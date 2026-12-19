import { useState, type KeyboardEvent } from 'react'

import { useWidth } from '../hooks/useWidth'
import { niceScale } from './charts'

export interface Series {
  name: string
  color: string
  values: (number | null)[]
}

const HEIGHT = 240
const PAD = { top: 12, right: 12, bottom: 26, left: 56 }

/** 1250000 as "12.5L" would confuse visitors, so thousands are K and millions M. */
export function short(value: number) {
  const size = Math.abs(value)
  if (size >= 1_000_000) return `${trim(value / 1_000_000)}M`
  if (size >= 10_000) return `${trim(value / 1000)}K`
  return value.toLocaleString('en-IN')
}
const trim = (value: number) => String(Math.round(value * 10) / 10)

/**
 * Lines over days, on one scale. Pointing anywhere, or the arrow keys, reads all lines at that
 * day. The same numbers are in a table below.
 */
export function TrendChart({
  label,
  days,
  series,
  format,
}: {
  label: string
  days: string[]
  series: Series[]
  format: (value: number) => string
}) {
  const [box, width] = useWidth<HTMLDivElement>()
  const [active, setActive] = useState<number | null>(null)
  const all = series.flatMap((line) => line.values).filter((value) => value !== null)
  const { least, most, ticks } = niceScale(Math.min(0, ...all), Math.max(0, ...all))
  const inner = Math.max(width - PAD.left - PAD.right, 1)
  const tall = HEIGHT - PAD.top - PAD.bottom
  const x = (index: number) =>
    PAD.left + (days.length === 1 ? inner / 2 : (index / (days.length - 1)) * inner)
  const y = (value: number) => PAD.top + (1 - (value - least) / (most - least)) * tall
  const name = (day: string) =>
    new Date(`${day}T12:00Z`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
  const every = Math.ceil(days.length / Math.max(Math.floor(inner / 72), 1))

  function point(clientX: number, left: number) {
    const share = (clientX - left - PAD.left) / inner
    setActive(Math.min(Math.max(Math.round(share * (days.length - 1)), 0), days.length - 1))
  }
  function keys(event: KeyboardEvent) {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
    if (!step) return
    event.preventDefault()
    setActive((now) => Math.min(Math.max((now ?? days.length - 1) + step, 0), days.length - 1))
  }

  return (
    <figure>
      {series.length > 1 && (
        <figcaption className="mb-3 flex flex-wrap gap-x-5 gap-y-1 text-sm">
          {series.map((line) => (
            <span key={line.name} className="inline-flex items-center gap-2">
              <span
                aria-hidden
                className="h-0.5 w-5 rounded-full"
                style={{ background: line.color }}
              />
              {line.name}
            </span>
          ))}
        </figcaption>
      )}
      <div
        ref={box}
        tabIndex={0}
        role="application"
        aria-label={`${label}. Use the left and right arrow keys to read the days.`}
        onKeyDown={keys}
        onBlur={() => setActive(null)}
        onPointerLeave={() => setActive(null)}
        onPointerMove={(event) =>
          point(event.clientX, event.currentTarget.getBoundingClientRect().left)
        }
        onPointerDown={(event) =>
          point(event.clientX, event.currentTarget.getBoundingClientRect().left)
        }
        className="relative touch-pan-y rounded-md"
      >
        <svg width="100%" height={HEIGHT} aria-hidden className="block">
          {ticks.map((tick) => (
            <g key={tick}>
              <line
                x1={PAD.left}
                x2={PAD.left + inner}
                y1={y(tick)}
                y2={y(tick)}
                stroke="var(--color-line)"
              />
              <text
                x={PAD.left - 8}
                y={y(tick) + 4}
                textAnchor="end"
                className="tabular fill-muted text-xs"
              >
                {short(tick)}
              </text>
            </g>
          ))}
          {days.map(
            (day, index) =>
              index % every === 0 && (
                <text
                  key={day}
                  x={x(index)}
                  y={HEIGHT - 6}
                  textAnchor={index === 0 ? 'start' : 'middle'}
                  className="fill-muted text-xs"
                >
                  {name(day)}
                </text>
              ),
          )}
          {active !== null && (
            <line
              x1={x(active)}
              x2={x(active)}
              y1={PAD.top}
              y2={PAD.top + tall}
              stroke="var(--color-muted)"
            />
          )}
          {series.map((line) => (
            <path
              key={line.name}
              d={pathOf(line.values, x, y)}
              fill="none"
              stroke={line.color}
              strokeWidth={2}
              strokeLinejoin="round"
              strokeLinecap="round"
            />
          ))}
          {active !== null &&
            series.map((line) => {
              const value = line.values[active]
              return (
                value != null && (
                  <circle
                    key={line.name}
                    cx={x(active)}
                    cy={y(value)}
                    r={5}
                    fill={line.color}
                    stroke="var(--color-surface)"
                    strokeWidth={2}
                  />
                )
              )
            })}
        </svg>
        {active !== null && (
          <div
            role="status"
            className="pointer-events-none absolute top-2 z-10 min-w-36 rounded-md bg-ink px-3 py-2 text-sm text-white shadow-raised"
            style={
              x(active) < width / 2 ? { left: x(active) + 12 } : { right: width - x(active) + 12 }
            }
          >
            <p className="text-white/70">{name(days[active]!)}</p>
            {series.map((line) => (
              <p key={line.name} className="flex items-center gap-2 whitespace-nowrap">
                <span
                  aria-hidden
                  className="h-0.5 w-3 rounded-full"
                  style={{ background: line.color }}
                />
                <span className="tabular font-bold">
                  {line.values[active] == null ? 'not counted' : format(line.values[active])}
                </span>
                <span className="text-white/70">{line.name}</span>
              </p>
            ))}
          </div>
        )}
      </div>
      <details className="mt-2 text-sm">
        <summary className="w-fit font-medium text-brand">Show as a table</summary>
        <div className="mt-2 max-h-72 overflow-auto rounded-md border border-line">
          <table className="w-full text-left">
            <caption className="sr-only">{label}</caption>
            <thead className="sticky top-0 bg-canvas text-muted">
              <tr>
                <th scope="col" className="px-3 py-2 font-semibold">
                  Day
                </th>
                {series.map((line) => (
                  <th key={line.name} scope="col" className="px-3 py-2 text-right font-semibold">
                    {line.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {days.map((day, index) => (
                <tr key={day}>
                  <th scope="row" className="px-3 py-1.5 font-normal">
                    {name(day)}
                  </th>
                  {series.map((line) => (
                    <td key={line.name} className="px-3 py-1.5 text-right">
                      {line.values[index] == null ? '–' : format(line.values[index])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  )
}

/** A line that stops where nothing is known, instead of falling to zero. */
function pathOf(
  values: (number | null)[],
  x: (index: number) => number,
  y: (value: number) => number,
) {
  let drawing = false
  return values
    .map((value, index) => {
      if (value === null) {
        drawing = false
        return ''
      }
      const step = `${drawing ? 'L' : 'M'}${x(index).toFixed(1)},${y(value).toFixed(1)}`
      drawing = true
      return step
    })
    .join('')
}
