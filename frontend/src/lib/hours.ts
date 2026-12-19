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

/** "2026-12-20" on the calendar of another time zone. */
export function todayIn(timeZone: string, now = new Date()) {
  return now.toLocaleDateString('sv-SE', { timeZone }) // Sweden writes dates this way.
}

/** A moment, from what a clock in that time zone shows: "2026-12-20T19:00". */
export function inZone(local: string, timeZone: string): string {
  const guess = new Date(`${local}:00Z`).getTime()
  const shown = new Date(guess).toLocaleString('sv-SE', { timeZone }).replace(' ', 'T')
  return new Date(2 * guess - new Date(`${shown}Z`).getTime()).toISOString()
}

/** The times a table can be asked for on a day: every half hour while the place is open. */
export function slotsOn(hours: Hours, date: string, timeZone: string, now = new Date()) {
  if (!date) return []
  const minutes = (time: string) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3))
  // Sunday is 0 for JavaScript, and last in our week.
  const day = DAYS[(new Date(`${date}T12:00Z`).getUTCDay() + 6) % 7]![0]
  const slots: string[] = []
  for (const [from, to] of hours[day] ?? []) {
    const end = to <= from ? 24 * 60 : minutes(to)
    for (let at = Math.ceil(minutes(from) / 30) * 30; at + 30 <= end; at += 30) {
      const time = `${String(Math.floor(at / 60)).padStart(2, '0')}:${String(at % 60).padStart(2, '0')}`
      // The restaurant wants to know at least half an hour before.
      if (new Date(inZone(`${date}T${time}`, timeZone)).getTime() > now.getTime() + 35 * 60_000) {
        slots.push(time)
      }
    }
  }
  return slots
}
