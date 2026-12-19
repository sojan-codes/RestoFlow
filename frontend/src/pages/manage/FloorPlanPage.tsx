import { useQuery } from '@tanstack/react-query'
import {
  Box,
  CircleCheck,
  Copy,
  LayoutGrid,
  Plus,
  Redo2,
  RotateCw,
  Save,
  Trash2,
  Undo2,
} from 'lucide-react'
import { useEffect, useState, type KeyboardEvent } from 'react'

import { apiGet, apiPost, apiPut, type Schemas } from '../../api/client'
import { FloorView } from '../../components/floor/FloorView'
import { Field, Form, fieldErrors } from '../../components/form'
import {
  Badge,
  Button,
  ButtonLink,
  Card,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  PageHeader,
  Segments,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import {
  firstPlan,
  GRID,
  isTable,
  KINDS,
  makeThing,
  newId,
  tidy,
  type Kind,
  type Layout,
  type Room,
  type Thing,
} from '../../lib/floor'
import { useBranch, useRestaurant } from '../../lib/restaurant'
import { useTables } from './TablesPage'

type Table = Schemas['DiningTable']
const NEW = 'new'

/** Where the owner draws the rooms. The service screen then shows the plan live. */
export function FloorPlanPage() {
  const { id } = useRestaurant()
  const { branch, branchApi } = useBranch()
  const list = useTables()
  const [floorChoice, setFloor] = useState<string | null>(null)
  const [layoutChoice, setLayout] = useState<string | null>(null)
  const floors = list.data?.floors ?? []
  const floor = floors.find((entry) => entry.id === floorChoice) ?? floors[0]
  const layouts = useQuery({
    queryKey: ['layouts', branch.id, floor?.id],
    queryFn: ({ signal }) =>
      apiGet<Schemas['FloorLayoutList']>(`${branchApi}/floors/${floor!.id}/layouts/`, signal),
    select: (data) => data.results,
    enabled: !!floor,
  })
  const rows = layouts.data
  const layout = rows?.find((entry) => entry.id === layoutChoice) ?? rows?.[0]
  const tables = list.data?.tables.filter((table) => table.floor_id === floor?.id) ?? []
  return (
    <>
      <PageHeader
        title="Floor plans"
        intro="Draw your rooms as they are. Waiters then see on the plan who sits where."
      />
      <ErrorNotice error={list.error ?? layouts.error} />
      {list.isPending && <Loading />}
      {list.data && !floor && (
        <Empty icon={LayoutGrid} title="Add a floor first">
          <p>A plan shows a floor with its tables.</p>
          <ButtonLink to={`/manage/${id}/tables`} variant="primary" className="mt-4">
            Go to the tables
          </ButtonLink>
        </Empty>
      )}
      {floors.length > 1 && floor && (
        <div className="mb-4">
          <Segments
            label="Floor"
            value={floor.id}
            onChange={(next) => {
              setFloor(next)
              setLayout(null)
            }}
            options={floors.map((entry) => [entry.id, entry.name] as const)}
          />
        </div>
      )}
      {floor && rows && (
        <Editor
          // Another plan starts afresh. A reload of the same one must not undo unsaved work.
          key={`${floor.id}:${layoutChoice === NEW ? NEW : (layout?.id ?? NEW)}`}
          floor={floor}
          tables={tables}
          layouts={rows}
          layout={layoutChoice === NEW ? undefined : layout}
          onOpen={setLayout}
        />
      )}
    </>
  )
}

interface EditorProps {
  floor: Schemas['Floor']
  tables: Table[]
  layouts: Layout[]
  layout: Layout | undefined
  onOpen: (id: string | null) => void
}

function Editor({ floor, tables, layouts, layout, onOpen }: EditorProps) {
  const { branch, branchApi } = useBranch()
  const [room, setRoom] = useState<Room>(() => layout ?? firstPlan(tables))
  const [past, setPast] = useState<Room[]>([])
  const [future, setFuture] = useState<Room[]>([])
  const [saved, setSaved] = useState<Room | null>(layout ? room : null)
  const [version, setVersion] = useState(layout?.version ?? 0)
  const [chosen, setChosen] = useState<string | null>(null)
  const [flat, setFlat] = useState(true)
  const [naming, setNaming] = useState(false)
  const path = `${branchApi}/floors/${floor.id}/layouts/`
  const refresh = [
    ['layouts', branch.id],
    ['tables', branch.id],
  ]
  const thing = room.objects.find((entry) => entry.id === chosen)
  const changed = room !== saved

  const save = useAction(
    () =>
      apiPut<Layout>(`${path}${layout!.id}/`, { name: layout!.name, version, ...measures(room) }),
    {
      refresh,
      success: 'Plan saved',
      onSuccess: (row) => {
        setVersion(row.version)
        setSaved(room)
      },
    },
  )
  const activate = useAction(() => apiPost(`${path}${layout!.id}/activate/`), {
    refresh,
    success: 'Waiters see this plan now',
  })
  const remove = useAction(() => apiPost(`${path}${layout!.id}/remove/`), {
    refresh,
    success: 'Plan removed',
    onSuccess: () => onOpen(null),
  })

  useEffect(() => {
    if (!changed || !saved) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [changed, saved])

  function change(next: Room) {
    setPast((before) => [...before.slice(-60), room])
    setFuture([])
    setRoom(next)
  }
  function step(from: Room[], setFrom: typeof setPast, setTo: typeof setPast) {
    const next = from.at(-1)
    if (!next) return
    setFrom(from.slice(0, -1))
    setTo((rows) => [...rows, room])
    setRoom(next)
  }
  const undo = () => step(past, setPast, setFuture)
  const redo = () => step(future, setFuture, setPast)

  function update(next: Thing) {
    change({
      ...room,
      objects: room.objects.map((entry) => (entry.id === next.id ? tidy(next, room) : entry)),
    })
  }
  function add(kind: Kind, table?: Table) {
    // Not exactly on top of what was added just before.
    const shift = (room.objects.length % 5) * 30
    const next = makeThing(kind, room.width / 2 + shift, room.depth / 2 + shift, table)
    change({ ...room, objects: [...room.objects, tidy(next, room)] })
    setChosen(next.id)
  }
  function drop() {
    change({ ...room, objects: room.objects.filter((entry) => entry.id !== chosen) })
    setChosen(null)
  }
  function duplicate(entry: Thing) {
    const next = tidy({ ...entry, id: newId(), x: entry.x + 40, y: entry.y + 40 }, room)
    change({ ...room, objects: [...room.objects, next] })
    setChosen(next.id)
  }

  function keys(event: KeyboardEvent) {
    const command = event.ctrlKey || event.metaKey
    if ((event.target as HTMLElement).closest('input, select, textarea')) return
    const key = event.key.toLowerCase()
    if (command && key === 'z') {
      event.preventDefault()
      return event.shiftKey ? redo() : undo()
    }
    if (command && key === 'y') {
      event.preventDefault()
      return redo()
    }
    if (!thing || command) return
    const move = {
      arrowleft: [-GRID, 0],
      arrowright: [GRID, 0],
      arrowup: [0, -GRID],
      arrowdown: [0, GRID],
    }[key]
    if (move) {
      event.preventDefault()
      update({ ...thing, x: thing.x + move[0]!, y: thing.y + move[1]! })
    } else if (key === 'delete' || key === 'backspace') drop()
    else if (key === 'r') update({ ...thing, rotation: (thing.rotation ?? 0) + 15 })
    else if (key === 'escape') setChosen(null)
  }

  const placed = new Set(room.objects.map((entry) => entry.table_id))
  const missing = tables.filter((table) => !placed.has(table.id))
  const busy = save.isPending || activate.isPending || remove.isPending

  return (
    <div onKeyDown={keys}>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {layouts.length > 0 && (
          <label>
            <span className="sr-only">Plan</span>
            <select
              value={layout?.id ?? NEW}
              onChange={(event) => onOpen(event.target.value)}
              className="min-h-11 rounded-md border border-line bg-surface px-3 font-semibold shadow-card"
            >
              {layouts.map((entry) => (
                <option key={entry.id} value={entry.id}>
                  {entry.name}
                  {entry.is_active ? ' (in use)' : ''}
                </option>
              ))}
              <option value={NEW}>New plan…</option>
            </select>
          </label>
        )}
        <Segments
          label="View"
          value={flat ? 'plan' : '3d'}
          onChange={(next) => setFlat(next === 'plan')}
          options={[
            ['plan', 'From above'],
            ['3d', '3D'],
          ]}
        />
        <Button aria-label="Undo" onClick={undo} disabled={past.length === 0}>
          <Undo2 aria-hidden />
        </Button>
        <Button aria-label="Redo" onClick={redo} disabled={future.length === 0}>
          <Redo2 aria-hidden />
        </Button>
        {changed && <Badge tone="warn">Not saved</Badge>}
        {layout?.is_active && !changed && (
          <Badge tone="good" icon={CircleCheck}>
            In use
          </Badge>
        )}
        <span className="ml-auto flex flex-wrap gap-2">
          {layout && !layout.is_active && (
            <>
              <Button variant="danger" busy={busy} onClick={() => remove.mutate()}>
                Remove
              </Button>
              <Button busy={busy} disabled={changed} onClick={() => activate.mutate()}>
                Use this plan
              </Button>
            </>
          )}
          {layout && <Button onClick={() => setNaming(true)}>Save as another</Button>}
          <Button
            variant="primary"
            busy={busy}
            disabled={!changed}
            onClick={() => (layout ? save.mutate() : setNaming(true))}
          >
            <Save aria-hidden /> Save
          </Button>
        </span>
      </div>
      <ErrorNotice error={save.error ?? activate.error ?? remove.error} />

      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_19rem]">
        <div className="rounded-lg border border-line bg-surface p-3 shadow-card">
          <FloorView
            flat={flat}
            room={room}
            tables={tables}
            label={`Plan of ${floor.name}. Use the list of things to change it with the keyboard.`}
            editing={{ chosen, onChoose: setChosen, onChange: update }}
          />
          <p className="mt-2 text-sm text-muted">
            {flat
              ? 'Drag things to move them. One square is a metre. Arrow keys move, R turns, Delete removes.'
              : 'Drag to turn the room, scroll or pinch to come closer.'}
          </p>
        </div>
        <div className="space-y-4">
          {thing ? (
            <Chosen
              key={thing.id}
              thing={thing}
              table={tables.find((table) => table.id === thing.table_id)}
              onChange={update}
              onDuplicate={() => duplicate(thing)}
              onRemove={drop}
            />
          ) : (
            <Card>
              <h2 className="text-lg font-bold">The room</h2>
              <div className="mt-3 grid grid-cols-2 gap-3">
                <Measure
                  label="Width"
                  value={room.width}
                  least={200}
                  onChange={(width) => change(resize(room, { width }))}
                />
                <Measure
                  label="Depth"
                  value={room.depth}
                  least={200}
                  onChange={(depth) => change(resize(room, { depth }))}
                />
              </div>
            </Card>
          )}
          {missing.length > 0 && (
            <Card>
              <h2 className="text-lg font-bold">Tables not on the plan</h2>
              <ul className="mt-3 flex flex-wrap gap-2">
                {missing.map((table) => (
                  <li key={table.id}>
                    <Button
                      size="small"
                      onClick={() => add(table.seats <= 2 ? 'round_table' : 'square_table', table)}
                    >
                      <Plus aria-hidden /> {table.label}
                    </Button>
                  </li>
                ))}
              </ul>
            </Card>
          )}
          <Card>
            <h2 className="text-lg font-bold">Add</h2>
            <ul className="mt-3 flex flex-wrap gap-2">
              {(Object.keys(KINDS) as Kind[])
                .filter((kind) => !kind.endsWith('_table'))
                .map((kind) => (
                  <li key={kind}>
                    <Button size="small" onClick={() => add(kind)}>
                      <span
                        aria-hidden
                        className="size-3 rounded-sm"
                        style={{ background: KINDS[kind].color }}
                      />
                      {KINDS[kind].label}
                    </Button>
                  </li>
                ))}
            </ul>
          </Card>
          <details className="rounded-lg border border-line bg-surface p-5 shadow-card">
            <summary className="font-display text-lg font-bold">
              Everything on the plan ({room.objects.length})
            </summary>
            <ul className="mt-3 max-h-72 overflow-y-auto">
              {room.objects.map((entry) => (
                <li key={entry.id}>
                  <button
                    type="button"
                    aria-pressed={entry.id === chosen}
                    onClick={() => setChosen(entry.id)}
                    className="min-h-9 w-full rounded-md px-2 text-left hover:bg-canvas aria-pressed:bg-brand-soft aria-pressed:font-semibold"
                  >
                    {nameOf(entry, tables)}
                  </button>
                </li>
              ))}
            </ul>
          </details>
        </div>
      </div>
      {naming && (
        <NameDialog
          path={path}
          room={room}
          first={layouts.length === 0}
          refresh={refresh}
          onClose={() => setNaming(false)}
          onSaved={(row) => {
            setNaming(false)
            onOpen(row.id)
          }}
        />
      )}
    </div>
  )
}

const measures = ({ width, depth, objects }: Room) => ({ width, depth, objects })

function resize(room: Room, size: Partial<Room>): Room {
  const next = { ...room, ...size }
  return { ...next, objects: next.objects.map((thing) => tidy(thing, next)) }
}

function nameOf(thing: Thing, tables: Table[]) {
  const table = tables.find((entry) => entry.id === thing.table_id)
  if (isTable(thing)) return table ? `Table ${table.label}` : 'A table that was removed'
  return thing.label ? `${KINDS[thing.kind].label}: ${thing.label}` : KINDS[thing.kind].label
}

function NameDialog(props: {
  path: string
  room: Room
  first: boolean
  refresh: string[][]
  onClose: () => void
  onSaved: (row: Layout) => void
}) {
  const save = useAction(
    ({ name }: Record<string, string>) =>
      apiPost<Layout>(props.path, { name, ...measures(props.room) }),
    { refresh: props.refresh, success: 'Plan saved', onSuccess: props.onSaved },
  )
  return (
    <Dialog title="Save the plan" onClose={props.onClose}>
      <Form onSubmit={save.mutate} error={save.error}>
        <Field
          name="name"
          label="Name"
          maxLength={60}
          placeholder="Every day"
          defaultValue={props.first ? 'Every day' : ''}
          hint="You can keep several, for example one for parties."
          errors={fieldErrors(save.error)}
        />
        <Button type="submit" variant="primary" busy={save.isPending}>
          Save
        </Button>
      </Form>
    </Dialog>
  )
}

function Chosen({
  thing,
  table,
  onChange,
  onDuplicate,
  onRemove,
}: {
  thing: Thing
  table: Table | undefined
  onChange: (thing: Thing) => void
  onDuplicate: () => void
  onRemove: () => void
}) {
  const set = (values: Partial<Thing>) => onChange({ ...thing, ...values })
  return (
    <Card>
      <h2 className="text-lg font-bold">{table ? `Table ${table.label}` : KINDS[thing.kind].label}</h2>
      {table && <p className="text-sm text-muted">{table.seats} seats</p>}
      {isTable(thing) && (
        <div className="mt-3">
          <Segments
            label="Shape"
            value={thing.kind}
            onChange={(kind) => set({ kind })}
            options={[
              ['round_table', 'Round'],
              ['square_table', 'Square'],
            ]}
          />
        </div>
      )}
      {['text', 'toilet', 'kitchen', 'stairs'].includes(thing.kind) && (
        <label className="mt-3 block text-sm font-medium">
          What it says
          <input
            defaultValue={thing.label}
            maxLength={40}
            placeholder={KINDS[thing.kind].label}
            onBlur={(event) => event.target.value !== thing.label && set({ label: event.target.value })}
            className="mt-1 min-h-11 w-full rounded-md border border-line bg-surface px-3"
          />
        </label>
      )}
      <div className="mt-3 grid grid-cols-2 gap-3">
        <Measure label="From left" value={thing.x} least={0} onChange={(x) => set({ x })} />
        <Measure label="From top" value={thing.y} least={0} onChange={(y) => set({ y })} />
        <Measure label="Width" value={thing.width} least={5} onChange={(width) => set({ width })} />
        <Measure label="Depth" value={thing.depth} least={5} onChange={(depth) => set({ depth })} />
        <Measure
          label="Turned by"
          unit="°"
          value={thing.rotation ?? 0}
          least={0}
          step={15}
          onChange={(rotation) => set({ rotation })}
        />
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button size="small" onClick={() => set({ rotation: (thing.rotation ?? 0) + 45 })}>
          <RotateCw aria-hidden /> Turn
        </Button>
        {!table && (
          <Button size="small" onClick={onDuplicate}>
            <Copy aria-hidden /> Copy
          </Button>
        )}
        <Button size="small" variant="danger" onClick={onRemove}>
          <Trash2 aria-hidden /> Take off
        </Button>
      </div>
      {table && (
        <p className="mt-3 flex gap-2 text-sm text-muted">
          <Box className="mt-0.5 size-4 shrink-0" aria-hidden />
          Taking it off the plan does not remove the table.
        </p>
      )}
    </Card>
  )
}

/** A number that takes effect when one leaves it or presses Enter, so half a number does nothing. */
function Measure({
  label,
  value,
  least,
  unit = 'cm',
  step = GRID,
  onChange,
}: {
  label: string
  value: number
  least: number
  unit?: string
  step?: number
  onChange: (value: number) => void
}) {
  function take(text: string) {
    const next = Math.round(Number(text))
    if (text && Number.isFinite(next) && next !== value) onChange(Math.max(next, least))
  }
  return (
    <label className="text-sm font-medium">
      {label} <span className="font-normal text-muted">({unit})</span>
      <input
        key={value}
        type="number"
        min={least}
        max={10_000}
        step={step}
        defaultValue={value}
        onBlur={(event) => take(event.target.value)}
        onKeyDown={(event) => event.key === 'Enter' && take(event.currentTarget.value)}
        className="tabular mt-1 min-h-11 w-full rounded-md border border-line bg-surface px-3"
      />
    </label>
  )
}
