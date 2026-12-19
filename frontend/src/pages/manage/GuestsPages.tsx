import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import {
  Armchair,
  CalendarDays,
  Check,
  EyeOff,
  Gift,
  MessageSquareWarning,
  Phone,
  Plus,
  Star,
  UsersRound,
} from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'

import { apiGet, apiPost, apiPut, withQuery, type Schemas } from '../../api/client'
import { Checkbox, Field, Form, Select, fieldErrors } from '../../components/form'
import { Stars } from '../../components/Stars'
import {
  Badge,
  Button,
  Card,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  More,
  Notice,
  PageHeader,
  Segments,
  Table,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatDate, formatDateTime, formatMoney, formatTime } from '../../lib/format'
import { inZone, todayIn } from '../../lib/hours'
import { useBranch, useRestaurant } from '../../lib/restaurant'
import { useLiveBranch } from '../../lib/service'

type Reservation = Schemas['Reservation']
type Step = Schemas['ReservationStepEnum']

// --- reservations -------------------------------------------------------------------------

const RESERVATION = {
  requested: { label: 'Waiting for you', tone: 'warn' },
  confirmed: { label: 'Confirmed', tone: 'good' },
  seated: { label: 'Here', tone: 'info' },
  declined: { label: 'Declined', tone: 'neutral' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
  no_show: { label: 'Did not come', tone: 'bad' },
} as const

export function ReservationsPage() {
  const { api, id, setBranch } = useRestaurant()
  const { branch, branchApi } = useBranch()
  useLiveBranch()
  // Empty for everything from today on.
  const [day, setDay] = useState('')
  const [adding, setAdding] = useState(false)
  const [deciding, setDeciding] = useState<{
    row: Reservation
    status: Step
  } | null>(null)
  const key = ['reservations', id]
  const list = useQuery({
    queryKey: [...key, branch.id, day],
    queryFn: ({ signal }) =>
      apiGet<Schemas['ReservationList']>(
        withQuery(`${branchApi}/reservations/`, { first: day, last: day }),
        signal,
      ),
    refetchInterval: 60_000,
  })
  const elsewhere = useQuery({
    queryKey: [...key, 'waiting'],
    queryFn: ({ signal }) =>
      apiGet<Schemas['WaitingRequestsList']>(`${api}/reservations/waiting/`, signal),
    select: (data) => data.results.filter((row) => row.branch.id !== branch.id),
    refetchInterval: 60_000,
  })
  const step = useAction(
    ({ id, status }: { id: string; status: Step }) =>
      apiPost(`${branchApi}/reservations/${id}/step/`, { status }),
    { refresh: [key], success: 'Reservation updated' },
  )
  const rows = list.data?.results ?? []
  const waiting = rows.filter((row) => row.status === 'requested')
  const days = new Map<string, Reservation[]>()
  for (const row of rows.filter((entry) => entry.status !== 'requested')) {
    const date = formatDate(row.starts_at, branch.timezone)
    days.set(date, [...(days.get(date) ?? []), row])
  }
  const guests = (found: Reservation[]) =>
    found
      .filter((row) => row.status === 'confirmed' || row.status === 'seated')
      .reduce((sum, row) => sum + row.party_size, 0)

  const card = (row: Reservation) => (
    <li
      key={row.id}
      className={`rounded-lg border bg-surface p-4 shadow-card ${row.status === 'requested' ? 'border-accent' : 'border-line'}`}
    >
      <div className="flex flex-wrap items-start gap-x-5 gap-y-2">
        <div className="tabular w-20">
          <p className="font-display text-2xl leading-none font-bold">
            {formatTime(row.starts_at, branch.timezone)}
          </p>
          {row.status === 'requested' && (
            <p className="mt-1 text-sm text-muted">{formatDate(row.starts_at, branch.timezone)}</p>
          )}
        </div>
        <div className="min-w-0 grow">
          <p className="text-lg font-semibold">{row.name}</p>
          <p className="flex flex-wrap gap-x-4 gap-y-1 text-muted">
            <span className="inline-flex items-center gap-1.5">
              <UsersRound className="size-4" aria-hidden /> {row.party_size}
            </span>
            <a
              href={`tel:${row.phone.replace(/[^+\d]/g, '')}`}
              className="inline-flex items-center gap-1.5 hover:text-brand"
            >
              <Phone className="size-4" aria-hidden /> {row.phone}
            </a>
            {row.table && (
              <span className="inline-flex items-center gap-1.5">
                <Armchair className="size-4" aria-hidden /> Table {row.table}
              </span>
            )}
          </p>
          {row.note && <p className="mt-2">“{row.note}”</p>}
        </div>
        <Badge tone={RESERVATION[row.status].tone}>{RESERVATION[row.status].label}</Badge>
      </div>
      {(row.status === 'requested' || row.status === 'confirmed') && (
        <div className="mt-3 flex flex-wrap gap-2 border-t border-line pt-3">
          {row.status === 'requested' ? (
            <>
              <Button
                size="small"
                variant="primary"
                onClick={() => setDeciding({ row, status: 'confirmed' })}
              >
                <Check aria-hidden /> Confirm
              </Button>
              <Button size="small" onClick={() => setDeciding({ row, status: 'declined' })}>
                Decline
              </Button>
            </>
          ) : (
            <>
              <Button
                size="small"
                variant="primary"
                busy={step.isPending}
                onClick={() => step.mutate({ id: row.id, status: 'seated' })}
              >
                They are here
              </Button>
              <Button size="small" onClick={() => setDeciding({ row, status: 'confirmed' })}>
                {row.table ? 'Change table' : 'Choose a table'}
              </Button>
              <Button size="small" onClick={() => step.mutate({ id: row.id, status: 'no_show' })}>
                Did not come
              </Button>
              <Button
                size="small"
                variant="danger"
                onClick={() => setDeciding({ row, status: 'cancelled' })}
              >
                Cancel
              </Button>
            </>
          )}
        </div>
      )}
    </li>
  )

  return (
    <>
      <PageHeader
        title="Reservations"
        intro={branch.name}
        actions={
          <>
            <input
              type="date"
              aria-label="Show one day"
              value={day}
              onChange={(event) => setDay(event.target.value)}
              className="min-h-11 rounded-md border border-line bg-surface px-3 shadow-card"
            />
            {day && <Button onClick={() => setDay('')}>From today on</Button>}
            <Button variant="primary" onClick={() => setAdding(true)}>
              <Plus aria-hidden /> Write one down
            </Button>
          </>
        }
      />
      {elsewhere.data?.map((row) => (
        <div key={row.branch.id} className="mb-4">
          <Notice tone="warn">
            <span className="flex flex-wrap items-center justify-between gap-3">
              {row.count === 1 ? 'One request is' : `${row.count} requests are`} waiting at{' '}
              {row.branch.name}.
              <Button size="small" onClick={() => setBranch(row.branch.id)}>
                Show {row.branch.name}
              </Button>
            </span>
          </Notice>
        </div>
      ))}
      <ErrorNotice error={list.error ?? elsewhere.error ?? step.error} />
      {list.isPending && <Loading />}
      {list.data && rows.length === 0 && (
        <Empty icon={CalendarDays} title={day ? 'Nothing on this day' : 'No reservations yet'}>
          Guests ask for a table on your page. You can also write one down for someone on the phone.
        </Empty>
      )}
      {waiting.length > 0 && (
        <section className="mb-8">
          <h2 className="mb-3 text-lg font-bold">
            Waiting for your answer <Badge tone="warn">{waiting.length}</Badge>
          </h2>
          <ul className="grid gap-3 lg:grid-cols-2">{waiting.map(card)}</ul>
        </section>
      )}
      {[...days].map(([title, found]) => (
        <section key={title} className="mb-8">
          <h2 className="mb-3 flex items-baseline gap-3 text-lg font-bold">
            {title}
            <span className="text-base font-normal text-muted">{guests(found)} guests</span>
          </h2>
          <ul className="grid gap-3 lg:grid-cols-2">{found.map(card)}</ul>
        </section>
      ))}
      {deciding && <DecideDialog {...deciding} refresh={key} onClose={() => setDeciding(null)} />}
      {adding && <AddReservation refresh={key} onClose={() => setAdding(false)} />}
    </>
  )
}

function TableSelect({ value, size }: { value: string | null; size?: number }) {
  const { branch, branchApi, allowed } = useBranch()
  const tables = useQuery({
    queryKey: ['tables', branch.id],
    queryFn: ({ signal }) => apiGet<Schemas['DiningTableList']>(`${branchApi}/tables/`, signal),
    enabled: allowed('table.view'),
  })
  if (!tables.data) return null
  return (
    <Select name="table_id" label="Table" canBeEmpty defaultValue={value ?? ''}>
      <option value="">Decide later</option>
      {tables.data.results.map((table) => (
        <option key={table.id} value={table.id}>
          {table.label}, {table.seats} seats
          {size && table.seats < size ? ' (too small)' : ''}
        </option>
      ))}
    </Select>
  )
}

const DECISION = {
  confirmed: ['Confirm the table', 'Confirm'],
  declined: ['Decline the reservation', 'Decline'],
  cancelled: ['Cancel the reservation', 'Cancel reservation'],
} as const

function DecideDialog({
  row,
  status,
  refresh,
  onClose,
}: {
  row: Reservation
  status: Step
  refresh: string[]
  onClose: () => void
}) {
  const { branchApi } = useBranch()
  const [title, button] = DECISION[status as keyof typeof DECISION]
  const save = useAction(
    (values: Record<string, string>) =>
      apiPost(`${branchApi}/reservations/${row.id}/step/`, {
        status,
        answer: values.answer,
        ...('table_id' in values ? { table_id: values.table_id || null } : {}),
      }),
    { refresh: [refresh], success: 'Reservation updated', onSuccess: onClose },
  )
  return (
    <Dialog title={title} onClose={onClose}>
      <Form onSubmit={save.mutate} error={save.error}>
        <p className="text-muted">
          {row.name}, {row.party_size} people, {formatDateTime(row.starts_at)}
        </p>
        {status === 'confirmed' && <TableSelect value={row.table_id} size={row.party_size} />}
        <Field
          name="answer"
          label="Message to the guest"
          optional
          maxLength={300}
          hint="Guests with an account get it by email."
          errors={fieldErrors(save.error)}
        />
        <Button
          type="submit"
          variant={status === 'confirmed' ? 'primary' : 'danger'}
          busy={save.isPending}
        >
          {button}
        </Button>
      </Form>
    </Dialog>
  )
}

function AddReservation({ refresh, onClose }: { refresh: string[]; onClose: () => void }) {
  const { branch, branchApi } = useBranch()
  const save = useAction(
    ({ starts_at, table_id, ...values }: Record<string, string>) =>
      apiPost(`${branchApi}/reservations/`, {
        ...values,
        table_id: table_id || null,
        starts_at: inZone(starts_at!, branch.timezone),
      }),
    { refresh: [refresh], success: 'Reservation saved', onSuccess: onClose },
  )
  const errors = fieldErrors(save.error)
  return (
    <Dialog title="Write down a reservation" onClose={onClose}>
      <Form onSubmit={save.mutate} error={save.error}>
        <div className="grid gap-5 sm:grid-cols-2">
          <Field name="name" label="Name" maxLength={100} errors={errors} />
          <Field name="phone" label="Phone" type="tel" maxLength={20} errors={errors} />
          <Field
            name="starts_at"
            label="When"
            type="datetime-local"
            defaultValue={`${todayIn(branch.timezone)}T19:00`}
            errors={errors}
          />
          <Field
            name="party_size"
            label="People"
            type="number"
            min={1}
            max={100}
            defaultValue={2}
            errors={errors}
          />
        </div>
        <TableSelect value={null} />
        <Field name="note" label="Note" optional maxLength={300} errors={errors} />
        <Button type="submit" variant="primary" busy={save.isPending}>
          Save
        </Button>
      </Form>
    </Dialog>
  )
}

// --- reviews ------------------------------------------------------------------------------

/**
 * The entry that is open, by its ID in the address. So a notice can lead to it, also when it is
 * not on the first page of the list, and a reload keeps it open.
 */
function useOpened<T extends { id: string }>(name: string, key: string[], path: string, rows: T[]) {
  const [params, setParams] = useSearchParams()
  const id = params.get(name)
  const listed = rows.find((row) => row.id === id)
  const one = useQuery({
    queryKey: [...key, 'one', id],
    queryFn: ({ signal }) => apiGet<{ results: T[] }>(withQuery(path, { id }), signal),
    enabled: !!id && !listed,
  })
  return {
    opened: listed ?? (id ? one.data?.results[0] : undefined),
    error: id && !listed ? one.error : null,
    open: (next: string | null) => setParams(next ? { [name]: next } : {}),
  }
}

type Review = Schemas['Review']

export function ReviewsPage() {
  const { api, id, access } = useRestaurant()
  useLiveBranch()
  const key = ['manage-reviews', id]
  const path = `${api}/reviews/`
  const list = useInfiniteQuery({
    queryKey: key,
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['ReviewPage']>(withQuery(path, { cursor: pageParam }), signal),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
  })
  const rows = list.data?.pages.flatMap((page) => page.results) ?? []
  const { opened, open, error } = useOpened<Review>('review', key, path, rows)
  const several = access.branches.length > 1
  return (
    <>
      <PageHeader
        title="Reviews"
        intro="Only guests who really ate with you can write one. Everyone can read your reply."
      />
      <ErrorNotice error={list.error ?? error} />
      {list.isPending && <Loading />}
      {list.data && rows.length === 0 && <Empty icon={Star} title="No reviews yet" />}
      <ul className="grid gap-4 lg:grid-cols-2">
        {rows.map((review) => (
          <li
            key={review.id}
            className={`flex flex-col rounded-lg border border-line bg-surface p-5 shadow-card ${review.is_hidden ? 'opacity-70' : ''}`}
          >
            <ReviewText review={review} several={several} />
            {review.reply && (
              <p className="mt-3 rounded-md bg-canvas p-3 text-sm whitespace-pre-line">
                <strong>Your reply:</strong> {review.reply}
              </p>
            )}
            <div className="mt-4">
              <Button size="small" onClick={() => open(review.id)}>
                {review.reply ? 'Change the reply' : 'Reply'}
              </Button>
            </div>
          </li>
        ))}
      </ul>
      <More query={list} />
      {opened && (
        <AnswerReview
          key={opened.id}
          review={opened}
          several={several}
          refresh={key}
          onClose={() => open(null)}
        />
      )}
    </>
  )
}

function ReviewText({ review, several }: { review: Review; several: boolean }) {
  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <Stars rating={review.rating} />
        <span className="font-semibold">{review.author}</span>
        <span className="text-sm text-muted">
          {several && `${review.branch.name} · `}
          {formatDate(review.created_at)}
        </span>
        {review.is_hidden && (
          <Badge icon={EyeOff} tone="warn">
            Hidden
          </Badge>
        )}
      </div>
      <p className="mt-3 grow whitespace-pre-line">
        {review.comment || <span className="text-muted">No words, only stars.</span>}
      </p>
    </>
  )
}

function AnswerReview({
  review,
  several,
  refresh,
  onClose,
}: {
  review: Review
  several: boolean
  refresh: string[]
  onClose: () => void
}) {
  const { api, restaurant } = useRestaurant()
  const [hide, setHide] = useState(review.is_hidden)
  const save = useAction(
    (values: Record<string, string>) =>
      // At its own branch, which need not be the one chosen in the menu.
      apiPost(`${api}/branches/${review.branch.id}/reviews/${review.id}/answer/`, {
        reply: values.reply,
        is_hidden: hide,
      }),
    { refresh: [refresh, ['reviews', restaurant.slug]], success: 'Saved', onSuccess: onClose },
  )
  return (
    <Dialog title={`Review by ${review.author}`} onClose={onClose}>
      <div className="mb-5 rounded-md bg-canvas p-4">
        <ReviewText review={review} several={several} />
      </div>
      <Form onSubmit={save.mutate} error={save.error}>
        <Field
          name="reply"
          label="Your reply"
          multiline
          optional
          maxLength={1000}
          defaultValue={review.reply}
          errors={fieldErrors(save.error)}
        />
        <Checkbox
          label="Hide this review"
          hint="For insults and private details. The stars still count, and the audit log keeps it."
          checked={hide}
          onChange={(event) => setHide(event.target.checked)}
        />
        <Button type="submit" variant="primary" busy={save.isPending}>
          Save
        </Button>
      </Form>
    </Dialog>
  )
}

// --- complaints ---------------------------------------------------------------------------

type Complaint = Schemas['Complaint']
const COMPLAINT = {
  open: { label: 'New', tone: 'bad' },
  in_progress: { label: 'Being handled', tone: 'warn' },
  resolved: { label: 'Resolved', tone: 'good' },
} as const

/** Where and when it happened, in one line. */
function aboutVisit({ branch, visit }: Complaint, several: boolean) {
  return [
    several && branch.name,
    visit && (visit.kind === 'pickup' ? 'Pickup' : `Table ${visit.place}`),
    visit && `${formatDateTime(visit.opened_at)}`,
    !!visit?.orders.length &&
      `${visit.orders.length > 1 ? 'Orders' : 'Order'} ${visit.orders.join(', ')}`,
  ]
    .filter(Boolean)
    .join(' · ')
}

export function ComplaintsPage() {
  const { api, id, access } = useRestaurant()
  useLiveBranch()
  const [view, setView] = useState<'open' | 'resolved'>('open')
  const [adding, setAdding] = useState(false)
  const key = ['complaints', id]
  const path = `${api}/complaints/`
  const list = useInfiniteQuery({
    queryKey: [...key, view],
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['ComplaintPage']>(
        withQuery(path, { cursor: pageParam, resolved: String(view === 'resolved') }),
        signal,
      ),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
  })
  const rows = list.data?.pages.flatMap((page) => page.results) ?? []
  const { opened, open, error } = useOpened<Complaint>('complaint', key, path, rows)
  const several = access.branches.length > 1
  return (
    <>
      <PageHeader
        title="Complaints"
        intro="Guests with an account get your answer by email, and find it under My orders."
        actions={
          <Button variant="primary" onClick={() => setAdding(true)}>
            <Plus aria-hidden /> Write one down
          </Button>
        }
      />
      <div className="mb-4">
        <Segments
          label="Which"
          value={view}
          onChange={setView}
          options={[
            ['open', 'To handle'],
            ['resolved', 'Resolved'],
          ]}
        />
      </div>
      <ErrorNotice error={list.error ?? error} />
      {list.isPending && <Loading />}
      {list.data && rows.length === 0 && (
        <Empty
          icon={MessageSquareWarning}
          title={view === 'open' ? 'Nothing to handle' : 'Nothing resolved yet'}
        />
      )}
      <ul className="space-y-3">
        {rows.map((entry) => (
          <li key={entry.id}>
            <button
              type="button"
              onClick={() => open(entry.id)}
              className="w-full rounded-lg border border-line bg-surface p-5 text-left shadow-card transition hover:border-brand/50"
            >
              <span className="flex flex-wrap items-center gap-3">
                <span className="text-lg font-semibold">{entry.person || 'Someone'}</span>
                <span className="mr-auto text-sm text-muted">
                  {formatDateTime(entry.created_at)}
                </span>
                {entry.assigned_to && <span className="text-sm">{entry.assigned_to}</span>}
                <Badge tone={COMPLAINT[entry.status].tone}>{COMPLAINT[entry.status].label}</Badge>
              </span>
              <span className="block text-sm text-muted">{aboutVisit(entry, several)}</span>
              <span className="mt-2 block whitespace-pre-line">{entry.body}</span>
              {entry.resolution && (
                <span className="mt-2 block text-muted">Your answer: {entry.resolution}</span>
              )}
            </button>
          </li>
        ))}
      </ul>
      <More query={list} />
      {adding && <AddComplaint refresh={key} onClose={() => setAdding(false)} />}
      {opened && (
        <HandleComplaint
          key={opened.id}
          complaint={opened}
          several={several}
          refresh={key}
          onClose={() => open(null)}
        />
      )}
    </>
  )
}

function AddComplaint({ refresh, onClose }: { refresh: string[]; onClose: () => void }) {
  const { branch, branchApi } = useBranch()
  const save = useAction(
    (values: Record<string, string>) => apiPost(`${branchApi}/complaints/`, values),
    { refresh: [refresh], success: 'Complaint saved', onSuccess: onClose },
  )
  const errors = fieldErrors(save.error)
  return (
    <Dialog title="Write down a complaint" onClose={onClose}>
      <Form onSubmit={save.mutate} error={save.error}>
        <p className="text-muted">{branch.name}</p>
        <Field name="name" label="Who" optional maxLength={100} errors={errors} />
        <Field name="body" label="What happened" multiline maxLength={2000} errors={errors} />
        <Button type="submit" variant="primary" busy={save.isPending}>
          Save
        </Button>
      </Form>
    </Dialog>
  )
}

function HandleComplaint({
  complaint,
  several,
  refresh,
  onClose,
}: {
  complaint: Complaint
  several: boolean
  refresh: string[]
  onClose: () => void
}) {
  const { api } = useRestaurant()
  const branchId = complaint.branch.id // Not always the one chosen in the menu.
  const colleagues = useQuery({
    queryKey: ['colleagues', branchId],
    queryFn: ({ signal }) =>
      apiGet<Schemas['PersonList']>(`${api}/branches/${branchId}/colleagues/`, signal),
    select: (data) => data.results,
  })
  const save = useAction(
    (values: Record<string, string>) =>
      apiPut(`${api}/branches/${branchId}/complaints/${complaint.id}/`, {
        ...values,
        assigned_to_id: values.assigned_to_id || null,
      }),
    { refresh: [refresh], success: 'Complaint saved', onSuccess: onClose },
  )
  const errors = fieldErrors(save.error)
  return (
    <Dialog title={`Complaint of ${complaint.person || 'someone'}`} onClose={onClose}>
      <Form onSubmit={save.mutate} error={save.error}>
        <div className="rounded-md bg-canvas p-3">
          <p className="text-sm text-muted">{aboutVisit(complaint, several)}</p>
          <p className="whitespace-pre-line">{complaint.body}</p>
        </div>
        {complaint.contact && (
          <p>
            Answer them here, or at{' '}
            <a href={`mailto:${complaint.contact}`} className="text-brand underline">
              {complaint.contact}
            </a>
          </p>
        )}
        <div className="grid gap-5 sm:grid-cols-2">
          <Select name="status" label="Status" defaultValue={complaint.status} errors={errors}>
            {Object.entries(COMPLAINT).map(([value, { label }]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
          {/* Waits for the names, because a list without the right one would change it. */}
          {colleagues.data && (
            <Select
              name="assigned_to_id"
              label="Who handles it"
              canBeEmpty
              defaultValue={complaint.assigned_to_id ?? ''}
              errors={errors}
            >
              <option value="">Nobody yet</option>
              {colleagues.data.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.full_name}
                </option>
              ))}
            </Select>
          )}
        </div>
        <Field
          name="resolution"
          label="Your answer"
          hint={
            complaint.contact
              ? 'The guest gets this by email. Needed to resolve it.'
              : 'What you did about it. Needed to resolve it.'
          }
          multiline
          optional
          maxLength={2000}
          defaultValue={complaint.resolution}
          errors={errors}
        />
        <ErrorNotice error={colleagues.error} />
        <Button type="submit" variant="primary" busy={save.isPending || !colleagues.data}>
          Save
        </Button>
      </Form>
    </Dialog>
  )
}

// --- points -------------------------------------------------------------------------------

export function LoyaltyPage() {
  const { api, id, restaurant } = useRestaurant()
  const key = ['loyalty', id]
  const loyalty = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiGet<Schemas['Loyalty']>(`${api}/loyalty/`, signal),
  })
  return (
    <>
      <PageHeader
        title="Loyalty points"
        intro="Guests with an account earn points when they pay, and use them on a later bill."
      />
      <ErrorNotice error={loyalty.error} />
      {loyalty.isPending && <Loading />}
      {loyalty.data && (
        <LoyaltyView data={loyalty.data} currency={restaurant.currency} refresh={key} />
      )}
    </>
  )
}

function LoyaltyView({
  data,
  currency,
  refresh,
}: {
  data: Schemas['Loyalty']
  currency: string
  refresh: string[]
}) {
  const { api } = useRestaurant()
  const { program, members } = data
  const [active, setActive] = useState(program.is_active ?? false)
  const [rate, setRate] = useState(program.points_per_100)
  const [worth, setWorth] = useState(program.point_value)
  const [adjusting, setAdjusting] = useState<Schemas['LoyaltyMember'] | null>(null)
  const save = useAction(
    (values: Record<string, string>) => apiPut(`${api}/loyalty/`, { ...values, is_active: active }),
    { refresh: [refresh], success: 'Loyalty program saved' },
  )
  const adjust = useAction(
    (values: Record<string, string>) =>
      apiPost(`${api}/loyalty/${adjusting?.customer_id}/adjust/`, values),
    {
      refresh: [refresh],
      success: 'Points changed',
      onSuccess: () => setAdjusting(null),
    },
  )
  const errors = fieldErrors(save.error)
  const back = rate * Number(worth)
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[1fr_1.3fr]">
      <Card>
        <h2 className="mb-4 text-lg font-bold">Rules</h2>
        <Form onSubmit={save.mutate} error={save.error}>
          <Checkbox
            label="The program is running"
            checked={active}
            onChange={(event) => setActive(event.target.checked)}
          />
          <Field
            name="points_per_100"
            label={`Points for every ${formatMoney(100, currency)} spent`}
            type="number"
            min={1}
            max={1000}
            value={rate}
            onChange={(event) => setRate(Number(event.target.value))}
            errors={errors}
          />
          <Field
            name="point_value"
            label={`What one point is worth, in ${currency}`}
            type="number"
            step="0.01"
            min="0.01"
            value={worth}
            onChange={(event) => setWorth(event.target.value)}
            errors={errors}
          />
          <Field
            name="minimum_points"
            label="Points needed before using them"
            type="number"
            min={1}
            defaultValue={program.minimum_points}
            errors={errors}
          />
          <p className="rounded-md bg-brand-soft px-4 py-3">
            A guest who spends {formatMoney(1000, currency)} gets{' '}
            <strong>{formatMoney((back * 10).toFixed(2), currency)}</strong> back for a later visit,
            which is {Number(back.toFixed(2))} %.
          </p>
          <Button type="submit" variant="primary" busy={save.isPending}>
            Save
          </Button>
        </Form>
      </Card>
      {members.length === 0 ? (
        <Empty icon={Gift} title="Nobody has points yet" />
      ) : (
        <Table head={['Guest', 'Points', 'Worth', '']}>
          {members.map((member) => (
            <tr key={member.customer_id}>
              <td className="font-semibold">{member.name}</td>
              <td className="tabular">{member.points.toLocaleString('en-IN')}</td>
              <td className="tabular text-muted">
                {formatMoney((member.points * Number(program.point_value)).toFixed(2), currency)}
              </td>
              <td className="text-right">
                <Button size="small" onClick={() => setAdjusting(member)}>
                  Adjust
                </Button>
              </td>
            </tr>
          ))}
        </Table>
      )}
      {adjusting && (
        <Dialog title={`Points of ${adjusting.name}`} onClose={() => setAdjusting(null)}>
          <Form onSubmit={adjust.mutate} error={adjust.error}>
            <Field
              name="points"
              label="Give points, or take them with a minus"
              type="number"
              errors={fieldErrors(adjust.error)}
            />
            <Field name="note" label="Why" maxLength={200} errors={fieldErrors(adjust.error)} />
            <Button type="submit" variant="primary" busy={adjust.isPending}>
              Save
            </Button>
          </Form>
        </Dialog>
      )}
    </div>
  )
}
