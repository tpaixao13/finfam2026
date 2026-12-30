import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { brl, dateBR } from '../lib/format'
import { useAction, useSession } from '../lib/session'
import type { Goal, GoalSquare, Investment } from '../lib/types'
import type { BankInvestments } from '../pages/BankInvestments'
import { Button, Field, Modal, Money, Segmented, Select } from './ui'

const SQUARE_COUNTS = [50, 100, 200, 300, 365, 500]

/** Campos do formulário exclusivos deste tipo: quantidade, ordem e prévia dos valores. */
export function SquaresFields({ total, count, order, onCount, onOrder }: {
  total: number; count: string; order: string; onCount: (v: string) => void; onOrder: (v: string) => void }) {
  return (
    <>
      <Field label="Em quantos quadrados">
        <Select value={count} onChange={(e) => onCount(e.target.value)}
          options={SQUARE_COUNTS.map((n) => ({ value: String(n), label: `${n} quadrados` }))} />
      </Field>
      {/* sem <Field>: um <label> em volta faria o clique no título marcar a primeira opção */}
      <div className="field squares-order">
        <span className="field-label" aria-hidden>Valores na grade</span>
        <Segmented ariaLabel="Valores na grade" value={order} onChange={onOrder}
          options={[{ value: 'mix', label: 'Embaralhados' }, { value: 'seq', label: 'Em ordem' }]} />
      </div>
      <SquaresPreview total={total} count={Number(count)} />
    </>
  )
}

/** Faixa aproximada dos valores, ou o mínimo que falta (1 centavo no menor quadrado, como no backend). */
function SquaresPreview({ total, count }: { total: number; count: number }) {
  if (!Number.isFinite(total) || total <= 0) return null
  const sum = count * (count + 1) / 2
  if (total < sum / 100) return <p className="span-2 form-error" role="status">Para {count} quadrados, o total mínimo é {brl(sum / 100)}.</p>
  return <p className="span-2 invoice-hint" role="status">{count} quadrados, de cerca de <b>{brl(total / sum)}</b> a <b>{brl(total * count / sum)}</b>, somando <b>{brl(total)}</b>.</p>
}

/** Grade de quadrados: clicar pinta (depósito) ou desfaz. Rola por dentro para o card não crescer sem fim. */
export function SquaresBoard({ goal, onChanged }: { goal: Goal; onChanged: () => void }) {
  const [picked, setPicked] = useState<GoalSquare | null>(null)
  const squares = goal.squares ?? []
  // mesma precisão na grade inteira; valores longos ("3.921,59") pedem quadrados maiores
  const digits = squares.some((s) => !Number.isInteger(s.amount)) ? 2 : 0
  const format = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: digits, maximumFractionDigits: digits })
  const long = squares.some((s) => format.format(s.amount).length > 6)
  return (
    <>
      <div className={`squares${long ? ' squares-long' : ''}`} role="group" aria-label={`Quadrados da meta ${goal.title}`}>
        {squares.map((s) => (
          <button key={s.id} type="button" className={`square${s.paid_at ? ' on' : ''}`} onClick={() => setPicked(s)}
            aria-haspopup="dialog" aria-label={`${brl(s.amount)}${s.paid_at ? ', depositado' : ''}`}>
            {format.format(s.amount)}
          </button>
        ))}
      </div>
      <PaintModal goal={goal} square={picked} onClose={() => setPicked(null)} onDone={onChanged} />
    </>
  )
}

function PaintModal({ goal, square, onClose, onDone }:
  { goal: Goal; square: GoalSquare | null; onClose: () => void; onDone: () => void }) {
  const act = useAction()
  const { meta } = useSession()
  const [bank, setBank] = useState('')
  const [investment, setInvestment] = useState('')
  const [busy, setBusy] = useState(false)
  const undo = !!square?.paid_at
  const path = square ? `/goals/${goal.id}/squares/${square.id}` : ''
  const { list: investments, hint: investmentsHint } = useInvestmentChoices(!!square && !undo, goal.title)
  const chosen = investments.find((i) => i.value === investment)

  async function confirm(e: React.FormEvent) {
    e.preventDefault()
    if (!square) return
    setBusy(true)
    const r = await act(() => undo ? api.del<{ message: string }>(path) : api.post<{ message: string }>(path,
      { bank: bank || null, investment_id: chosen && !chosen.fromBank ? Number(investment.slice(1)) : null,
        bank_investment_id: chosen?.fromBank ? Number(investment.slice(1)) : null }))
    setBusy(false)
    if (r) { setBank(''); setInvestment(''); onClose(); onDone() }
  }

  return (
    <Modal open={!!square} onClose={onClose} title={undo ? 'Desfazer depósito' : 'Depositar na meta'}
      footer={<><Button variant="ghost" onClick={onClose}>Cancelar</Button>
        <Button type="submit" form="paint-form" busy={busy} variant={undo ? 'danger' : 'primary'}>{undo ? 'Desfazer depósito' : 'Pintar quadrado'}</Button></>}>
      {square && (
        <form id="paint-form" className="form-grid" onSubmit={confirm}>
          <p className="span-2"><Money value={square.amount} tone={undo ? 'income' : undefined} className="paint-value" /></p>
          {undo ? (
            <p className="span-2 muted">Depositado em {dateBR(square.paid_at)}{square.bank ? ` · ${square.bank}` : ''}{square.investment ? ` · aplicado em ${square.investment}` : ''}.
              {' '}O quadrado volta a ficar em branco e o valor sai de "{goal.title}"{square.investment_id ? ' e do aporte em Investimentos' : ''}.</p>
          ) : (
            <>
              <p className="span-2 muted">O quadrado fica pintado e o valor entra em "{goal.title}".</p>
              <Field label="Saiu de qual conta? (opcional)" className="span-2">
                <Select value={bank} onChange={(e) => setBank(e.target.value)} placeholder="Não informar" options={meta?.banks ?? []} />
              </Field>
              <Field label="Aplicou em algum investimento? (opcional)" className="span-2"
                hint={chosen ? (chosen.fromBank ? 'Investimento do banco: o FinFam só anota onde foi aplicado. O saldo o banco atualiza na próxima leitura.'
                  : 'O valor entra como aporte nesse investimento, com o mesmo tipo e taxa, e aparece em Investimentos.') : investmentsHint}>
                <Select value={investment} onChange={(e) => setInvestment(e.target.value)} placeholder="Não, ficou na conta"
                  options={investments} />
              </Field>
            </>
          )}
        </form>
      )}
    </Modal>
  )
}

interface InvestmentChoice { value: string; label: string; fromBank: boolean }

/** Onde o depósito pode ter sido aplicado: investimentos lançados no FinFam (renda fixa em R$, viram aporte)
 *  e os que o banco informa pelo Open Finance (só anotados). `hint` diz por que a lista está vazia. */
function useInvestmentChoices(open: boolean, goalTitle: string) {
  const [state, setState] = useState<{ list: InvestmentChoice[]; hint?: string }>({ list: [] })
  useEffect(() => {
    if (!open) return
    let alive = true
    setState({ list: [], hint: 'Carregando seus investimentos…' })
    Promise.all([
      api.get<{ fixed: Investment[] }>('/investments'),
      api.get<BankInvestments>('/pluggy/investments').catch(() => null),
    ]).then(([mine, bank]) => {
      const manual = mine.fixed
        .filter((i) => i.currency === 'BRL' && !(i.description ?? '').endsWith(` · ${goalTitle}`))
        .map((i) => ({ value: `f${i.id}`, fromBank: false,
          label: `${i.description || i.investment_type} · ${i.annual_rate.toLocaleString('pt-BR')}% a.a.${i.user_name ? ` · ${i.user_name}` : ''}` }))
      const banks = (bank?.enabled ? bank.items : []).filter((i) => i.currency === 'BRL')
        .map((i) => ({ value: `b${i.id}`, fromBank: true, label: `${i.name} · ${i.bank} (do banco)` }))
      const list = [...manual, ...banks]
      if (alive) setState({ list, hint: list.length ? undefined : 'Você ainda não tem investimento em reais. Cadastre em Investimentos para aplicar aqui.' })
    }).catch((e: unknown) => { if (alive) setState({ list: [], hint: `Não deu para carregar os investimentos: ${e instanceof Error ? e.message : 'erro'}` }) })
    return () => { alive = false }
  }, [open, goalTitle])
  return state
}
