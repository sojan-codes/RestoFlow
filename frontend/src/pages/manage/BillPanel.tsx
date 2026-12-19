import { useQuery } from '@tanstack/react-query'
import {
  Banknote,
  CreditCard,
  ExternalLink,
  Percent,
  ReceiptText,
  Split,
  TicketPercent,
  Undo2,
  X,
} from 'lucide-react'
import { useRef, useState } from 'react'

import { apiGet, apiPost, type Schemas } from '../../api/client'
import { Stepper } from '../../components/DishSheet'
import { Field, Form, fieldErrors } from '../../components/form'
import { BillLines, BillSums, METHOD, SimulatedMark, type Bill } from '../../components/Receipt'
import { Badge, Button, Dialog, ErrorNotice, Loading, Segments } from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatMoney, formatTime } from '../../lib/format'
import { useBranch, useRestaurant } from '../../lib/restaurant'
import { newKey } from '../../lib/visit'

type SessionBills = Schemas['SessionBills']

const live = (branchId: string) => [['live', branchId]]

export function useSessionBills(sessionId: string) {
  const { branch, branchApi, allowed } = useBranch()
  return useQuery({
    queryKey: ['live', branch.id, 'bills', sessionId],
    queryFn: ({ signal }) =>
      apiGet<SessionBills>(`${branchApi}/sessions/${sessionId}/bills/`, signal),
    enabled: allowed('bill.view'),
  })
}

/** Everything about paying for one party: what is left, the bills, and taking money. */
export function BillPanel({ sessionId }: { sessionId: string }) {
  const { branch, branchApi, allowed } = useBranch()
  const { restaurant } = useRestaurant()
  const data = useSessionBills(sessionId)
  const [picking, setPicking] = useState(false)
  const [picks, setPicks] = useState<Record<string, number>>({})
  const create = useAction(
    (items?: { order_item_id: string; quantity: number }[]) =>
      apiPost(`${branchApi}/sessions/${sessionId}/bills/`, items ? { items } : {}),
    {
      refresh: live(branch.id),
      onSuccess: () => {
        setPicking(false)
        setPicks({})
      },
    },
  )
  if (!data.data) return data.error ? <ErrorNotice error={data.error} /> : <Loading />
  const { bills, unbilled, unpaid } = data.data
  const chosen = Object.entries(picks).filter(([, quantity]) => quantity > 0)
  const shown = bills.filter((bill) => bill.status !== 'void')
  return (
    <div className="space-y-5">
      <p className="flex items-center justify-between rounded-lg bg-brand-soft px-4 py-3 font-semibold">
        Still to pay
        <span className="tabular text-xl font-bold">{formatMoney(unpaid, restaurant.currency)}</span>
      </p>
      <ErrorNotice error={create.error} />
      {unbilled.length > 0 && allowed('bill.manage') && (
        <div className="rounded-lg border border-line p-4">
          <p className="mb-2 font-bold">Not on a bill yet</p>
          <ul className="divide-y divide-line">
            {unbilled.map((item) => (
              <li key={item.order_item_id} className="flex items-center gap-3 py-2">
                <span className="grow">
                  {item.quantity} × {item.name}
                  <span className="block text-sm text-muted">{item.ordered_by}</span>
                </span>
                {picking ? (
                  <Stepper
                    label={`How many ${item.name} on this bill`}
                    min={0}
                    max={item.quantity}
                    value={picks[item.order_item_id] ?? 0}
                    onChange={(quantity) => setPicks({ ...picks, [item.order_item_id]: quantity })}
                  />
                ) : (
                  <span className="tabular">
                    {formatMoney(Number(item.unit_price) * item.quantity, restaurant.currency)}
                  </span>
                )}
              </li>
            ))}
          </ul>
          <div className="mt-3 flex flex-wrap gap-2">
            {picking ? (
              <>
                <Button
                  variant="primary"
                  disabled={chosen.length === 0}
                  busy={create.isPending}
                  onClick={() =>
                    create.mutate(
                      chosen.map(([order_item_id, quantity]) => ({ order_item_id, quantity })),
                    )
                  }
                >
                  Make a bill of these
                </Button>
                <Button onClick={() => setPicking(false)}>Back</Button>
              </>
            ) : (
              <>
                <Button
                  variant="primary"
                  busy={create.isPending}
                  onClick={() => create.mutate(undefined)}
                >
                  <ReceiptText aria-hidden /> One bill for everything
                </Button>
                <Button onClick={() => setPicking(true)}>
                  <Split aria-hidden /> Split by dish
                </Button>
              </>
            )}
          </div>
        </div>
      )}
      {shown.map((bill) => (
        <BillCard key={bill.id} bill={bill} />
      ))}
    </div>
  )
}

const STATUS = {
  open: <Badge tone="warn">To pay</Badge>,
  paid: <Badge tone="good">Paid</Badge>,
  void: <Badge tone="bad">Cancelled</Badge>,
}

export function BillCard({ bill }: { bill: Bill }) {
  const { restaurant } = useRestaurant()
  const { branch, branchApi, allowed } = useBranch()
  const [doing, setDoing] = useState<'void' | 'reduce' | null>(null)
  const [refunding, setRefunding] = useState<Schemas['Payment'] | null>(null)
  const untouched = bill.status === 'open' && bill.payments.length === 0
  const drop = useAction(
    (reduction: string) =>
      apiPost(`${branchApi}/bills/${bill.id}/reductions/${reduction}/remove/`),
    { refresh: live(branch.id) },
  )
  const over = Number(bill.outstanding) < 0
  return (
    <article className="rounded-lg border border-line">
      <header className="flex flex-wrap items-center gap-2 border-b border-line bg-canvas/60 px-4 py-2.5">
        <h3 className="font-bold">Bill {bill.number}</h3>
        {STATUS[bill.status]}
        {bill.is_simulated && <SimulatedMark />}
        <a
          href={`/r/${restaurant.slug}/receipt/${bill.receipt_token}`}
          target="_blank"
          rel="noreferrer"
          className="ml-auto inline-flex min-h-9 items-center gap-1.5 text-sm font-semibold text-brand hover:underline"
        >
          Receipt <ExternalLink className="size-4" aria-hidden />
        </a>
      </header>
      <div className="p-4">
        <BillLines bill={bill} people />
        <BillSums bill={bill} />
        {untouched && bill.reductions.length > 0 && allowed('discount.apply') && (
          <p className="mt-1 flex flex-wrap gap-3 text-sm">
            {bill.reductions.map((reduction) => (
              <button
                key={reduction.id}
                type="button"
                className="inline-flex items-center gap-1 text-bad underline"
                onClick={() => drop.mutate(reduction.id)}
              >
                <X className="size-3.5" aria-hidden /> Take off {reduction.name}
              </button>
            ))}
          </p>
        )}
        {bill.void_reason && <p className="mt-2 text-muted">Cancelled: {bill.void_reason}</p>}
        {bill.payments.length > 0 && (
          <ul className="mt-3 divide-y divide-line rounded-md bg-canvas px-3">
            {bill.payments.map((payment) => {
              const left = Number(payment.amount) - Number(payment.refunded)
              return (
                <li key={payment.id} className="flex flex-wrap items-center gap-2 py-2">
                  <span className="font-semibold">{METHOD[payment.method]}</span>
                  {payment.is_simulated && <SimulatedMark />}
                  <span className="text-sm text-muted">
                    {[payment.paid_by, formatTime(payment.created_at, undefined)]
                      .filter(Boolean)
                      .join(' · ')}
                  </span>
                  {payment.status !== 'verified' && (
                    <Badge tone={payment.status === 'pending' ? 'info' : 'neutral'}>
                      {payment.status === 'pending' ? 'In progress' : 'Not paid'}
                    </Badge>
                  )}
                  {Number(payment.refunded) > 0 && (
                    <Badge tone="warn">
                      {formatMoney(payment.refunded, bill.currency)} given back
                    </Badge>
                  )}
                  <span className="tabular ml-auto">
                    {formatMoney(payment.amount, bill.currency)}
                  </span>
                  {payment.status === 'verified' && left > 0 && allowed('refund.create') && (
                    <Button
                      size="small"
                      variant="quiet"
                      onClick={() => setRefunding(payment)}
                      aria-label={`Give back money from the ${METHOD[payment.method]} payment`}
                    >
                      <Undo2 aria-hidden />
                    </Button>
                  )}
                </li>
              )
            })}
          </ul>
        )}
        {over && (
          <p className="mt-3 font-semibold text-bad">
            {formatMoney(-Number(bill.outstanding), bill.currency)} too much was paid. Please give it
            back.
          </p>
        )}
        <ErrorNotice error={drop.error} />
        {bill.status === 'open' && allowed('payment.record') && <TakeMoney bill={bill} />}
        {untouched && (
          <div className="mt-4 flex flex-wrap gap-2 border-t border-line pt-4">
            {allowed('discount.apply') && (
              <Button size="small" onClick={() => setDoing('reduce')}>
                <TicketPercent aria-hidden /> Discount or code
              </Button>
            )}
            {allowed('bill.manage') && (
              <Button size="small" variant="danger" onClick={() => setDoing('void')}>
                Cancel this bill
              </Button>
            )}
          </div>
        )}
      </div>
      {doing === 'void' && <VoidDialog bill={bill} onClose={() => setDoing(null)} />}
      {doing === 'reduce' && <ReduceDialog bill={bill} onClose={() => setDoing(null)} />}
      {refunding && (
        <RefundDialog payment={refunding} bill={bill} onClose={() => setRefunding(null)} />
      )}
    </article>
  )
}

function TakeMoney({ bill }: { bill: Bill }) {
  const { branch, branchApi } = useBranch()
  const left = Number(bill.outstanding)
  const [method, setMethod] = useState<'cash' | 'card'>('cash')
  const [parts, setParts] = useState(1)
  const [typed, setTyped] = useState<string | null>(null)
  const [tendered, setTendered] = useState('')
  const key = useRef(newKey())
  // Whole paisa, and the last one pays what rounding left over.
  const share = parts > 1 ? (Math.floor((left * 100) / parts) / 100).toFixed(2) : left.toFixed(2)
  const amount = typed ?? share
  const take = useAction(
    () =>
      apiPost(
        `${branchApi}/bills/${bill.id}/payments/`,
        { method, amount, tendered: method === 'cash' && tendered ? tendered : null },
        { 'Idempotency-Key': key.current },
      ),
    {
      refresh: live(branch.id),
      success: 'Payment recorded',
      onSuccess: () => {
        key.current = newKey()
        setTyped(null)
        setTendered('')
        setParts(Math.max(parts - 1, 1))
      },
    },
  )
  const change = Number(tendered) - Number(amount)
  const errors = fieldErrors(take.error)
  const input = 'mt-1 min-h-12 w-full rounded-md border border-line bg-surface px-3 text-lg tabular'
  return (
    <form
      className="mt-4 space-y-4 rounded-lg bg-canvas p-4"
      onSubmit={(event) => {
        event.preventDefault()
        take.mutate()
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segments
          label="How they pay"
          value={method}
          onChange={setMethod}
          options={[
            [
              'cash',
              <span key="cash" className="inline-flex items-center gap-1.5">
                <Banknote className="size-4" aria-hidden /> Cash
              </span>,
            ],
            [
              'card',
              <span key="card" className="inline-flex items-center gap-1.5">
                <CreditCard className="size-4" aria-hidden /> Card
              </span>,
            ],
          ]}
        />
        <div className="flex items-center gap-2 text-sm">
          <span>Split equally</span>
          <Stepper
            label="Number of people paying"
            min={1}
            max={30}
            value={parts}
            onChange={(next) => {
              setParts(next)
              setTyped(null)
            }}
          />
        </div>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="text-sm font-semibold">
          Amount
          <input
            type="number"
            step="0.01"
            min="0.01"
            max={left}
            required
            value={amount}
            onChange={(event) => setTyped(event.target.value)}
            className={input}
          />
          {errors.amount && <span className="font-normal text-bad">{errors.amount.join(' ')}</span>}
        </label>
        {method === 'cash' && (
          <label className="text-sm font-semibold">
            Cash handed over <span className="font-normal text-muted">(optional)</span>
            <input
              type="number"
              step="0.01"
              min={amount}
              value={tendered}
              onChange={(event) => setTendered(event.target.value)}
              className={input}
            />
          </label>
        )}
      </div>
      {method === 'cash' && change > 0 && (
        <p className="flex justify-between rounded-md bg-accent px-4 py-2 text-lg font-bold text-[#2a1c00]">
          Change <span className="tabular">{formatMoney(change.toFixed(2), bill.currency)}</span>
        </p>
      )}
      {method === 'card' && (
        <p className="text-sm text-muted">
          Take the card on your own terminal first. This only notes that it went through.
        </p>
      )}
      {!errors.amount && <ErrorNotice error={take.error} />}
      <Button type="submit" variant="primary" size="large" className="w-full" busy={take.isPending}>
        Record {formatMoney(Number(amount) || 0, bill.currency)}
      </Button>
    </form>
  )
}

function VoidDialog({ bill, onClose }: { bill: Bill; onClose: () => void }) {
  const { branch, branchApi } = useBranch()
  const save = useAction(
    (values: Record<string, string>) => apiPost(`${branchApi}/bills/${bill.id}/void/`, values),
    { refresh: live(branch.id), success: 'Bill cancelled', onSuccess: onClose },
  )
  return (
    <Dialog title={`Cancel bill ${bill.number}`} onClose={onClose}>
      <Form onSubmit={save.mutate} error={save.error}>
        <p className="text-muted">The dishes can then go on a new bill. The number stays used.</p>
        <Field name="reason" label="Reason" maxLength={200} errors={fieldErrors(save.error)} />
        <Button type="submit" variant="danger" busy={save.isPending}>
          Cancel the bill
        </Button>
      </Form>
    </Dialog>
  )
}

function ReduceDialog({ bill, onClose }: { bill: Bill; onClose: () => void }) {
  const { branch, branchApi } = useBranch()
  const discounts = useQuery({
    queryKey: ['branch-discounts', branch.id],
    queryFn: ({ signal }) => apiGet<Schemas['DiscountList']>(`${branchApi}/discounts/`, signal),
  })
  const apply = useAction(
    (data: { discount_id?: string; code?: string }) =>
      apiPost(`${branchApi}/bills/${bill.id}/reductions/`, data),
    { refresh: live(branch.id), success: 'Taken off the bill', onSuccess: onClose },
  )
  return (
    <Dialog title="Discount or code" onClose={onClose}>
      {!!discounts.data?.results.length && (
        <div className="mb-6 grid gap-2">
          {discounts.data.results.map((discount) => (
            <Button
              key={discount.id}
              className="justify-between"
              onClick={() => apply.mutate({ discount_id: discount.id })}
            >
              <span className="inline-flex items-center gap-2">
                <Percent aria-hidden className="text-brand" /> {discount.name}
              </span>
              {discount.kind === 'percent'
                ? `${Number(discount.value)}%`
                : formatMoney(discount.value, bill.currency)}
            </Button>
          ))}
        </div>
      )}
      <Form onSubmit={({ code }) => apply.mutate({ code })} error={apply.error}>
        <Field
          name="code"
          label="Coupon code"
          maxLength={30}
          autoComplete="off"
          errors={fieldErrors(apply.error)}
        />
        <Button type="submit" variant="primary" busy={apply.isPending}>
          Use the code
        </Button>
      </Form>
    </Dialog>
  )
}

function RefundDialog({
  payment,
  bill,
  onClose,
}: {
  payment: Schemas['Payment']
  bill: Bill
  onClose: () => void
}) {
  const { branch, branchApi } = useBranch()
  const key = useRef(newKey())
  const left = (Number(payment.amount) - Number(payment.refunded)).toFixed(2)
  const save = useAction(
    (values: Record<string, string>) =>
      apiPost(`${branchApi}/payments/${payment.id}/refund/`, values, {
        'Idempotency-Key': key.current,
      }),
    { refresh: live(branch.id), success: 'Refund recorded', onSuccess: onClose },
  )
  const errors = fieldErrors(save.error)
  return (
    <Dialog title="Give money back" onClose={onClose}>
      <Form onSubmit={save.mutate} error={save.error}>
        <p className="text-muted">
          {payment.is_simulated
            ? 'This payment was simulated, so there is no real money to give back.'
            : 'Hand over the money or refund it on your terminal. This records it, with your name. Loyalty points earned with it are taken back in the same proportion.'}
        </p>
        <Field
          name="amount"
          label={`Amount, at most ${formatMoney(left, bill.currency)}`}
          type="number"
          step="0.01"
          min="0.01"
          max={left}
          defaultValue={left}
          errors={errors}
        />
        <Field name="reason" label="Reason" maxLength={200} errors={errors} />
        <Button type="submit" variant="danger" busy={save.isPending}>
          Record the refund
        </Button>
      </Form>
    </Dialog>
  )
}
