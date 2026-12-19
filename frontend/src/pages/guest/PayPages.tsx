import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CircleCheck, CircleX, Clock, Printer, QrCode, Users, Wallet } from 'lucide-react'
import { QRCodeSVG } from 'qrcode.react'
import { useRef, useState } from 'react'
import { useParams } from 'react-router'

import { apiGet, apiPost, type Schemas } from '../../api/client'
import { Stepper } from '../../components/DishSheet'
import { Field, Form, fieldErrors } from '../../components/form'
import { BillLines, BillSums, METHOD, SimulatedMark, type Bill } from '../../components/Receipt'
import {
  Badge,
  Button,
  ButtonLink,
  Empty,
  ErrorNotice,
  Loading,
  Notice,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { Logo } from '../../lib/brand'
import { formatDateTime, formatMoney } from '../../lib/format'
import { useMe, useOwnPlaces } from '../../lib/session'
import { newKey, type Visit } from '../../lib/visit'

type GuestBills = Schemas['GuestBills']

const billsKey = (slug: string) => ['visit', slug, 'bills']

/** The "Pay" part of a visit: everything together, only one's own, or in equal parts. */
export function PayView({ slug, currency, visit }: { slug: string; currency: string; visit: Visit }) {
  const client = useQueryClient()
  const path = `/public/${slug}/bills/`
  const bills = useQuery({
    // Under the visit's key, so live events refresh it too.
    queryKey: billsKey(slug),
    queryFn: ({ signal }) => apiGet<GuestBills>(path, signal),
    refetchInterval: 30_000,
  })
  const store = (next: GuestBills) => client.setQueryData(billsKey(slug), next)
  const create = useAction((scope: 'all' | 'mine') => apiPost<GuestBills>(path, { scope }), {
    onSuccess: store,
  })
  if (!bills.data) {
    return bills.error ? (
      <ErrorNotice error={bills.error} retry={() => void bills.refetch()} />
    ) : (
      <Loading />
    )
  }
  const data = bills.data
  const billed = data.bills.reduce((sum, bill) => sum + Math.max(Number(bill.outstanding), 0), 0)
  const rest = Number(data.unpaid) - billed
  const mine = Number(data.mine)
  return (
    <div className="space-y-5 pt-4">
      {Number(data.unpaid) <= 0 && data.bills.length > 0 && (
        <div className="rounded-xl bg-good p-6 text-center text-white">
          <CircleCheck className="mx-auto size-10" aria-hidden />
          <p className="mt-2 font-display text-2xl font-bold">All paid. Thank you!</p>
        </div>
      )}
      {data.bills.length === 0 && rest <= 0 && (
        <Empty icon={Wallet} title="Nothing to pay yet" />
      )}
      {rest > 0.001 && (
        <section className="rounded-xl border border-line bg-surface p-5 shadow-card">
          <h2 className="text-xl font-bold">
            {data.bills.length ? 'Not on a bill yet' : 'Ready to pay?'}
          </h2>
          <p className="mt-1 text-muted">
            {formatMoney(rest.toFixed(2), currency)} before charges and tax. Once a bill is made, its
            dishes cannot be changed.
          </p>
          <ErrorNotice error={create.error} />
          <div className="mt-4 flex flex-wrap gap-3">
            <Button
              variant="accent"
              size="large"
              busy={create.isPending}
              onClick={() => create.mutate('all')}
            >
              <Users aria-hidden />
              {visit.people.length > 1 ? 'Bill for the whole table' : 'Make my bill'}
            </Button>
            {visit.people.length > 1 && mine > 0 && mine < rest - 0.001 && (
              <Button size="large" busy={create.isPending} onClick={() => create.mutate('mine')}>
                Only what I ordered, {formatMoney(mine, currency)}
              </Button>
            )}
          </div>
        </section>
      )}
      {data.bills.map((bill) => (
        <GuestBill
          key={bill.id}
          slug={slug}
          bill={bill}
          providers={data.providers}
          people={visit.people.length}
          store={store}
        />
      ))}
    </div>
  )
}

function GuestBill({
  slug,
  bill,
  providers,
  people,
  store,
}: {
  slug: string
  bill: Bill
  providers: GuestBills['providers']
  people: number
  store: (bills: GuestBills) => void
}) {
  const path = `/public/${slug}/bills/${bill.id}`
  const left = Number(bill.outstanding)
  const [parts, setParts] = useState(1)
  const key = useRef(newKey())
  const share = (Math.floor((left * 100) / parts) / 100).toFixed(2)
  const coupon = useAction(
    (values: Record<string, string>) => apiPost<GuestBills>(`${path}/coupon/`, values),
    { success: 'The code worked', onSuccess: store },
  )
  const pay = useAction(
    (provider: string) =>
      apiPost<Schemas['PaymentStarted']>(
        `${path}/payments/`,
        parts > 1 ? { provider, amount: share } : { provider },
        { 'Idempotency-Key': key.current },
      ),
    {
      onSuccess: ({ pay_url }) => {
        key.current = newKey()
        window.location.assign(pay_url)
      },
    },
  )
  return (
    <section className="rounded-xl border border-line bg-surface p-5 shadow-card">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-xl font-bold">Bill {bill.number}</h2>
        <span className="flex gap-2">
          {bill.is_simulated && <SimulatedMark />}
          {bill.status === 'paid' ? <Badge tone="good">Paid</Badge> : <Badge tone="warn">To pay</Badge>}
        </span>
      </div>
      <BillLines bill={bill} people={people > 1} />
      <BillSums bill={bill} />
      {Number(bill.paid) > 0 && left > 0 && (
        <p className="mt-2 flex justify-between font-semibold">
          Left to pay <span className="tabular">{formatMoney(bill.outstanding, bill.currency)}</span>
        </p>
      )}
      {bill.status === 'open' && (
        <div className="mt-5 space-y-5 border-t border-line pt-5">
          {bill.payments.length === 0 && bill.reductions.length === 0 && (
            <Form
              onSubmit={coupon.mutate}
              error={coupon.error}
              className="flex flex-wrap items-end gap-3"
            >
              <div className="grow">
                <Field
                  name="code"
                  label="Coupon code"
                  optional
                  maxLength={30}
                  autoComplete="off"
                  errors={fieldErrors(coupon.error)}
                />
              </div>
              <Button type="submit" busy={coupon.isPending}>
                Use
              </Button>
            </Form>
          )}
          <PointsForm slug={slug} bill={bill} store={store} />
          <p>
            <strong>At the table:</strong> ask for the bill and pay the waiter in cash or by card.
          </p>
          {providers.map((provider) => (
            <div
              key={provider.name}
              className="rounded-lg border-2 border-dashed border-warn/50 bg-warn-soft/40 p-4"
            >
              {provider.is_simulated && <SimulatedMark />}
              <p className="mt-2">
                This restaurant is trying out online payment. No money leaves your account, and the
                restaurant gets none.
              </p>
              <div className="mt-3 flex flex-wrap items-center gap-3">
                <span className="text-sm font-semibold">Split equally between</span>
                <Stepper
                  label="Number of people paying"
                  min={1}
                  max={30}
                  value={parts}
                  onChange={setParts}
                />
              </div>
              <ErrorNotice error={pay.error} />
              <Button
                variant="accent"
                size="large"
                className="mt-4 w-full"
                busy={pay.isPending}
                onClick={() => pay.mutate(provider.name)}
              >
                <QrCode aria-hidden /> Try paying{' '}
                {formatMoney(parts > 1 ? share : left.toFixed(2), bill.currency)}
              </Button>
            </div>
          ))}
        </div>
      )}
      {bill.status === 'paid' && (
        <ButtonLink to={`/r/${slug}/receipt/${bill.receipt_token}`} className="mt-4">
          Receipt
        </ButtonLink>
      )}
    </section>
  )
}

/** Only for someone with enough points here, on a bill nobody has paid yet. */
function PointsForm({
  slug,
  bill,
  store,
}: {
  slug: string
  bill: Bill
  store: (bills: GuestBills) => void
}) {
  const me = useMe()
  const places = useOwnPlaces(!!me.data)
  const place = places.data?.find((entry) => entry.slug === slug)
  const use = useAction(
    (values: Record<string, string>) =>
      apiPost<GuestBills>(`/public/${slug}/bills/${bill.id}/points/`, values),
    { refresh: [['own-places']], success: 'Your points were used', onSuccess: store },
  )
  if (!place?.point_value || place.points < place.minimum_points) return null
  if (bill.payments.length > 0 || bill.reductions.some((row) => row.points > 0)) return null
  const worth = Number(place.point_value)
  const useful = Math.min(place.points, Math.floor(Number(bill.total) / worth))
  return (
    <Form
      onSubmit={use.mutate}
      error={use.error}
      className="flex flex-wrap items-end gap-3 rounded-lg bg-accent-soft p-4"
    >
      <p className="w-full font-semibold">
        You have {place.points} points, worth{' '}
        {formatMoney((place.points * worth).toFixed(2), bill.currency)}
      </p>
      <div className="grow">
        <Field
          name="points"
          label="Points to use"
          type="number"
          min={place.minimum_points}
          max={place.points}
          defaultValue={Math.max(useful, place.minimum_points)}
          errors={fieldErrors(use.error)}
        />
      </div>
      <Button type="submit" variant="primary" busy={use.isPending}>
        Use points
      </Button>
    </Form>
  )
}

/** The pretend payment company's own page. A real company would have its own website here. */
export function SimulatedPaymentPage() {
  const { reference = '' } = useParams()
  const client = useQueryClient()
  const key = ['simulated', reference]
  const path = `/simulated-payments/${reference}/`
  const charge = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiGet<Schemas['SimulatedCharge']>(path, signal),
    // So this screen notices when the code was scanned with a phone.
    refetchInterval: (query) => (query.state.data?.status === 'waiting' ? 2000 : false),
  })
  const decide = useAction(
    (outcome: 'paid' | 'refused') => apiPost<Schemas['SimulatedCharge']>(path, { outcome }),
    { onSuccess: (next) => client.setQueryData(key, next) },
  )
  const data = charge.data
  return (
    <main className="grid min-h-dvh place-items-center bg-[repeating-linear-gradient(135deg,#fff0cf_0_22px,#ffe6ad_22px_44px)] p-4">
      <div className="w-full max-w-md rounded-xl bg-surface p-6 text-center shadow-raised sm:p-8">
        <SimulatedMark large />
        <h1 className="mt-5 text-2xl font-bold">Demo payment, no real money</h1>
        <p className="mt-2 text-muted">
          This page plays the part of a payment company. Nothing you press here charges anyone.
        </p>
        {charge.isPending && <Loading />}
        <ErrorNotice error={charge.error ?? decide.error} />
        {data && (
          <>
            <p className="mt-6 text-muted">To {data.payee}</p>
            <p className="tabular font-display text-4xl font-extrabold">
              {formatMoney(data.amount, data.currency)}
            </p>
            {data.status === 'waiting' ? (
              <>
                <div className="relative mx-auto my-6 w-fit">
                  <QRCodeSVG
                    value={window.location.href}
                    size={200}
                    marginSize={2}
                    title="Demo QR code. It opens this page on another device."
                  />
                  <span className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 rounded bg-accent px-2 py-0.5 font-bold text-[#2a1c00]">
                    DEMO
                  </span>
                </div>
                <p className="mb-5 text-sm text-muted">
                  Scan it with another phone to open this page there, or decide here:
                </p>
                <div className="grid gap-3">
                  <Button
                    variant="primary"
                    size="large"
                    busy={decide.isPending}
                    onClick={() => decide.mutate('paid')}
                  >
                    Pretend to pay
                  </Button>
                  <Button busy={decide.isPending} onClick={() => decide.mutate('refused')}>
                    Pretend it was refused
                  </Button>
                </div>
              </>
            ) : (
              <>
                <p className="my-6 flex items-center justify-center gap-2 text-lg font-semibold">
                  {data.status === 'paid' ? (
                    <>
                      <CircleCheck className="size-6 text-good" aria-hidden /> Simulated as paid
                    </>
                  ) : (
                    <>
                      <CircleX className="size-6 text-bad" aria-hidden /> Simulated as refused
                    </>
                  )}
                </p>
                <a
                  href={data.return_url}
                  className="inline-flex min-h-14 w-full items-center justify-center rounded-lg bg-accent px-6 text-lg font-semibold text-[#2a1c00]"
                >
                  Back to the restaurant
                </a>
              </>
            )}
          </>
        )}
      </div>
    </main>
  )
}

/** Where a payment company sends people back to. Only the server knows whether it worked. */
export function PaymentResultPage() {
  const { slug = '', paymentId = '' } = useParams()
  const payment = useQuery({
    queryKey: ['payment', paymentId],
    queryFn: ({ signal }) =>
      apiGet<Schemas['PaymentStatus']>(`/public/${slug}/payments/${paymentId}/`, signal),
    refetchInterval: (query) =>
      ['created', 'pending'].includes(query.state.data?.status ?? '') ? 3000 : false,
  })
  const data = payment.data
  const back = (
    <ButtonLink to={`/r/${slug}/visit`} size="large">
      Back to your order
    </ButtonLink>
  )
  return (
    <main className="mx-auto max-w-md px-5 py-16 text-center">
      <ErrorNotice error={payment.error} retry={() => void payment.refetch()} />
      {payment.isPending && <Loading label="Asking whether it went through…" />}
      {data && (
        <>
          {data.is_simulated && <SimulatedMark large />}
          {data.status === 'verified' && (
            <>
              <CircleCheck className="mx-auto mt-6 size-16 animate-rise text-good" aria-hidden />
              <h1 className="mt-4 text-3xl font-bold">
                {data.is_simulated ? 'The demo payment went through' : 'Payment received'}
              </h1>
              <p className="tabular mt-2 text-xl">{formatMoney(data.amount, data.currency)}</p>
              {data.is_simulated && <p className="mt-2 text-muted">No real money was paid.</p>}
              <div className="mt-8 flex flex-wrap justify-center gap-3">
                {back}
                <ButtonLink
                  to={`/r/${slug}/receipt/${data.receipt_token}`}
                  variant="accent"
                  size="large"
                >
                  See the receipt
                </ButtonLink>
              </div>
            </>
          )}
          {(data.status === 'pending' || data.status === 'created') && (
            <>
              <Clock className="mx-auto mt-6 size-16 text-info" aria-hidden />
              <h1 className="mt-4 text-3xl font-bold">Not paid yet</h1>
              <p className="mt-2 text-muted">
                We keep asking. If you did pay, this page changes by itself.
              </p>
              <div className="mt-8">{back}</div>
            </>
          )}
          {['failed', 'expired', 'cancelled'].includes(data.status) && (
            <>
              <CircleX className="mx-auto mt-6 size-16 text-bad" aria-hidden />
              <h1 className="mt-4 text-3xl font-bold">It did not go through</h1>
              <p className="mt-2 text-muted">Your bill is still open. Try again or pay the waiter.</p>
              <div className="mt-8">{back}</div>
            </>
          )}
        </>
      )}
    </main>
  )
}

/** A digital receipt. Looks right on a phone, and on paper. */
export function ReceiptPage() {
  const { slug = '', token = '' } = useParams()
  const receipt = useQuery({
    queryKey: ['receipt', slug, token],
    queryFn: ({ signal }) =>
      apiGet<Schemas['Receipt']>(`/public/${slug}/receipts/${token}/`, signal),
  })
  const data = receipt.data
  if (!data) {
    return (
      <main className="mx-auto max-w-md px-5 py-16">
        {receipt.isPending ? (
          <Loading />
        ) : (
          <Empty title="There is no receipt here">The link may be incomplete.</Empty>
        )}
      </main>
    )
  }
  const { bill } = data
  const paid = bill.payments.filter((payment) => payment.status === 'verified')
  return (
    <main className="mx-auto max-w-md px-4 py-10 print:py-0">
      <article className="rounded-xl border border-line bg-surface p-6 shadow-raised print:border-0 print:shadow-none">
        <header className="border-b border-dashed border-line pb-5 text-center">
          <h1 className="text-2xl font-bold">{data.restaurant}</h1>
          {data.legal_name && <p>{data.legal_name}</p>}
          <p className="text-sm whitespace-pre-line text-muted">{data.address || data.branch}</p>
          {data.tax_number && <p className="text-sm text-muted">PAN/VAT {data.tax_number}</p>}
        </header>
        {bill.is_simulated && (
          <div className="mt-5 text-center">
            <SimulatedMark large />
            <p className="mt-2 text-sm font-semibold text-warn">
              Not proof of payment. No real money was paid for the parts marked as simulated.
            </p>
          </div>
        )}
        <dl className="my-5 grid grid-cols-2 gap-y-1 text-sm">
          <dt className="text-muted">Bill</dt>
          <dd className="text-right">No. {bill.number}</dd>
          <dt className="text-muted">Table</dt>
          <dd className="text-right">{bill.table}</dd>
          <dt className="text-muted">Date</dt>
          <dd className="text-right">{formatDateTime(bill.created_at, data.timezone)}</dd>
        </dl>
        <BillLines bill={bill} />
        <BillSums bill={bill} />
        <ul className="mt-4 border-t border-dashed border-line pt-4">
          {paid.map((payment) => (
            <li key={payment.id} className="flex flex-wrap items-center justify-between gap-2 py-0.5">
              <span className="flex flex-wrap items-center gap-2">
                {METHOD[payment.method]} {payment.is_simulated && <SimulatedMark />}
              </span>
              <span className="tabular">{formatMoney(payment.amount, bill.currency)}</span>
              {Number(payment.refunded) > 0 && (
                <span className="w-full text-right text-sm text-muted">
                  {formatMoney(payment.refunded, bill.currency)} given back
                </span>
              )}
            </li>
          ))}
        </ul>
        {bill.status !== 'paid' && (
          <div className="mt-4">
            <Notice tone="warn">
              {formatMoney(bill.outstanding, bill.currency)} is still to be paid.
            </Notice>
          </div>
        )}
        {data.footer && <p className="mt-6 text-center">{data.footer}</p>}
      </article>
      <div className="no-print mt-6 flex items-center justify-between">
        <Logo />
        <Button onClick={() => window.print()}>
          <Printer aria-hidden /> Print or save
        </Button>
      </div>
    </main>
  )
}
