import { useQuery } from '@tanstack/react-query'
import { QRCodeSVG } from 'qrcode.react'
import { useState } from 'react'

import { apiGet, apiPost, apiPut, type Schemas } from '../../api/client'
import { Field, Form, Select, fieldErrors } from '../../components/form'
import {
  Badge,
  Button,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  Notice,
  PageHeader,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { useBranch, useRestaurant } from '../../lib/restaurant'

type Floor = Schemas['Floor']
type Table = Schemas['DiningTable']

export const CLEANING = {
  clean: <Badge tone="good">Clean</Badge>,
  needed: <Badge tone="warn">Needs cleaning</Badge>,
  cleaning: <Badge tone="info">Being cleaned</Badge>,
}
const NEXT = {
  clean: ['needed', 'Needs cleaning'],
  needed: ['cleaning', 'Start cleaning'],
  cleaning: ['clean', 'Clean now'],
} as const

export function useTables(enabled = true) {
  const { branch, branchApi } = useBranch()
  return useQuery({
    queryKey: ['tables', branch.id],
    enabled,
    queryFn: async ({ signal }) => {
      const [floors, tables] = await Promise.all([
        apiGet<Schemas['FloorList']>(`${branchApi}/floors/`, signal),
        apiGet<Schemas['DiningTableList']>(`${branchApi}/tables/`, signal),
      ])
      // "10" comes after "9", which a plain comparison of text gets wrong.
      const byLabel = new Intl.Collator('en', { numeric: true }).compare
      tables.results.sort((a, b) => byLabel(a.label, b.label))
      return { floors: floors.results, tables: tables.results }
    },
  })
}

export function TablesPage() {
  const { branch, branchApi, allowed } = useBranch()
  const [floor, setFloor] = useState<Floor | 'new' | null>(null)
  const [table, setTable] = useState<Table | { floor_id: string } | null>(null)
  const [codes, setCodes] = useState<Table[] | null>(null)
  const list = useTables()
  const clean = useAction(
    (entry: Table) =>
      apiPost(`${branchApi}/tables/${entry.id}/cleaning/`, {
        cleaning_status: NEXT[entry.cleaning_status][0],
      }),
    { refresh: [['tables', branch.id]] },
  )
  const manage = allowed('table.manage')
  if (codes) return <CodesPage tables={codes} onBack={() => setCodes(null)} />
  return (
    <>
      <PageHeader
        title="Tables"
        intro={branch.name}
        actions={
          manage && (
            <>
              {!!list.data?.tables.length && (
                <Button onClick={() => setCodes(list.data.tables)}>Print QR codes</Button>
              )}
              <Button variant="primary" onClick={() => setFloor('new')}>
                Add a floor
              </Button>
            </>
          )
        }
      />
      <ErrorNotice error={list.error ?? clean.error} />
      {list.isPending && <Loading />}
      {list.data?.floors.length === 0 && (
        <Empty title="No floors yet">
          A floor is any part with its own tables, such as the ground floor or the terrace.
        </Empty>
      )}
      <div className="space-y-8">
        {list.data?.floors.map((entry) => (
          <section key={entry.id}>
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <h2 className="mr-auto text-lg font-semibold">{entry.name}</h2>
              {manage && (
                <>
                  <Button
                    size="small"
                    onClick={() => setFloor(entry)}
                    aria-label={`Edit ${entry.name}`}
                  >
                    Edit
                  </Button>
                  <Button size="small" onClick={() => setTable({ floor_id: entry.id })}>
                    Add a table
                  </Button>
                </>
              )}
            </div>
            <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
              {list.data.tables
                .filter((found) => found.floor_id === entry.id)
                .map((found) => (
                  <li key={found.id} className="rounded-lg border border-line bg-surface p-4">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="text-lg font-semibold">{found.label}</p>
                        <p className="text-sm text-muted">{found.seats} seats</p>
                      </div>
                      {CLEANING[found.cleaning_status]}
                    </div>
                    <div className="mt-3 flex flex-wrap gap-2">
                      {allowed('table.status') && (
                        <Button
                          size="small"
                          busy={clean.isPending && clean.variables?.id === found.id}
                          onClick={() => clean.mutate(found)}
                          aria-label={`${NEXT[found.cleaning_status][1]}: ${found.label}`}
                        >
                          {NEXT[found.cleaning_status][1]}
                        </Button>
                      )}
                      {manage && (
                        <>
                          <Button
                            size="small"
                            onClick={() => setTable(found)}
                            aria-label={`Edit ${found.label}`}
                          >
                            Edit
                          </Button>
                          <Button
                            size="small"
                            onClick={() => setCodes([found])}
                            aria-label={`QR code of ${found.label}`}
                          >
                            QR code
                          </Button>
                        </>
                      )}
                    </div>
                  </li>
                ))}
            </ul>
          </section>
        ))}
      </div>
      {floor && (
        <FloorDialog
          floor={floor === 'new' ? null : floor}
          next={list.data?.floors.length ?? 0}
          onClose={() => setFloor(null)}
        />
      )}
      {table && (
        <TableDialog
          table={'id' in table ? table : null}
          floorId={table.floor_id}
          floors={list.data?.floors ?? []}
          onClose={() => setTable(null)}
        />
      )}
    </>
  )
}

/** Save and remove for one kind of record of the branch. */
function useRecord(kind: 'floors' | 'tables', recordId: string | undefined, onClose: () => void) {
  const { branch, branchApi } = useBranch()
  const path = `${branchApi}/${kind}/`
  const options = { refresh: [['tables', branch.id]], onSuccess: onClose }
  const save = useAction(
    (data: unknown) => (recordId ? apiPut(`${path}${recordId}/`, data) : apiPost(path, data)),
    options,
  )
  const remove = useAction(() => apiPost(`${path}${recordId}/remove/`), options)
  return { save, remove, error: save.error ?? remove.error }
}

function FloorDialog(props: { floor: Floor | null; next: number; onClose: () => void }) {
  const { floor, onClose } = props
  const { save, remove, error } = useRecord('floors', floor?.id, onClose)
  return (
    <Dialog title={floor ? 'Edit floor' : 'Add a floor'} onClose={onClose}>
      <Form
        onSubmit={({ name }) => save.mutate({ name, position: floor?.position ?? props.next })}
        error={error}
      >
        <Field
          name="name"
          label="Name"
          maxLength={100}
          placeholder="Ground floor"
          defaultValue={floor?.name}
          errors={fieldErrors(save.error)}
        />
        <div className="flex justify-between gap-3">
          <Button type="submit" variant="primary" busy={save.isPending}>
            Save
          </Button>
          {floor && (
            <Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
              Remove
            </Button>
          )}
        </div>
      </Form>
    </Dialog>
  )
}

function TableDialog(props: {
  table: Table | null
  floorId: string
  floors: Floor[]
  onClose: () => void
}) {
  const { table, onClose } = props
  const { save, remove, error } = useRecord('tables', table?.id, onClose)
  const errors = fieldErrors(save.error)
  return (
    <Dialog title={table ? `Table ${table.label}` : 'Add a table'} onClose={onClose}>
      <Form
        onSubmit={({ label, seats, floor_id }) =>
          save.mutate({ label, seats: Number(seats), floor_id })
        }
        error={error}
      >
        <Field
          name="label"
          label="Name or number"
          maxLength={30}
          defaultValue={table?.label}
          errors={errors}
        />
        <Field
          name="seats"
          label="Seats"
          type="number"
          min={1}
          max={100}
          defaultValue={table?.seats ?? 4}
          errors={errors}
        />
        <Select name="floor_id" label="Floor" defaultValue={props.floorId} errors={errors}>
          {props.floors.map((floor) => (
            <option key={floor.id} value={floor.id}>
              {floor.name}
            </option>
          ))}
        </Select>
        <div className="flex justify-between gap-3">
          <Button type="submit" variant="primary" busy={save.isPending}>
            Save
          </Button>
          {table && (
            <Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
              Remove
            </Button>
          )}
        </div>
      </Form>
    </Dialog>
  )
}

/** Codes to cut out and put on the tables. */
function CodesPage({ tables, onBack }: { tables: Table[]; onBack: () => void }) {
  const { branch, branchApi } = useBranch()
  const { restaurant } = useRestaurant()
  const codes = useQuery({
    queryKey: ['codes', branch.id, tables.map((table) => table.id)],
    queryFn: ({ signal }) =>
      Promise.all(
        tables.map((table) =>
          apiGet<Schemas['TableQr']>(`${branchApi}/tables/${table.id}/qr/`, signal),
        ),
      ),
  })
  const replace = useAction(
    (table: string) => apiPost(`${branchApi}/tables/${table}/qr/`),
    { refresh: [['codes', branch.id]], success: 'The old code no longer works' },
  )
  return (
    <>
      <PageHeader
        title="QR codes"
        intro="Guests scan the code to see the menu and order at that table."
        actions={
          <>
            <Button onClick={onBack}>Back to the tables</Button>
            <Button variant="primary" onClick={() => window.print()}>
              Print
            </Button>
          </>
        }
      />
      <ErrorNotice error={codes.error ?? replace.error} />
      {codes.isPending && <Loading />}
      <ul className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3 print:grid-cols-2">
        {codes.data?.map((code) => (
          <li
            key={code.table_id}
            className="break-inside-avoid rounded-lg border border-line bg-surface p-6 text-center"
          >
            <p className="font-display text-lg font-semibold">{restaurant.name}</p>
            <QRCodeSVG
              value={code.url}
              size={180}
              marginSize={2}
              title={`QR code of table ${code.label}`}
              className="mx-auto my-4"
            />
            <p className="text-2xl font-semibold">Table {code.label}</p>
            <p className="text-muted">Scan to see the menu and order</p>
            <div className="no-print mt-4 flex justify-center gap-2">
              <a href={code.url} target="_blank" rel="noreferrer" className="text-brand underline">
                Try it
              </a>
              <button
                type="button"
                className="text-bad underline"
                onClick={() => replace.mutate(code.table_id)}
              >
                Replace the code
              </button>
            </div>
          </li>
        ))}
      </ul>
      <div className="no-print mt-6">
        <Notice>Replacing a code makes the printed one useless, so print the new one at once.</Notice>
      </div>
    </>
  )
}
