import { CalendarRange } from 'lucide-react'
import { useState } from 'react'

import { todayIn } from '../lib/hours'
import { addDays, PRESETS, type Period, type Preset } from '../lib/period'

/** Which days a report is about. Ready-made periods first, then any two days. */
export function PeriodPicker({
  value,
  onChange,
  timeZone,
}: {
  value: Period
  onChange: (period: Period) => void
  timeZone: string
}) {
  const today = todayIn(timeZone)
  const found = (Object.keys(PRESETS) as Preset[]).find((name) => {
    const period = PRESETS[name].days(today)
    return period.first === value.first && period.last === value.last
  })
  const [own, setOwn] = useState(false)
  const custom = own || !found
  const input = 'min-h-11 rounded-md border border-line bg-surface px-3 shadow-card'
  return (
    <div className="flex flex-wrap items-center gap-2">
      <label className="relative">
        <span className="sr-only">Period</span>
        <CalendarRange
          className="pointer-events-none absolute top-1/2 left-3 size-5 -translate-y-1/2 text-brand"
          aria-hidden
        />
        <select
          className={`${input} pl-10 font-semibold`}
          value={custom ? 'own' : found}
          onChange={(event) => {
            const name = event.target.value
            setOwn(name === 'own')
            if (name !== 'own') onChange(PRESETS[name as Preset].days(today))
          }}
        >
          {Object.entries(PRESETS).map(([name, { label }]) => (
            <option key={name} value={name}>
              {label}
            </option>
          ))}
          <option value="own">Other days…</option>
        </select>
      </label>
      {custom && (
        <>
          <input
            type="date"
            aria-label="First day"
            className={input}
            value={value.first}
            min={addDays(value.last, -366)}
            max={value.last}
            onChange={(event) =>
              event.target.value && onChange({ ...value, first: event.target.value })
            }
          />
          <span aria-hidden>–</span>
          <input
            type="date"
            aria-label="Last day"
            className={input}
            value={value.last}
            min={value.first}
            max={today}
            onChange={(event) =>
              event.target.value && onChange({ ...value, last: event.target.value })
            }
          />
        </>
      )}
    </div>
  )
}
