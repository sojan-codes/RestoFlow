import { keepPreviousData, useQuery } from '@tanstack/react-query'
import {
  ArrowDownRight,
  ArrowUpRight,
  Banknote,
  ChartNoAxesCombined,
  Download,
  ReceiptText,
  ShoppingCart,
  TrendingUp,
} from 'lucide-react'
import { useState, type ReactNode } from 'react'

import { apiGet, withQuery, type Schemas } from '../../api/client'
import { Columns, Ranking } from '../../components/charts'
import { PeriodPicker } from '../../components/Period'
import { TrendChart } from '../../components/TrendChart'
import {
  Button,
  Card,
  Empty,
  ErrorNotice,
  Loading,
  Notice,
  PageHeader,
  Segments,
  Stat,
  Table,
} from '../../components/ui'
import { formatDate, formatMoney, words } from '../../lib/format'
import { todayIn } from '../../lib/hours'
import { changeOf, PRESETS, saveFile, toCsv, type Period } from '../../lib/period'
import { useCan, useRestaurant } from '../../lib/restaurant'

type Finance = Schemas['FinanceReport']
type Figures = Schemas['Figures']

const INCOME = '#0f8a66'
const SPENDING = '#c9540f'

/** How the business is doing, over any days, for one branch or all of them. */
export function ReportsPage() {
  const { access, branch } = useRestaurant()
  const may = useCan()
  const money = may('report.finance')
  const staff = may('report.staff')
  const zone = branch?.timezone ?? 'Asia/Kathmandu'
  const [tab, setTab] = useState<'money' | 'staff'>(money ? 'money' : 'staff')
  const [period, setPeriod] = useState<Period>(() => PRESETS.month.days(todayIn(zone)))
  const [branchId, setBranchId] = useState('')
  const needed = tab === 'money' ? 'report.finance' : 'report.staff'
  const branches = access.branches.filter((entry) => may(needed, entry.id))
  const chosen = branches.some((entry) => entry.id === branchId) ? branchId : ''
  const query = { ...period, branch_id: chosen }
  if (!money && !staff) return <Empty title="You may not see reports" />
  return (
    <>
      <PageHeader
        title="Reports"
        intro={`${formatDate(period.first)} to ${formatDate(period.last)}`}
        actions={
          money &&
          staff && (
            <Segments
              label="Report"
              value={tab}
              onChange={setTab}
              options={[
                ['money', 'Money'],
                ['staff', 'Staff'],
              ]}
            />
          )
        }
      />
      <div className="no-print mb-6 flex flex-wrap items-center gap-2">
        <PeriodPicker value={period} onChange={setPeriod} timeZone={zone} />
        {branches.length > 1 && (
          <label>
            <span className="sr-only">Branch</span>
            <select
              value={chosen}
              onChange={(event) => setBranchId(event.target.value)}
              className="min-h-11 rounded-md border border-line bg-surface px-3 font-semibold shadow-card"
            >
              <option value="">Every branch</option>
              {branches.map((entry) => (
                <option key={entry.id} value={entry.id}>
                  {entry.name}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      {tab === 'money' ? <Money query={query} /> : <Staff query={query} />}
    </>
  )
}

type Query = Period & { branch_id: string }

function useReport<T>(kind: 'finance' | 'staff', query: Query) {
  const { api, id } = useRestaurant()
  return useQuery({
    queryKey: ['report', id, kind, query],
    queryFn: ({ signal }) =>
      apiGet<T>(withQuery(`${api}/reports/${kind}/`, { ...query }), signal),
    placeholderData: keepPreviousData, // The old numbers stay until the new ones are there.
  })
}

function Money({ query }: { query: Query }) {
  const { restaurant } = useRestaurant()
  const report = useReport<Finance>('finance', query)
  const data = report.data
  const cash = (value: string | number) => formatMoney(value, restaurant.currency)
  const whole = (value: string | number) => cash(Math.round(Number(value)))
  if (!data) return report.error ? <ErrorNotice error={report.error} /> : <Loading />
  const { total, previous } = data
  const dishes = data.dishes.map((dish) => ({
    name: `${dish.name} (${dish.quantity})`,
    value: Number(dish.value),
  }))
  const busy = data.hours.flatMap((count, hour) => (count ? [hour] : []))
  const from = busy[0] ?? 8
  const hours = data.hours.slice(from, (busy.at(-1) ?? 20) + 1)

  function download() {
    const rows = [
      ['Day', 'Income', 'Spending'],
      ...data!.days.map((day) => [day.day, Number(day.income), Number(day.spending)]),
    ]
    saveFile(`${restaurant.slug}-${query.first}-${query.last}.csv`, toCsv(rows))
  }

  return (
    <div
      className={`space-y-6 transition-opacity ${report.isPlaceholderData ? 'opacity-60' : ''}`}
      aria-busy={report.isFetching}
    >
      <ErrorNotice error={report.error} />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat
          icon={Banknote}
          tone="good"
          label="Income"
          value={whole(total.income)}
          note={<Change now={total.income} before={previous.income} />}
        />
        <Stat
          icon={ShoppingCart}
          tone="warn"
          label="Spending"
          value={whole(total.spending)}
          note={<Change now={total.spending} before={previous.spending} lessIsGood />}
        />
        <Stat
          icon={TrendingUp}
          label="Profit"
          value={whole(total.profit)}
          note={<Change now={total.profit} before={previous.profit} />}
        />
        <Stat
          icon={ReceiptText}
          tone="info"
          label="Orders"
          value={total.orders.toLocaleString('en-IN')}
          note={
            total.average_bill
              ? `${whole(total.average_bill)} for a bill on average`
              : 'No bills in these days'
          }
        />
      </div>
      {Number(total.simulated) > 0 && (
        <Notice tone="warn">
          {cash(total.simulated)} of simulated payments are not in any of these numbers.
        </Notice>
      )}
      <Card>
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold">Income and spending by day</h2>
            <p className="text-sm text-muted">
              Spending is goods and expenses{total.pay !== null && ', without pay'}.
            </p>
          </div>
          <Button size="small" onClick={download}>
            <Download aria-hidden /> Save for a spreadsheet
          </Button>
        </div>
        <TrendChart
          label="Income and spending by day"
          days={data.days.map((day) => day.day)}
          series={[
            {
              name: 'Income',
              color: INCOME,
              values: data.days.map((day) => Number(day.income)),
            },
            {
              name: 'Spending',
              color: SPENDING,
              values: data.days.map((day) => Number(day.spending)),
            },
          ]}
          format={whole}
        />
      </Card>
      <div className="grid items-start gap-6 lg:grid-cols-2">
        <Result total={total} previous={previous} data={data} cash={cash} />
        <Card>
          <h2 className="mb-1 text-lg font-bold">What sells best</h2>
          <p className="mb-5 text-sm text-muted">By price on the menu, with how many were sold.</p>
          {dishes.length ? (
            <Ranking rows={dishes} format={whole} />
          ) : (
            <p className="text-muted">Nothing was sold in these days.</p>
          )}
        </Card>
      </div>
      {data.branches.length > 1 && <Branches data={data} whole={whole} />}
      {busy.length > 0 && (
        <Card>
          <h2 className="mb-5 text-lg font-bold">When orders come in</h2>
          <Columns
            label="Orders by hour"
            unit="orders"
            data={hours.map((value, index) => ({
              name: `${String(from + index).padStart(2, '0')}:00`,
              value,
            }))}
          />
        </Card>
      )}
    </div>
  )
}

function Change({
  now,
  before,
  lessIsGood,
}: {
  now: string
  before: string
  lessIsGood?: boolean
}) {
  const change = changeOf(Number(now), Number(before))
  if (change === null) return 'Nothing to compare with'
  const good = lessIsGood ? change <= 0 : change >= 0
  const Icon = change >= 0 ? ArrowUpRight : ArrowDownRight
  return (
    <span className="inline-flex items-center gap-1">
      <Icon className={`size-4 ${good ? 'text-good' : 'text-bad'}`} aria-hidden />
      <span>
        <span className="sr-only">{good ? 'Better: ' : 'Worse: '}</span>
        {change >= 0 ? '+' : '−'}
        {Math.abs(change)} % against the days before
      </span>
    </span>
  )
}

/** From what came in to what is left, line by line, so anyone can check it. */
function Result({
  total,
  previous,
  data,
  cash,
}: {
  total: Figures
  previous: Figures
  data: Finance
  cash: (value: string) => string
}) {
  const line = (label: string, key: keyof Figures, kind: 'plus' | 'minus' | 'sum' = 'plus') => {
    if (total[key] === null) return null
    const show = (value: Figures[keyof Figures]) =>
      `${kind === 'minus' && Number(value) ? '−' : ''}${cash(String(value ?? 0))}`
    return (
      <tr className={kind === 'sum' ? 'border-t-2 border-line font-bold' : ''}>
        <th scope="row" className={`py-1.5 pr-3 text-left ${kind === 'sum' ? '' : 'font-normal'}`}>
          {label}
        </th>
        <td className="py-1.5 text-right">{show(total[key])}</td>
        <td className="py-1.5 pl-4 text-right font-normal text-muted max-sm:hidden">
          {show(previous[key])}
        </td>
      </tr>
    )
  }
  return (
    <Card>
      <h2 className="mb-3 text-lg font-bold">From income to profit</h2>
      <table className="w-full">
        <thead className="text-sm text-muted">
          <tr>
            <th className="sr-only">What</th>
            <th scope="col" className="text-right font-medium">
              These days
            </th>
            <th scope="col" className="pl-4 text-right font-medium max-sm:hidden">
              The days before
            </th>
          </tr>
        </thead>
        <tbody>
          {line('Cash', 'cash')}
          {line('Card', 'card')}
          {line('Online', 'online')}
          {line('Given back', 'refunds', 'minus')}
          {line('Income', 'income', 'sum')}
          {line('Tax in it', 'tax', 'minus')}
          {line('Goods for the kitchen', 'purchases', 'minus')}
          {line('Expenses', 'expenses', 'minus')}
          {line('Pay', 'pay', 'minus')}
          {line('Profit', 'profit', 'sum')}
        </tbody>
      </table>
      {total.pay === null && (
        <p className="mt-3 text-sm text-muted">
          Pay is not taken off, because it belongs to the whole restaurant or you may not see it.
        </p>
      )}
      {data.expenses.length > 0 && (
        <>
          <h3 className="mt-5 mb-3 font-semibold">Expenses</h3>
          <Ranking
            rows={data.expenses.map((row) => ({
              name: words(row.category),
              value: Number(row.amount),
            }))}
            format={(value) => cash(String(Math.round(value)))}
          />
        </>
      )}
    </Card>
  )
}

function Branches({ data, whole }: { data: Finance; whole: (value: string) => string }) {
  return (
    <section>
      <h2 className="mb-3 text-lg font-bold">Branches side by side</h2>
      <Table head={['Branch', 'Income', 'Spending', 'Profit before pay', 'Orders', 'Average bill']}>
        {data.branches.map(({ id, name, figures, previous }) => (
          <tr key={id}>
            <td className="font-semibold">{name}</td>
            <td>
              {whole(figures.income)}
              <span className="block text-sm text-muted">
                <Change now={figures.income} before={previous.income} />
              </span>
            </td>
            <td>{whole(figures.spending)}</td>
            <td className="font-semibold">{whole(figures.profit)}</td>
            <td>{figures.orders}</td>
            <td>{figures.average_bill ? whole(figures.average_bill) : '–'}</td>
          </tr>
        ))}
      </Table>
    </section>
  )
}

function Staff({ query }: { query: Query }) {
  const { restaurant } = useRestaurant()
  const report = useReport<Schemas['StaffFiguresList']>('staff', query)
  if (!report.data) return report.error ? <ErrorNotice error={report.error} /> : <Loading />
  const rows = report.data.results
  const none: ReactNode = <span className="text-muted">–</span>
  return (
    <div className={report.isPlaceholderData ? 'opacity-60' : ''}>
      <ErrorNotice error={report.error} />
      {rows.length === 0 ? (
        <Empty icon={ChartNoAxesCombined} title="Nothing recorded in these days">
          Shifts, tasks, orders and payments show up here.
        </Empty>
      ) : (
        <Table
          head={['Person', 'Shifts', 'Hours', 'Parties', 'They ordered', 'Orders', 'Payments', 'Tasks']}
        >
          {rows.map((row) => (
            <tr key={row.id}>
              <td className="font-semibold">{row.name}</td>
              <td>
                <Named label="Shifts">
                  {row.shifts || none}
                  {row.late + row.missed > 0 && (
                    <span className="block text-sm text-warn">
                      {[
                        row.late && `${row.late} late`,
                        row.missed && `${row.missed} without clocking in`,
                      ]
                        .filter(Boolean)
                        .join(', ')}
                    </span>
                  )}
                </Named>
              </td>
              <td>
                <Named label="Hours">
                  {Number(row.worked)}
                  <span className="text-muted"> of {Number(row.planned)}</span>
                </Named>
              </td>
              <td>
                <Named label="Parties">{row.parties || none}</Named>
              </td>
              <td>
                <Named label="They ordered">
                  {Number(row.served_value)
                    ? formatMoney(Math.round(Number(row.served_value)), restaurant.currency)
                    : none}
                </Named>
              </td>
              <td>
                <Named label="Orders">{row.orders_taken || none}</Named>
              </td>
              <td>
                <Named label="Payments">{row.payments || none}</Named>
              </td>
              <td>
                <Named label="Tasks">{row.tasks_done || none}</Named>
              </td>
            </tr>
          ))}
        </Table>
      )}
      <p className="mt-4 max-w-prose text-sm text-muted">
        These are facts for a conversation, not a ranking. A chef has no parties, and a quiet week
        has reasons. Hours are only as good as the clocking in.
      </p>
    </div>
  )
}

/** On a phone the head of the table is gone, so each number says what it is. */
function Named({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="max-sm:flex max-sm:justify-between max-sm:gap-4">
      <span className="text-sm text-muted sm:hidden">{label}</span>
      <div className="max-sm:text-right">{children}</div>
    </div>
  )
}
