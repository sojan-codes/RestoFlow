import { expect, test } from 'vitest'

import type { Schemas } from '../api/client'
import { firstPlan, isTable, makeThing, seatSpots, tidy } from './floor'

const table = (label: string, seats: number): Schemas['DiningTable'] => ({
  id: label,
  floor_id: 'f',
  label,
  seats,
  cleaning_status: 'clean',
  is_occupied: false,
})

test('the first plan holds every table once, inside the room and apart from each other', () => {
  for (const count of [0, 1, 7, 30]) {
    const tables = Array.from({ length: count }, (_, index) => table(`${index}`, 2 + (index % 5)))
    const room = firstPlan(tables)
    const placed = room.objects.filter(isTable)
    expect(new Set(placed.map((thing) => thing.table_id)).size).toBe(count)
    expect(new Set(room.objects.map((thing) => thing.id)).size).toBe(room.objects.length)
    for (const thing of placed) {
      expect(thing.x).toBeGreaterThan(thing.width / 2)
      expect(thing.x).toBeLessThan(room.width - thing.width / 2)
      expect(thing.y).toBeLessThan(room.depth - thing.depth / 2)
    }
    expect(new Set(placed.map((thing) => `${thing.x},${thing.y}`)).size).toBe(count)
  }
})

test('things stay in the room, and turn in whole degrees from 0 to 359', () => {
  const room = { width: 500, depth: 400 }
  const wall = makeThing('wall', 0, 0)
  expect(tidy({ ...wall, x: -20.4, y: 900, rotation: -45 }, room)).toMatchObject({
    x: 0,
    y: 400,
    rotation: 315,
  })
  expect(tidy({ ...wall, rotation: 359.7 }, room).rotation).toBe(0)
})

test('every seat gets a chair, outside the table', () => {
  for (const kind of ['round_table', 'square_table'] as const) {
    const thing = makeThing(kind, 100, 100, table('1', 5))
    const spots = seatSpots(thing, 5)
    expect(spots).toHaveLength(5)
    for (const { x, y } of spots) {
      expect(Math.abs(x) > thing.width / 2 || Math.abs(y) > thing.depth / 2 || Math.hypot(x, y) > thing.width / 2).toBe(true)
    }
  }
})
