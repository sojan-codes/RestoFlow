import type Konva from 'konva'
import { useEffect, useRef, useState } from 'react'
import { Arc, Circle, Ellipse, Group, Layer, Line, Rect, Stage, Text, Transformer } from 'react-konva'

import type { Schemas } from '../../api/client'
import { GRID, isNamed, isTable, KINDS, seatSpots, snap, type Look, type Room, type Thing } from '../../lib/floor'

type Table = Schemas['DiningTable']

const FONT = 'Figtree Variable, sans-serif'
const CHOSEN = '#ffb31f'

interface Props {
  room: Room
  tables: Table[]
  look?: (table: Table) => Look
  /** Pressing a table, in the live view. */
  onPick?: (table: Table) => void
  editing?: {
    chosen: string | null
    onChoose: (id: string | null) => void
    onChange: (thing: Thing) => void
  }
  label: string
}

/** A floor from above. Scales to the space it gets. For the keyboard there are lists beside it. */
export default function Plan({ room, tables, look, onPick, editing, label }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const transformer = useRef<Konva.Transformer>(null)
  const nodes = useRef(new Map<string, Konva.Group>())
  const [space, setSpace] = useState(0)
  const chosen = editing?.chosen ?? null
  const thing = room.objects.find((entry) => entry.id === chosen)

  useEffect(() => {
    // "contain-inline-size" below keeps the drawing from holding this box open, so that it also
    // gets narrower again.
    const watcher = new ResizeObserver(([entry]) => setSpace(entry!.contentRect.width))
    if (box.current) watcher.observe(box.current)
    return () => watcher.disconnect()
  }, [])
  // After every change, because the frame must follow the thing it is around.
  useEffect(() => {
    const node = chosen ? nodes.current.get(chosen) : undefined
    transformer.current?.nodes(node ? [node] : [])
  }, [chosen, thing, space])

  const tallest = typeof window === 'undefined' ? 700 : window.innerHeight * 0.72
  const scale = Math.min(space / room.width, tallest / room.depth) || 0
  // Walls lie under tables, whatever was added first.
  const ordered = [...room.objects].sort((a, b) => Number(isTable(a)) - Number(isTable(b)))

  return (
    <div
      ref={box}
      role="img"
      aria-label={label}
      className="contain-inline-size grid w-full place-items-center overflow-hidden rounded-lg"
    >
      {scale > 0 && (
        <Stage
          width={room.width * scale}
          height={room.depth * scale}
          scaleX={scale}
          scaleY={scale}
          onPointerDown={(event) => event.target.name() === 'floor' && editing?.onChoose(null)}
        >
          <Layer>
            <Rect
              name="floor"
              width={room.width}
              height={room.depth}
              fill="#fbfaf6"
              stroke="#dde5df"
              strokeWidth={4}
            />
            {editing && <Lines room={room} />}
            {ordered.map((entry) => {
              const table = tables.find((found) => found.id === entry.table_id)
              // A table that was removed since the plan was saved.
              if (isTable(entry) && !table) return null
              const pick = onPick && table ? () => onPick(table) : undefined
              return (
                <Group
                  key={entry.id}
                  ref={(node) => {
                    if (node) nodes.current.set(entry.id, node)
                    else nodes.current.delete(entry.id)
                  }}
                  x={entry.x}
                  y={entry.y}
                  rotation={entry.rotation}
                  draggable={!!editing}
                  listening={!!editing || !!pick}
                  onPointerDown={() => editing?.onChoose(entry.id)}
                  onClick={pick}
                  onTap={pick}
                  onMouseEnter={(event) => {
                    event.target.getStage()!.container().style.cursor = editing ? 'move' : 'pointer'
                  }}
                  onMouseLeave={(event) => {
                    event.target.getStage()!.container().style.cursor = ''
                  }}
                  onDragEnd={({ target }) =>
                    editing?.onChange({ ...entry, x: snap(target.x()), y: snap(target.y()) })
                  }
                  onTransformEnd={({ target }) => {
                    // The frame changes the scale. A plan keeps the real measures instead.
                    const changed = {
                      ...entry,
                      x: target.x(),
                      y: target.y(),
                      width: entry.width * Math.abs(target.scaleX()),
                      depth: entry.depth * Math.abs(target.scaleY()),
                      rotation: target.rotation(),
                    }
                    target.scale({ x: 1, y: 1 })
                    editing?.onChange(changed)
                  }}
                >
                  <Drawing thing={entry} table={table} look={table && look?.(table)} />
                </Group>
              )
            })}
            {editing && (
              <Transformer
                ref={transformer}
                rotationSnaps={[0, 45, 90, 135, 180, 225, 270, 315]}
                flipEnabled={false}
                ignoreStroke
                anchorSize={14}
                anchorCornerRadius={7}
                anchorStroke={CHOSEN}
                borderStroke={CHOSEN}
                borderStrokeWidth={2}
                boundBoxFunc={(before, after) =>
                  Math.abs(after.width) < 8 || Math.abs(after.height) < 8 ? before : after
                }
              />
            )}
          </Layer>
        </Stage>
      )}
    </div>
  )
}

/** One line for every metre. Tables move in steps of ten centimetres. */
function Lines({ room }: { room: Room }) {
  const step = GRID * 10
  const across = Array.from({ length: Math.floor(room.width / step) }, (_, i) => (i + 1) * step)
  const down = Array.from({ length: Math.floor(room.depth / step) }, (_, i) => (i + 1) * step)
  return (
    <Group listening={false}>
      {across.map((x) => (
        <Line key={`x${x}`} points={[x, 0, x, room.depth]} stroke="#ebe8dd" strokeWidth={1.5} />
      ))}
      {down.map((y) => (
        <Line key={`y${y}`} points={[0, y, room.width, y]} stroke="#ebe8dd" strokeWidth={1.5} />
      ))}
    </Group>
  )
}

function Drawing({ thing, table, look }: { thing: Thing; table?: Table; look?: Look }) {
  const { width, depth, kind } = thing
  const { color, label } = KINDS[kind]
  const corner = { x: -width / 2, y: -depth / 2, width, height: depth }
  if (table) return <TableDrawing thing={thing} table={table} look={look} />
  switch (kind) {
    case 'plant':
      return (
        <>
          <Circle radius={width / 2} fill={color} opacity={0.85} />
          <Circle radius={width / 4} fill="#7cc08d" />
        </>
      )
    case 'chair':
      return <Rect {...corner} fill={color} cornerRadius={8} />
    case 'door':
      return (
        <>
          <Rect {...corner} fill="#fbfaf6" stroke={color} strokeWidth={3} />
          <Arc
            x={-width / 2}
            innerRadius={width - 2}
            outerRadius={width}
            angle={90}
            rotation={-90}
            fill={color}
            opacity={0.6}
          />
        </>
      )
    case 'stairs':
      return (
        <>
          <Rect {...corner} fill="#e6eae7" stroke={color} strokeWidth={3} />
          {Array.from({ length: Math.max(Math.floor(depth / 30) - 1, 1) }, (_, index) => {
            const y = -depth / 2 + (index + 1) * 30
            return (
              <Line
                key={index}
                points={[-width / 2, y, width / 2, y]}
                stroke={color}
                strokeWidth={3}
              />
            )
          })}
        </>
      )
    default:
      return (
        <>
          {kind !== 'text' && (
            <Rect {...corner} fill={color} cornerRadius={kind === 'sofa' ? 18 : 3} />
          )}
          {/* Keeps a text easy to grab. */}
          {kind === 'text' && <Rect {...corner} fill="transparent" />}
          {isNamed(thing) && (
            <Text
              {...corner}
              text={thing.label || label}
              fontFamily={FONT}
              fontStyle="600"
              fontSize={Math.min(26, depth * 0.7)}
              fill={kind === 'text' ? color : '#15211c'}
              align="center"
              verticalAlign="middle"
            />
          )}
        </>
      )
  }
}

function TableDrawing({ thing, table, look }: { thing: Thing; table: Table; look?: Look }) {
  const { width, depth, rotation } = thing
  const fill = look?.fill ?? '#ffffff'
  const ink = look?.ink ?? '#15211c'
  const size = Math.min(34, width * 0.38, depth * 0.5)
  const shadow = { shadowColor: '#0f2a22', shadowOpacity: 0.18, shadowBlur: 10, shadowOffsetY: 4 }
  const border = { stroke: look ? fill : '#9db0a6', strokeWidth: 3 }
  return (
    <>
      {seatSpots(thing, table.seats).map((spot, index) => (
        <Rect
          key={index}
          x={spot.x}
          y={spot.y}
          rotation={spot.angle}
          offsetX={17}
          offsetY={9}
          width={34}
          height={18}
          cornerRadius={7}
          fill="#b9a68e"
        />
      ))}
      {thing.kind === 'round_table' ? (
        <Ellipse radiusX={width / 2} radiusY={depth / 2} fill={fill} {...border} {...shadow} />
      ) : (
        <Rect
          x={-width / 2}
          y={-depth / 2}
          width={width}
          height={depth}
          cornerRadius={10}
          fill={fill}
          {...border}
          {...shadow}
        />
      )}
      {/* The name stays upright, however the table stands. */}
      <Group rotation={-(rotation ?? 0)} listening={false}>
        <Text
          x={-75}
          y={-size / 2 - (look?.note ? 7 : 0)}
          width={150}
          text={table.label}
          align="center"
          fontFamily={FONT}
          fontStyle="700"
          fontSize={size}
          fill={ink}
        />
        {look?.note && (
          <Text
            x={-75}
            y={size / 2 - 5}
            width={150}
            text={look.note}
            align="center"
            fontFamily={FONT}
            fontStyle="600"
            fontSize={13}
            fill={ink}
          />
        )}
      </Group>
    </>
  )
}
