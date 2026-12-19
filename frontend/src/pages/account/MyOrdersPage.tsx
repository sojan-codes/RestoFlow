import { useQuery } from '@tanstack/react-query'
import { CalendarDays, Gift, MapPin, ShoppingBag, Star, Utensils } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'

import { apiGet, apiPost, type Schemas } from '../../api/client'
import {
  Badge,
  Button,
  ButtonLink,
  Empty,
  ErrorNotice,
  Loading,
  PageHeader,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatDateTime, formatMoney } from '../../lib/format'
import { useOwnPlaces } from '../../lib/session'
import { Stars } from '../../components/Stars'
import { ComplaintDialog, ReviewDialog } from '../guest/CarePages'
import { SignedIn } from './SignIn'

export function MyOrdersPage() {
  return (
    <SignedIn>
      {() => (
        <main className="mx-auto max-w-3xl px-4 py-10 sm:px-6">
          <PageHeader
            title="My orders"
            intro="Your visits, reservations and points at every restaurant."
          />
          <Points />
          <Reservations />
          <Complaints />
          <Visits />
        </main>
      )}
    </SignedIn>
  )
}

const RESERVATION = {
  requested: { label: 'Waiting for an answer', tone: 'warn' },
  confirmed: { label: 'Confirmed', tone: 'good' },
  seated: { label: 'You were there', tone: 'neutral' },
  declined: { label: 'Not possible', tone: 'bad' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
  no_show: { label: 'Missed', tone: 'neutral' },
} as const

function Points() {
  const places = useOwnPlaces().data?.filter((place) => place.point_value && place.points > 0)
  if (!places?.length) return null
  return (
    <section className="mb-8" aria-label="Your points">
      <ul className="grid gap-3 sm:grid-cols-2">
        {places.map((place) => (
          <li
            key={place.slug}
            className="flex items-center gap-4 rounded-xl bg-deep p-5 text-white shadow-card"
          >
            <span className="grid size-12 shrink-0 place-items-center rounded-full bg-accent text-[#2a1c00]">
              <Gift className="size-6" aria-hidden />
            </span>
            <div>
              <p className="font-display text-2xl leading-tight font-bold">
                {place.points.toLocaleString('en-IN')} points
              </p>
              <p className="text-white/75">
                {formatMoney((place.points * Number(place.point_value)).toFixed(2), place.currency)}{' '}
                at{' '}
                <Link to={`/r/${place.slug}`} className="underline">
                  {place.restaurant}
                </Link>
              </p>
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Reservations() {
  const [now] = useState(() => Date.now())
  const cancel = useAction(
    ({ slug, id }: { slug: string; id: string }) =>
      apiPost(`/public/${slug}/reservations/${id}/cancel/`),
    { refresh: [['own-places']], success: 'Your reservation is cancelled' },
  )
  const rows = useOwnPlaces()
    .data?.flatMap((place) => place.reservations)
    .filter((row) => new Date(row.starts_at).getTime() > now - 6 * 3600_000)
    .sort((a, b) => a.starts_at.localeCompare(b.starts_at))
  if (!rows?.length) return null
  return (
    <section className="mb-10">
      <h2 className="mb-3 text-xl font-bold">Reservations</h2>
      <ErrorNotice error={cancel.error} />
      <ul className="space-y-3">
        {rows.map((row) => {
          const { label, tone } = RESERVATION[row.status]
          return (
            <li
              key={row.id}
              className="flex flex-wrap items-center gap-4 rounded-xl border border-line bg-surface p-5 shadow-card"
            >
              <CalendarDays className="size-6 text-brand" aria-hidden />
              <div className="mr-auto">
                <p className="font-semibold">
                  {formatDateTime(row.starts_at, row.timezone)}, {row.party_size} people
                </p>
                <p className="text-muted">
                  <Link to={`/r/${row.slug}`} className="hover:underline">
                    {row.restaurant}
                  </Link>
                  , {row.branch}
                </p>
                {row.answer && <p className="mt-1">“{row.answer}”</p>}
              </div>
              <Badge tone={tone}>{label}</Badge>
              {(row.status === 'requested' || row.status === 'confirmed') && (
                <Button
                  size="small"
                  busy={cancel.isPending}
                  onClick={() => cancel.mutate({ slug: row.slug, id: row.id })}
                >
                  Cancel
                </Button>
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}

const COMPLAINT = {
  open: { label: 'Sent', tone: 'info' },
  in_progress: { label: 'They are looking into it', tone: 'warn' },
  resolved: { label: 'Resolved', tone: 'good' },
} as const

function Complaints() {
  const rows = useOwnPlaces().data?.flatMap((place) =>
    place.complaints.map((row) => ({ ...row, restaurant: place.restaurant })),
  )
  if (!rows?.length) return null
  return (
    <section className="mb-10">
      <h2 className="mb-3 text-xl font-bold">What you wrote to restaurants</h2>
      <ul className="space-y-3">
        {rows.map((row) => (
          <li key={row.id} className="rounded-xl border border-line bg-surface p-5 shadow-card">
            <p className="flex flex-wrap items-center justify-between gap-2">
              <span>
                <span className="font-semibold">{row.restaurant}</span>{' '}
                <span className="text-sm text-muted">{formatDateTime(row.created_at)}</span>
              </span>
              <Badge tone={COMPLAINT[row.status].tone}>{COMPLAINT[row.status].label}</Badge>
            </p>
            <p className="mt-2 whitespace-pre-line text-muted">{row.body}</p>
            {row.resolution && (
              <div className="mt-3 rounded-lg bg-canvas p-3">
                <p className="text-sm font-semibold">{row.restaurant} answers</p>
                <p className="mt-1 whitespace-pre-line">{row.resolution}</p>
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

function Visits() {
  const places = useOwnPlaces()
  const [writing, setWriting] = useState<{
    what: 'review' | 'complaint'
    visit: Schemas['OwnVisit']
  } | null>(null)
  const visits = useQuery({
    queryKey: ['own-visits'],
    queryFn: ({ signal }) => apiGet<Schemas['OwnVisitList']>('/account/visits/', signal),
    select: (data) => data.results,
  })
  if (visits.isPending) return <Loading />
  if (!visits.data) return <ErrorNotice error={visits.error} retry={() => void visits.refetch()} />
  if (visits.data.length === 0) {
    return (
      <Empty icon={ShoppingBag} title="No orders yet">
        <p>Orders you make while signed in show up here.</p>
        <ButtonLink to="/restaurants" variant="accent" className="mt-5">
          Find something to eat
        </ButtonLink>
      </Empty>
    )
  }
  const reviews = places.data?.flatMap((place) => place.reviews)
  const written = reviews?.find((review) => review.visit_id === writing?.visit.id)
  const served = (visit: Schemas['OwnVisit']) =>
    visit.orders.some((order) => order.status === 'served' || order.status === 'completed')
  return (
    <>
      <h2 className="mb-3 text-xl font-bold">Visits</h2>
      <ul className="space-y-4">
        {visits.data.map((visit) => (
          <li key={visit.id} className="rounded-xl border border-line bg-surface p-5 shadow-card">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <Link
                  to={`/r/${visit.slug}`}
                  className="font-display text-xl font-bold hover:text-brand hover:underline"
                >
                  {visit.restaurant}
                </Link>
                <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
                  <span className="inline-flex items-center gap-1">
                    <MapPin className="size-4" aria-hidden /> {visit.branch}
                  </span>
                  <span>{formatDateTime(visit.opened_at)}</span>
                </p>
              </div>
              <Badge
                tone={visit.is_open ? 'good' : 'neutral'}
                icon={visit.kind === 'pickup' ? ShoppingBag : Utensils}
              >
                {visit.kind === 'pickup' ? 'Pickup' : 'At the table'}
              </Badge>
            </div>
            <ul className="mt-4 border-t border-line pt-3">
              {visit.orders
                .flatMap((order) => order.items)
                .filter((item) => item.status !== 'cancelled')
                .map((item) => (
                  <li key={item.id} className="flex justify-between gap-4 py-0.5">
                    <span>
                      {item.quantity} × {item.name}
                    </span>
                    <span className="tabular text-muted">
                      {formatMoney(item.total, visit.currency)}
                    </span>
                  </li>
                ))}
            </ul>
            <div className="mt-3 flex items-center justify-between border-t border-line pt-3">
              <span className="tabular font-bold">{formatMoney(visit.total, visit.currency)}</span>
              <span className="flex flex-wrap gap-2">
                {visit.receipts.map((token, index) => (
                  <ButtonLink key={token} to={`/r/${visit.slug}/receipt/${token}`} size="small">
                    Receipt {visit.receipts.length > 1 && index + 1}
                  </ButtonLink>
                ))}
                {visit.is_open && (
                  <ButtonLink to={`/r/${visit.slug}/visit`} size="small" variant="accent">
                    Follow this order
                  </ButtonLink>
                )}
              </span>
            </div>
            <OwnReview review={reviews?.find((review) => review.visit_id === visit.id)} />
            {reviews && (
              <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3">
                {served(visit) && (
                  <Button
                    size="small"
                    variant={
                      reviews.some((review) => review.visit_id === visit.id) ? 'secondary' : 'primary'
                    }
                    onClick={() => setWriting({ what: 'review', visit })}
                  >
                    <Star aria-hidden />{' '}
                    {reviews.some((review) => review.visit_id === visit.id)
                      ? 'Change your review'
                      : 'Write a review'}
                  </Button>
                )}
                <Button
                  size="small"
                  variant="quiet"
                  onClick={() => setWriting({ what: 'complaint', visit })}
                >
                  Something went wrong
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {writing?.what === 'review' && (
        <ReviewDialog
          slug={writing.visit.slug}
          visitId={writing.visit.id}
          restaurant={writing.visit.restaurant}
          before={written}
          onClose={() => setWriting(null)}
        />
      )}
      {writing?.what === 'complaint' && (
        <ComplaintDialog
          slug={writing.visit.slug}
          visitId={writing.visit.id}
          restaurant={writing.visit.restaurant}
          onClose={() => setWriting(null)}
        />
      )}
    </>
  )
}

function OwnReview({ review }: { review?: Schemas['OwnReview'] }) {
  if (!review) return null
  return (
    <div className="mt-3 border-t border-line pt-3" role="group" aria-label="Your review">
      <p className="flex flex-wrap items-center gap-2">
        <Stars rating={review.rating} />
        {review.is_hidden && <Badge tone="warn">The restaurant does not show it</Badge>}
      </p>
      {review.comment && <p className="mt-1 whitespace-pre-line">{review.comment}</p>}
      {review.reply && (
        <div className="mt-2 rounded-lg bg-canvas p-3 text-sm">
          <p className="font-semibold">The restaurant answers</p>
          <p className="mt-1 whitespace-pre-line text-muted">{review.reply}</p>
        </div>
      )}
    </div>
  )
}
