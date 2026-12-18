import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { Logo, PLATFORM } from '../lib/brand'

/** A single narrow column, for signing in and for links from emails. */
export function PublicPage({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="mx-auto max-w-md px-6 py-12 sm:py-20">
      <Link to="/" aria-label={`${PLATFORM}, start page`}>
        <Logo />
      </Link>
      <div className="mt-8 rounded-xl border border-line bg-surface p-6 shadow-raised sm:p-8">
        <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
        <div className="mt-6">{children}</div>
      </div>
    </main>
  )
}
