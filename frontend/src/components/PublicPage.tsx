import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { usePageTitle } from '../hooks/usePageTitle'
import { Logo, PLATFORM } from '../lib/brand'
import { useSiteInfo } from '../lib/site'

/** A single narrow column, for signing in and for links from emails. */
export function PublicPage({ title, children }: { title: string; children: ReactNode }) {
  usePageTitle(title)
  const only = useSiteInfo().data?.name // Where there is one restaurant, it is its website.
  return (
    <main className="mx-auto max-w-md px-6 py-12 sm:py-20">
      <Link to="/" aria-label={`${only ?? PLATFORM}, start page`}>
        {only ? (
          <span className="font-display text-xl font-extrabold tracking-tight">{only}</span>
        ) : (
          <Logo />
        )}
      </Link>
      <div className="mt-8 rounded-xl border border-line bg-surface p-6 shadow-raised sm:p-8">
        <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
        <div className="mt-6">{children}</div>
      </div>
    </main>
  )
}
