import { afterEach, expect, it, vi } from 'vitest'

import { randomId } from './random'

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/

afterEach(() => vi.unstubAllGlobals())

it('makes a UUID', () => {
  expect(randomId()).toMatch(UUID)
})

it('also does on a page without HTTPS, as on a phone in the local network', () => {
  const real = globalThis.crypto
  vi.stubGlobal('crypto', { getRandomValues: real.getRandomValues.bind(real) })
  const ids = new Set(Array.from({ length: 200 }, randomId))
  expect(ids.size).toBe(200)
  for (const id of ids) expect(id).toMatch(UUID)
})
