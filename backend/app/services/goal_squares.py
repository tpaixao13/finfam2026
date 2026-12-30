"""Meta em quadradinhos: o total dividido em quadrados de valor crescente (1, 2, 3 … n).

Cada quadrado vale i / (1 + 2 + … + n) do total. O arredondamento é pelo maior resto,
então a soma bate exatamente com o total e nenhum quadrado fica com zero.
Valores inteiros (R$) quando o total é inteiro e dá ao menos R$ 1 no menor quadrado;
senão, em centavos.
"""
import random
from decimal import Decimal

from app.core.types import utcnow
from app.models import Goal, GoalSquare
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


def paint(square: GoalSquare, bank: str | None) -> None:
    if square.paid_at:
        raise SquaresError('Esse quadrado já está pintado.')
    square.paid_at = utcnow()
    square.bank = (bank or '').strip()[:60] or None


def unpaint(square: GoalSquare) -> None:
    if not square.paid_at:
        raise SquaresError('Esse quadrado ainda não foi pintado.')
    square.paid_at = None
    square.bank = None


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
