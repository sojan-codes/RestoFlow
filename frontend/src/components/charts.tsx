import { useState } from 'react'

/**
 * Columns over time, for one series. Every value can be read by pointing at its column, with
 * the keyboard, or from the table that screen readers get.
 */
export function Columns({
  data,
  unit,
  label,
  format = String,
}: {
  data: { name: string; value: number }[]
  /** What is counted, such as "orders". */
  unit: string
  label: string
  format?: (value: number) => string
}) {
  const [active, setActive] = useState<number | null>(null)
  const most = Math.max(...data.map((entry) => entry.value), 1)
  const step = niceStep(most)
  const top = Math.ceil(most / step) * step
  const lines = Array.from({ length: top / step + 1 }, (_, index) => index * step)
  // As many names as fit without touching.
  const every = Math.ceil(data.length / 8)
  const shown = active === null ? null : data[active]
  return (
    <figure>
      <div className="relative grid grid-cols-[auto_1fr] gap-x-3" aria-hidden>
        <div className="tabular relative h-48 text-right text-xs text-muted">
          {lines.map((line) => (
            <span
              key={line}
              className="absolute right-0 translate-y-1/2"
              style={{ bottom: `${(line / top) * 100}%` }}
            >
              {format(line)}
            </span>
          ))}
          <span className="invisible">{format(top)}</span>
        </div>
        <div className="relative h-48">
          {lines.map((line) => (
            <span
              key={line}
              className="absolute inset-x-0 border-t border-line"
              style={{ bottom: `${(line / top) * 100}%` }}
            />
          ))}
          <div
            className="absolute inset-0 flex items-stretch"
            onPointerLeave={() => setActive(null)}
          >
            {data.map((entry, index) => (
              <div
                key={entry.name}
                // The whole height reacts, because a small value is hard to point at.
                onPointerEnter={() => setActive(index)}
                onPointerDown={() => setActive(index)}
                className="relative flex flex-1 items-end justify-center px-px"
              >
                <span
                  className={`w-full max-w-6 rounded-t transition-[height,background-color] duration-300 ${active === index ? 'bg-brand-strong' : 'bg-brand'}`}
                  style={{ height: `${(entry.value / top) * 100}%` }}
                />
              </div>
            ))}
          </div>
          {shown && active !== null && (
            <div
              className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded-md bg-ink px-3 py-1.5 text-sm whitespace-nowrap text-white shadow-raised"
              style={{
                left: `${Math.min(Math.max(((active + 0.5) / data.length) * 100, 12), 88)}%`,
                bottom: 'auto',
                top: `${Math.max(100 - (shown.value / top) * 100 - 3, 14)}%`,
              }}
            >
              <span className="text-white/70">{shown.name}</span>{' '}
              <span className="tabular font-bold">{format(shown.value)}</span> {unit}
            </div>
          )}
        </div>
        <span />
        <div className="mt-2 flex text-xs text-muted">
          {data.map((entry, index) => (
            <span key={entry.name} className="relative h-4 flex-1">
              {index % every === 0 && (
                <span className="absolute left-1/2 -translate-x-1/2 whitespace-nowrap">
                  {entry.name}
                </span>
              )}
            </span>
          ))}
        </div>
      </div>
      {/* Around the table, because a table itself cannot be made that small. */}
      <div className="sr-only">
        <table>
        <caption>{label}</caption>
        <tbody>
          {data.map((entry) => (
            <tr key={entry.name}>
              <th scope="row">{entry.name}</th>
              <td>
                {format(entry.value)} {unit}
              </td>
            </tr>
          ))}
        </tbody>
        </table>
      </div>
    </figure>
  )
}

function niceStep(most: number) {
  const rough = most / 4
  const power = 10 ** Math.floor(Math.log10(Math.max(rough, 1)))
  return [1, 2, 5, 10].map((n) => n * power).find((step) => step >= rough) ?? 1
}

/** Round numbers for an axis that holds everything between two values. */
export function niceScale(least: number, most: number) {
  const step = niceStep(Math.max(most - least, 1))
  const from = Math.floor(least / step) * step
  const to = Math.max(Math.ceil(most / step) * step, from + step)
  const ticks = Array.from({ length: Math.round((to - from) / step) + 1 }, (_, i) => from + i * step)
  return { least: from, most: to, ticks }
}

/** A ranking. The name and the number are written out, the bar only helps the eye. */
export function Ranking({
  rows,
  format = String,
}: {
  rows: { name: string; value: number }[]
  format?: (value: number) => string
}) {
  const most = Math.max(...rows.map((row) => row.value), 1)
  return (
    <ol className="space-y-3">
      {rows.map((row) => (
        <li key={row.name}>
          <div className="flex justify-between gap-4">
            <span className="truncate font-medium">{row.name}</span>
            <span className="tabular text-muted">{format(row.value)}</span>
          </div>
          <div className="mt-1 h-2 rounded-full bg-canvas" aria-hidden>
            <div
              className="h-full rounded-full bg-brand transition-[width] duration-500"
              style={{ width: `${(row.value / most) * 100}%` }}
            />
          </div>
        </li>
      ))}
    </ol>
  )
}
