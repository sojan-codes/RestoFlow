import { expect, test } from 'vitest'

import { dayText, isOpen, type Hours } from './hours'

const HOURS: Hours = {
  fri: [
    ['11:00', '15:00'],
    ['18:00', '01:00'],
  ],
}
const at = (utc: string) => isOpen(HOURS, 'Asia/Kathmandu', new Date(utc))

test.each([
  // Kathmandu is 5:45 ahead. 18 December 2026 is a Friday.
  ['2026-12-18T05:14:00Z', false], // Friday 10:59
  ['2026-12-18T05:15:00Z', true], // Friday 11:00
  ['2026-12-18T09:15:00Z', false], // Friday 15:00
  ['2026-12-18T18:00:00Z', true], // Friday 23:45
  ['2026-12-18T19:00:00Z', true], // Saturday 00:45, still Friday's evening
  ['2026-12-18T19:15:00Z', false], // Saturday 01:00
  ['2026-12-17T19:00:00Z', false], // Friday 00:45, after a closed Thursday
])('at %s the restaurant is open: %s', (time, open) => {
  expect(at(time)).toBe(open)
})

test('a day in words', () => {
  expect(dayText(HOURS, 'fri')).toBe('11:00 – 15:00, 18:00 – 01:00')
  expect(dayText(HOURS, 'mon')).toBe('Closed')
})
