import { useQuery } from '@tanstack/react-query'
import { CalendarPlus, Clock, Mail, MapPin, Phone, QrCode, ShoppingBag } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useNavigate, useParams } from 'react-router'

import { ApiError, apiGet, apiPost, type Schemas } from '../../api/client'
import { DishSheet, type Offer } from '../../components/DishSheet'
import { Field, Form, fieldErrors } from '../../components/form'
import {
  Badge,
  Button,
  ButtonLink,
  Dialog,
  ErrorNotice,
  Loading,
  Notice,
  Segments,
} from '../../components/ui'
import { usePageTitle } from '../../hooks/usePageTitle'
import { useAction } from '../../lib/action'
import { Picture, cuisineLabel } from '../../lib/brand'
import { DAYS, dayText, isOpen, type Hours } from '../../lib/hours'
import { useMe } from '../../lib/session'
import { Themed } from '../../lib/theme'
import { useStoreVisit, useVisit, type Visit } from '../../lib/visit'
import { ChatWindow, ReserveDialog } from './CarePages'
import { useBranchChoice } from './MenuPages'
import { SiteSections } from './SiteSections'

type Restaurant = Schemas['PublicRestaurant']
type Branch = Schemas['PublicBranch']

export function usePublicRestaurant(slug: string) {
  return useQuery({
    queryKey: ['public', slug],
    queryFn: ({ signal }) => apiGet<Restaurant>(`/public/${slug}/`, signal),
    staleTime: 60_000,
    // Someone who publishes a change and goes back to the page must see it, however soon.
    refetchOnWindowFocus: 'always',
  })
}

/** Loads the restaurant of a guest page, and explains when there is none. */
export function WithRestaurant({ children }: { children: (restaurant: Restaurant) => ReactNode }) {
  const { slug = '' } = useParams()
  const restaurant = usePublicRestaurant(slug)
  if (restaurant.data) {
    return <Themed theme={restaurant.data.site}>{children(restaurant.data)}</Themed>
  }
  const missing = restaurant.error instanceof ApiError && restaurant.error.status === 404
  return (
    <main className="mx-auto max-w-xl px-5 py-16">
      {missing && (
        <>
          <h1 className="text-3xl font-bold">This restaurant is not here</h1>
          <p className="mt-3">The address may be wrong, or the restaurant has closed its page.</p>
          <ButtonLink to="/restaurants" variant="accent" className="mt-6">
            Find another place
          </ButtonLink>
        </>
      )}
      {!missing && restaurant.error && (
        <ErrorNotice error={restaurant.error} retry={() => void restaurant.refetch()} />
      )}
      {restaurant.isPending && <Loading />}
    </main>
  )
}

export function RestaurantPage() {
  return (
    <WithRestaurant>
      {(restaurant) => <RestaurantView key={restaurant.slug} restaurant={restaurant} />}
    </WithRestaurant>
  )
}

/** The page of a restaurant. The preview in the website editor shows it without its chat. */
export function RestaurantView({
  restaurant,
  preview,
}: {
  restaurant: Restaurant
  preview?: boolean
}) {
  const Frame = preview ? 'div' : 'main'
  usePageTitle(preview ? 'Website' : restaurant.name)
  const [branch, setBranch] = useBranchChoice(restaurant.branches)
  const [dish, setDish] = useState<Offer | null>(null)
  const [pickup, setPickup] = useState(false)
  const [reserving, setReserving] = useState(false)
  const visit = useVisit(restaurant.slug)
  const hours = (branch?.opening_hours ?? {}) as Hours
  const open = !!branch && isOpen(hours, branch.timezone)
  const canOrder = !!branch?.accepts_pickup && open
  const reservable =
    restaurant.takes_reservations &&
    !!branch &&
    Object.values(hours).some((spans) => spans.length > 0)

  const order = visit.data ? (
    <ButtonLink to={`/r/${restaurant.slug}/visit`} variant="accent" size="large">
      <ShoppingBag aria-hidden /> Continue your order
    </ButtonLink>
  ) : canOrder ? (
    <Button variant="accent" size="large" onClick={() => setPickup(true)}>
      <ShoppingBag aria-hidden /> Order for pickup
    </Button>
  ) : null

  return (
    <Frame>
      <div className="@container relative h-52 overflow-hidden sm:h-72">
        <Picture src={restaurant.cover_image} name={restaurant.name} eager className="size-full" />
        <div className="absolute inset-0 bg-linear-to-t from-deep/80 via-deep/15 to-transparent" />
      </div>
      <div className="mx-auto max-w-6xl px-4 sm:px-6">
        <div className="relative -mt-16 rounded-xl border border-line bg-surface p-5 shadow-raised sm:p-7">
          <div className="flex flex-wrap items-start gap-5">
            {restaurant.logo && (
              <img
                src={restaurant.logo}
                alt=""
                className="size-20 rounded-xl border border-line bg-white object-contain"
              />
            )}
            <div className="min-w-0 grow">
              <h1 className="text-3xl leading-tight font-extrabold tracking-tight sm:text-4xl">
                {restaurant.name}
              </h1>
              <p className="mt-1 text-muted">
                {[restaurant.cuisines.map(cuisineLabel).join(', '), restaurant.city]
                  .filter(Boolean)
                  .join(' · ')}
              </p>
              {restaurant.profile.description && (
                <p className="mt-3 max-w-prose whitespace-pre-line">
                  {restaurant.profile.description}
                </p>
              )}
            </div>
            <div className="flex flex-wrap gap-3">
              {order}
              {reservable && (
                <Button size="large" onClick={() => setReserving(true)}>
                  <CalendarPlus aria-hidden /> Reserve a table
                </Button>
              )}
            </div>
          </div>
          {restaurant.branches.length > 1 && branch && (
            <div className="mt-5">
              <Segments
                label="Branch"
                value={branch.id}
                onChange={setBranch}
                options={restaurant.branches.map((entry) => [entry.id, entry.name] as const)}
              />
            </div>
          )}
          {branch && <BranchFacts branch={branch} profile={restaurant.profile} open={open} />}
        </div>
        {!branch && (
          <div className="mt-8">
            <Notice>This restaurant has no open branch at the moment.</Notice>
          </div>
        )}
        {branch && (
          <div className="mt-4">
            {!order && (
              <p className="flex items-center gap-2 py-3 text-muted">
                <QrCode className="size-5" aria-hidden />
                To order here, scan the code on your table.
              </p>
            )}
            <SiteSections
              sections={restaurant.site.sections}
              restaurant={restaurant}
              branch={branch}
              onPick={setDish}
              onReserve={reservable ? () => setReserving(true) : undefined}
            />
          </div>
        )}
      </div>
      {dish && (
        <DishSheet
          offer={dish}
          currency={restaurant.currency}
          onClose={() => setDish(null)}
          footer={
            order ?? (
              <p className="text-muted">
                {branch?.accepts_pickup
                  ? 'The restaurant is closed now. You can order when it opens.'
                  : 'Scan the code on your table to order this.'}
              </p>
            )
          }
        />
      )}
      {branch && !preview && (
        <ChatWindow slug={restaurant.slug} name={restaurant.name} branchId={branch.id} />
      )}
      {reserving && branch && (
        <ReserveDialog
          slug={restaurant.slug}
          name={restaurant.name}
          branch={branch}
          onClose={() => setReserving(false)}
        />
      )}
      {pickup && branch && (
        <PickupDialog restaurant={restaurant} branch={branch} onClose={() => setPickup(false)} />
      )}
    </Frame>
  )
}

function BranchFacts({
  branch,
  profile,
  open,
}: {
  branch: Branch
  profile: Schemas['PublicProfile']
  open: boolean
}) {
  const hours = branch.opening_hours as Hours
  const known = Object.values(hours).some((spans) => spans.length > 0)
  const phone = branch.phone || profile.phone
  return (
    <div className="mt-5 flex flex-wrap items-start gap-x-8 gap-y-3 border-t border-line pt-5">
      {known && (
        <details className="group">
          <summary className="flex list-none items-center gap-2">
            <Clock className="size-5 text-brand" aria-hidden />
            <Badge tone={open ? 'good' : 'neutral'}>{open ? 'Open now' : 'Closed now'}</Badge>
            <span className="text-sm text-brand underline">All hours</span>
          </summary>
          <dl className="mt-3 w-64 text-sm">
            {DAYS.map(([day, label]) => (
              <div key={day} className="flex justify-between gap-4 py-0.5">
                <dt>{label}</dt>
                <dd className="tabular text-muted">{dayText(hours, day)}</dd>
              </div>
            ))}
          </dl>
        </details>
      )}
      {branch.address && (
        <p className="flex gap-2">
          <MapPin className="size-5 shrink-0 text-brand" aria-hidden />
          <span className="whitespace-pre-line">{branch.address}</span>
        </p>
      )}
      {phone && (
        <a
          href={`tel:${phone.replace(/[^+\d]/g, '')}`}
          className="flex gap-2 hover:text-brand hover:underline"
        >
          <Phone className="size-5 text-brand" aria-hidden />
          {phone}
        </a>
      )}
      {profile.email && (
        <a href={`mailto:${profile.email}`} className="flex gap-2 hover:text-brand hover:underline">
          <Mail className="size-5 text-brand" aria-hidden />
          {profile.email}
        </a>
      )}
    </div>
  )
}

function PickupDialog({
  restaurant,
  branch,
  onClose,
}: {
  restaurant: Restaurant
  branch: Branch
  onClose: () => void
}) {
  const me = useMe()
  const navigate = useNavigate()
  const store = useStoreVisit(restaurant.slug)
  const start = useAction(
    (values: Record<string, string>) =>
      apiPost<Visit>(`/public/${restaurant.slug}/pickup/`, {
        branch_id: branch.id,
        name: values.name,
        phone: values.phone,
      }),
    {
      onSuccess: (visit) => {
        store(visit)
        void navigate(`/r/${restaurant.slug}/visit`)
      },
    },
  )
  const errors = fieldErrors(start.error)
  const next = `/r/${restaurant.slug}?branch=${branch.id}`
  return (
    <Dialog title={`Pick up at ${branch.name}`} onClose={onClose}>
      {me.isPending && <Loading />}
      {me.data === null && (
        <>
          <p>
            Sign in first, so the restaurant knows who the order is for. It takes a minute, and your
            orders stay in one place.
          </p>
          <div className="mt-5 flex flex-wrap gap-3">
            <ButtonLink to={`/login?next=${encodeURIComponent(next)}`} variant="accent">
              Sign in
            </ButtonLink>
            <ButtonLink to="/register">Create an account</ButtonLink>
          </div>
        </>
      )}
      {me.data && (
        <Form onSubmit={start.mutate} error={start.error}>
          <p className="text-muted">{branch.address}</p>
          <Field
            name="name"
            label="Name for the order"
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
            hint="Only for this order, in case the restaurant has a question."
            errors={errors}
          />
          <Button type="submit" variant="accent" size="large" busy={start.isPending}>
            Choose dishes
          </Button>
        </Form>
      )}
    </Dialog>
  )
}
