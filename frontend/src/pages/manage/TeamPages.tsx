import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import {
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  CircleCheck,
  ListTodo,
  LogIn,
  LogOut,
  Plus,
  Wallet,
} from 'lucide-react'
import { useState } from 'react'

import { apiGet, apiPost, apiPut, withQuery, type Schemas } from '../../api/client'
import { Field, Form, Select, fieldErrors } from '../../components/form'
import {
  Badge,
  Button,
  Card,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  More,
  PageHeader,
  Table,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatDate, formatDateTime, formatMoney, formatTime } from '../../lib/format'
import { useBranch, useRestaurant } from '../../lib/restaurant'

type Shift = Schemas['Shift']
type Task = Schemas['Task']

const DAY = 24 * 60 * 60 * 1000

/** "2026-12-18" in the time of the person looking at the plan. */
export const isoDay = (date: Date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`

/** For an <input type="datetime-local">. */
const localInput = (value: string | Date) => {
  const date = new Date(value)
  return `${isoDay(date)}T${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
}

function startOfWeek(date: Date) {
  const start = new Date(date.getFullYear(), date.getMonth(), date.getDate())
  return new Date(start.getTime() - start.getDay() * DAY) // Sunday, as in Nepal.
}

function useColleagues() {
  const { branch, branchApi } = useBranch()
  return useQuery({
    queryKey: ['colleagues', branch.id],
    queryFn: ({ signal }) => apiGet<Schemas['PersonList']>(`${branchApi}/colleagues/`, signal),
    select: (data) => data.results,
  })
}

// --- one's own day ------------------------------------------------------------------------

export function MyDay() {
  const { branch, branchApi } = useBranch()
  const key = ['my-day', branch.id]
  const day = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiGet<Schemas['MyDay']>(`${branchApi}/my-day/`, signal),
  })
  const act = useAction((path: string) => apiPost(`${branchApi}/my-day/${path}/`), {
    refresh: [key, ['tasks', branch.id]],
  })
  if (!day.data) return <ErrorNotice error={day.error} />
  const { shifts, tasks } = day.data
  if (shifts.length === 0 && tasks.length === 0) return null
  return (
    <div className="mb-6 grid items-start gap-6 lg:grid-cols-2">
      {shifts.length > 0 && (
        <Card>
          <h2 className="mb-3 flex items-center gap-2 text-lg font-bold">
            <CalendarDays className="size-5 text-brand" aria-hidden /> Your shifts
          </h2>
          <ul className="divide-y divide-line">
            {shifts.slice(0, 5).map((shift) => {
              const soon = new Date(shift.starts_at).getTime() - Date.now() < DAY / 2
              return (
                <li key={shift.id} className="flex flex-wrap items-center gap-3 py-2.5">
                  <div className="mr-auto">
                    <p className="font-semibold">{formatDate(shift.starts_at)}</p>
                    <p className="text-sm text-muted">
                      {formatTime(shift.starts_at)} – {formatTime(shift.ends_at)}
                      {shift.note && ` · ${shift.note}`}
                    </p>
                  </div>
                  {shift.clocked_out_at ? (
                    <Badge tone="good">Done</Badge>
                  ) : (
                    soon && (
                      <Button
                        size="small"
                        variant={shift.clocked_in_at ? 'secondary' : 'primary'}
                        busy={act.isPending}
                        onClick={() => act.mutate(`shifts/${shift.id}/clock`)}
                      >
                        {shift.clocked_in_at ? <LogOut aria-hidden /> : <LogIn aria-hidden />}
                        {shift.clocked_in_at ? 'Clock out' : 'Clock in'}
                      </Button>
                    )
                  )}
                </li>
              )
            })}
          </ul>
        </Card>
      )}
      {tasks.length > 0 && (
        <Card>
          <h2 className="mb-3 flex items-center gap-2 text-lg font-bold">
            <ListTodo className="size-5 text-brand" aria-hidden /> To do
          </h2>
          <ul className="divide-y divide-line">
            {tasks.map((task) => (
              <li key={task.id} className="flex items-start gap-3 py-2.5">
                <div className="grow">
                  <p className="font-semibold">{task.title}</p>
                  <p className="text-sm text-muted">
                    {[task.note, task.due_at && `until ${formatDateTime(task.due_at)}`]
                      .filter(Boolean)
                      .join(' · ')}
                  </p>
                </div>
                <Button
                  size="small"
                  busy={act.isPending}
                  aria-label={`Done: ${task.title}`}
                  onClick={() => act.mutate(`tasks/${task.id}/done`)}
                >
                  <CircleCheck aria-hidden /> Done
                </Button>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <ErrorNotice error={act.error} />
    </div>
  )
}

// --- the plan -----------------------------------------------------------------------------

export function ShiftsPage() {
  const { branch, branchApi } = useBranch()
  const [week, setWeek] = useState(() => startOfWeek(new Date()))
  const [editing, setEditing] = useState<Shift | { day: Date } | null>(null)
  const days = Array.from({ length: 7 }, (_, index) => new Date(week.getTime() + index * DAY))
  const first = isoDay(days[0]!)
  const shifts = useQuery({
    queryKey: ['shifts', branch.id, first],
    queryFn: ({ signal }) =>
      apiGet<Schemas['ShiftList']>(
        withQuery(`${branchApi}/shifts/`, { first, last: isoDay(days[6]!) }),
        signal,
      ),
  })
  return (
    <>
      <PageHeader
        title="Shifts"
        intro={branch.name}
        actions={
          <div className="flex items-center gap-1">
            <Button
              aria-label="Week before"
              onClick={() => setWeek(new Date(week.getTime() - 7 * DAY))}
            >
              <ChevronLeft aria-hidden />
            </Button>
            <Button onClick={() => setWeek(startOfWeek(new Date()))}>This week</Button>
            <Button
              aria-label="Week after"
              onClick={() => setWeek(new Date(week.getTime() + 7 * DAY))}
            >
              <ChevronRight aria-hidden />
            </Button>
          </div>
        }
      />
      <ErrorNotice error={shifts.error} />
      <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-4 2xl:grid-cols-7">
        {days.map((day) => {
          const today = isoDay(day) === isoDay(new Date())
          const found = shifts.data?.results.filter(
            (shift) => isoDay(new Date(shift.starts_at)) === isoDay(day),
          )
          return (
            <section
              key={isoDay(day)}
              className={`flex min-h-44 flex-col rounded-lg border bg-surface p-3 shadow-card ${today ? 'border-brand' : 'border-line'}`}
            >
              <h2 className="mb-2 flex items-baseline justify-between text-base font-bold">
                {day.toLocaleDateString('en-GB', { weekday: 'long' })}
                <span className={`text-sm font-medium ${today ? 'text-brand' : 'text-muted'}`}>
                  {day.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}
                </span>
              </h2>
              <ul className="grow space-y-2">
                {found?.map((shift) => (
                  <li key={shift.id}>
                    <button
                      type="button"
                      onClick={() => setEditing(shift)}
                      className="w-full rounded-md bg-brand-soft px-3 py-2 text-left transition hover:brightness-95"
                    >
                      <span className="block font-semibold">{shift.member}</span>
                      <span className="tabular block text-sm text-muted">
                        {formatTime(shift.starts_at)} – {formatTime(shift.ends_at)}
                      </span>
                      {shift.clocked_in_at && (
                        <span className="text-sm text-good">
                          {shift.clocked_out_at ? 'Worked' : 'Here now'}
                        </span>
                      )}
                    </button>
                  </li>
                ))}
              </ul>
              <Button
                size="small"
                variant="quiet"
                className="mt-2"
                aria-label={`Add a shift on ${day.toLocaleDateString('en-GB', { weekday: 'long' })}`}
                onClick={() => setEditing({ day })}
              >
                <Plus aria-hidden /> Shift
              </Button>
            </section>
          )
        })}
      </div>
      {editing && (
        <ShiftDialog
          shift={'id' in editing ? editing : null}
          day={'day' in editing ? editing.day : null}
          onClose={() => setEditing(null)}
        />
      )}
    </>
  )
}

function ShiftDialog({
  shift,
  day,
  onClose,
}: {
  shift: Shift | null
  day: Date | null
  onClose: () => void
}) {
  const { branch, branchApi } = useBranch()
  const colleagues = useColleagues()
  const path = `${branchApi}/shifts/`
  const options = {
    refresh: [
      ['shifts', branch.id],
      ['my-day', branch.id],
    ],
    onSuccess: onClose,
  }
  const at = (hour: number) => localInput(new Date((day ?? new Date()).getTime() + hour * 3600_000))
  const save = useAction(
    (values: Record<string, string>) => {
      const data = {
        member_id: values.member_id,
        note: values.note,
        starts_at: new Date(values.starts_at!).toISOString(),
        ends_at: new Date(values.ends_at!).toISOString(),
      }
      return shift ? apiPut(`${path}${shift.id}/`, data) : apiPost(path, data)
    },
    { ...options, success: 'Shift saved' },
  )
  const remove = useAction(() => apiPost(`${path}${shift?.id}/remove/`), options)
  const errors = fieldErrors(save.error)
  return (
    <Dialog title={shift ? `Shift of ${shift.member}` : 'Add a shift'} onClose={onClose}>
      {!colleagues.data ? (
        <Loading />
      ) : (
        <Form onSubmit={save.mutate} error={save.error ?? remove.error}>
          <Select name="member_id" label="Who" defaultValue={shift?.member_id} errors={errors}>
            {colleagues.data.map((person) => (
              <option key={person.id} value={person.id}>
                {person.full_name}
              </option>
            ))}
          </Select>
          <div className="grid gap-5 sm:grid-cols-2">
            <Field
              name="starts_at"
              label="From"
              type="datetime-local"
              defaultValue={shift ? localInput(shift.starts_at) : at(10)}
              errors={errors}
            />
            <Field
              name="ends_at"
              label="Until"
              type="datetime-local"
              defaultValue={shift ? localInput(shift.ends_at) : at(18)}
              errors={errors}
            />
          </div>
          <Field
            name="note"
            label="Note"
            optional
            maxLength={200}
            defaultValue={shift?.note}
            errors={errors}
          />
          <div className="flex justify-between gap-3">
            <Button type="submit" variant="primary" busy={save.isPending}>
              Save
            </Button>
            {shift && (
              <Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
                Remove
              </Button>
            )}
          </div>
        </Form>
      )}
    </Dialog>
  )
}

export function TasksPage() {
  const { branch, branchApi } = useBranch()
  const colleagues = useColleagues()
  const [editing, setEditing] = useState<Task | 'new' | null>(null)
  const path = `${branchApi}/tasks/`
  const key = ['tasks', branch.id]
  const list = useInfiniteQuery({
    queryKey: key,
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['TaskPage']>(withQuery(path, { cursor: pageParam }), signal),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
  })
  const row = editing === 'new' ? null : editing
  const options = { refresh: [key, ['my-day', branch.id]], onSuccess: () => setEditing(null) }
  const save = useAction(
    (values: Record<string, string>) => {
      const data = {
        title: values.title,
        note: values.note,
        assigned_to_id: values.assigned_to_id || null,
        due_at: values.due_at ? new Date(values.due_at).toISOString() : null,
      }
      return row ? apiPut(`${path}${row.id}/`, data) : apiPost(path, data)
    },
    { ...options, success: 'Task saved' },
  )
  const remove = useAction(() => apiPost(`${path}${row?.id}/remove/`), options)
  const errors = fieldErrors(save.error)
  const tasks = list.data?.pages.flatMap((page) => page.results) ?? []
  const open = tasks.filter((task) => !task.done_at)
  const done = tasks.filter((task) => task.done_at)
  return (
    <>
      <PageHeader
        title="Tasks"
        intro="People see their tasks on their overview, and tick them off there."
        actions={
          <Button variant="primary" onClick={() => setEditing('new')}>
            <Plus aria-hidden /> New task
          </Button>
        }
      />
      <ErrorNotice error={list.error} />
      {list.isPending && <Loading />}
      {list.data && tasks.length === 0 && <Empty icon={ListTodo} title="Nothing to do" />}
      <div className="grid items-start gap-6 lg:grid-cols-2">
        {[
          { title: 'Open', rows: open },
          { title: 'Done', rows: done },
        ]
          .filter(({ rows }) => rows.length > 0)
          .map(({ title, rows }) => (
            <section key={title}>
              <h2 className="mb-3 text-lg font-bold">
                {title} <span className="text-muted">{rows.length}</span>
              </h2>
              <ul className="space-y-2">
                {rows.map((task) => {
                  const late = !task.done_at && task.due_at && new Date(task.due_at) < new Date()
                  return (
                    <li key={task.id}>
                      <button
                        type="button"
                        onClick={() => setEditing(task)}
                        className="w-full rounded-lg border border-line bg-surface p-4 text-left shadow-card transition hover:border-brand/50"
                      >
                        <span className="flex items-start justify-between gap-3">
                          <span className={`font-semibold ${task.done_at ? 'text-muted' : ''}`}>
                            {task.title}
                          </span>
                          {late && <Badge tone="bad">Late</Badge>}
                        </span>
                        <span className="text-sm text-muted">
                          {task.done_at
                            ? `${task.done_by}, ${formatDateTime(task.done_at)}`
                            : [
                                task.assigned_to ?? 'Whoever has time',
                                task.due_at && `until ${formatDateTime(task.due_at)}`,
                              ]
                                .filter(Boolean)
                                .join(' · ')}
                        </span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            </section>
          ))}
      </div>
      <More query={list} />
      {editing && (
        <Dialog title={row ? 'Edit task' : 'New task'} onClose={() => setEditing(null)}>
          <Form onSubmit={save.mutate} error={save.error ?? remove.error}>
            <Field
              name="title"
              label="What is to be done"
              maxLength={150}
              defaultValue={row?.title}
              errors={errors}
            />
            <Field
              name="note"
              label="Details"
              optional
              multiline
              maxLength={1000}
              defaultValue={row?.note}
              errors={errors}
            />
            <div className="grid gap-5 sm:grid-cols-2">
              <Select
                name="assigned_to_id"
                label="Who"
                canBeEmpty
                defaultValue={row?.assigned_to_id ?? ''}
                errors={errors}
              >
                <option value="">Whoever has time</option>
                {colleagues.data?.map((person) => (
                  <option key={person.id} value={person.id}>
                    {person.full_name}
                  </option>
                ))}
              </Select>
              <Field
                name="due_at"
                label="Until"
                type="datetime-local"
                optional
                defaultValue={row?.due_at ? localInput(row.due_at) : ''}
                errors={errors}
              />
            </div>
            <div className="flex justify-between gap-3">
              <Button type="submit" variant="primary" busy={save.isPending}>
                Save
              </Button>
              {row && (
                <Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
                  Remove
                </Button>
              )}
            </div>
          </Form>
        </Dialog>
      )}
    </>
  )
}

// --- pay ----------------------------------------------------------------------------------

const PERIOD = { month: 'a month', day: 'a day', hour: 'an hour' }

export function PayrollPage() {
  const { api, id, restaurant } = useRestaurant()
  const [doing, setDoing] = useState<{
    what: 'salary' | 'payments'
    row: Schemas['PayrollRow']
  } | null>(null)
  const key = ['payroll', id]
  const list = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiGet<Schemas['PayrollRowList']>(`${api}/payroll/`, signal),
  })
  const save = useAction(
    ({ path, values }: { path: string; values: Record<string, string> }) =>
      apiPost(`${api}/payroll/${path}/`, values),
    { refresh: [key], success: 'Saved', onSuccess: () => setDoing(null) },
  )
  const errors = fieldErrors(save.error)
  const today = isoDay(new Date())
  const close = () => {
    save.reset()
    setDoing(null)
  }
  return (
    <>
      <PageHeader
        title="Pay"
        intro="What everyone earns and was paid. This page records payments, it does not send money."
      />
      <ErrorNotice error={list.error} />
      {list.isPending && <Loading />}
      {list.data?.results.length === 0 && <Empty icon={Wallet} title="No staff yet" />}
      {!!list.data?.results.length && (
        <Table head={['Person', 'Earns', 'Last paid', '']}>
          {list.data.results.map((row) => (
            <tr key={row.member_id}>
              <td className="font-semibold">{row.full_name}</td>
              <td>
                {row.salary ? (
                  <>
                    {formatMoney(row.salary.amount, restaurant.currency)}{' '}
                    <span className="text-muted">{PERIOD[row.salary.period]}</span>
                  </>
                ) : (
                  <span className="text-muted">Not set</span>
                )}
              </td>
              <td>
                {row.last_payment ? (
                  <>
                    {formatMoney(row.last_payment.amount, restaurant.currency)}{' '}
                    <span className="text-muted">on {formatDate(row.last_payment.paid_on)}</span>
                  </>
                ) : (
                  <span className="text-muted">Never</span>
                )}
              </td>
              <td>
                <span className="flex flex-wrap justify-end gap-2">
                  <Button size="small" onClick={() => setDoing({ what: 'salary', row })}>
                    Change salary
                  </Button>
                  <Button
                    size="small"
                    variant="primary"
                    onClick={() => setDoing({ what: 'payments', row })}
                  >
                    Record payment
                  </Button>
                </span>
              </td>
            </tr>
          ))}
        </Table>
      )}
      {doing && (
        <Dialog
          title={`${doing.what === 'salary' ? 'Salary' : 'Payment'}: ${doing.row.full_name}`}
          onClose={close}
        >
          <Form
            onSubmit={(values) =>
              save.mutate({ path: `${doing.row.member_id}/${doing.what}`, values })
            }
            error={save.error}
          >
            <Field
              name="amount"
              label={`Amount in ${restaurant.currency}`}
              type="number"
              step="0.01"
              min={0}
              defaultValue={doing.row.salary?.amount}
              errors={errors}
            />
            {doing.what === 'salary' ? (
              <div className="grid gap-5 sm:grid-cols-2">
                <Select
                  name="period"
                  label="For"
                  defaultValue={doing.row.salary?.period ?? 'month'}
                  errors={errors}
                >
                  <option value="month">A month</option>
                  <option value="day">A day</option>
                  <option value="hour">An hour</option>
                </Select>
                <Field
                  name="starts_on"
                  label="From"
                  type="date"
                  defaultValue={today}
                  errors={errors}
                />
              </div>
            ) : (
              <>
                <div className="grid gap-5 sm:grid-cols-2">
                  <Field
                    name="period_start"
                    label="For work from"
                    type="date"
                    defaultValue={`${today.slice(0, 8)}01`}
                    errors={errors}
                  />
                  <Field
                    name="period_end"
                    label="Until"
                    type="date"
                    defaultValue={today}
                    errors={errors}
                  />
                </div>
                <Field
                  name="paid_on"
                  label="Paid on"
                  type="date"
                  defaultValue={today}
                  errors={errors}
                />
                <Field name="note" label="Note" optional maxLength={200} errors={errors} />
              </>
            )}
            <Button type="submit" variant="primary" busy={save.isPending}>
              Save
            </Button>
          </Form>
        </Dialog>
      )}
    </>
  )
}
