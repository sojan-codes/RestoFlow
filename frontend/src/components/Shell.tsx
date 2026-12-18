import { useState, type ReactNode } from 'react'
import { Link, NavLink, useLocation } from 'react-router'

import { useSignOut, type Me } from '../lib/session'

export interface NavGroup {
  title?: string
  links: { to: string; label: string; end?: boolean; count?: number }[]
}

/** The frame around every staff page: navigation, who is signed in, and the page itself. */
export function Shell({
  me,
  name,
  groups,
  tools,
  children,
}: {
  me: Me
  name: string
  groups: NavGroup[]
  tools?: ReactNode
  children: ReactNode
}) {
  const { pathname } = useLocation()
  // On a phone the menu closes by itself once a page was chosen.
  const [openAt, setOpenAt] = useState<string | null>(null)
  const open = openAt === pathname
  const signOut = useSignOut()

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[15rem_1fr]">
      <a
        href="#content"
        className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-surface focus:p-3"
      >
        Skip to the content
      </a>
      <div className="no-print border-line bg-surface max-lg:border-b lg:sticky lg:top-0 lg:h-dvh lg:overflow-y-auto lg:border-r">
        <div className="flex items-center justify-between gap-3 px-5 py-4">
          <p className="truncate font-display text-lg font-semibold">{name}</p>
          <button
            type="button"
            className="min-h-10 rounded-md border border-line px-3 text-sm font-medium lg:hidden"
            aria-expanded={open}
            aria-controls="menu"
            onClick={() => setOpenAt(open ? null : pathname)}
          >
            Menu
          </button>
        </div>
        <div id="menu" className={`px-3 pb-6 lg:block ${open ? '' : 'hidden'}`}>
          {tools && <div className="mb-4 px-2">{tools}</div>}
          <nav aria-label="Main" className="space-y-5">
            {groups
              .filter((group) => group.links.length > 0)
              .map((group, index) => (
                <div key={group.title ?? index}>
                  {group.title && (
                    <p className="px-2 pb-1 text-sm font-medium text-muted">{group.title}</p>
                  )}
                  <ul>
                    {group.links.map((link) => (
                      <li key={link.to}>
                        <NavLink
                          to={link.to}
                          end={link.end}
                          className="flex min-h-10 items-center justify-between rounded-md px-2 hover:bg-canvas aria-[current=page]:bg-brand-soft aria-[current=page]:font-medium aria-[current=page]:text-brand"
                        >
                          {link.label}
                          {!!link.count && (
                            <span className="rounded-full bg-brand px-2 text-sm text-white">
                              {link.count}
                            </span>
                          )}
                        </NavLink>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
          </nav>
          <div className="mt-6 border-t border-line px-2 pt-4 text-sm">
            <p className="truncate font-medium">{me.full_name}</p>
            <p className="truncate text-muted">{me.email}</p>
            <div className="mt-2 flex gap-4">
              <Link to="/home" className="text-brand underline">
                My account
              </Link>
              <button type="button" className="text-brand underline" onClick={() => void signOut()}>
                Sign out
              </button>
            </div>
          </div>
        </div>
      </div>
      <main id="content" className="min-w-0 px-4 py-6 sm:px-8 lg:py-8">
        {children}
      </main>
    </div>
  )
}
