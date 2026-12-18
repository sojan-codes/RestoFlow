import type { ReactNode } from 'react'
import { Link } from 'react-router'

/** A single narrow column, for signing in and for links from emails. */
export function PublicPage({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="mx-auto max-w-md px-6 py-12 sm:py-20">
      <Link to="/" className="font-display text-lg font-semibold text-brand">
        Restaurant Platform
      </Link>
      <h1 className="mt-6 text-2xl font-semibold tracking-tight">{title}</h1>
      <div className="mt-6">{children}</div>
    </main>
  )
}
