import { LogIn, Menu, Search, Store, UserRound, X } from 'lucide-react'
import { useState } from 'react'
import { Link, Navigate, NavLink, Outlet, useLocation } from 'react-router'

import { Logo, PLATFORM } from '../lib/brand'
import { startPage, useMe, useSignOut } from '../lib/session'
import { useSiteInfo } from '../lib/site'
import { ButtonLink } from './ui'

const LINKS = [
  ['/restaurants', 'Restaurants'],
  ['/restaurants?pickup=true', 'Pickup'],
  ['/my-orders', 'My orders'],
] as const

/** Pages that make no sense where there is only one restaurant. */
const MARKET = ['/', '/restaurants', '/partner', '/apply', '/application']

/** The public website: for hungry people first. Owners find their way in the corner. */
export function CustomerLayout() {
  const { pathname, search } = useLocation()
  const [openAt, setOpenAt] = useState<string | null>(null)
  const here = pathname + search
  const open = openAt === here
  const me = useMe()
  const signOut = useSignOut()
  const works = me.data && (me.data.platform || me.data.restaurants.length > 0)

  const site = useSiteInfo().data
  const single = !!site?.is_single
  const home = single && site.slug ? `/r/${site.slug}` : '/'
  const links = single
    ? ([[home, 'Menu'], ['/my-orders', 'My orders']] as const)
    : LINKS
  if (single && site.slug && MARKET.includes(pathname)) return <Navigate to={home} replace />
  const brand = single ? (
    <span className="font-display text-xl font-extrabold tracking-tight">{site.name}</span>
  ) : null

  const account = me.data ? (
    <>
      {works && (
        <ButtonLink to={startPage(me.data)} size="small">
          <Store aria-hidden /> My workplace
        </ButtonLink>
      )}
      <ButtonLink to="/account" size="small">
        <UserRound aria-hidden /> {me.data.full_name.split(' ')[0]}
      </ButtonLink>
    </>
  ) : (
    <ButtonLink to={`/login?next=${encodeURIComponent(here)}`} variant="primary" size="small">
      <LogIn aria-hidden /> Sign in
    </ButtonLink>
  )

  return (
    <div className="flex min-h-dvh flex-col">
      <a
        href="#content"
        className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-surface focus:p-3"
      >
        Skip to the content
      </a>
      <header className="no-print sticky top-0 z-30 border-b border-line bg-surface/95 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-7xl items-center gap-6 px-4 sm:px-6">
          <Link to={home} aria-label={`${(single && site.name) || PLATFORM}, start page`}>
            {brand ?? <Logo />}
          </Link>
          <nav aria-label="Main" className="hidden items-center gap-1 md:flex">
            {links.map(([to, label]) => (
              <NavLink
                key={to}
                to={to}
                className={`rounded-md px-3 py-2 font-medium hover:bg-canvas ${here === to ? 'text-brand' : 'text-muted'}`}
                aria-current={here === to ? 'page' : undefined}
              >
                {label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto hidden items-center gap-2 md:flex">
            {!single && (
              <Link
                to="/partner"
                className="rounded-md px-3 py-2 text-sm font-medium text-muted hover:text-ink"
              >
                For restaurants
              </Link>
            )}
            {account}
          </div>
          <div className="ml-auto flex gap-1 md:hidden">
            {!single && (
              <Link
                to="/restaurants"
                aria-label="Search"
                className="grid size-11 place-items-center rounded-full hover:bg-canvas"
              >
                <Search className="size-5" aria-hidden />
              </Link>
            )}
            <button
              type="button"
              aria-label="Menu"
              aria-expanded={open}
              aria-controls="site-menu"
              onClick={() => setOpenAt(open ? null : here)}
              className="grid size-11 place-items-center rounded-full hover:bg-canvas"
            >
              {open ? (
                <X className="size-5" aria-hidden />
              ) : (
                <Menu className="size-5" aria-hidden />
              )}
            </button>
          </div>
        </div>
        {open && (
          <div
            id="site-menu"
            className="animate-fade space-y-1 border-t border-line px-4 py-4 md:hidden"
          >
            {[...links, ...(single ? [] : [['/partner', 'For restaurants'] as const])].map(([to, label]) => (
              <Link
                key={to}
                to={to}
                className="block rounded-md px-3 py-3 text-lg font-medium hover:bg-canvas"
              >
                {label}
              </Link>
            ))}
            <div className="flex flex-wrap gap-2 px-3 pt-3">{account}</div>
          </div>
        )}
      </header>
      <div id="content" className="grow">
        <Outlet />
      </div>
      <footer className="no-print mt-20 bg-deep text-white/75">
        <div className="mx-auto grid max-w-7xl gap-10 px-4 py-12 sm:grid-cols-2 sm:px-6 lg:grid-cols-[2fr_1fr_1fr_1fr]">
          <div className="text-white">
            {brand ?? <Logo light />}
            <p className="mt-3 max-w-xs text-white/70">
              {single
                ? 'See the menu, reserve a table, and order from your table or on the way.'
                : 'Find good food nearby, see the real menu, and order from your table or on the way.'}
            </p>
          </div>
          {!single && (
            <FooterLinks
              title="Discover"
              links={[
                ['/restaurants', 'All restaurants'],
                ['/restaurants?open_now=true', 'Open now'],
                ['/restaurants?pickup=true', 'Order for pickup'],
              ]}
            />
          )}
          <FooterLinks
            title="Your account"
            links={[
              ['/my-orders', 'My orders'],
              ['/account', 'Account settings'],
              ['/register', 'Create an account'],
            ]}
          />
          <FooterLinks
            title={single ? 'For the team' : 'For restaurants'}
            links={[
              ...(single
                ? []
                : ([
                    ['/partner', `Work with ${PLATFORM}`],
                    ['/apply', 'Register your restaurant'],
                  ] as const)),
              ['/login', 'Staff sign-in'],
            ]}
          />
        </div>
        {me.data && (
          <div className="mx-auto max-w-7xl border-t border-deep-line px-4 py-4 text-sm sm:px-6">
            Signed in as {me.data.email}.{' '}
            <button type="button" className="underline" onClick={() => void signOut()}>
              Sign out
            </button>
          </div>
        )}
      </footer>
    </div>
  )
}

function FooterLinks({
  title,
  links,
}: {
  title: string
  links: (readonly [to: string, label: string])[]
}) {
  return (
    <nav aria-label={title}>
      <p className="font-semibold text-white">{title}</p>
      <ul className="mt-3 space-y-2">
        {links.map(([to, label]) => (
          <li key={to}>
            <Link to={to} className="hover:text-accent">
              {label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  )
}
