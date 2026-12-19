import { useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarCheck, MessageCircle, X } from 'lucide-react'
import { useCallback, useEffect, useId, useState } from 'react'
import { Link, useLocation } from 'react-router'

import { apiGet, apiPost, withQuery, type Schemas } from '../../api/client'
import { Field, Form, Select, fieldErrors } from '../../components/form'
import { StarInput, Stars } from '../../components/Stars'
import { Bubbles, Composer } from '../../components/Talk'
import { Button, ButtonLink, Dialog, ErrorNotice, Loading, More } from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatDate } from '../../lib/format'
import { inZone, slotsOn, todayIn, type Hours } from '../../lib/hours'
import { useLive } from '../../lib/live'
import { useMe } from '../../lib/session'

type Branch = Schemas['PublicBranch']
type Chat = Schemas['Chat']

// --- reserving ----------------------------------------------------------------------------

export function ReserveDialog({
  slug,
  name,
  branch,
  onClose,
}: {
  slug: string
  name: string
  branch: Branch
  onClose: () => void
}) {
  const me = useMe()
  const { pathname, search } = useLocation()
  const [day, setDay] = useState(() => todayIn(branch.timezone))
  const reserve = useAction(
    ({ time, ...values }: Record<string, string>) =>
      apiPost<Schemas['OwnReservation']>(`/public/${slug}/reservations/`, {
        ...values,
        branch_id: branch.id,
        starts_at: inZone(`${day}T${time}`, branch.timezone),
      }),
    { refresh: [['own-places']] },
  )
  const errors = fieldErrors(reserve.error)
  const slots = slotsOn(branch.opening_hours as Hours, day, branch.timezone)
  return (
    <Dialog title={`Reserve a table at ${name}`} onClose={onClose}>
      {me.isPending && <Loading />}
      {me.data === null && (
        <>
          <p>Sign in first, so you get the restaurant&apos;s answer and can change your mind.</p>
          <div className="mt-5 flex flex-wrap gap-3">
            <ButtonLink
              to={`/login?next=${encodeURIComponent(pathname + search)}`}
              variant="accent"
            >
              Sign in
            </ButtonLink>
            <ButtonLink to="/register">Create an account</ButtonLink>
          </div>
        </>
      )}
      {reserve.data && (
        <div className="text-center">
          <span className="mx-auto grid size-14 place-items-center rounded-full bg-good-soft text-good">
            <CalendarCheck className="size-7" aria-hidden />
          </span>
          <p className="mt-4 font-display text-xl font-bold">Your request is on its way</p>
          <p className="mt-2 text-muted">
            {name} will confirm it by email. The table is yours once they do.
          </p>
          <ButtonLink to="/my-orders" variant="primary" className="mt-5">
            See my reservations
          </ButtonLink>
        </div>
      )}
      {me.data && !reserve.data && (
        <Form onSubmit={reserve.mutate} error={reserve.error}>
          <p className="text-muted">{branch.name}. Times are the restaurant&apos;s own.</p>
          <div className="grid grid-cols-2 gap-4">
            <Field
              name="day"
              label="Day"
              type="date"
              min={todayIn(branch.timezone)}
              value={day}
              onChange={(event) => setDay(event.target.value)}
            />
            <Select key={day} name="time" label="Time" errors={{ time: errors.starts_at ?? [] }}>
              {slots.length === 0 && <option value="">Closed that day</option>}
              {slots.map((slot) => (
                <option key={slot}>{slot}</option>
              ))}
            </Select>
          </div>
          <Field
            name="party_size"
            label="How many people"
            type="number"
            min={1}
            max={30}
            defaultValue={2}
            errors={errors}
          />
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              name="name"
              label="Name"
              autoComplete="name"
              maxLength={100}
              defaultValue={me.data.full_name}
              errors={errors}
            />
            <Field
              name="phone"
              label="Phone"
              type="tel"
              autoComplete="tel"
              maxLength={20}
              errors={errors}
            />
          </div>
          <Field
            name="note"
            label="Anything we should know"
            placeholder="A high chair, a birthday, a quiet corner…"
            optional
            maxLength={300}
            errors={errors}
          />
          <Button
            type="submit"
            variant="accent"
            size="large"
            className="w-full"
            busy={reserve.isPending}
            disabled={slots.length === 0}
          >
            Ask for this table
          </Button>
        </Form>
      )}
    </Dialog>
  )
}

// --- after a visit ------------------------------------------------------------------------

interface VisitProps {
  slug: string
  visitId: string
  restaurant: string
  onClose: () => void
}

export function ReviewDialog({
  slug,
  visitId,
  restaurant,
  before,
  onClose,
}: VisitProps & { before?: Schemas['OwnReview'] }) {
  const [rating, setRating] = useState(before?.rating ?? 0)
  const send = useAction(
    (values: Record<string, string>) =>
      apiPost(`/public/${slug}/visits/${visitId}/review/`, {
        rating,
        comment: values.comment,
      }),
    {
      refresh: [['own-places'], ['reviews', slug]],
      success: 'Thank you for your review!',
      onSuccess: onClose,
    },
  )
  return (
    <Dialog title={`How was ${restaurant}?`} onClose={onClose}>
      <Form onSubmit={send.mutate} error={send.error}>
        <StarInput value={rating} onChange={setRating} />
        <Field
          name="comment"
          label="What did you like, or not?"
          defaultValue={before?.comment}
          multiline
          optional
          maxLength={1000}
          hint="Everyone can read this, together with your first name."
          errors={fieldErrors(send.error)}
        />
        <Button type="submit" variant="accent" size="large" busy={send.isPending}>
          {before ? 'Save your review' : 'Send review'}
        </Button>
      </Form>
    </Dialog>
  )
}

export function ComplaintDialog({ slug, visitId, restaurant, onClose }: VisitProps) {
  const send = useAction(
    (values: Record<string, string>) =>
      apiPost(`/public/${slug}/visits/${visitId}/complaint/`, values),
    {
      refresh: [['own-places']],
      success: 'The restaurant has your message',
      onSuccess: onClose,
    },
  )
  return (
    <Dialog title="Something went wrong?" onClose={onClose}>
      <Form onSubmit={send.mutate} error={send.error}>
        <p className="text-muted">
          Only {restaurant} reads this, with your name and email so they can answer you.
        </p>
        <Field
          name="body"
          label="What happened"
          multiline
          maxLength={2000}
          errors={fieldErrors(send.error)}
        />
        <Button type="submit" variant="primary" busy={send.isPending}>
          Send to the restaurant
        </Button>
      </Form>
    </Dialog>
  )
}

/** What guests wrote, about every branch. Says so when there is nothing yet. */
export function ReviewList({
  slug,
  title,
  several,
}: {
  slug: string
  title?: string
  /** Whether to name the branch of each review. */
  several?: boolean
}) {
  const list = useInfiniteQuery({
    queryKey: ['reviews', slug],
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['ReviewPage']>(
        withQuery(`/public/${slug}/reviews/`, {
          cursor: pageParam,
          limit: '6',
        }),
        signal,
      ),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
  })
  const heading = useId()
  const rows = list.data?.pages.flatMap((page) => page.results) ?? []
  return (
    <section className="mt-14" aria-labelledby={heading}>
      <h2 id={heading} className="mb-5 text-2xl font-bold tracking-tight">
        {title || 'What guests say'}
      </h2>
      <ErrorNotice error={list.error} retry={() => void list.refetch()} />
      {list.isPending && <Loading />}
      {list.data && rows.length === 0 && (
        <p className="rounded-xl border border-line bg-surface p-6 text-center text-muted shadow-card">
          No reviews yet. After a visit, guests can write one under{' '}
          <Link to="/my-orders" className="text-brand underline">
            My orders
          </Link>
          .
        </p>
      )}
      <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {rows.map((review) => (
          <li
            key={review.id}
            className="flex flex-col rounded-xl border border-line bg-surface p-5 shadow-card"
          >
            <div className="flex items-center justify-between gap-3">
              <Stars rating={review.rating} />
              <span className="text-sm text-muted">{formatDate(review.created_at)}</span>
            </div>
            {review.comment && <p className="mt-3 whitespace-pre-line">{review.comment}</p>}
            <p className="mt-2 text-sm font-semibold">
              {review.author}
              {several && <span className="font-normal text-muted">, {review.branch.name}</span>}
            </p>
            {review.reply && (
              <div className="mt-4 rounded-lg bg-canvas p-3 text-sm">
                <p className="font-semibold">The restaurant answers</p>
                <p className="mt-1 whitespace-pre-line text-muted">{review.reply}</p>
              </div>
            )}
          </li>
        ))}
      </ul>
      <More query={list} />
    </section>
  )
}

// --- the chat -----------------------------------------------------------------------------

const QUICK = ['When are you open?', 'What is on the menu?', 'Can I reserve a table?']

/** A button in the corner that opens a conversation with the chatbot, and then a person. */
export function ChatWindow({
  slug,
  name,
  branchId,
}: {
  slug: string
  name: string
  branchId: string
}) {
  const [open, setOpen] = useState(false)
  // The last message somebody saw in the open window, to notice an answer that came later.
  const seenKey = `chat-seen:${slug}`
  const [seen, setSeen] = useState(() => localStorage.getItem(seenKey))
  const client = useQueryClient()
  const key = ['chat', slug]
  const path = `/public/${slug}/chat/`
  const chat = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiGet<Chat>(path, signal),
    // The socket below says when there is something new. This is the safety net. Also while the
    // chatbot answers, because someone from the team can take over at any moment.
    refetchInterval: ({ state }) =>
      state.data?.messages.length && !state.data.is_closed ? (open ? 8000 : 20_000) : false,
  })
  const first = chat.data?.messages[0]?.id
  const refresh = useCallback(
    () => void client.invalidateQueries({ queryKey: ['chat', slug] }),
    [client, slug],
  )
  // A new conversation has another secret in its cookie, so it needs another connection.
  useLive(
    first && !chat.data?.is_closed ? `/ws/public/${slug}/chat/?from=${first}` : null,
    refresh,
  )
  const last = chat.data?.messages.at(-1)
  useEffect(() => {
    if (open && last) localStorage.setItem(seenKey, last.id)
  }, [open, last, seenKey])
  const store = (data: Chat) => client.setQueryData(key, data)
  const write = useAction((body: string) => apiPost<Chat>(path, { body, branch_id: branchId }), {
    onSuccess: store,
  })
  const person = useAction(() => apiPost<Chat>(`${path}person/`), {
    onSuccess: store,
  })
  const data = chat.data
  if (!data?.is_enabled) return null
  const talking = data.messages.length > 0 && !data.is_closed
  const answered = last?.sender === 'staff' && last.id !== seen

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="no-print fixed right-4 bottom-4 z-20 inline-flex min-h-14 items-center gap-2 rounded-full bg-deep px-5 font-semibold text-white shadow-raised transition hover:-translate-y-0.5 sm:right-6 sm:bottom-6"
      >
        <MessageCircle className="size-6 text-accent" aria-hidden />
        {answered ? 'New answer' : talking ? 'Your conversation' : 'Ask us'}
        {answered && <span className="size-2.5 animate-ring rounded-full bg-accent" aria-hidden />}
      </button>
    )
  }
  return (
    <section
      aria-label={`Chat with ${name}`}
      className="no-print fixed inset-x-0 bottom-0 z-40 flex h-[min(36rem,85dvh)] animate-sheet flex-col overflow-hidden rounded-t-xl bg-canvas shadow-raised ring-1 ring-line sm:inset-x-auto sm:right-6 sm:bottom-6 sm:w-96 sm:animate-rise sm:rounded-xl"
    >
      <header className="flex items-center gap-3 bg-deep px-4 py-3 text-white">
        <div className="min-w-0 grow">
          <p className="truncate font-display text-lg leading-tight font-bold">{name}</p>
          <p className="text-sm text-white/70">
            {data.is_closed
              ? 'This conversation has ended'
              : data.with_person
                ? `You are talking to ${data.with_person}`
                : data.handler === 'waiting'
                  ? 'Waiting for someone from the team'
                  : 'Our chatbot answers at once'}
          </p>
        </div>
        <button
          type="button"
          aria-label="Close the chat"
          onClick={() => {
            setSeen(last?.id ?? null)
            setOpen(false)
          }}
          className="grid size-10 place-items-center rounded-full hover:bg-white/10"
        >
          <X className="size-5" aria-hidden />
        </button>
      </header>
      <Bubbles
        className="grow"
        messages={data.messages.map((message) => ({
          ...message,
          mine: message.sender === 'customer',
          author: message.sender === 'staff' ? message.author : null,
        }))}
        empty={
          <li className="max-w-[85%] self-start rounded-xl rounded-bl-sm border border-line bg-surface px-3.5 py-2">
            {data.welcome}
          </li>
        }
      />
      {data.messages.length < 3 && (
        <div className="flex flex-wrap gap-2 px-4 pb-3">
          {QUICK.map((question) => (
            <button
              key={question}
              type="button"
              disabled={write.isPending}
              onClick={() => write.mutate(question)}
              className="rounded-full border border-brand/40 bg-surface px-3 py-1.5 text-sm font-medium text-brand transition hover:bg-brand-soft"
            >
              {question}
            </button>
          ))}
        </div>
      )}
      {data.handler === 'bot' && !data.is_closed && (
        <div className="px-4 pb-3 text-center">
          <Button size="small" busy={person.isPending} onClick={() => person.mutate()}>
            Talk to a person
          </Button>
          <ErrorNotice error={person.error} />
        </div>
      )}
      <Composer
        label={data.is_closed ? 'Begin a new conversation' : 'Write a message'}
        onSend={write.mutateAsync}
        busy={write.isPending}
        error={write.error}
      />
    </section>
  )
}
