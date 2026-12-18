import { keepPreviousData, useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { ArrowRight, LocateFixed, MapPin, QrCode, Search, ShoppingBag, UtensilsCrossed } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'

import { apiGet, withQuery, type Schemas } from '../../api/client'
import { RestaurantGrid } from '../../components/RestaurantCard'
import { Button, Empty, ErrorNotice, More, Skeleton } from '../../components/ui'
import { CUISINES, Picture, cuisineLabel } from '../../lib/brand'
import { formatMoney } from '../../lib/format'

type Home = Schemas['DiscoverHome']

function useHome() {
  return useQuery({
    queryKey: ['discover-home'],
    queryFn: ({ signal }) => apiGet<Home>('/discover/home/', signal),
    staleTime: 60_000,
  })
}

/** Asks the browser where the person is. It is used for one search and never stored. */
function useHereabouts() {
  const navigate = useNavigate()
  const [state, setState] = useState<'idle' | 'asking' | 'refused'>('idle')
  function find() {
    if (!('geolocation' in navigator)) {
      setState('refused')
      return
    }
    setState('asking')
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        setState('idle')
        void navigate(
          withQuery('/restaurants', {
            sort: 'near',
            // Three decimals are about 100 metres: enough to sort by distance.
            latitude: coords.latitude.toFixed(3),
            longitude: coords.longitude.toFixed(3),
          }),
        )
      },
      () => setState('refused'),
      { timeout: 10_000 },
    )
  }
  return { state, find }
}

export function SearchBar({ q = '', city = '', cities }: { q?: string; city?: string; cities: string[] }) {
  const navigate = useNavigate()
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    void navigate(
      withQuery('/restaurants', {
        q: (data.get('q') as string).trim(),
        city: data.get('city') as string,
      }),
    )
  }
  return (
    <form
      role="search"
      onSubmit={submit}
      className="flex flex-col gap-2 rounded-xl bg-surface p-2 text-ink shadow-raised sm:flex-row sm:items-center"
    >
      <label className="flex min-h-13 grow items-center gap-3 rounded-lg px-4 focus-within:bg-canvas">
        <Search className="size-5 shrink-0 text-brand" aria-hidden />
        <span className="sr-only">Restaurant, dish or kind of food</span>
        <input
          key={q}
          name="q"
          type="search"
          defaultValue={q}
          maxLength={100}
          placeholder="Momo, pizza, a restaurant…"
          className="w-full min-w-0 bg-transparent text-lg outline-none placeholder:text-muted"
        />
      </label>
      <label className="flex min-h-13 items-center gap-3 rounded-lg px-4 focus-within:bg-canvas sm:w-56 sm:border-l sm:border-line">
        <MapPin className="size-5 shrink-0 text-brand" aria-hidden />
        <span className="sr-only">City</span>
        <select
          key={city}
          name="city"
          defaultValue={city}
          className="w-full min-w-0 bg-transparent text-lg outline-none"
        >
          <option value="">Anywhere</option>
          {cities.map((name) => (
            <option key={name}>{name}</option>
          ))}
        </select>
      </label>
      <Button type="submit" variant="accent" className="min-h-13 px-7 text-lg">
        Search
      </Button>
    </form>
  )
}

export function MarketHomePage() {
  const home = useHome()
  const data = home.data
  const here = useHereabouts()
  const cities = data?.cities.map((entry) => entry.name) ?? []
  const pictures = data?.dishes.filter((dish) => dish.image).slice(0, 3) ?? []
  return (
    <main>
      <section className="relative overflow-hidden bg-deep text-white">
        <div className="mx-auto grid max-w-7xl items-center gap-10 px-4 py-12 sm:px-6 sm:py-16 lg:grid-cols-[1.25fr_1fr] lg:py-20">
          <div className="relative z-10">
            <h1 className="max-w-xl text-4xl leading-[1.05] font-extrabold tracking-tight sm:text-6xl">
              What are you <span className="text-accent">hungry</span> for?
            </h1>
            <p className="mt-4 max-w-lg text-lg text-white/75">
              Look through real menus from restaurants near you. Order for pickup, or from your
              table when you get there.
            </p>
            <div className="mt-8 max-w-2xl">
              <SearchBar cities={cities} />
            </div>
            <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2">
              <button
                type="button"
                onClick={here.find}
                disabled={here.state === 'asking'}
                className="inline-flex min-h-10 items-center gap-2 font-semibold text-accent hover:underline"
              >
                <LocateFixed className="size-5" aria-hidden />
                {here.state === 'asking' ? 'Looking for you…' : 'Find places near me'}
              </button>
              {cities.slice(0, 4).map((city) => (
                <Link
                  key={city}
                  to={withQuery('/restaurants', { city })}
                  className="text-white/75 underline-offset-4 hover:text-white hover:underline"
                >
                  {city}
                </Link>
              ))}
            </div>
            {here.state === 'refused' && (
              <p role="status" className="mt-2 text-white/80">
                We could not find out where you are. Choose a city instead.
              </p>
            )}
          </div>
          <div className="relative hidden h-96 lg:block" aria-hidden>
            {pictures.map((dish, index) => (
              <Picture
                key={dish.id}
                src={dish.image}
                name={dish.name}
                eager
                className={`absolute animate-rise rounded-full shadow-raised ring-8 ring-deep ${
                  [
                    'top-0 right-10 size-72',
                    'bottom-0 left-0 size-56',
                    'right-0 bottom-2 size-40',
                  ][index]
                }`}
              />
            ))}
          </div>
        </div>
      </section>

      <div className="mx-auto max-w-7xl space-y-16 px-4 pt-10 sm:px-6">
        <ErrorNotice error={home.error} retry={() => void home.refetch()} />
        {data?.popular.length === 0 && (
          <Empty icon={UtensilsCrossed} title="The first restaurants are on their way">
            Come back soon, or tell your favourite place about us.
          </Empty>
        )}
        {!!data?.cuisines.length && (
          <section aria-labelledby="cuisines">
            <h2 id="cuisines" className="text-2xl font-bold tracking-tight">
              Pick a kitchen
            </h2>
            <ul className="-mx-4 mt-4 flex snap-x gap-3 overflow-x-auto px-4 pb-2 sm:mx-0 sm:flex-wrap sm:px-0">
              {data.cuisines.map(({ name, places }) => {
                const Icon = CUISINES[name]?.icon ?? UtensilsCrossed
                return (
                  <li key={name} className="snap-start">
                    <Link
                      to={withQuery('/restaurants', { cuisine: name })}
                      className="flex items-center gap-3 rounded-full border border-line bg-surface py-2 pr-5 pl-2 shadow-card transition hover:border-brand hover:bg-brand-soft"
                    >
                      <span className="grid size-10 place-items-center rounded-full bg-accent-soft text-warn">
                        <Icon className="size-5" aria-hidden />
                      </span>
                      <span className="font-semibold whitespace-nowrap">{cuisineLabel(name)}</span>
                      <span className="text-sm text-muted">{places}</span>
                    </Link>
                  </li>
                )
              })}
            </ul>
          </section>
        )}
        {data?.popular.length !== 0 && (
          <section aria-labelledby="popular">
            <SectionHead id="popular" title="Popular right now" to="/restaurants" />
            <RestaurantGrid listings={data?.popular} />
          </section>
        )}
        {data?.dishes.length !== 0 && <Dishes dishes={data?.dishes} />}
        <HowItWorks />
        {!!data?.newest.length && (
          <section aria-labelledby="newest">
            <SectionHead id="newest" title="New here" to="/restaurants?sort=new" />
            <RestaurantGrid listings={data.newest.slice(0, 4)} />
          </section>
        )}
      </div>
    </main>
  )
}

function SectionHead({ id, title, to }: { id: string; title: string; to: string }) {
  return (
    <div className="mb-5 flex items-end justify-between gap-4">
      <h2 id={id} className="text-2xl font-bold tracking-tight sm:text-3xl">
        {title}
      </h2>
      <Link
        to={to}
        className="inline-flex items-center gap-1 font-semibold whitespace-nowrap text-brand hover:underline"
      >
        See all <ArrowRight className="size-4" aria-hidden />
      </Link>
    </div>
  )
}

function Dishes({ dishes }: { dishes: Home['dishes'] | undefined }) {
  return (
    <section aria-labelledby="dishes">
      <h2 id="dishes" className="mb-5 text-2xl font-bold tracking-tight sm:text-3xl">
        Dishes people order
      </h2>
      <ul className="-mx-4 flex snap-x gap-4 overflow-x-auto px-4 pb-3 sm:mx-0 sm:grid sm:grid-cols-3 sm:overflow-visible sm:px-0 lg:grid-cols-6">
        {dishes
          ? dishes.slice(0, 12).map((dish) => (
              <li key={dish.id} className="w-44 shrink-0 snap-start sm:w-auto">
                <Link to={`/r/${dish.slug}?branch=${dish.branch_id}`} className="group block">
                  <div className="@container aspect-square overflow-hidden rounded-xl">
                    <Picture
                      src={dish.image}
                      name={dish.name}
                      className="size-full transition duration-500 group-hover:scale-105"
                    />
                  </div>
                  <p className="mt-2 leading-snug font-semibold">{dish.name}</p>
                  <p className="text-sm text-muted">{dish.restaurant}</p>
                  <p className="text-sm font-semibold text-brand">
                    {formatMoney(dish.price, dish.currency)}
                  </p>
                </Link>
              </li>
            ))
          : Array.from({ length: 6 }, (_, index) => (
              <li key={index} className="w-44 shrink-0 sm:w-auto">
                <Skeleton className="aspect-square rounded-xl" />
              </li>
            ))}
      </ul>
    </section>
  )
}

const WAYS = [
  [
    QrCode,
    'At the table',
    'Scan the code on your table. Order together with your friends, change your mind until the kitchen starts, and see when the food is ready.',
  ],
  [
    ShoppingBag,
    'On the way',
    'Choose a place that offers pickup, order ahead, and collect your food when it is done.',
  ],
] as const

function HowItWorks() {
  return (
    <section aria-label="Two ways to order" className="grid gap-5 md:grid-cols-2">
      {WAYS.map(([Icon, title, text], index) => (
        <div
          key={title}
          className={`flex gap-5 rounded-xl p-6 sm:p-8 ${index ? 'bg-accent-soft' : 'bg-brand-soft'}`}
        >
          <Icon className="size-10 shrink-0 text-brand" strokeWidth={1.6} aria-hidden />
          <div>
            <h2 className="text-xl font-bold">{title}</h2>
            <p className="mt-1 max-w-md text-ink/80">{text}</p>
          </div>
        </div>
      ))}
    </section>
  )
}

const PAGE = 24

export function SearchPage() {
  const [params, setParams] = useSearchParams()
  const home = useHome()
  const here = useHereabouts()
  const filters = Object.fromEntries(
    ['q', 'city', 'cuisine', 'open_now', 'pickup', 'sort', 'latitude', 'longitude'].map((name) => [
      name,
      params.get(name) ?? '',
    ]),
  )
  const list = useInfiniteQuery({
    queryKey: ['discover', filters],
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['SearchResult']>(
        withQuery('/discover/', { ...filters, offset: String(pageParam), limit: String(PAGE) }),
        signal,
      ),
    initialPageParam: 0,
    getNextPageParam: (page, _, offset) =>
      offset + PAGE < page.total ? offset + PAGE : undefined,
    placeholderData: keepPreviousData,
  })
  const found = list.data?.pages.flatMap((page) => page.results)
  const total = list.data?.pages[0]?.total ?? 0

  function set(name: string, value: string) {
    const next = new URLSearchParams(params)
    if (value) next.set(name, value)
    else next.delete(name)
    setParams(next, { replace: true })
  }
  const chip = (name: string, value: string, label: string) => {
    const on = filters[name] === value
    return (
      <button
        key={name + value}
        type="button"
        aria-pressed={on}
        onClick={() => set(name, on ? '' : value)}
        className="min-h-10 rounded-full border border-line bg-surface px-4 font-medium whitespace-nowrap transition hover:border-brand aria-pressed:border-brand aria-pressed:bg-brand aria-pressed:text-white"
      >
        {label}
      </button>
    )
  }

  return (
    <main>
      <div className="bg-deep px-4 py-6 sm:px-6">
        <div className="mx-auto max-w-4xl">
          <SearchBar
            q={filters.q}
            city={filters.city}
            cities={home.data?.cities.map((entry) => entry.name) ?? []}
          />
        </div>
      </div>
      <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        <div className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-2 sm:mx-0 sm:flex-wrap sm:px-0">
          <button
            type="button"
            onClick={here.find}
            aria-pressed={filters.sort === 'near'}
            className="inline-flex min-h-10 items-center gap-2 rounded-full border border-line bg-surface px-4 font-medium whitespace-nowrap hover:border-brand aria-pressed:border-brand aria-pressed:bg-brand aria-pressed:text-white"
          >
            <LocateFixed className="size-4" aria-hidden />
            {here.state === 'asking' ? 'Looking for you…' : 'Near me'}
          </button>
          {chip('open_now', 'true', 'Open now')}
          {chip('pickup', 'true', 'Pickup')}
          {chip('sort', 'rating', 'Best rated')}
          {chip('sort', 'new', 'Newest')}
          <span className="mx-1 w-px shrink-0 bg-line" aria-hidden />
          {home.data?.cuisines.map(({ name }) => chip('cuisine', name, cuisineLabel(name)))}
        </div>
        <h1 className="mt-6 mb-5 text-2xl font-bold tracking-tight" aria-live="polite">
          {list.data
            ? `${total} ${total === 1 ? 'place' : 'places'}${filters.q ? ` for “${filters.q}”` : ''}${filters.city ? ` in ${filters.city}` : ''}`
            : 'Looking for places…'}
        </h1>
        {here.state === 'refused' && (
          <p role="status" className="mb-4 text-muted">
            We could not find out where you are. Choose a city instead.
          </p>
        )}
        <ErrorNotice error={list.error} retry={() => void list.refetch()} />
        {list.data && total === 0 ? (
          <Empty icon={Search} title="Nothing fits all of that">
            <p>Try fewer words or take away a filter.</p>
            <Button className="mt-4" onClick={() => setParams({})}>
              Show every restaurant
            </Button>
          </Empty>
        ) : (
          <RestaurantGrid listings={found} />
        )}
        <More query={list} />
      </div>
    </main>
  )
}
