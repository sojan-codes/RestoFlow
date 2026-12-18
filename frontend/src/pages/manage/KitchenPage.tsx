import {
  Bell,
  BellOff,
  Check,
  ChefHat,
  Flame,
  Maximize,
  ShoppingBag,
  TimerReset,
  WifiOff,
} from 'lucide-react'
import { useCallback, useRef, useState } from 'react'

import { Button, Empty, ErrorNotice, Loading } from '../../components/ui'
import type { LiveEvent } from '../../lib/live'
import { useBranch } from '../../lib/restaurant'
import {
  minutesSince,
  useKitchen,
  useLiveBranch,
  useNow,
  useStep,
  waited,
  type Order,
} from '../../lib/service'

const COLUMNS = [
  { title: 'New', has: ['placed', 'accepted'] },
  { title: 'Cooking', has: ['preparing'] },
  { title: 'Ready', has: ['ready'] },
] as const

/** Two short tones. Made by the browser, so there is no sound file to load. */
function chime(context: AudioContext) {
  for (const [delay, pitch] of [
    [0, 660],
    [0.18, 880],
  ] as const) {
    const tone = context.createOscillator()
    const volume = context.createGain()
    tone.frequency.value = pitch
    volume.gain.setValueAtTime(0.25, context.currentTime + delay)
    volume.gain.exponentialRampToValueAtTime(0.001, context.currentTime + delay + 0.35)
    tone.connect(volume).connect(context.destination)
    tone.start(context.currentTime + delay)
    tone.stop(context.currentTime + delay + 0.4)
  }
}

/** Large, dark and made for wet fingers. One press moves an order on. */
export function KitchenPage() {
  const { branch, allowed } = useBranch()
  const now = useNow(10_000)
  const orders = useKitchen()
  const audio = useRef<AudioContext | null>(null)
  const [sound, setSound] = useState(false)
  const screen = useRef<HTMLDivElement>(null)
  const onEvent = useCallback((event: LiveEvent) => {
    if (event.type === 'order.placed' && audio.current) chime(audio.current)
  }, [])
  const state = useLiveBranch(onEvent)
  const step = useStep()

  function toggleSound() {
    if (sound) {
      void audio.current?.close()
      audio.current = null
    } else {
      // Browsers allow sound only after a press, which this is.
      audio.current = new AudioContext()
      chime(audio.current)
    }
    setSound(!sound)
  }

  return (
    <div
      ref={screen}
      className="theme-dark -mx-4 -my-6 min-h-[calc(100dvh-4rem)] bg-canvas p-4 text-ink sm:-mx-8 sm:p-6 lg:-my-8 lg:min-h-dvh"
    >
      <header className="mb-5 flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-2xl font-bold">Kitchen · {branch.name}</h1>
        {state === 'offline' && (
          <span role="status" className="flex items-center gap-2 text-warn">
            <WifiOff className="size-5" aria-hidden /> Reconnecting…
          </span>
        )}
        <Button size="small" aria-pressed={sound} onClick={toggleSound}>
          {sound ? <Bell aria-hidden /> : <BellOff aria-hidden />}
          {sound ? 'Sound on' : 'Sound off'}
        </Button>
        <Button size="small" onClick={() => void screen.current?.requestFullscreen?.()}>
          <Maximize aria-hidden /> Full screen
        </Button>
      </header>
      <ErrorNotice error={orders.error ?? step.error} />
      {orders.isPending && <Loading />}
      {orders.data && (
        <div className="grid items-start gap-4 lg:grid-cols-3">
          {COLUMNS.map(({ title, has }) => {
            const found = orders.data.filter((order) =>
              (has as readonly string[]).includes(order.status),
            )
            return (
              <section key={title} aria-label={title}>
                <h2 className="mb-3 flex items-center gap-2 text-lg font-bold">
                  {title}
                  <span className="tabular rounded-full bg-surface px-2.5 text-base">
                    {found.length}
                  </span>
                </h2>
                <div className="space-y-4">
                  {found.map((order) => (
                    <Ticket
                      key={order.id}
                      order={order}
                      now={now}
                      mayWork={allowed('kitchen.update')}
                      busy={step.isPending && !!step.variables?.path.includes(order.id)}
                      run={(path) => step.mutate({ path })}
                    />
                  ))}
                  {found.length === 0 && title === 'New' && (
                    <Empty icon={ChefHat} title="Nothing waiting" />
                  )}
                </div>
              </section>
            )
          })}
        </div>
      )}
    </div>
  )
}

function Ticket({
  order,
  now,
  mayWork,
  busy,
  run,
}: {
  order: Order
  now: number
  mayWork: boolean
  busy: boolean
  run: (path: string) => void
}) {
  const minutes = minutesSince(order.placed_at, now)
  const late = order.status !== 'ready' && minutes >= 20
  const slow = order.status !== 'ready' && minutes >= 10
  const path = `kitchen/orders/${order.id}`
  return (
    <article
      className={`animate-rise overflow-hidden rounded-xl border-2 bg-surface ${order.priority ? 'border-accent' : late ? 'border-bad' : 'border-line'}`}
    >
      <header
        className={`flex items-center gap-3 px-4 py-3 ${order.priority ? 'bg-accent text-[#2a1c00]' : 'border-b border-line'}`}
      >
        <p className="flex min-w-0 grow items-center gap-2 font-display text-2xl font-extrabold">
          {order.kind === 'pickup' && <ShoppingBag className="size-6 shrink-0" aria-hidden />}
          <span className="truncate">
            {order.kind === 'pickup' ? order.table : `Table ${order.table}`}
          </span>
        </p>
        {order.priority > 0 && (
          <span className="inline-flex items-center gap-1 font-bold">
            <Flame className="size-5" aria-hidden /> Urgent
          </span>
        )}
        <div className="text-right leading-tight">
          <p className="text-sm opacity-80">No. {order.number}</p>
          <p
            className={`tabular font-bold ${order.priority ? '' : late ? 'text-bad' : slow ? 'text-warn' : ''}`}
          >
            {waited(minutes)}
          </p>
        </div>
      </header>
      {order.note && (
        <p className="bg-accent-soft px-4 py-2 font-semibold text-warn">{order.note}</p>
      )}
      <ul className="divide-y divide-line">
        {order.items
          .filter((item) => item.status !== 'cancelled')
          .map((item) => {
            const done = item.status === 'ready' || item.status === 'served'
            return (
              <li key={item.id}>
                <button
                  type="button"
                  disabled={!mayWork || item.status === 'served'}
                  aria-pressed={done}
                  aria-label={`${item.quantity} ${item.name}: ${done ? 'not ready after all' : 'ready'}`}
                  onClick={() => run(`kitchen/items/${item.id}/${done ? 'undo' : 'ready'}`)}
                  className="flex min-h-14 w-full items-start gap-3 px-4 py-3 text-left transition-colors enabled:hover:bg-canvas/60"
                >
                  <span
                    className={`mt-0.5 grid size-7 shrink-0 place-items-center rounded-md border-2 ${done ? 'border-good bg-good text-canvas' : 'border-muted'}`}
                  >
                    {done && <Check className="size-5" strokeWidth={3.5} aria-hidden />}
                  </span>
                  <span className={done ? 'text-muted line-through' : ''}>
                    <span className="text-xl font-bold">
                      {item.quantity} × {item.name}
                    </span>
                    {item.options.length > 0 && (
                      <span className="block text-lg">
                        {item.options.map((option) => option.name).join(', ')}
                      </span>
                    )}
                    {item.note && (
                      <span className="block text-lg font-semibold text-warn">{item.note}</span>
                    )}
                  </span>
                </button>
              </li>
            )
          })}
      </ul>
      {mayWork && order.status !== 'ready' && (
        <div className="flex gap-2 border-t border-line p-3">
          {order.status === 'placed' && (
            <Button size="large" busy={busy} onClick={() => run(`${path}/accept`)}>
              Accept
            </Button>
          )}
          {order.status === 'preparing' ? (
            <Button
              variant="accent"
              size="large"
              className="grow"
              busy={busy}
              onClick={() => run(`${path}/ready`)}
            >
              <Check aria-hidden /> All ready
            </Button>
          ) : (
            <Button
              variant="accent"
              size="large"
              className="grow"
              busy={busy}
              onClick={() => run(`${path}/start`)}
            >
              <Flame aria-hidden /> Start cooking
            </Button>
          )}
        </div>
      )}
      {order.status === 'ready' && order.ready_at && (
        <p className="flex items-center gap-2 border-t border-line px-4 py-3 text-good">
          <TimerReset className="size-5" aria-hidden />
          Waiting to be served for {waited(minutesSince(order.ready_at, now))}
        </p>
      )}
    </article>
  )
}
