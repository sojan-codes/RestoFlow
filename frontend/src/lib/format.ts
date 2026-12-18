const LOCALE = 'en-GB'

export function formatDateTime(value: string, timeZone?: string) {
  return new Date(value).toLocaleString(LOCALE, { dateStyle: 'medium', timeStyle: 'short', timeZone })
}

export function formatDate(value: string, timeZone?: string) {
  return new Date(value).toLocaleDateString(LOCALE, { dateStyle: 'medium', timeZone })
}

export function formatTime(value: string, timeZone?: string) {
  return new Date(value).toLocaleTimeString(LOCALE, { timeStyle: 'short', timeZone })
}

/** "450.00" as "Rs 450". Only for showing: every calculation happens on the server. */
export function formatMoney(value: string | number, currency = 'NPR') {
  const amount = Number(value)
  const digits = Number.isInteger(amount) ? 0 : 2
  const text = Math.abs(amount).toLocaleString('en-IN', {
    minimumFractionDigits: digits,
    maximumFractionDigits: 2,
  })
  return `${amount < 0 ? '−' : ''}${currency === 'NPR' ? 'Rs' : currency} ${text}`
}

/** "order.prioritize" or "in_progress" as ordinary words. */
export function words(value: string) {
  const text = value.replace(/[._-]+/g, ' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}
