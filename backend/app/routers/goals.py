"""Metas financeiras."""
from datetime import date as _date, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.types import utcnow
from app.core.db import db, get_or_404
from app.core.deps import Ctx, Period, get_ctx, get_period
from app.models import BankConnection, BankInvestment, Goal, GoalSquare, Investment
from app.services import goal_squares
from app.services.goal_service import calculate, calculate_all
from app.services.finance import brl
from app.services.serializers import goal_out
from app.routers.pluggy import _seen as seen_connections  # bancos que a pessoa enxerga

router = APIRouter(prefix='/goals', tags=['goals'])

GoalType = Literal['saving', 'spending_limit', 'debt_reduction', 'squares']


class GoalIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    type: GoalType
    target_amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    category: str | None = Field(None, max_length=50)
    due_date: _date | None = None
    start_date: _date | None = None
    user_id: int | None = None
    squares_count: int | None = Field(None, description='Só na meta em quadradinhos: ' + ', '.join(map(str, goal_squares.COUNTS)))
    shuffle: bool = Field(True, description='Quadradinhos: valores embaralhados na grade')


class PaintIn(BaseModel):
    bank: str | None = Field(None, max_length=60)
    investment_id: int | None = Field(None, gt=0, le=2**63 - 1, description='Lança o valor como aporte neste investimento (renda fixa em R$)')
    bank_investment_id: int | None = Field(None, gt=0, le=2**63 - 1,
                                           description='Investimento do banco (Open Finance) onde foi aplicado: só anota')


class GoalUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=120)
    type: GoalType | None = None
    target_amount: Decimal | None = Field(None, gt=0, max_digits=12, decimal_places=2)
    category: str | None = Field(None, max_length=50)
    due_date: _date | None = None


def _get(ctx: Ctx, goal_id: int) -> Goal:
    return get_or_404(Goal.query.filter(Goal.id == goal_id, Goal.user_id.in_(ctx.uids)),
                      'Meta não encontrada.')


def _square(ctx: Ctx, goal_id: int, square_id: int) -> tuple[Goal, GoalSquare]:
    goal = _get(ctx, goal_id)
    if not goal.active:
        _bad(goal_squares.SquaresError('Meta arquivada: os quadrados não mudam mais.'))
    square = get_or_404(GoalSquare.query.filter(GoalSquare.id == square_id, GoalSquare.goal_id == goal.id),
                        'Quadrado não encontrado.')
    return goal, square


def _bad(exc: Exception):
    raise HTTPException(400, str(exc))


def _saved(goal: Goal, ctx: Ctx, message: str) -> dict:
    now = datetime.now()
    return {'message': message, 'goal': goal_out(calculate(goal, ctx.uids, now.month, now.year))}


@router.get('', summary='Metas ativas com progresso e coaching')
def list_goals(period: Period = Depends(get_period), ctx: Ctx = Depends(get_ctx)):
    goals = (Goal.query.filter(Goal.user_id.in_(ctx.uids), Goal.active == True)  # noqa: E712
             .order_by(Goal.created_at).all())
    return {'month': period.month, 'year': period.year,
            'goals': [goal_out(d) for d in calculate_all(goals, ctx.uids, period.month, period.year)]}


@router.post('', status_code=201, summary='Cria meta')
def create(body: GoalIn, ctx: Ctx = Depends(get_ctx)):
    goal = Goal(user_id=ctx.member(body.user_id).id, title=body.title.strip(), type=body.type,
                target_amount=body.target_amount, category=(body.category or '').strip() or None,
                due_date=body.due_date, start_date=body.start_date or _date.today())
    if body.type == 'squares':
        if Goal.query.filter(Goal.user_id == goal.user_id, Goal.type == 'squares').count() >= goal_squares.MAX_GOALS:
            _bad(goal_squares.SquaresError(f'Limite de {goal_squares.MAX_GOALS} metas em quadradinhos por pessoa.'))
        goal.category = None
        try:
            goal_squares.build(goal, body.squares_count or 0, body.shuffle)
        except goal_squares.SquaresError as exc:
            _bad(exc)
    db.session.add(goal)
    db.session.commit()
    return _saved(goal, ctx, f'Meta "{goal.title}" criada com sucesso!')


@router.patch('/{goal_id}', summary='Edita meta')
def update(goal_id: int, body: GoalUpdate, ctx: Ctx = Depends(get_ctx)):
    goal = _get(ctx, goal_id)
    sent = body.model_fields_set
    squares = 'squares' in (goal.type, body.type)
    if squares and (body.type not in (None, goal.type) or 'target_amount' in sent and body.target_amount != goal.target_amount):
        _bad(goal_squares.SquaresError('Na meta em quadradinhos o tipo e o valor não mudam: crie uma meta nova.'))
    if body.title:
        goal.title = body.title.strip()
    if body.type:
        goal.type = body.type
    if body.target_amount:
        goal.target_amount = body.target_amount
    if 'category' in sent and not squares:
        goal.category = (body.category or '').strip() or None
    if 'due_date' in sent:
        goal.due_date = body.due_date
    db.session.commit()
    return _saved(goal, ctx, f'Meta "{goal.title}" atualizada!')


@router.post('/{goal_id}/squares/{square_id}', summary='Quadradinhos: pinta o quadrado (depósito feito)')
def paint_square(goal_id: int, square_id: int, body: PaintIn | None = None, ctx: Ctx = Depends(get_ctx)):
    goal, square = _square(ctx, goal_id, square_id)
    body = body or PaintIn()
    base = None
    if body.investment_id is not None:
        base = get_or_404(Investment.query.filter(Investment.id == body.investment_id,
                                                  Investment.user_id.in_(ctx.uids)), 'Investimento não encontrado.')
    applied = None
    if body.bank_investment_id is not None:
        if base is not None:
            _bad(goal_squares.SquaresError('Escolha um investimento só: o lançado no FinFam ou o do banco.'))
        bi = get_or_404(BankInvestment.query.join(BankConnection).filter(
            BankInvestment.id == body.bank_investment_id, seen_connections(ctx)), 'Investimento não encontrado.')
        applied = f'{bi.name or bi.subtype or "Investimento"} · {bi.connection.label}'
    try:
        goal_squares.paint(goal, square, body.bank, base, applied)
    except goal_squares.SquaresError as exc:
        db.session.rollback()
        _bad(exc)
    db.session.commit()
    left = len(goal.squares) - goal_squares.painted(goal)
    where = f' e aplicado em {goal_squares.label(base)}' if base else f' e anotado em {applied}' if applied else ''
    return _saved(goal, ctx, f'{brl(square.amount)} guardado{where}. ' + (
        f'Faltam {left} quadrados.' if left else '🎉 Todos os quadrados pintados!'))


@router.delete('/{goal_id}/squares/{square_id}', summary='Quadradinhos: desfaz o depósito do quadrado')
def unpaint_square(goal_id: int, square_id: int, ctx: Ctx = Depends(get_ctx)):
    goal, square = _square(ctx, goal_id, square_id)
    had_investment = goal_squares.own_investment(square, ctx.uids) is not None
    try:
        removed = goal_squares.unpaint(square, ctx.uids)
    except goal_squares.SquaresError as exc:
        _bad(exc)
    db.session.commit()
    note = ('' if not had_investment else ' O valor também saiu do aporte em Investimentos.' if removed
            else ' O aporte em Investimentos foi editado depois e ficou como está: ajuste por lá se quiser.')
    return _saved(goal, ctx, f'Depósito de {brl(square.amount)} desfeito.{note}')


@router.post('/{goal_id}/complete', summary='Marca meta como concluída')
def complete(goal_id: int, ctx: Ctx = Depends(get_ctx)):
    goal = _get(ctx, goal_id)
    goal.completed_at = utcnow()
    db.session.commit()
    return {'message': f'🎉 Meta "{goal.title}" concluída!'}


@router.delete('/{goal_id}', summary='Arquiva meta')
def archive(goal_id: int, ctx: Ctx = Depends(get_ctx)):
    goal = _get(ctx, goal_id)
    goal.active = False
    db.session.commit()
    return {'message': f'Meta "{goal.title}" arquivada.'}
