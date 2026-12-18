import { useQuery } from '@tanstack/react-query'
import {
  BellRing,
  Check,
  ChefHat,
  Pencil,
  Receipt,
  ShoppingBag,
  Sparkles,
  Trash2,
  Users,
  UtensilsCrossed,
  WifiOff,
} from 'lucide-react'
import { useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router'

import { ApiError, apiGet, apiPost, apiPut, type Schemas } from '../../api/client'
import { DishSheet, Stepper, type Choice, type Offer } from '../../components/DishSheet'
import { Field, Form, fieldErrors } from '../../components/form'
import {
  Badge,
  Button,
  ButtonLink,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  Segments,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatMoney, formatTime } from '../../lib/format'
import { useMe } from '../../lib/session'
import {
  newKey,
  STEPS,
  stepOf,
  useLiveVisit,
  useStoreVisit,
  useVisit,
  type Order,
  type OrderItem,
  type Visit,
} from '../../lib/visit'
import { MenuList } from './MenuPages'
import { PayView } from './PayPages'
import { WithRestaurant } from './RestaurantPages'

type Restaurant = Schemas['PublicRestaurant']
type CartItem = Schemas['CartItem']

/** Opened by scanning the code on a table. */
export function TablePage() {
  const { slug = '', token = '' } = useParams()
  const navigate = useNavigate()
  const me = useMe()
  const store = useStoreVisit(slug)
  const visit = useVisit(slug)
  const table = useQuery({
    queryKey: ['public-table', slug, token],
    queryFn: ({ signal }) =>
      apiGet<Schemas['PublicTable']>(`/public/${slug}/tables/${token}/`, signal),
  })
  const join = useAction(
    (values: Record<string, string>) =>
      apiPost<Visit>(`/public/${slug}/sessions/`, { token, display_name: values.display_name }),
    {
      onSuccess: (joined) => {
        store(joined)
        void navigate(`/r/${slug}/visit`, { replace: true })
      },
    },
  )
  return (
    <WithRestaurant>
      {(restaurant) => {
        if (table.isPending || visit.isLoading || me.isPending) {
          return (
            <main className="px-5 py-10">
              <Loading />
            </main>
          )
        }
        if (!table.data) {
          const replaced = table.error instanceof ApiError && table.error.status === 404
          return (
            <main className="mx-auto max-w-xl px-5 py-16">
              {replaced ? (
                <>
                  <h1 className="text-3xl font-bold">This code no longer works</h1>
                  <p className="mt-3">
                    It was replaced. Please ask the staff, or scan the code on your table again.
                  </p>
                  <ButtonLink to={`/r/${slug}`} className="mt-6">
                    See the menu of {restaurant.name}
                  </ButtonLink>
                </>
              ) : (
                <ErrorNotice error={table.error} retry={() => void table.refetch()} />
              )}
            </main>
          )
        }
        const here = visit.data?.kind === 'dine_in' && visit.data.table === table.data.label
        return (
          <main className="mx-auto max-w-md px-5 py-10 text-center sm:py-16">
            <p className="font-semibold text-brand">{restaurant.name}</p>
            <p className="text-muted">{table.data.branch_name}</p>
            <div className="mx-auto my-8 grid size-40 place-items-center rounded-full bg-accent-soft ring-12 ring-accent/25">
              <div>
                <p className="text-sm font-semibold text-warn">Table</p>
                <h1 className="text-5xl font-extrabold">
                  <span className="sr-only">Table </span>
                  {table.data.label}
                </h1>
              </div>
            </div>
            {here ? (
              <ButtonLink to={`/r/${slug}/visit`} variant="accent" size="large" className="w-full">
                Back to your order
              </ButtonLink>
            ) : (
              <div className="text-left">
                <Form onSubmit={join.mutate} error={join.error}>
                  <Field
                    name="display_name"
                    label="What should we call you?"
                    autoComplete="given-name"
                    maxLength={40}
                    defaultValue={me.data?.full_name.split(' ')[0]}
                    hint="Your friends at the table see it next to what you order."
                    errors={fieldErrors(join.error)}
                  />
                  <Button
                    type="submit"
                    variant="accent"
                    size="large"
                    className="w-full"
                    busy={join.isPending}
                  >
                    See the menu and order
                  </Button>
                </Form>
              </div>
            )}
          </main>
        )
      }}
    </WithRestaurant>
  )
}

export function VisitPage() {
  return (
    <WithRestaurant>{(restaurant) => <VisitView restaurant={restaurant} />}</WithRestaurant>
  )
}

function VisitView({ restaurant }: { restaurant: Restaurant }) {
  const visit = useVisit(restaurant.slug, { always: true })
  const live = useLiveVisit(restaurant.slug, !!visit.data)
  if (visit.isPending) {
    return (
      <main className="px-5 py-10">
        <Loading />
      </main>
    )
  }
  if (!visit.data) {
    return (
      <main className="mx-auto max-w-xl px-5 py-16">
        <ErrorNotice error={visit.error} retry={() => void visit.refetch()} />
        {!visit.error && (
          <Empty icon={UtensilsCrossed} title="Thank you for your visit">
            <p>Your visit has ended. To order again, scan the code on your table.</p>
            <div className="mt-5 flex flex-wrap justify-center gap-3">
              <ButtonLink to={`/r/${restaurant.slug}`}>{restaurant.name}</ButtonLink>
              <ButtonLink to="/my-orders">My orders</ButtonLink>
            </div>
          </Empty>
        )}
      </main>
    )
  }
  return <OpenVisit restaurant={restaurant} visit={visit.data} offline={live === 'offline'} />
}

function useGuest(slug: string) {
  const store = useStoreVisit(slug)
  const base = `/public/${slug}`
  return { base, options: { onSuccess: store } }
}

function OpenVisit({
  restaurant,
  visit,
  offline,
}: {
  restaurant: Restaurant
  visit: Visit
  offline: boolean
}) {
  const { base, options } = useGuest(restaurant.slug)
  const [view, setView] = useState<'menu' | 'orders' | 'pay'>(visit.orders.length ? 'orders' : 'menu')
  const [dish, setDish] = useState<Offer | null>(null)
  const [cartOpen, setCartOpen] = useState(false)
  const add = useAction((choice: Choice) => apiPost<Visit>(`${base}/cart/`, choice), {
    success: 'Added to the order',
    onSuccess: (next) => {
      options.onSuccess(next)
      setDish(null)
    },
  })
  const count = visit.cart.reduce((sum, row) => sum + row.quantity, 0)
  const cartTotal = visit.cart.reduce(
    (sum, row) => sum + Number(row.unit_price ?? 0) * row.quantity,
    0,
  )
  const placed = () => {
    setCartOpen(false)
    setView('orders')
    window.scrollTo({ top: 0 })
  }
  const cart = <Cart restaurant={restaurant} visit={visit} total={cartTotal} onPlaced={placed} />

  return (
    <main className="mx-auto max-w-7xl px-4 pt-6 pb-28 sm:px-6 lg:pb-10">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-muted">
            {restaurant.name} · {visit.branch_name}
          </p>
          <h1 className="text-3xl font-extrabold tracking-tight">
            {visit.kind === 'pickup' ? 'Pickup order' : `Table ${visit.table}`}
          </h1>
          {visit.kind === 'dine_in' && (
            <p className="mt-1 flex items-center gap-2 text-sm text-muted">
              <Users className="size-4" aria-hidden />
              {visit.people.join(', ')}
            </p>
          )}
        </div>
        <Segments
          label="View"
          value={view}
          onChange={setView}
          options={[
            ['menu', 'Menu'],
            ['orders', `Orders${visit.orders.length ? ` (${visit.orders.length})` : ''}`],
            ['pay', 'Pay'],
          ]}
        />
      </div>
      {offline && (
        <p role="status" className="mt-3 flex items-center gap-2 text-sm text-warn">
          <WifiOff className="size-4" aria-hidden />
          The connection is slow. This page still updates every half minute.
        </p>
      )}
      <div className="mt-4 grid items-start gap-8 lg:grid-cols-[1fr_22rem]">
        <div className="min-w-0">
          {view === 'pay' && (
            <PayView slug={restaurant.slug} currency={restaurant.currency} visit={visit} />
          )}
          {view === 'menu' && (
            <MenuList
              slug={restaurant.slug}
              branchId={visit.branch_id}
              currency={restaurant.currency}
              onPick={(offer) => {
                add.reset()
                setDish(offer)
              }}
              inOrder={(offer) =>
                visit.cart
                  .filter((row) => row.item_id === offer.id)
                  .reduce((sum, row) => sum + row.quantity, 0)
              }
            />
          )}
          {view === 'orders' && (
            <Orders restaurant={restaurant} visit={visit} onMenu={() => setView('menu')} />
          )}
        </div>
        <aside className="sticky top-20 space-y-4 max-lg:hidden">
          <div className="rounded-xl border border-line bg-surface p-5 shadow-card">
            <h2 className="mb-3 text-lg font-bold">Your order</h2>
            {cart}
          </div>
          {visit.kind === 'dine_in' && <Service restaurant={restaurant} visit={visit} />}
        </aside>
      </div>
      {visit.kind === 'dine_in' && (
        <div className="mt-8 lg:hidden">
          <Service restaurant={restaurant} visit={visit} />
        </div>
      )}
      {count > 0 && (
        <div className="fixed inset-x-0 bottom-0 z-30 animate-sheet border-t border-line bg-surface p-3 shadow-raised lg:hidden">
          <Button
            variant="accent"
            size="large"
            className="w-full justify-between"
            onClick={() => setCartOpen(true)}
          >
            <span className="inline-flex items-center gap-2">
              <ShoppingBag aria-hidden /> {count} {count === 1 ? 'dish' : 'dishes'}
            </span>
            <span className="tabular">{formatMoney(cartTotal, restaurant.currency)}</span>
          </Button>
        </div>
      )}
      {cartOpen && count > 0 && (
        <Dialog title="Your order" onClose={() => setCartOpen(false)}>
          {cart}
        </Dialog>
      )}
      {dish && (
        <DishSheet
          offer={dish}
          currency={restaurant.currency}
          busy={add.isPending}
          error={add.error}
          onAdd={add.mutate}
          onClose={() => setDish(null)}
        />
      )}
    </main>
  )
}

function Cart({
  restaurant,
  visit,
  total,
  onPlaced,
}: {
  restaurant: Restaurant
  visit: Visit
  total: number
  onPlaced: () => void
}) {
  const { base, options } = useGuest(restaurant.slug)
  const [note, setNote] = useState('')
  // Kept until it worked, so pressing again after a lost connection cannot order twice.
  const key = useRef(newKey())
  const place = useAction(
    () => apiPost<Visit>(`${base}/orders/`, { note: note.trim() }, { 'Idempotency-Key': key.current }),
    {
      success: 'Your order is on its way to the kitchen',
      onSuccess: (next) => {
        key.current = newKey()
        setNote('')
        options.onSuccess(next)
        onPlaced()
      },
    },
  )
  const change = useAction(
    ({ row, quantity }: { row: CartItem; quantity: number }) =>
      quantity > 0
        ? apiPut<Visit>(`${base}/cart/${row.id}/`, { quantity, note: row.note })
        : apiPost<Visit>(`${base}/cart/${row.id}/remove/`),
    options,
  )
  if (visit.cart.length === 0) {
    return <p className="text-muted">Nothing chosen yet. Press a dish to add it.</p>
  }
  const blocked = visit.cart.some((row) => !row.is_available)
  return (
    <>
      <ul className="divide-y divide-line">
        {visit.cart.map((row) => (
          <li key={row.id} className="py-3 first:pt-0">
            <div className="flex justify-between gap-3">
              <p className="font-semibold">
                {!row.is_mine && `${row.quantity} × `}
                {row.name}
              </p>
              <p className="tabular whitespace-nowrap">
                {row.unit_price &&
                  formatMoney(Number(row.unit_price) * row.quantity, restaurant.currency)}
              </p>
            </div>
            <p className="text-sm text-muted">
              {[...row.options, row.note].filter(Boolean).join(' · ')}
            </p>
            {!row.is_available && (
              <p className="text-sm text-bad">Sold out. Please take it out of the order.</p>
            )}
            {row.is_mine ? (
              <div className="mt-2 flex items-center gap-2">
                <Stepper
                  label={`How many ${row.name}`}
                  value={row.quantity}
                  onChange={(quantity) => change.mutate({ row, quantity })}
                />
                <button
                  type="button"
                  aria-label={`Remove ${row.name}`}
                  onClick={() => change.mutate({ row, quantity: 0 })}
                  className="grid size-11 place-items-center rounded-full text-muted hover:bg-bad-soft hover:text-bad"
                >
                  <Trash2 className="size-5" aria-hidden />
                </button>
              </div>
            ) : (
              <p className="text-sm text-muted">Chosen by {row.added_by}</p>
            )}
          </li>
        ))}
      </ul>
      <label className="mt-2 block text-sm font-semibold">
        Note for the whole order <span className="font-normal text-muted">(optional)</span>
        <input
          value={note}
          maxLength={300}
          onChange={(event) => setNote(event.target.value)}
          className="mt-1 min-h-11 w-full rounded-md border border-line bg-surface px-3 font-normal"
        />
      </label>
      <ErrorNotice error={place.error ?? change.error} />
      <p className="mt-4 flex justify-between text-lg font-bold">
        Total <span className="tabular">{formatMoney(total, restaurant.currency)}</span>
      </p>
      <Button
        variant="accent"
        size="large"
        className="mt-3 w-full"
        busy={place.isPending}
        disabled={blocked || change.isPending}
        onClick={() => place.mutate()}
      >
        <ChefHat aria-hidden /> Send to the kitchen
      </Button>
      {visit.people.length > 1 && (
        <p className="mt-2 text-center text-sm text-muted">This sends what everyone has chosen.</p>
      )}
    </>
  )
}

function Orders({
  restaurant,
  visit,
  onMenu,
}: {
  restaurant: Restaurant
  visit: Visit
  onMenu: () => void
}) {
  if (visit.orders.length === 0) {
    return (
      <div className="pt-6">
        <Empty icon={ChefHat} title="Nothing ordered yet">
          <Button variant="accent" className="mt-3" onClick={onMenu}>
            Choose something
          </Button>
        </Empty>
      </div>
    )
  }
  return (
    <div className="space-y-5 pt-4">
      {visit.orders.map((order) => (
        <OrderCard key={order.id} order={order} restaurant={restaurant} pickup={visit.kind === 'pickup'} />
      ))}
      <p className="flex justify-between rounded-xl bg-brand-soft px-5 py-4 text-lg font-bold">
        Ordered so far <span className="tabular">{formatMoney(visit.total, restaurant.currency)}</span>
      </p>
    </div>
  )
}

/** How far an order is. Also used for past orders. */
export function Progress({ status, pickup }: { status: Order['status']; pickup?: boolean }) {
  if (status === 'cancelled') return <Badge tone="bad">Cancelled</Badge>
  const step = stepOf(status)
  return (
    <ol className="flex" aria-label="Progress">
      {STEPS.map(([name, label], index) => {
        const done = index <= step
        const current = index === step && status !== 'served' && status !== 'completed'
        return (
          <li
            key={name}
            aria-current={index === step ? 'step' : undefined}
            className="relative flex-1 text-center text-sm"
          >
            {index > 0 && (
              <span
                aria-hidden
                className={`absolute top-3.5 right-1/2 h-1 w-full transition-colors duration-500 ${done ? 'bg-brand' : 'bg-line'}`}
              />
            )}
            <span
              className={`relative z-10 mx-auto grid size-8 place-items-center rounded-full transition-colors duration-500 ${done ? 'bg-brand text-white' : 'bg-line text-muted'} ${current ? 'animate-ring' : ''}`}
            >
              {done ? <Check className="size-4" strokeWidth={3} aria-hidden /> : index + 1}
            </span>
            <span className={`mt-1 block ${index === step ? 'font-bold' : 'text-muted'}`}>
              {pickup && name === 'served' ? 'Picked up' : label}
            </span>
          </li>
        )
      })}
    </ol>
  )
}

function OrderCard({
  order,
  restaurant,
  pickup,
}: {
  order: Order
  restaurant: Restaurant
  pickup: boolean
}) {
  const [editing, setEditing] = useState<OrderItem | null>(null)
  return (
    <article className="animate-rise rounded-xl border border-line bg-surface p-5 shadow-card">
      <div className="mb-5 flex items-baseline justify-between gap-3">
        <h2 className="text-lg font-bold">Order {order.number}</h2>
        <p className="text-sm text-muted">{formatTime(order.placed_at)}</p>
      </div>
      <Progress status={order.status} pickup={pickup} />
      {pickup && order.status === 'ready' && (
        <p className="mt-4 rounded-lg bg-good-soft px-4 py-3 font-semibold text-good">
          Your food is ready. Say your name at the counter.
        </p>
      )}
      <ul className="mt-5 divide-y divide-line border-t border-line">
        {order.items.map((item) => (
          <li key={item.id} className="flex items-start gap-3 py-3">
            <div className={`min-w-0 grow ${item.status === 'cancelled' ? 'text-muted line-through' : ''}`}>
              <p>
                <span className="font-semibold">{item.quantity} ×</span> {item.name}
              </p>
              <p className="text-sm text-muted">
                {[...item.options.map((option) => option.name), item.note, item.ordered_by]
                  .filter(Boolean)
                  .join(' · ')}
              </p>
            </div>
            <span className="tabular whitespace-nowrap">
              {formatMoney(item.total, restaurant.currency)}
            </span>
            {item.status === 'waiting' && item.is_mine && (
              <Button
                size="small"
                variant="quiet"
                onClick={() => setEditing(item)}
                aria-label={`Change ${item.name}`}
              >
                <Pencil aria-hidden />
              </Button>
            )}
          </li>
        ))}
      </ul>
      {editing && (
        <ChangeDialog
          order={order}
          item={editing}
          slug={restaurant.slug}
          onClose={() => setEditing(null)}
        />
      )}
    </article>
  )
}

function ChangeDialog({
  order,
  item,
  slug,
  onClose,
}: {
  order: Order
  item: OrderItem
  slug: string
  onClose: () => void
}) {
  const { base, options } = useGuest(slug)
  const [quantity, setQuantity] = useState(item.quantity)
  const done = (visit: Visit) => {
    options.onSuccess(visit)
    onClose()
  }
  const save = useAction(
    (values: Record<string, string>) =>
      apiPut<Visit>(`${base}/order-items/${item.id}/`, {
        quantity,
        note: values.note,
        version: order.version,
      }),
    { success: 'Changed', onSuccess: done },
  )
  const cancel = useAction(() => apiPost<Visit>(`${base}/order-items/${item.id}/cancel/`), {
    success: 'Taken out of the order',
    onSuccess: done,
  })
  return (
    <Dialog title={item.name} onClose={onClose}>
      <p className="mb-5 text-muted">You can change this until the kitchen starts.</p>
      <Form onSubmit={save.mutate} error={save.error ?? cancel.error}>
        <Stepper label="How many" value={quantity} onChange={setQuantity} />
        <Field
          name="note"
          label="A wish for the kitchen"
          optional
          maxLength={200}
          defaultValue={item.note}
          errors={fieldErrors(save.error)}
        />
        <div className="flex flex-wrap justify-between gap-3">
          <Button type="submit" variant="primary" busy={save.isPending}>
            Save
          </Button>
          <Button variant="danger" busy={cancel.isPending} onClick={() => cancel.mutate()}>
            <Trash2 aria-hidden /> Cancel this dish
          </Button>
        </div>
      </Form>
    </Dialog>
  )
}

const CALLS = [
  ['waiter', 'Call the waiter', BellRing],
  ['bill', 'Ask for the bill', Receipt],
  ['cleaning', 'Clean the table', Sparkles],
] as const

function Service({ restaurant, visit }: { restaurant: Restaurant; visit: Visit }) {
  const { base, options } = useGuest(restaurant.slug)
  const call = useAction(
    (reason: string) => apiPost<Visit>(`${base}/waiter-calls/`, { reason }),
    { success: 'Someone is coming', ...options },
  )
  return (
    <section
      aria-label="Service"
      className="rounded-xl border border-line bg-surface p-5 shadow-card"
    >
      <h2 className="mb-3 text-lg font-bold">Need something?</h2>
      <ErrorNotice error={call.error} />
      <div className="grid gap-2">
        {CALLS.map(([reason, label, Icon]) => {
          const waiting = visit.open_calls.includes(reason)
          return (
            <Button
              key={reason}
              className="justify-start"
              disabled={waiting}
              busy={call.isPending && call.variables === reason}
              onClick={() => call.mutate(reason)}
            >
              <Icon aria-hidden className="text-brand" />
              {waiting ? 'We know, someone is coming' : label}
            </Button>
          )
        })}
      </div>
    </section>
  )
}
