import {
  ArrowRightLeft,
  BellRing,
  CheckCheck,
  ClipboardPlus,
  Clock,
  DoorOpen,
  Flame,
  Phone,
  Receipt,
  ShoppingBag,
  Sparkles,
  UserRoundCheck,
  Users,
  UtensilsCrossed,
  WifiOff,
} from 'lucide-react'
import { useCallback, useState } from 'react'

import { useQuery } from '@tanstack/react-query'
import { ApiError, apiGet, apiPost, type Schemas } from '../../api/client'
import { FloorView } from '../../components/floor/FloorView'
import { Select } from '../../components/form'
import {
  Badge,
  Button,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  PageHeader,
  Segments,
} from '../../components/ui'
import type { Look } from '../../lib/floor'
import { formatMoney } from '../../lib/format'
import { useBranch, useRestaurant } from '../../lib/restaurant'
import {
  minutesSince,
  OPEN_STATUSES,
  ORDER_STATUS,
  useLiveBranch,
  useNow,
  useSessions,
  useStep,
  useWaiterCalls,
  waited,
  type Order,
  type OrderItem,
  type Session,
} from '../../lib/service'
import { BillPanel } from './BillPanel'
import { TakeOrder } from './TakeOrder'
import { useTables } from './TablesPage'

const CALL = {
  waiter: { label: 'Would like the waiter', icon: BellRing },
  bill: { label: 'Would like to pay', icon: Receipt },
  cleaning: { label: 'Table needs a wipe', icon: Sparkles },
}

const VIEWS = [
  ['list', 'List'],
  ['plan', 'Plan'],
  ['3d', '3D'],
] as const
type View = (typeof VIEWS)[number][0]

/** What waiters and managers look at all evening: who sits where, and who needs something. */
export function ServicePage() {
  const { restaurant } = useRestaurant()
  const { branch, branchApi, allowed } = useBranch()
  const now = useNow()
  const state = useLiveBranch()
  // Without this, as for a cashier, there are no floors to show. The visits still are.
  const seesTables = allowed('table.view')
  const tables = useTables(seesTables)
  const sessions = useSessions()
  const calls = useWaiterCalls()
  const step = useStep()
  const [openId, setOpenId] = useState<string | null>(null)
  const opened = sessions.data?.find((session) => session.id === openId)
  const pickups = sessions.data?.filter((session) => session.kind === 'pickup') ?? []
  const seat = useStep()
  const [view, setView] = useState<View>(
    () => VIEWS.find(([name]) => name === localStorage.getItem('service-view'))?.[0] ?? 'list',
  )
  const [free, setFree] = useState<string | null>(null)
  const freeOne = tables.data?.tables.find((table) => table.id === free)
  const layouts = useQuery({
    queryKey: ['tables', branch.id, 'layouts'],
    queryFn: ({ signal }) => apiGet<Schemas['FloorLayoutList']>(`${branchApi}/layouts/`, signal),
    select: (data) => data.results,
    enabled: seesTables,
  })
  const rows = sessions.data
  const look = useCallback(
    (table: Schemas['DiningTable']): Look => {
      const session = rows?.find((entry) => entry.table_id === table.id)
      if (session) {
        const { fill, ink, text } = mood(session)
        return { fill, ink, note: text }
      }
      return table.cleaning_status === 'clean'
        ? { fill: '#ffffff', ink: '#15211c', note: 'Free' }
        : { fill: '#fff0cf', ink: '#865200', note: 'Needs cleaning' }
    },
    [rows],
  )
  function pick(table: Schemas['DiningTable']) {
    const session = rows?.find((entry) => entry.table_id === table.id)
    if (session) setOpenId(session.id)
    else setFree(table.id)
  }

  async function sitDown(tableId: string) {
    const session = await apiPost<Session>(`${branchApi}/sessions/`, { table_id: tableId })
    await sessions.refetch()
    setFree(null)
    setOpenId(session.id)
  }

  const freeTable = (table: Schemas['DiningTable']) => (
    <FreeTable
      table={table}
      onSeat={allowed('order.create') ? () => sitDown(table.id) : undefined}
      onClean={
        allowed('table.status')
          ? () =>
              step.mutate({
                path: `tables/${table.id}/cleaning`,
                data: { cleaning_status: 'clean' },
              })
          : undefined
      }
    />
  )

  const seated = sessions.data?.filter((session) => session.kind === 'dine_in') ?? []
  const taken = seated.length
  const ready =
    sessions.data?.flatMap((session) => session.orders).filter((order) => order.status === 'ready')
      .length ?? 0

  return (
    <>
      <PageHeader
        title="Service"
        intro={`${branch.name} · ${seesTables ? `${taken} of ${tables.data?.tables.length ?? 0} tables` : taken === 1 ? '1 table' : `${taken} tables`} taken${ready ? ` · ${ready} ready to serve` : ''}`}
        actions={
          state === 'offline' && (
            <Badge tone="warn" icon={WifiOff}>
              Reconnecting…
            </Badge>
          )
        }
      />
      <ErrorNotice error={tables.error ?? sessions.error ?? step.error ?? seat.error} />
      {!!calls.data?.length && (
        <ul aria-label="Guests who need something" className="mb-6 grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {calls.data.map((call) => {
            const { label, icon: Icon } = CALL[call.reason]
            return (
              <li
                key={call.id}
                className="flex animate-rise items-center gap-3 rounded-lg bg-accent px-4 py-3 text-[#2a1c00] shadow-card"
              >
                <Icon className="size-6 shrink-0" aria-hidden />
                <div className="min-w-0 grow">
                  <p className="font-bold">Table {call.table}</p>
                  <p className="text-sm">
                    {label} · {waited(minutesSince(call.created_at, now))}
                  </p>
                </div>
                {allowed('order.update') && (
                  <Button
                    size="small"
                    onClick={() => step.mutate({ path: `waiter-calls/${call.id}/done` })}
                  >
                    Done
                  </Button>
                )}
              </li>
            )
          })}
        </ul>
      )}
      {((seesTables && tables.isPending) || sessions.isPending) && <Loading />}
      {tables.data?.floors.length === 0 && (
        <Empty icon={UtensilsCrossed} title="No tables yet">
          Someone who manages tables can add them under Tables and QR codes.
        </Empty>
      )}
      {pickups.length > 0 && (
        <section className="mb-8">
          <h2 className="mb-3 flex items-center gap-2 text-lg font-bold">
            <ShoppingBag className="size-5 text-brand" aria-hidden /> To pick up
          </h2>
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {pickups.map((session) => (
              <li key={session.id}>
                <VisitTile
                  session={session}
                  now={now}
                  currency={restaurant.currency}
                  onOpen={() => setOpenId(session.id)}
                />
              </li>
            ))}
          </ul>
        </section>
      )}
      {!seesTables && sessions.data && (
        <section>
          <h2 className="mb-3 text-lg font-bold">At the tables</h2>
          {seated.length === 0 && <Empty icon={UtensilsCrossed} title="Nobody is here yet" />}
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {seated.map((session) => (
              <li key={session.id}>
                <VisitTile
                  session={session}
                  now={now}
                  currency={restaurant.currency}
                  onOpen={() => setOpenId(session.id)}
                />
              </li>
            ))}
          </ul>
        </section>
      )}
      {!!layouts.data?.length && (
        <div className="mb-5">
          <Segments
            label="Show the tables"
            value={view}
            onChange={(next) => {
              localStorage.setItem('service-view', next)
              setView(next)
            }}
            options={VIEWS}
          />
        </div>
      )}
      <div className="space-y-8">
        {sessions.data &&
          tables.data?.floors.map((floor) => {
            const here = tables.data.tables.filter((table) => table.floor_id === floor.id)
            const layout =
              view === 'list' ? null : layouts.data?.find((entry) => entry.floor_id === floor.id)
            const drawn = new Set(layout?.objects.map((thing) => thing.table_id))
            return (
              <section key={floor.id}>
                <h2 className="mb-3 text-lg font-bold">{floor.name}</h2>
                {layout && (
                  <div className="mb-3 rounded-lg border border-line bg-surface p-3 shadow-card">
                    <FloorView
                      flat={view === 'plan'}
                      room={layout}
                      tables={here}
                      look={look}
                      onPick={pick}
                      label={`Plan of ${floor.name}. The list shows the same tables as buttons.`}
                    />
                  </div>
                )}
                <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                  {here
                    .filter((table) => !drawn.has(table.id))
                    .map((table) => {
                      const session = sessions.data.find((entry) => entry.table_id === table.id)
                      return (
                        <li key={table.id}>
                          {session ? (
                            <VisitTile
                              session={session}
                              now={now}
                              currency={restaurant.currency}
                              onOpen={() => setOpenId(session.id)}
                            />
                          ) : (
                            freeTable(table)
                          )}
                        </li>
                      )
                    })}
                </ul>
              </section>
            )
          })}
      </div>
      {freeOne && !rows?.some((entry) => entry.table_id === freeOne.id) && (
        <Dialog title={`Table ${freeOne.label}`} onClose={() => setFree(null)}>
          {freeTable(freeOne)}
        </Dialog>
      )}
      {opened && <VisitDialog session={opened} now={now} onClose={() => setOpenId(null)} />}
    </>
  )
}

function FreeTable({
  table,
  onSeat,
  onClean,
}: {
  table: Schemas['DiningTable']
  onSeat?: () => Promise<void>
  onClean?: () => void
}) {
  const clean = table.cleaning_status === 'clean'
  const [busy, setBusy] = useState(false)
  return (
    <div
      className={`flex h-full min-h-36 flex-col rounded-lg border border-dashed p-4 ${clean ? 'border-line bg-surface/60' : 'border-warn/50 bg-warn-soft/60'}`}
    >
      <div className="flex items-start justify-between gap-2">
        <p className="font-display text-2xl font-bold">{table.label}</p>
        <span className="flex items-center gap-1 text-sm text-muted">
          <Users className="size-4" aria-hidden /> {table.seats}
          <span className="sr-only">seats</span>
        </span>
      </div>
      <p className="text-sm text-muted">{clean ? 'Free' : 'Needs cleaning'}</p>
      <div className="mt-auto flex flex-wrap gap-2 pt-3">
        {!clean && onClean && (
          <Button size="small" onClick={onClean} aria-label={`Clean now: table ${table.label}`}>
            <Sparkles aria-hidden /> Clean now
          </Button>
        )}
        {clean && onSeat && (
          <Button
            size="small"
            busy={busy}
            aria-label={`Seat guests at table ${table.label}`}
            onClick={() => {
              setBusy(true)
              void onSeat().finally(() => setBusy(false))
            }}
          >
            <DoorOpen aria-hidden /> Seat guests
          </Button>
        )}
      </div>
    </div>
  )
}

/** The most urgent thing about a table, in one colour. */
function mood(session: Session): { text: string; tone: string; fill: string; ink: string } {
  const statuses = session.orders.map((order) => order.status)
  const white = { ink: '#ffffff' }
  if (statuses.includes('ready')) {
    return { text: 'Ready to serve', tone: 'bg-good text-white', fill: '#13754a', ...white }
  }
  if (statuses.includes('placed')) {
    return { text: 'New order', tone: 'bg-accent text-[#2a1c00]', fill: '#ffb31f', ink: '#2a1c00' }
  }
  if (statuses.some((status) => OPEN_STATUSES.includes(status))) {
    return { text: 'In the kitchen', tone: 'bg-info text-white', fill: '#1d5c96', ...white }
  }
  if (statuses.includes('served')) {
    return { text: 'Served', tone: 'bg-brand text-white', fill: '#0b6b50', ...white }
  }
  return { text: 'Choosing', tone: 'bg-muted text-white', fill: '#586860', ...white }
}

function VisitTile({
  session,
  now,
  currency,
  onOpen,
}: {
  session: Session
  now: number
  currency: string
  onOpen: () => void
}) {
  const { text, tone } = mood(session)
  return (
    <button
      type="button"
      onClick={onOpen}
      className="flex h-full min-h-36 w-full flex-col overflow-hidden rounded-lg border border-line bg-surface text-left shadow-card transition hover:-translate-y-0.5 hover:shadow-raised"
    >
      <span className={`w-full px-4 py-1.5 text-sm font-bold ${tone}`}>{text}</span>
      <span className="flex w-full grow flex-col p-4 pt-3">
        <span className="flex items-baseline justify-between gap-2">
          <span className="truncate font-display text-2xl font-bold">
            <span className="sr-only">{session.kind === 'pickup' ? 'Pickup for' : 'Table'} </span>
            {session.table}
          </span>
          <span className="tabular font-semibold">{formatMoney(session.total, currency)}</span>
        </span>
        <span className="truncate text-sm text-muted">
          {session.kind === 'dine_in' && (session.guests.join(', ') || 'Guests')}
        </span>
        <span className="mt-auto flex justify-between gap-3 pt-3 text-sm text-muted">
          <span className="inline-flex items-center gap-1">
            <Clock className="size-4" aria-hidden />
            {waited(minutesSince(session.opened_at, now))}
          </span>
          <span className="truncate">{session.waiter?.full_name}</span>
        </span>
      </span>
    </button>
  )
}

function VisitDialog({
  session,
  now,
  onClose,
}: {
  session: Session
  now: number
  onClose: () => void
}) {
  const { restaurant } = useRestaurant()
  const { allowed } = useBranch()
  const [view, setView] = useState<'orders' | 'take' | 'move' | 'waiter' | 'bill'>('orders')
  const step = useStep()
  const leave = useStep('The visit has ended', onClose)
  const [reason, setReason] = useState('')
  const unpaid = leave.error instanceof ApiError && leave.error.code === 'unpaid'
  const path = `sessions/${session.id}`
  const open = session.orders.some((order) => OPEN_STATUSES.includes(order.status))
  const title = session.kind === 'pickup' ? `Pickup for ${session.table}` : `Table ${session.table}`

  if (view === 'take') {
    return (
      <Dialog title={`Order for ${title.toLowerCase()}`} onClose={onClose} wide>
        <TakeOrder session={session} onDone={() => setView('orders')} />
      </Dialog>
    )
  }
  return (
    <Dialog title={title} onClose={onClose} wide>
      <div className="mb-5 flex flex-wrap items-center gap-x-5 gap-y-2 text-muted">
        <span className="inline-flex items-center gap-1.5">
          <Clock className="size-4" aria-hidden />
          {waited(minutesSince(session.opened_at, now))}
        </span>
        {session.guests.length > 0 && session.kind === 'dine_in' && (
          <span className="inline-flex items-center gap-1.5">
            <Users className="size-4" aria-hidden /> {session.guests.join(', ')}
          </span>
        )}
        {session.contact_phone && (
          <a
            href={`tel:${session.contact_phone.replace(/[^+\d]/g, '')}`}
            className="inline-flex items-center gap-1.5 text-brand underline"
          >
            <Phone className="size-4" aria-hidden /> {session.contact_phone}
          </a>
        )}
        {session.waiter && (
          <span className="inline-flex items-center gap-1.5">
            <UserRoundCheck className="size-4" aria-hidden /> {session.waiter.full_name}
          </span>
        )}
        <span className="tabular ml-auto text-lg font-bold text-ink">
          {formatMoney(session.total, restaurant.currency)}
        </span>
      </div>
      <div className="mb-5 flex flex-wrap gap-2">
        {allowed('order.create') && (
          <Button variant="primary" onClick={() => setView('take')}>
            <ClipboardPlus aria-hidden /> Take an order
          </Button>
        )}
        {allowed('bill.view') && session.orders.length > 0 && (
          <Button
            aria-pressed={view === 'bill'}
            onClick={() => setView(view === 'bill' ? 'orders' : 'bill')}
          >
            <Receipt aria-hidden /> {view === 'bill' ? 'Orders' : 'Bill and payment'}
          </Button>
        )}
        {allowed('order.assign') && (
          <Button
            aria-pressed={view === 'waiter'}
            onClick={() => setView(view === 'waiter' ? 'orders' : 'waiter')}
          >
            <UserRoundCheck aria-hidden /> Waiter
          </Button>
        )}
        {allowed('order.transfer') && session.kind === 'dine_in' && (
          <Button
            aria-pressed={view === 'move'}
            onClick={() => setView(view === 'move' ? 'orders' : 'move')}
          >
            <ArrowRightLeft aria-hidden /> Move
          </Button>
        )}
        {allowed('order.update') && (
          <Button
            disabled={open}
            busy={leave.isPending}
            onClick={() => leave.mutate({ path: `${path}/close` })}
          >
            <DoorOpen aria-hidden /> {session.kind === 'pickup' ? 'Picked up' : 'Guests left'}
          </Button>
        )}
      </div>
      <ErrorNotice error={step.error ?? leave.error} />
      {unpaid && allowed('bill.manage') && (
        <div className="mb-5 rounded-lg bg-canvas p-4">
          <label className="block font-semibold">
            If they left without paying, say why
            <input
              value={reason}
              maxLength={200}
              onChange={(event) => setReason(event.target.value)}
              className="mt-1 min-h-11 w-full rounded-md border border-line bg-surface px-3 font-normal"
            />
          </label>
          <p className="mt-1 text-sm text-muted">This goes into the audit log with your name.</p>
          <Button
            variant="danger"
            className="mt-3"
            disabled={!reason.trim()}
            busy={leave.isPending}
            onClick={() => leave.mutate({ path: `${path}/close`, data: { reason: reason.trim() } })}
          >
            End the visit unpaid
          </Button>
        </div>
      )}
      {view === 'bill' && <BillPanel sessionId={session.id} />}
      {view === 'move' && (
        <MoveTable
          onMove={(table) => {
            step.mutate({ path: `${path}/transfer`, data: { table_id: table } })
            setView('orders')
          }}
        />
      )}
      {view === 'waiter' && (
        <ChooseWaiter
          current={session.waiter?.id ?? ''}
          onChoose={(member) => {
            step.mutate({ path: `${path}/waiter`, data: { member_id: member || null } })
            setView('orders')
          }}
        />
      )}
      {session.orders.length === 0 && <Empty title="Nothing ordered yet" />}
      {view !== 'bill' && (
        <div className="space-y-4">
          {session.orders.map((order) => (
            <OrderPanel key={order.id} order={order} currency={restaurant.currency} />
          ))}
        </div>
      )}
    </Dialog>
  )
}

function MoveTable({ onMove }: { onMove: (tableId: string) => void }) {
  const tables = useTables()
  const free = tables.data?.tables.filter((table) => !table.is_occupied) ?? []
  return (
    <div className="mb-5 rounded-lg bg-canvas p-4">
      <p className="mb-3 font-semibold">Move to a free table</p>
      <div className="flex flex-wrap gap-2">
        {free.map((table) => (
          <Button key={table.id} onClick={() => onMove(table.id)}>
            {table.label}
            <span className="text-sm font-normal text-muted">{table.seats} seats</span>
          </Button>
        ))}
        {tables.data && free.length === 0 && <p className="text-muted">Every table is taken.</p>}
      </div>
    </div>
  )
}

function ChooseWaiter({
  current,
  onChoose,
}: {
  current: string
  onChoose: (memberId: string) => void
}) {
  const { branch, branchApi } = useBranch()
  const waiters = useQuery({
    queryKey: ['waiters', branch.id],
    queryFn: ({ signal }) => apiGet<Schemas['WaiterList']>(`${branchApi}/waiters/`, signal),
  })
  return (
    <div className="mb-5 rounded-lg bg-canvas p-4">
      <ErrorNotice error={waiters.error} />
      <Select name="waiter" label="Who looks after them" value={current} onChange={onChoose}>
        <option value="">Nobody in particular</option>
        {waiters.data?.results.map((waiter) => (
          <option key={waiter.id} value={waiter.id}>
            {waiter.full_name}
          </option>
        ))}
      </Select>
    </div>
  )
}

/** One order with everything staff can do about it. */
export function OrderPanel({ order, currency }: { order: Order; currency: string }) {
  const { allowed } = useBranch()
  const step = useStep()
  const [cancelling, setCancelling] = useState<Order | OrderItem | null>(null)
  const { label, tone } = ORDER_STATUS[order.status]
  const open = OPEN_STATUSES.includes(order.status)
  const ready = order.items.some((item) => item.status === 'ready')
  return (
    <article className="rounded-lg border border-line">
      <header className="flex flex-wrap items-center gap-2 border-b border-line bg-canvas/60 px-4 py-2.5">
        <h3 className="font-bold">Order {order.number}</h3>
        <Badge tone={tone}>{label}</Badge>
        {order.priority > 0 && open && (
          <Badge tone="warn" icon={Flame}>
            Urgent
          </Badge>
        )}
        <span className="ml-auto flex flex-wrap gap-2">
          {open && allowed('order.prioritize') && (
            <Button
              size="small"
              variant="quiet"
              onClick={() =>
                step.mutate({
                  path: `orders/${order.id}/priority`,
                  data: { priority: order.priority ? 0 : 1 },
                })
              }
            >
              <Flame aria-hidden /> {order.priority ? 'Not urgent' : 'Urgent'}
            </Button>
          )}
          {open && allowed('order.update') && (
            <Button size="small" variant="danger" onClick={() => setCancelling(order)}>
              Cancel
            </Button>
          )}
          {ready && allowed('order.update') && (
            <Button
              size="small"
              variant="primary"
              busy={step.isPending}
              onClick={() => step.mutate({ path: `orders/${order.id}/serve` })}
            >
              <CheckCheck aria-hidden /> Served
            </Button>
          )}
        </span>
      </header>
      {order.note && <p className="px-4 pt-3 font-semibold text-warn">{order.note}</p>}
      <ErrorNotice error={step.error} />
      <ul className="divide-y divide-line px-4">
        {order.items.map((item) => (
          <li key={item.id} className="flex items-start gap-3 py-2.5">
            <div className={`grow ${item.status === 'cancelled' ? 'text-muted line-through' : ''}`}>
              <span className="font-semibold">{item.quantity} ×</span> {item.name}
              <span className="block text-sm text-muted">
                {[...item.options.map((option) => option.name), item.note, item.ordered_by]
                  .filter(Boolean)
                  .join(' · ')}
              </span>
            </div>
            {item.status === 'ready' && open && (
              <Badge tone="good" icon={CheckCheck}>
                Ready
              </Badge>
            )}
            <span className="tabular">{formatMoney(item.total, currency)}</span>
            {['waiting', 'preparing', 'ready'].includes(item.status) && allowed('order.update') && (
              <button
                type="button"
                className="text-sm text-bad underline"
                aria-label={`Cancel ${item.name}`}
                onClick={() => setCancelling(item)}
              >
                Cancel
              </button>
            )}
          </li>
        ))}
      </ul>
      {cancelling && (
        <CancelDialog
          path={'items' in cancelling ? `orders/${order.id}` : `order-items/${cancelling.id}`}
          title={'items' in cancelling ? `Cancel order ${order.number}` : `Cancel ${cancelling.name}`}
          started={order.status !== 'placed' && order.status !== 'accepted'}
          onClose={() => setCancelling(null)}
        />
      )}
    </article>
  )
}

function CancelDialog({
  path,
  title,
  started,
  onClose,
}: {
  path: string
  title: string
  started: boolean
  onClose: () => void
}) {
  const [reason, setReason] = useState('')
  const cancel = useStep('Cancelled', onClose)
  return (
    <Dialog title={title} onClose={onClose}>
      <label className="block font-semibold">
        Reason {!started && <span className="font-normal text-muted">(optional)</span>}
        <input
          value={reason}
          maxLength={200}
          onChange={(event) => setReason(event.target.value)}
          className="mt-1 min-h-11 w-full rounded-md border border-line bg-surface px-3 font-normal"
        />
      </label>
      {started && (
        <p className="mt-2 text-sm text-muted">
          The kitchen has started, so this needs a reason and the permission to stop it.
        </p>
      )}
      <ErrorNotice error={cancel.error} />
      <div className="mt-5 flex gap-2">
        <Button
          variant="danger"
          busy={cancel.isPending}
          disabled={started && !reason.trim()}
          onClick={() => cancel.mutate({ path: `${path}/cancel`, data: { reason: reason.trim() } })}
        >
          Yes, cancel it
        </Button>
        <Button onClick={onClose}>Keep it</Button>
      </div>
    </Dialog>
  )
}
