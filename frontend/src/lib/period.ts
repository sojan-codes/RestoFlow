/** Two days as "2026-12-01", both included. */
export interface Period {
  first: string
  last: string
}

/** Calendar days are counted at noon UTC, so that no time zone can shift them. */
export function addDays(day: string, count: number) {
  const date = new Date(`${day}T12:00Z`)
  date.setUTCDate(date.getUTCDate() + count)
  return date.toISOString().slice(0, 10)
}

const monthStart = (day: string) => `${day.slice(0, 7)}-01`

export const PRESETS = {
  week: { label: 'Last 7 days', days: (today: string) => ({ first: addDays(today, -6), last: today }) },
  month: {
    label: 'Last 30 days',
    days: (today: string) => ({ first: addDays(today, -29), last: today }),
  },
  quarter: {
    label: 'Last 90 days',
    days: (today: string) => ({ first: addDays(today, -89), last: today }),
  },
  thisMonth: {
    label: 'This month',
    days: (today: string) => ({ first: monthStart(today), last: today }),
  },
  lastMonth: {
    label: 'Last month',
    days: (today: string) => {
      const last = addDays(monthStart(today), -1)
      return { first: monthStart(last), last }
    },
  },
  year: { label: 'This year', days: (today: string) => ({ first: `${today.slice(0, 4)}-01-01`, last: today }) },
} satisfies Record<string, { label: string; days: (today: string) => Period }>
export type Preset = keyof typeof PRESETS

/** How much something changed, as a whole percentage. Null when there was nothing before. */
export function changeOf(now: number, before: number) {
  return before ? Math.round(((now - before) / Math.abs(before)) * 100) : null
}

/**
 * Rows as a file for a spreadsheet. Text that begins like a formula gets a quote in front,
 * because a spreadsheet would otherwise run it.
 */
export function toCsv(rows: (string | number | null)[][]) {
  const cell = (value: string | number | null) => {
    let text = value === null ? '' : String(value)
    if (typeof value === 'string' && /^[=+\-@\t\r]/.test(text) && !/^-?\d+(\.\d+)?$/.test(text)) {
      text = `'${text}`
    }
    return /[",\n\r]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
  }
  return rows.map((row) => row.map(cell).join(',')).join('\r\n')
}

export function saveFile(name: string, text: string) {
  // The mark in front tells Excel that this is UTF-8.
  const url = URL.createObjectURL(new Blob([`\uFEFF${text}`], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  URL.revokeObjectURL(url)
}
