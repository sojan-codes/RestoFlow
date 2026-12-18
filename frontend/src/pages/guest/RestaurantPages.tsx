import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { useDeferredValue, useState, type ReactNode } from 'react'
import { Link, useParams } from 'react-router'

import { ApiError, apiGet, withQuery, type Schemas } from '../../api/client'
import {
  Badge,
  ButtonLink,
  Empty,
  ErrorNotice,
  Loading,
  More,
} from '../../components/ui'
import { DAYS, dayText, isOpen, type Hours } from '../../lib/hours'

export function FindRestaurantsPage() {
  const [text, setText] = useState('')
  const query = useDeferredValue(text.trim())
  const list = useInfiniteQuery({
    queryKey: ['public-restaurants', query],
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['ListedRestaurantPage']>(
        withQuery('/public/', { q: query, cursor: pageParam }),
        signal,
      ),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
  })
  const found = list.data?.pages.flatMap((page) => page.results) ?? []
  return (
    <main className="mx-auto max-w-3xl px-5 py-10">
      <Link to="/" className="text-brand underline">
        Start page
      </Link>
      <h1 className="mt-4 font-display text-3xl font-semibold">Find a restaurant</h1>
      <label className="mt-6 block font-medium">
        Name, city or kind of food
        <input
          type="search"
          value={text}
          maxLength={100}
          onChange={(event) => setText(event.target.value)}
          className="mt-1 min-h-12 w-full rounded-md border border-line bg-surface px-4 text-lg font-normal"
        />
      </label>
      <div className="mt-6">
        <ErrorNotice error={list.error} retry={() => void list.refetch()} />
        {list.isPending && <Loading />}
        {list.data && found.length === 0 && (
          <Empty title={query ? 'Nothing found' : 'No restaurant is listed yet'} />
        )}
        <ul className="divide-y divide-line">
          {found.map((restaurant) => (
            <li key={restaurant.slug}>
              <Link to={`/r/${restaurant.slug}`} className="block py-4 hover:text-brand">
                <span className="font-display text-xl font-semibold">{restaurant.name}</span>
                <span className="block text-muted">
                  {[restaurant.cuisine, restaurant.city].filter(Boolean).join(' · ')}
                </span>
              </Link>
            </li>
          ))}
        </ul>
        <More query={list} />
      </div>
    </main>
  )
}

export function usePublicRestaurant(slug: string) {
  return useQuery({
    queryKey: ['public', slug],
    queryFn: ({ signal }) => apiGet<Schemas['PublicRestaurant']>(`/public/${slug}/`, signal),
    staleTime: 60_000,
  })
}

/** Loads the restaurant of a guest page, and explains when there is none. */
export function WithRestaurant({
  children,
}: {
  children: (restaurant: Schemas['PublicRestaurant']) => ReactNode
}) {
  const { slug = '' } = useParams()
  const restaurant = usePublicRestaurant(slug)
  if (restaurant.data) return children(restaurant.data)
  const missing = restaurant.error instanceof ApiError && restaurant.error.status === 404
  return (
    <main className="mx-auto max-w-xl px-5 py-16">
      {missing && (
        <>
          <h1 className="text-2xl font-semibold">This restaurant is not here</h1>
          <p className="mt-3">The address may be wrong, or the restaurant has closed its page.</p>
          <ButtonLink to="/restaurants" className="mt-6">
            Find a restaurant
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
      {(restaurant) => (
        <main className="mx-auto max-w-3xl px-5 py-12">
          <h1 className="font-display text-4xl leading-tight font-semibold text-balance sm:text-5xl">
            {restaurant.name}
          </h1>
          <p className="mt-2 text-muted">
            {[restaurant.cuisine, restaurant.city].filter(Boolean).join(' · ')}
          </p>
          {restaurant.profile.description && (
            <p className="mt-6 max-w-prose text-lg whitespace-pre-line">
              {restaurant.profile.description}
            </p>
          )}
          <div className="mt-10 space-y-6">
            {restaurant.branches.map((branch) => (
              <BranchCard key={branch.id} branch={branch} slug={restaurant.slug} />
            ))}
          </div>
          <Contact profile={restaurant.profile} />
        </main>
      )}
    </WithRestaurant>
  )
}

function BranchCard({ branch, slug }: { branch: Schemas['PublicBranch']; slug: string }) {
  const hours = branch.opening_hours as Hours
  const known = Object.values(hours).some((spans) => spans.length > 0)
  return (
    <section className="rounded-lg border border-line bg-surface p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-xl font-semibold">{branch.name}</h2>
        {known &&
          (isOpen(hours, branch.timezone) ? (
            <Badge tone="good">Open now</Badge>
          ) : (
            <Badge>Closed now</Badge>
          ))}
      </div>
      {branch.address && <p className="mt-2 whitespace-pre-line">{branch.address}</p>}
      {branch.phone && (
        <p className="mt-1">
          <a href={`tel:${branch.phone.replace(/[^+\d]/g, '')}`} className="text-brand underline">
            {branch.phone}
          </a>
        </p>
      )}
      <ButtonLink to={`/r/${slug}/menu/${branch.id}`} variant="primary" className="mt-4">
        See the menu
      </ButtonLink>
      {known && (
        <details className="mt-4">
          <summary className="text-brand underline">Opening hours</summary>
          <dl className="mt-2 max-w-sm">
            {DAYS.map(([day, label]) => (
              <div key={day} className="flex justify-between gap-4 py-0.5">
                <dt>{label}</dt>
                <dd className="text-muted">{dayText(hours, day)}</dd>
              </div>
            ))}
          </dl>
        </details>
      )}
    </section>
  )
}

function Contact({ profile }: { profile: Schemas['PublicProfile'] }) {
  if (!profile.phone && !profile.email) return null
  return (
    <p className="mt-10 border-t border-line pt-5 text-muted">
      {profile.phone && (
        <a href={`tel:${profile.phone.replace(/[^+\d]/g, '')}`} className="mr-5 underline">
          {profile.phone}
        </a>
      )}
      {profile.email && (
        <a href={`mailto:${profile.email}`} className="underline">
          {profile.email}
        </a>
      )}
    </p>
  )
}
