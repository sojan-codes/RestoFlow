import { ChevronsUpDown, LogOut, Menu, UserRound, X, type LucideIcon } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link, NavLink, useLocation } from 'react-router'

import { Logo, PLATFORM } from '../lib/brand'
import { useSignOut, type Me } from '../lib/session'

export interface NavGroup {
  title?: string
  links: { to: string; label: string; icon: LucideIcon; end?: boolean; count?: number }[]
}

/** The frame around every staff page: navigation, who is signed in, and the page itself. */
export function Shell({
  me,
  name,
  caption,
  groups,
  tools,
  bell,
  children,
}: {
  me: Me
  name: string
  caption: string
  groups: NavGroup[]
  tools?: ReactNode
  bell?: ReactNode
  children: ReactNode
}) {
  const { pathname } = useLocation()
  // On a phone the menu closes by itself once a page was chosen.
  const [openAt, setOpenAt] = useState<string | null>(null)
  const open = openAt === pathname
  const signOut = useSignOut()

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[16.5rem_1fr]">
      <a
        href="#content"
        className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-surface focus:p-3"
      >
        Skip to the content
      </a>
      <div className="no-print z-30 bg-deep text-white max-lg:sticky max-lg:top-0 lg:sticky lg:top-0 lg:flex lg:h-dvh lg:flex-col">
        <div className="flex h-16 items-center justify-between gap-3 px-4">
          <Link to="/home" aria-label={`${PLATFORM}, my workplaces`}>
            <Logo light />
          </Link>
          <span className="flex items-center">
            {bell}
            <button
              type="button"
              className="grid size-11 place-items-center rounded-md hover:bg-white/10 lg:hidden"
              aria-label="Menu"
              aria-expanded={open}
              aria-controls="menu"
              onClick={() => setOpenAt(open ? null : pathname)}
            >
              {open ? (
                <X className="size-6" aria-hidden />
              ) : (
                <Menu className="size-6" aria-hidden />
              )}
            </button>
          </span>
        </div>
        <div
          id="menu"
          className={`min-h-0 grow flex-col overflow-y-auto px-3 pb-4 max-lg:max-h-[calc(100dvh-4rem)] lg:flex ${open ? 'flex animate-fade' : 'hidden'}`}
        >
          <div className="mb-4 rounded-lg bg-white/6 p-3">
            <p className="truncate font-display text-lg leading-tight font-bold">{name}</p>
            <p className="text-sm text-white/60">{caption}</p>
            {tools && <div className="mt-3">{tools}</div>}
          </div>
          <nav aria-label="Main" className="grow space-y-5">
            {groups
              .filter((group) => group.links.length > 0)
              .map((group, index) => (
                <div key={group.title ?? index}>
                  {group.title && (
                    <p className="px-3 pb-1 text-sm font-medium text-white/50">{group.title}</p>
                  )}
                  <ul className="space-y-0.5">
                    {group.links.map(({ to, label, icon: Icon, end, count }) => (
                      <li key={to}>
                        <NavLink
                          to={to}
                          end={end}
                          className="flex min-h-11 items-center gap-3 rounded-md px-3 font-medium text-white/80 transition-colors hover:bg-white/8 hover:text-white aria-[current=page]:bg-accent aria-[current=page]:font-semibold aria-[current=page]:text-[#2a1c00]"
                        >
                          <Icon className="size-5 shrink-0" aria-hidden />
                          <span className="grow">{label}</span>
                          {!!count && (
                            <span className="tabular rounded-full bg-white px-2 text-sm font-bold text-deep">
                              {count}
                            </span>
                          )}
                        </NavLink>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
          </nav>
          <div className="mt-6 border-t border-white/12 pt-4">
            <div className="flex items-center gap-3 px-2">
              <span className="grid size-10 shrink-0 place-items-center rounded-full bg-accent font-bold text-[#2a1c00]">
                {me.full_name.charAt(0).toUpperCase()}
              </span>
              <div className="min-w-0">
                <p className="truncate font-semibold">{me.full_name}</p>
                <p className="truncate text-sm text-white/60">{me.email}</p>
              </div>
            </div>
            <div className="mt-2 grid grid-cols-2 gap-1 text-sm">
              <Link
                to="/account"
                className="flex min-h-10 items-center gap-2 rounded-md px-3 hover:bg-white/10"
              >
                <UserRound className="size-4" aria-hidden /> Account
              </Link>
              <button
                type="button"
                className="flex min-h-10 items-center gap-2 rounded-md px-3 hover:bg-white/10"
                onClick={() => void signOut()}
              >
                <LogOut className="size-4" aria-hidden /> Sign out
              </button>
            </div>
          </div>
        </div>
      </div>
      <main id="content" className="min-w-0 px-4 py-6 sm:px-8 lg:py-8">
        <div className="mx-auto max-w-7xl">{children}</div>
      </main>
    </div>
  )
}

/** The branch chooser on the dark navigation. */
export function ShellSelect({
  label,
  value,
  onChange,
  children,
}: {
  label: string
  value: string | undefined
  onChange: (value: string) => void
  children: ReactNode
}) {
  return (
    <label className="relative block">
      <span className="sr-only">{label}</span>
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="min-h-10 w-full appearance-none rounded-md bg-white/12 pr-9 pl-3 font-semibold text-white hover:bg-white/18 [&>option]:text-ink"
      >
        {children}
      </select>
      <ChevronsUpDown
        className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2"
        aria-hidden
      />
    </label>
  )
}
