import { Minus, Plus } from 'lucide-react'
import { useState, type ReactNode } from 'react'

import type { Schemas } from '../api/client'
import { Picture } from '../lib/brand'
import { formatMoney } from '../lib/format'
import { Button, Dialog, ErrorNotice } from './ui'

export type Offer = Schemas['Offer']
export interface Choice {
  item_id: string
  options: string[]
  quantity: number
  note: string
}

export function Stepper({
  value,
  onChange,
  min = 1,
  max = 50,
  label,
}: {
  value: number
  onChange: (value: number) => void
  min?: number
  max?: number
  label: string
}) {
  const button =
    'grid size-11 place-items-center rounded-full text-brand transition hover:bg-brand-soft disabled:opacity-40'
  return (
    <div
      role="group"
      aria-label={label}
      className="inline-flex items-center rounded-full border border-line bg-surface"
    >
      <button
        type="button"
        className={button}
        disabled={value <= min}
        onClick={() => onChange(value - 1)}
        aria-label="Fewer"
      >
        <Minus className="size-5" aria-hidden />
      </button>
      <output className="tabular min-w-8 text-center text-lg font-bold">{value}</output>
      <button
        type="button"
        className={button}
        disabled={value >= max}
        onClick={() => onChange(value + 1)}
        aria-label="More"
      >
        <Plus className="size-5" aria-hidden />
      </button>
    </div>
  )
}

/** A dish with its choices. The price shown is a preview: the server works out the real one. */
export function DishSheet({
  offer,
  currency,
  busy,
  error,
  onAdd,
  onClose,
  button = 'Add to the order',
  footer,
}: {
  offer: Offer
  currency: string
  busy?: boolean
  error?: unknown
  onAdd?: (choice: Choice) => void
  onClose: () => void
  button?: string
  /** Shown in place of the button, when ordering is not possible here. */
  footer?: ReactNode
}) {
  const [picked, setPicked] = useState<string[]>(() =>
    // The first option of a choice that must be made, so ordering takes one tap.
    offer.option_groups.flatMap((group) =>
      group.min_choices === 1 && group.max_choices === 1 ? [group.options[0]!.id!] : [],
    ),
  )
  const [quantity, setQuantity] = useState(1)
  const [note, setNote] = useState('')

  const options = offer.option_groups.flatMap((group) => group.options)
  const extra = options
    .filter((option) => picked.includes(option.id!))
    .reduce((sum, option) => sum + Number(option.price_change), 0)
  const price = Math.max(Number(offer.price) + extra, 0) * quantity
  const missing = offer.option_groups.find(
    (group) =>
      group.options.filter((option) => picked.includes(option.id!)).length < group.min_choices!,
  )

  return (
    <Dialog
      title={offer.name}
      onClose={onClose}
      picture={
        offer.image && (
          <Picture src={offer.image} name={offer.name} eager className="aspect-[16/9] w-full" />
        )
      }
    >
      {offer.description && <p className="mb-5 text-muted">{offer.description}</p>}
      {!footer && (
        <div className="space-y-6">
          {offer.option_groups.map((group) => {
            const single = group.max_choices === 1
            const ids = group.options.map((option) => option.id!)
            const chosen = ids.filter((id) => picked.includes(id))
            return (
              <fieldset key={group.id}>
                <legend className="flex w-full items-baseline justify-between gap-3 font-semibold">
                  {group.name}
                  <span className="text-sm font-normal text-muted">
                    {group.min_choices === 0
                      ? `Optional${single ? '' : `, up to ${group.max_choices}`}`
                      : single
                        ? 'Choose one'
                        : `Choose ${group.min_choices} to ${group.max_choices}`}
                  </span>
                </legend>
                <div className="mt-2 space-y-2">
                  {group.options.map((option) => {
                    const on = picked.includes(option.id!)
                    const full = !single && !on && chosen.length >= group.max_choices!
                    return (
                      <label
                        key={option.id}
                        className={`flex min-h-12 items-center gap-3 rounded-lg border px-4 transition ${on ? 'border-brand bg-brand-soft' : 'border-line hover:border-brand/50'} ${full ? 'opacity-50' : ''}`}
                      >
                        <input
                          type={single ? 'radio' : 'checkbox'}
                          name={group.id}
                          checked={on}
                          disabled={full}
                          onChange={() => {
                            const others = picked.filter((id) => !ids.includes(id))
                            if (single) setPicked([...others, option.id!])
                            else
                              setPicked(
                                on
                                  ? picked.filter((id) => id !== option.id)
                                  : [...picked, option.id!],
                              )
                          }}
                          className="size-5 accent-brand"
                        />
                        <span className="grow">{option.name}</span>
                        {Number(option.price_change) !== 0 && (
                          <span className="tabular text-muted">
                            {Number(option.price_change) > 0 && '+'}
                            {formatMoney(option.price_change!, currency)}
                          </span>
                        )}
                      </label>
                    )
                  })}
                  {single && group.min_choices === 0 && chosen.length > 0 && (
                    <button
                      type="button"
                      className="text-sm text-brand underline"
                      onClick={() => setPicked(picked.filter((id) => !ids.includes(id)))}
                    >
                      None of these
                    </button>
                  )}
                </div>
              </fieldset>
            )
          })}
          <label className="block font-semibold">
            A wish for the kitchen <span className="font-normal text-muted">(optional)</span>
            <input
              value={note}
              maxLength={200}
              placeholder="No onions, please"
              onChange={(event) => setNote(event.target.value)}
              className="mt-2 min-h-12 w-full rounded-lg border border-line bg-surface px-4 font-normal"
            />
          </label>
        </div>
      )}
      <ErrorNotice error={error} />
      <div className="sticky bottom-0 -mx-5 mt-6 -mb-5 flex items-center gap-4 border-t border-line bg-surface p-4">
        {footer ?? (
          <>
            <Stepper value={quantity} onChange={setQuantity} label="How many" />
            <Button
              variant="accent"
              size="large"
              className="grow"
              busy={busy}
              disabled={!!missing}
              onClick={() =>
                onAdd?.({ item_id: offer.id, options: picked, quantity, note: note.trim() })
              }
            >
              {missing ? `Choose ${missing.name}` : button}
              {!missing && <span className="tabular">{formatMoney(price, currency)}</span>}
            </Button>
          </>
        )}
      </div>
    </Dialog>
  )
}
