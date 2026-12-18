import { Search, SendHorizontal, Trash2 } from 'lucide-react'
import { useRef, useState } from 'react'

import { apiPost } from '../../api/client'
import { DishSheet, type Choice, type Offer } from '../../components/DishSheet'
import { Button, ErrorNotice, Loading } from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatMoney } from '../../lib/format'
import { useBranch, useRestaurant } from '../../lib/restaurant'
import type { Session } from '../../lib/service'
import { newKey } from '../../lib/visit'
import { useBranchMenu } from './BranchMenuPage'

interface Row extends Choice {
  name: string
  details: string
}

/** For a waiter at the table: search, press, send. */
export function TakeOrder({ session, onDone }: { session: Session; onDone: () => void }) {
  const { restaurant } = useRestaurant()
  const { branch, branchApi } = useBranch()
  const menu = useBranchMenu()
  const [text, setText] = useState('')
  const [rows, setRows] = useState<Row[]>([])
  const [dish, setDish] = useState<Offer | null>(null)
  const key = useRef(newKey())
  const send = useAction(
    () =>
      apiPost(
        `${branchApi}/sessions/${session.id}/orders/`,
        {
          items: rows.map(({ item_id, options, quantity, note }) => ({
            item_id,
            options,
            quantity,
            note,
          })),
        },
        { 'Idempotency-Key': key.current },
      ),
    {
      refresh: [['live', branch.id]],
      success: 'Sent to the kitchen',
      onSuccess: () => {
        key.current = newKey()
        onDone()
      },
    },
  )

  function add(offer: Offer, choice: Choice) {
    const names = offer.option_groups
      .flatMap((group) => group.options)
      .filter((option) => choice.options.includes(option.id!))
      .map((option) => option.name)
    const details = [...names, choice.note].filter(Boolean).join(' · ')
    const same = rows.findIndex((row) => row.item_id === offer.id && row.details === details)
    setRows(
      same >= 0
        ? rows.map((row, index) =>
            index === same ? { ...row, quantity: row.quantity + choice.quantity } : row,
          )
        : [...rows, { ...choice, name: offer.name, details }],
    )
    setDish(null)
  }

  if (menu.isPending) return <Loading />
  const wanted = text.trim().toLowerCase()
  const found = menu.data?.items.filter((offer) => offer.name.toLowerCase().includes(wanted)) ?? []
  return (
    <div className="grid gap-6 md:grid-cols-[1.3fr_1fr]">
      <div>
        <ErrorNotice error={menu.error} />
        <label className="flex min-h-11 items-center gap-2 rounded-md border border-line px-3 focus-within:border-brand">
          <Search className="size-5 text-muted" aria-hidden />
          <span className="sr-only">Find a dish</span>
          <input
            type="search"
            autoFocus
            value={text}
            placeholder="Find a dish"
            onChange={(event) => setText(event.target.value)}
            className="w-full bg-transparent outline-none"
          />
        </label>
        <div className="mt-3 max-h-[50dvh] overflow-y-auto pr-1">
          {menu.data?.categories.map((category) => {
            const offers = found.filter((offer) => offer.category_id === category.id)
            if (offers.length === 0) return null
            return (
              <section key={category.id} className="mb-4">
                <h3 className="mb-1.5 text-sm font-semibold text-muted">{category.name}</h3>
                <ul className="grid grid-cols-2 gap-2">
                  {offers.map((offer) => (
                    <li key={offer.id}>
                      <button
                        type="button"
                        disabled={!offer.is_available}
                        onClick={() =>
                          offer.option_groups.length
                            ? setDish(offer)
                            : add(offer, {
                                item_id: offer.id,
                                options: [],
                                quantity: 1,
                                note: '',
                              })
                        }
                        className="flex h-full min-h-16 w-full flex-col justify-between rounded-md border border-line bg-surface px-3 py-2 text-left transition enabled:hover:border-brand enabled:hover:bg-brand-soft disabled:opacity-45"
                      >
                        <span className="leading-tight font-semibold">{offer.name}</span>
                        <span className="tabular text-sm text-muted">
                          {offer.is_available
                            ? formatMoney(offer.price, restaurant.currency)
                            : 'Sold out'}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            )
          })}
          {found.length === 0 && <p className="py-4 text-muted">No dish with that name.</p>}
        </div>
      </div>
      <div className="flex flex-col rounded-lg bg-canvas p-4">
        <h3 className="font-bold">This order</h3>
        {rows.length === 0 && <p className="mt-2 text-muted">Press a dish to add it.</p>}
        <ul className="mt-1 divide-y divide-line">
          {rows.map((row, index) => (
            <li key={index} className="flex items-start gap-2 py-2.5">
              <div className="min-w-0 grow">
                <span className="font-semibold">{row.quantity} ×</span> {row.name}
                {row.details && <span className="block text-sm text-muted">{row.details}</span>}
              </div>
              <button
                type="button"
                aria-label={`Remove ${row.name}`}
                className="grid size-9 place-items-center rounded-full text-muted hover:bg-bad-soft hover:text-bad"
                onClick={() => setRows(rows.filter((_, i) => i !== index))}
              >
                <Trash2 className="size-4" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
        <div className="mt-auto pt-4">
          <ErrorNotice error={send.error} />
          <div className="flex gap-2">
            <Button onClick={onDone}>Back</Button>
            <Button
              variant="primary"
              className="grow"
              disabled={rows.length === 0}
              busy={send.isPending}
              onClick={() => send.mutate()}
            >
              <SendHorizontal aria-hidden /> Send to the kitchen
            </Button>
          </div>
        </div>
      </div>
      {dish && (
        <DishSheet
          offer={dish}
          currency={restaurant.currency}
          onAdd={(choice) => add(dish, choice)}
          onClose={() => setDish(null)}
        />
      )}
    </div>
  )
}
