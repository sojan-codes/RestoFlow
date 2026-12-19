import type { Schemas } from '../api/client'
import { randomId } from './random'

/**
 * Floor plans. The 2D editor, the live view and the 3D view all read the same saved layout, and
 * share the measures and colours below, so they cannot disagree. Everything is in centimetres.
 */
export type Layout = Schemas['FloorLayout']
export type Thing = Schemas['LayoutObject']
export type Kind = Thing['kind']
type Table = Schemas['DiningTable']

/** What the canvas needs to know about a plan. A draft has no ID yet. */
export type Room = Pick<Layout, 'width' | 'depth' | 'objects'>

/** How a table looks at this moment. */
export interface Look {
  fill: string
  ink: string
  /** Said under the name of the table, such as "Ready to serve". */
  note?: string
}

export const GRID = 10

interface Shape {
  label: string
  width: number
  depth: number
  /** How tall it is in 3D. */
  height: number
  color: string
}
export const KINDS: Record<Kind, Shape> = {
  round_table: { label: 'Round table', width: 90, depth: 90, height: 75, color: '#c98d4b' },
  square_table: { label: 'Square table', width: 120, depth: 80, height: 75, color: '#c98d4b' },
  chair: { label: 'Chair', width: 40, depth: 40, height: 45, color: '#8a6a4a' },
  sofa: { label: 'Sofa', width: 180, depth: 70, height: 45, color: '#6f8a7d' },
  wall: { label: 'Wall', width: 300, depth: 15, height: 240, color: '#51605a' },
  door: { label: 'Door', width: 90, depth: 15, height: 205, color: '#b88a55' },
  window: { label: 'Window', width: 150, depth: 15, height: 240, color: '#8fc1dd' },
  counter: { label: 'Counter', width: 200, depth: 60, height: 100, color: '#7d5f45' },
  bar: { label: 'Bar', width: 250, depth: 60, height: 110, color: '#5f4532' },
  plant: { label: 'Plant', width: 45, depth: 45, height: 120, color: '#4f9a63' },
  stairs: { label: 'Stairs', width: 120, depth: 250, height: 100, color: '#a9b3ad' },
  toilet: { label: 'Toilets', width: 180, depth: 150, height: 220, color: '#b9c6d3' },
  kitchen: { label: 'Kitchen', width: 350, depth: 250, height: 220, color: '#c9cfc9' },
  text: { label: 'Text', width: 150, depth: 40, height: 0, color: '#586860' },
}

export const isTable = (thing: Thing) => thing.kind.endsWith('_table')
/** Things that say what they are on the plan. */
export const isNamed = (thing: Thing) => ['text', 'toilet', 'kitchen', 'stairs'].includes(thing.kind)

export const newId = () => randomId().slice(0, 18)
export const snap = (value: number) => Math.round(value / GRID) * GRID
const between = (value: number, least: number, most: number) =>
  Math.min(Math.max(value, least), most)

/** Keeps a thing within the room, with whole numbers, as the API wants them. */
export function tidy(thing: Thing, room: { width: number; depth: number }): Thing {
  return {
    ...thing,
    x: between(Math.round(thing.x), 0, room.width),
    y: between(Math.round(thing.y), 0, room.depth),
    width: between(Math.round(thing.width), 5, 10_000),
    depth: between(Math.round(thing.depth), 5, 10_000),
    rotation: ((Math.round(thing.rotation ?? 0) % 360) + 360) % 360,
  }
}

export function makeThing(kind: Kind, x: number, y: number, table?: Table): Thing {
  const { width, depth } = KINDS[kind]
  // A table for many people is longer.
  const longer = table && kind === 'square_table' ? Math.max(Math.ceil(table.seats / 2) * 60, 80) : width
  const wider = table && kind === 'round_table' ? Math.max(60 + table.seats * 10, 70) : null
  return {
    id: newId(),
    kind,
    x,
    y,
    width: wider ?? longer,
    depth: wider ?? depth,
    rotation: 0,
    table_id: table?.id ?? null,
    label: '',
  }
}

/** A first plan to change: walls around, a door, and every table in rows. */
export function firstPlan(tables: Table[]): Room {
  const columns = Math.max(Math.ceil(Math.sqrt(tables.length * 1.5)), 3)
  const rows = Math.max(Math.ceil(tables.length / columns), 2)
  const [cell, edge, thick] = [240, 60, 15]
  const width = columns * cell + 2 * edge
  const depth = rows * cell + 2 * edge
  const wall = (x: number, y: number, length: number, rotation = 0): Thing => ({
    ...makeThing('wall', x, y),
    width: length,
    depth: thick,
    rotation,
  })
  return {
    width,
    depth,
    objects: [
      wall(width / 2, 10, width - 5),
      wall(width / 2, depth - 10, width - 5),
      wall(10, depth / 2, depth - 5, 90),
      wall(width - 10, depth / 2, depth - 5, 90),
      { ...makeThing('door', width / 2, depth - 10), depth: 20 },
      ...tables.map((table, index) =>
        makeThing(
          table.seats <= 2 ? 'round_table' : 'square_table',
          edge + cell * ((index % columns) + 0.5),
          edge + cell * (Math.floor(index / columns) + 0.5),
          table,
        ),
      ),
    ].map((thing) => tidy(thing, { width, depth })),
  }
}

/** Where people sit around a table: the middle of each chair, seen from the table's middle. */
export function seatSpots(thing: Thing, seats: number): { x: number; y: number; angle: number }[] {
  const shown = Math.min(seats, 16)
  if (thing.kind === 'round_table') {
    return Array.from({ length: shown }, (_, index) => {
      const angle = (index / shown) * 2 * Math.PI
      return {
        x: Math.cos(angle) * (thing.width / 2 + 16),
        y: Math.sin(angle) * (thing.depth / 2 + 16),
        angle: (angle * 180) / Math.PI + 90,
      }
    })
  }
  const above = Math.ceil(shown / 2)
  const row = (count: number, y: number, angle: number) =>
    Array.from({ length: count }, (_, index) => ({
      x: ((index + 0.5) / count - 0.5) * thing.width,
      y,
      angle,
    }))
  return [
    ...row(above, -thing.depth / 2 - 16, 0),
    ...row(shown - above, thing.depth / 2 + 16, 180),
  ]
}
