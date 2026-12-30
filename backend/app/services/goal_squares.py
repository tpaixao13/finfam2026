"""Meta em quadradinhos: o total dividido em quadrados de valor crescente (1, 2, 3 … n).

Cada quadrado vale i / (1 + 2 + … + n) do total. O arredondamento é pelo maior resto,
então a soma bate exatamente com o total e nenhum quadrado fica com zero.
Valores inteiros (R$) quando o total é inteiro e dá ao menos R$ 1 no menor quadrado;
senão, em centavos.
"""
import random
from datetime import date
from decimal import Decimal

from sqlalchemy import func

from app.core.db import db
from app.core.types import utcnow
from app.models import Goal, GoalSquare, Investment
from app.services.finance import brl

COUNTS = (50, 100, 200, 300, 365, 500)
MAX_GOALS = 20  # por pessoa, contando as arquivadas (cada uma tem até 500 linhas)


class SquaresError(ValueError):
    pass


def _triangle(n: int) -> int:
    return n * (n + 1) // 2


def min_total(n: int) -> Decimal:
    """Menor total possível: 1 centavo no menor quadrado."""
    return Decimal(_triangle(n)) / 100


def split(total: Decimal, n: int) -> list[Decimal]:
    """Valores do 1º ao n-ésimo quadrado, somando exatamente `total`."""
    if n not in COUNTS:
        raise SquaresError(f'Quantidade de quadrados: escolha entre {", ".join(map(str, COUNTS))}.')
    tri = _triangle(n)
    whole = total == total.to_integral_value() and total >= tri
    unit = Decimal(1) if whole else Decimal('0.01')
    units = int(total / unit)
    if units < tri:
        raise SquaresError(f'Para {n} quadrados, o total mínimo é {brl(min_total(n))}.')
    base = [i * units // tri for i in range(1, n + 1)]
    rest = units - sum(base)
    # o que sobrou vai para os maiores restos (empate: o quadrado maior)
    order = sorted(range(n), key=lambda k: ((k + 1) * units % tri, k), reverse=True)
    for k in order[:rest]:
        base[k] += 1
    return [Decimal(v) * unit for v in base]


def build(goal: Goal, n: int, shuffle: bool) -> None:
    """Cria os quadrados da meta (embaralhados na grade, se pedido)."""
    values = split(Decimal(goal.target_amount), n)
    slots = list(range(n))
    if shuffle:
        random.shuffle(slots)
    goal.squares = [GoalSquare(user_id=goal.user_id, number=i + 1, slot=slots[i], amount=v)
                    for i, v in enumerate(values)]


def label(inv: Investment) -> str:
    return inv.description or inv.investment_type


def _monthly(goal: Goal, base: Investment) -> Investment:
    """O aporte do mês desta meta nesse investimento (mesmo dono, tipo e taxa); cria vazio se não houver.
    Um aporte por mês, e não um por quadrado, para a meta de 500 quadrados não lotar Investimentos."""
    if base.crypto_coin or (base.currency or 'BRL') != 'BRL':
        raise SquaresError('Escolha um investimento em reais (renda fixa): o quadrado é em R$.')
    today = date.today()
    suffix = f' · {goal.title}'
    name = label(base).removesuffix(suffix)  # escolheu o próprio aporte de outro mês: não repete o nome da meta
    fields = dict(user_id=base.user_id, description=name[:200 - len(suffix)] + suffix, currency='BRL',
                  investment_type=base.investment_type, annual_rate=base.annual_rate, year=today.year, month=today.month)
    inv = Investment.query.filter_by(crypto_coin=None, **fields).first()
    if inv is None:
        inv = Investment(amount=Decimal(0), **fields)
        db.session.add(inv)
        db.session.flush()
    return inv


def _claim(square: GoalSquare, painted: bool, values: dict) -> None:
    """Muda o quadrado só se ele ainda estiver no estado esperado (UPDATE condicional): dois cliques ao mesmo
    tempo não pintam nem desfazem duas vezes, e o aporte não recebe o valor em dobro."""
    state = GoalSquare.paid_at.isnot(None) if painted else GoalSquare.paid_at.is_(None)
    n = (GoalSquare.query.filter(GoalSquare.id == square.id, state)
         .update(values, synchronize_session=False))
    if n != 1:
        db.session.rollback()
        raise SquaresError('Esse quadrado ainda não foi pintado.' if painted else 'Esse quadrado já está pintado.')


def paint(goal: Goal, square: GoalSquare, bank: str | None, base: Investment | None = None,
          applied_to: str | None = None) -> None:
    """Pinta o quadrado; com `base` (já conferido como da família), soma o valor no aporte do mês.
    `applied_to` é um investimento do banco: só anota o nome — o banco atualiza o saldo sozinho, e lançar
    aporte aqui contaria o dinheiro duas vezes.
    Primeiro trava o quadrado (e com ele a escrita no banco), depois acha o aporte: um "desfazer" ao mesmo
    tempo não consegue apagar o aporte entre achar e somar."""
    _claim(square, False, {'paid_at': utcnow(), 'bank': (bank or '').strip()[:60] or None, 'investment_id': None,
                           'applied_to': (applied_to or '')[:120] or None})
    if base:
        inv = _monthly(goal, base)  # recusa (cripto, outra moeda) desfaz tudo: o router não confirma
        # soma no banco, arredondada: o SQLite faz conta em ponto flutuante
        Investment.query.filter(Investment.id == inv.id).update(
            {'amount': func.round(Investment.amount + square.amount, 2)}, synchronize_session=False)
        GoalSquare.query.filter(GoalSquare.id == square.id).update({'investment_id': inv.id}, synchronize_session=False)
    db.session.expire_all()


def own_investment(square: GoalSquare, uids: list[int]) -> Investment | None:
    """O aporte do quadrado, só se ainda for da família (defesa contra id reaproveitado)."""
    inv = square.investment
    return inv if inv is not None and inv.user_id in uids else None


def unpaint(square: GoalSquare, uids: list[int]) -> bool:
    """Desfaz o quadrado e tira o valor dele do aporte que lançou (o aporte zerado some).
    Devolve False quando o aporte ficou menor que o quadrado (mexido por fora) e ficou como está."""
    inv = own_investment(square, uids)
    _claim(square, True, {'paid_at': None, 'bank': None, 'investment_id': None, 'applied_to': None})
    ok = True
    if inv is not None:
        q = Investment.query.filter(Investment.id == inv.id)
        ok = q.filter(func.round(Investment.amount, 2) >= square.amount).update(
            {'amount': func.round(Investment.amount - square.amount, 2)}, synchronize_session=False) == 1
        if q.filter(func.round(Investment.amount, 2) <= 0).delete(synchronize_session=False):
            GoalSquare.query.filter(GoalSquare.investment_id == inv.id).update(
                {'investment_id': None}, synchronize_session=False)
    db.session.expire_all()
    return ok


def saved(goal: Goal) -> float:
    return float(sum((s.amount for s in goal.squares if s.paid_at), Decimal(0)))


def painted(goal: Goal) -> int:
    return sum(1 for s in goal.squares if s.paid_at)


def coaching(goal: Goal, remaining: float) -> str:
    total, done = len(goal.squares), painted(goal)
    if not total:
        return ''
    if not done:
        low = min(s.amount for s in goal.squares)
        high = max(s.amount for s in goal.squares)
        return f'Pinte um quadrado a cada depósito: são {total}, de {brl(low)} a {brl(high)}.'
    return f'Faltam {total - done} de {total} quadrados ({brl(remaining)}).'
