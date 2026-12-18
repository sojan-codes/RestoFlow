import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { Banknote, CreditCard, HandCoins, Plus, ReceiptText, ScrollText } from 'lucide-react'
import { useState } from 'react'

import { apiGet, apiPost, apiPut, withQuery, type Schemas } from '../../api/client'
import { Checkbox, Field, Form, Select, fieldErrors } from '../../components/form'
import { SimulatedMark } from '../../components/Receipt'
import {
  Badge,
  Button,
  Card,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  More,
  Notice,
  PageHeader,
  Stat,
  Table,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatDate, formatDateTime, formatMoney, words } from '../../lib/format'
import { useBranch, useRestaurant } from '../../lib/restaurant'
import { isoDay } from './TeamPages'

type Expense = Schemas['Expense']
type Day = Schemas['DayReport']

export const CATEGORIES = [
  'rent',
  'utilities',
  'supplies',
  'repairs',
  'marketing',
  'transport',
  'fees',
  'other',
] as const

export function ExpensesPage() {
  const { restaurant } = useRestaurant()
  const { branch, branchApi } = useBranch()
  const [editing, setEditing] = useState<Expense | 'new' | null>(null)
  const path = `${branchApi}/expenses/`
  const key = ['expenses', branch.id]
  const list = useInfiniteQuery({
    queryKey: key,
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['ExpensePage']>(withQuery(path, { cursor: pageParam }), signal),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
  })
  const row = editing === 'new' ? null : editing
  const [till, setTill] = useState(false)
  const options = {
    refresh: [key, ['shift-report', branch.id]],
    onSuccess: () => setEditing(null),
  }
  const save = useAction(
    (values: Record<string, string>) => {
      const data = { ...values, from_till: till }
      return row ? apiPut(`${path}${row.id}/`, data) : apiPost(path, data)
    },
    { ...options, success: 'Expense saved' },
  )
  const remove = useAction(() => apiPost(`${path}${row?.id}/remove/`), options)
  const errors = fieldErrors(save.error)
  const rows = list.data?.pages.flatMap((page) => page.results) ?? []
  const open = (expense: Expense | 'new') => {
    setTill(expense === 'new' ? false : (expense.from_till ?? false))
    setEditing(expense)
  }
  return (
    <>
      <PageHeader
        title="Expenses"
        intro={`${branch.name}. Ingredients belong under Purchases, and pay under Pay.`}
        actions={
          <Button variant="primary" onClick={() => open('new')}>
            <Plus aria-hidden /> Add an expense
          </Button>
        }
      />
      <ErrorNotice error={list.error} />
      {list.isPending && <Loading />}
      {list.data && rows.length === 0 && <Empty icon={HandCoins} title="No expenses yet" />}
      {rows.length > 0 && (
        <Table head={['Day', 'For', 'Amount', '']}>
          {rows.map((expense) => (
            <tr key={expense.id}>
              <td className="whitespace-nowrap">{formatDate(expense.spent_on)}</td>
              <td>
                <span className="font-semibold">{words(expense.category)}</span>{' '}
                {expense.from_till && <Badge>From the till</Badge>}
                {expense.note && <span className="block text-sm text-muted">{expense.note}</span>}
              </td>
              <td>{formatMoney(expense.amount, restaurant.currency)}</td>
              <td className="text-right">
                <Button size="small" onClick={() => open(expense)}>
                  Edit
                </Button>
              </td>
            </tr>
          ))}
        </Table>
      )}
      <More query={list} />
      {editing && (
        <Dialog title={row ? 'Edit expense' : 'Add an expense'} onClose={() => setEditing(null)}>
          <Form onSubmit={save.mutate} error={save.error ?? remove.error}>
            <div className="grid gap-5 sm:grid-cols-2">
              <Select
                name="category"
                label="For"
                defaultValue={row?.category ?? 'supplies'}
                errors={errors}
              >
                {CATEGORIES.map((category) => (
                  <option key={category} value={category}>
                    {words(category)}
                  </option>
                ))}
              </Select>
              <Field
                name="amount"
                label={`Amount in ${restaurant.currency}`}
                type="number"
                step="0.01"
                min="0.01"
                defaultValue={row?.amount}
                errors={errors}
              />
            </div>
            <Field
              name="spent_on"
              label="Day"
              type="date"
              defaultValue={row?.spent_on ?? isoDay(new Date())}
              errors={errors}
            />
            <Field
              name="note"
              label="Note"
              optional
              maxLength={200}
              defaultValue={row?.note}
              errors={errors}
            />
            <Checkbox
              label="Taken out of the till"
              hint="The shift report then expects less cash."
              checked={till}
              onChange={(event) => setTill(event.target.checked)}
            />
            <div className="flex justify-between gap-3">
              <Button type="submit" variant="primary" busy={save.isPending}>
                Save
              </Button>
              {row && (
                <Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
                  Remove
                </Button>
              )}
            </div>
          </Form>
        </Dialog>
      )}
    </>
  )
}

/** Closing a business day: what the books say against what is in the till. */
export function ShiftReportPage() {
  const { branch, branchApi } = useBranch()
  const [day, setDay] = useState('today')
  const report = useQuery({
    queryKey: ['shift-report', branch.id, day],
    queryFn: ({ signal }) => apiGet<Day>(`${branchApi}/shift-reports/${day}/`, signal),
  })
  return (
    <>
      <PageHeader
        title="Close the day"
        intro={branch.name}
        actions={
          <label className="flex items-center gap-2 text-sm font-semibold">
            Business day
            <input
              type="date"
              value={day === 'today' ? (report.data?.business_day ?? '') : day}
              onChange={(event) => setDay(event.target.value || 'today')}
              className="min-h-11 rounded-md border border-line bg-surface px-3 font-normal"
            />
          </label>
        }
      />
      <ErrorNotice error={report.error} retry={() => void report.refetch()} />
      {report.isPending && <Loading />}
      {report.data && (
        <DayView
          // Starts afresh for another day, and after it was saved.
          key={report.data.business_day + (report.data.report?.submitted_at ?? '')}
          day={report.data}
        />
      )}
      <PastReports onOpen={setDay} />
    </>
  )
}

function DayView({ day }: { day: Day }) {
  const { restaurant } = useRestaurant()
  const { branch, branchApi } = useBranch()
  const { figures, report } = day
  const money = (value: string | number) => formatMoney(value, restaurant.currency)
  const [opening, setOpening] = useState(report?.opening_cash ?? '0')
  const [counted, setCounted] = useState<string>(report?.counted_cash ?? '')
  const save = useAction(
    (values: Record<string, string>) =>
      apiPut(`${branchApi}/shift-reports/${day.business_day}/`, {
        opening_cash: opening || '0',
        counted_cash: counted,
        note: values.note,
      }),
    {
      refresh: [['shift-report', branch.id]],
      success: 'The day is closed',
    },
  )
  const errors = fieldErrors(save.error)
  const expected =
    Number(opening) +
    Number(figures.cash) -
    Number(figures.cash_refunds) -
    Number(figures.till_expenses)
  const difference = Number(counted) - expected
  const input = 'mt-1 min-h-12 w-full rounded-md border border-line bg-surface px-3 text-lg tabular'
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat icon={Banknote} tone="good" label="Cash" value={money(figures.cash)} />
        <Stat icon={CreditCard} tone="info" label="Card" value={money(figures.card)} />
        <Stat
          icon={ReceiptText}
          label="Orders"
          value={figures.orders}
          note={`Bills: ${figures.bills}. Cancelled orders: ${figures.cancelled_orders}`}
        />
        <Stat
          icon={HandCoins}
          tone="warn"
          label="Spent"
          value={money(figures.expenses)}
          note={`${money(figures.refunds)} given back, ${money(figures.discounts)} in discounts`}
        />
      </div>
      {Number(figures.simulated) > 0 && (
        <div className="mt-4">
          <Notice tone="warn">
            <span className="flex flex-wrap items-center gap-2">
              <SimulatedMark /> {money(figures.simulated)} was only pretend and is in none of these
              sums.
            </span>
          </Notice>
        </div>
      )}
      {figures.open_bills > 0 && (
        <div className="mt-4">
          <Notice tone="warn">
            {figures.open_bills} {figures.open_bills === 1 ? 'bill is' : 'bills are'} not paid yet.
          </Notice>
        </div>
      )}
      <div className="mt-6 grid items-start gap-6 lg:grid-cols-2">
        <Card>
          <h2 className="mb-4 text-lg font-bold">Count the till</h2>
          <Form onSubmit={save.mutate} error={save.error}>
            <div className="grid gap-5 sm:grid-cols-2">
              <label className="text-sm font-semibold">
                In the till this morning
                <input
                  type="number"
                  step="0.01"
                  min={0}
                  value={opening}
                  onChange={(event) => setOpening(event.target.value)}
                  className={input}
                />
              </label>
              <label className="text-sm font-semibold">
                In the till now
                <input
                  type="number"
                  step="0.01"
                  min={0}
                  required
                  value={counted}
                  onChange={(event) => setCounted(event.target.value)}
                  className={input}
                />
              </label>
            </div>
            <Field
              name="note"
              label="Note"
              optional
              multiline
              maxLength={2000}
              defaultValue={report?.note}
              errors={errors}
            />
            <Button type="submit" variant="primary" size="large" busy={save.isPending}>
              {report ? 'Correct the report' : 'Close the day'}
            </Button>
          </Form>
        </Card>
        <Card>
          <h2 className="mb-4 text-lg font-bold">Does it add up?</h2>
          <dl className="space-y-1">
            {(
              [
                ['This morning', Number(opening)],
                ['Cash taken', Number(figures.cash)],
                ['Cash given back', -Number(figures.cash_refunds)],
                ['Paid out of the till', -Number(figures.till_expenses)],
              ] as const
            ).map(([label, value]) => (
              <div key={label} className="flex justify-between">
                <dt className="text-muted">{label}</dt>
                <dd className="tabular">{money(value.toFixed(2))}</dd>
              </div>
            ))}
            <div className="flex justify-between border-t border-line pt-2 text-lg font-bold">
              <dt>Should be there</dt>
              <dd className="tabular">{money(expected.toFixed(2))}</dd>
            </div>
          </dl>
          {counted !== '' && (
            <p
              role="status"
              className={`mt-4 flex justify-between rounded-lg px-4 py-3 text-lg font-bold ${Math.abs(difference) < 0.005 ? 'bg-good-soft text-good' : 'bg-bad-soft text-bad'}`}
            >
              {Math.abs(difference) < 0.005 ? (
                'It adds up'
              ) : (
                <>
                  {difference > 0 ? 'Too much' : 'Missing'}
                  <span className="tabular">{money(Math.abs(difference).toFixed(2))}</span>
                </>
              )}
            </p>
          )}
          {report && (
            <p className="mt-4 text-sm text-muted">
              Closed by {report.submitted_by}, {formatDateTime(report.submitted_at)}
            </p>
          )}
        </Card>
      </div>
    </>
  )
}

function PastReports({ onOpen }: { onOpen: (day: string) => void }) {
  const { restaurant } = useRestaurant()
  const { branch, branchApi } = useBranch()
  const list = useInfiniteQuery({
    queryKey: ['shift-report', branch.id, 'list'],
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['ShiftReportPage']>(
        withQuery(`${branchApi}/shift-reports/`, { cursor: pageParam }),
        signal,
      ),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
  })
  const rows = list.data?.pages.flatMap((page) => page.results) ?? []
  if (rows.length === 0) return null
  return (
    <section className="mt-10">
      <h2 className="mb-3 flex items-center gap-2 text-lg font-bold">
        <ScrollText className="size-5 text-brand" aria-hidden /> Earlier days
      </h2>
      <Table head={['Day', 'Counted', 'Difference', 'Closed by', '']}>
        {rows.map((row) => (
          <tr key={row.id}>
            <td className="font-semibold">{formatDate(row.business_day)}</td>
            <td>{formatMoney(row.counted_cash, restaurant.currency)}</td>
            <td className={Number(row.difference) === 0 ? 'text-good' : 'text-bad'}>
              {formatMoney(row.difference, restaurant.currency)}
            </td>
            <td className="text-muted">{row.submitted_by}</td>
            <td className="text-right">
              <Button size="small" onClick={() => onOpen(row.business_day)}>
                Open
              </Button>
            </td>
          </tr>
        ))}
      </Table>
      <More query={list} />
    </section>
  )
}
