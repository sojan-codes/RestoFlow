import { expect, test } from 'vitest'

import { niceScale } from '../components/charts'
import { addDays, changeOf, PRESETS, toCsv } from './period'

test('periods count calendar days, across months and leap years', () => {
  expect(addDays('2028-02-28', 1)).toBe('2028-02-29')
  expect(addDays('2027-01-01', -1)).toBe('2026-12-31')
  expect(PRESETS.week.days('2026-12-19')).toEqual({ first: '2026-12-13', last: '2026-12-19' })
  expect(PRESETS.lastMonth.days('2026-03-15')).toEqual({ first: '2026-02-01', last: '2026-02-28' })
})

test('a change needs something to compare with, and a smaller loss is better', () => {
  expect(changeOf(5, 0)).toBeNull()
  expect(changeOf(150, 100)).toBe(50)
  expect(changeOf(-50, -100)).toBe(50)
})

test('a spreadsheet never gets a formula, and numbers stay numbers', () => {
  expect(toCsv([['=HYPERLINK("x")', -5, '-5', 'a,b', null]])).toBe(
    '"\'=HYPERLINK(""x"")",-5,-5,"a,b",',
  )
})

test('the axis holds every value in round steps', () => {
  for (const [least, most] of [[0, 0], [0, 7], [0, 123456], [-3200, 900]] as const) {
    const scale = niceScale(least, most)
    expect(scale.least).toBeLessThanOrEqual(least)
    expect(scale.most).toBeGreaterThanOrEqual(Math.max(most, 1))
    expect(scale.ticks.at(-1)).toBe(scale.most)
    expect(scale.ticks.length).toBeLessThan(8)
  }
})
