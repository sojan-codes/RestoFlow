/** Opening times, as the API keeps them: days without an entry are closed. */
export type Hours = Record<string, [string, string][]>

export const DAYS = [
  ['mon', 'Monday'],
  ['tue', 'Tuesday'],
  ['wed', 'Wednesday'],
  ['thu', 'Thursday'],
  ['fri', 'Friday'],
  ['sat', 'Saturday'],
  ['sun', 'Sunday'],
] as const

/** The day of the week and the time in another time zone. */
function localNow(timeZone: string, now: Date) {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone,
    weekday: 'short',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(now)
  const part = (type: string) => parts.find((entry) => entry.type === type)?.value ?? ''
  return { day: part('weekday').toLowerCase(), time: `${part('hour')}:${part('minute')}` }
}

export function isOpen(hours: Hours, timeZone: string, now = new Date()): boolean {
  const { day, time } = localNow(timeZone, now)
  const index = DAYS.findIndex(([name]) => name === day)
  const before = DAYS[(index + 6) % 7]![0]
  const today = (hours[day] ?? []).some(([from, to]) =>
    from < to ? from <= time && time < to : from <= time,
  )
  // Last night's opening time may still be running after midnight.
  const overnight = (hours[before] ?? []).some(([from, to]) => from > to && time < to)
  return today || overnight
}

export function dayText(hours: Hours, day: string) {
  const spans = hours[day] ?? []
  return spans.length ? spans.map(([from, to]) => `${from} – ${to}`).join(', ') : 'Closed'
}
