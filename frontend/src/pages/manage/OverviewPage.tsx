import { useQuery } from '@tanstack/react-query'
import {
  ArrowRight,
  Armchair,
  Banknote,
  ChefHat,
  ConciergeBell,
  ReceiptText,
  Timer,
  UsersRound,
  UtensilsCrossed,
} from 'lucide-react'
import { Link } from 'react-router'

import { apiGet, type Schemas } from '../../api/client'
import { Columns, Ranking } from '../../components/charts'
import {
  ButtonLink,
  Card,
  Empty,
  ErrorNotice,
  PageHeader,
  Skeleton,
  Stat,
} from '../../components/ui'
import { formatDate, formatMoney } from '../../lib/format'
import { useBranch, useIsMember, useRestaurant } from '../../lib/restaurant'
import { useLiveBranch, useSessions } from '../../lib/service'
import { MyDay } from './TeamPages'

function greeting() {
  const hour = new Date().getHours()
  return hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'
}

export function OverviewPage() {
  const { id, me, branch } = useRestaurant()
  const name = me.full_name.split(' ')[0]
  if (!branch) {
    return (
      <>
        <PageHeader title={`${greeting()}, ${name}`} />
        <Empty icon={UsersRound} title="You are not assigned to a branch yet">
          Ask an owner or manager to give you a role at a branch.
        </Empty>
      </>
    )
  }
  return <BranchOverview key={branch.id} id={id} name={name!} />
}

function BranchOverview({ id, name }: { id: string; name: string }) {
  const { branch, allowed } = useBranch()
  const seesOrders = allowed('order.view')
  const isMember = useIsMember()
  const links = [
    allowed('order.view') && (['service', 'Open service', ConciergeBell] as const),
    allowed('kitchen.view') && (['kitchen', 'Open the kitchen', ChefHat] as const),
    ['menu-today', "Today's menu", UtensilsCrossed] as const,
  ].filter((entry) => !!entry)
  return (
    <>
      <PageHeader
        title={`${greeting()}, ${name}`}
        intro={`This is how ${branch.name} is doing today.`}
        actions={links.map(([path, label, Icon], index) => (
          <ButtonLink
            key={path}
            to={`/manage/${id}/${path}`}
            variant={index === 0 ? 'primary' : 'secondary'}
          >
            <Icon aria-hidden /> {label}
          </ButtonLink>
        ))}
      />
      {isMember && <MyDay />}
      {seesOrders ? (
        <Today />
      ) : (
        <Empty icon={ChefHat} title="You are all set">
          Choose where you work today from the buttons above.
        </Empty>
      )}
    </>
  )
}

function Today() {
  const { id, restaurant } = useRestaurant()
  const { branch, branchApi } = useBranch()
  useLiveBranch()
  const sessions = useSessions()
  const today = useQuery({
    queryKey: ['live', branch.id, 'today'],
    queryFn: ({ signal }) => apiGet<Schemas['Today']>(`${branchApi}/today/`, signal),
    refetchInterval: 60_000,
  })
  const day = today.data
  if (!day) {
    return today.error ? (
      <ErrorNotice error={today.error} retry={() => void today.refetch()} />
    ) : (
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" role="status" aria-label="Loading">
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton key={index} className="h-34 rounded-lg" />
        ))}
      </div>
    )
  }
  const change = day.orders - day.orders_last_week
  const waiting = sessions.data?.filter((s) => s.orders.some((o) => o.status === 'ready')) ?? []
  // Only the hours around which something happened, so the columns are wide enough to read.
  const busy = day.hours.flatMap((hour, index) => (hour.orders ? [index] : []))
  const from = Math.max((busy[0] ?? 6) - 1, 0)
  const to = Math.max((busy.at(-1) ?? 18) + 1, from + 11)
  const hours = day.hours.slice(from, to + 1)
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat
          icon={ReceiptText}
          label="Orders today"
          value={day.orders}
          note={
            day.orders_last_week
              ? `${change >= 0 ? '+' : '−'}${Math.abs(change)} against a week ago at this time`
              : `${day.open_orders} still open`
          }
        />
        <Stat
          icon={Banknote}
          tone="good"
          label="Ordered today"
          value={formatMoney(day.ordered_value, restaurant.currency)}
          note={
            day.orders
              ? `${formatMoney((Number(day.ordered_value) / day.orders).toFixed(0), restaurant.currency)} per order`
              : 'Before bills and discounts'
          }
        />
        <Stat
          icon={Armchair}
          tone="info"
          label="Tables taken"
          value={
            <>
              {day.tables_taken}
              <span className="text-xl text-muted"> of {day.tables}</span>
            </>
          }
          note={`${day.visits} ${day.visits === 1 ? 'party' : 'parties'} so far`}
        />
        <Stat
          icon={Timer}
          tone="warn"
          label="Time to ready"
          value={day.minutes_to_ready === null ? '–' : `${day.minutes_to_ready} min`}
          note="Half of the orders were faster"
        />
      </div>
      {waiting.length > 0 && (
        <Link
          to={`/manage/${id}/service`}
          className="mt-4 flex items-center gap-3 rounded-lg bg-good px-5 py-3 font-semibold text-white transition hover:brightness-110"
        >
          <ConciergeBell className="size-5" aria-hidden />
          <span className="grow">
            Ready to serve: {waiting.map((session) => session.table).join(', ')}
          </span>
          <ArrowRight className="size-5" aria-hidden />
        </Link>
      )}
      <div className="mt-6 grid items-start gap-6 lg:grid-cols-[1.7fr_1fr]">
        <Card>
          <h2 className="text-lg font-bold">Orders by hour</h2>
          <p className="mb-5 text-sm text-muted">{formatDate(day.business_day)}</p>
          {day.orders ? (
            <Columns
              label="Orders by hour"
              unit="orders"
              data={hours.map((hour) => ({
                name: `${String(hour.hour).padStart(2, '0')}:00`,
                value: hour.orders,
              }))}
            />
          ) : (
            <p className="grid h-48 place-items-center text-muted">
              The first order will show here.
            </p>
          )}
        </Card>
        <Card>
          <h2 className="mb-5 text-lg font-bold">Selling best today</h2>
          {day.dishes.length ? (
            <Ranking
              rows={day.dishes.map((dish) => ({
                name: dish.name,
                value: dish.quantity,
              }))}
            />
          ) : (
            <p className="text-muted">Nothing ordered yet.</p>
          )}
        </Card>
      </div>
    </>
  )
}
