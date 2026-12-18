import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'

import { apiGet, type Health } from '../api/client'
import { useSocketHealth, type CheckState } from '../hooks/useSocketHealth'

const LABELS: Record<CheckState, string> = {
  checking: 'Checking…',
  ok: 'Working',
  failed: 'Not working',
}

const COLORS: Record<CheckState, string> = {
  checking: 'text-muted',
  ok: 'text-good',
  failed: 'text-bad',
}

function StatusRow({ name, detail, state }: { name: string; detail: string; state: CheckState }) {
  return (
    <li className="flex items-baseline justify-between gap-6 py-4">
      <div>
        <p className="font-medium">{name}</p>
        <p className="text-sm text-muted">{detail}</p>
      </div>
      <p className={`shrink-0 text-sm font-medium ${COLORS[state]}`}>{LABELS[state]}</p>
    </li>
  )
}

export function StatusPage() {
  const health = useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => apiGet<Health>('/health/', signal),
    retry: false,
  })
  const api: CheckState = health.isPending ? 'checking' : health.isSuccess ? 'ok' : 'failed'
  const socket = useSocketHealth()

  return (
    <main className="mx-auto max-w-xl px-6 py-16">
      <h1 className="text-2xl font-semibold">Restaurant Management Platform</h1>
      <p className="mt-2 text-muted">
        Checks whether the parts of the platform can reach each other.
      </p>
      <ul className="mt-8 divide-y divide-line rounded-lg border border-line bg-surface px-5">
        <StatusRow name="API and database" detail="GET /api/v1/health/" state={api} />
        <StatusRow name="Real-time connection" detail="WebSocket /ws/health/" state={socket} />
      </ul>
      <Link to="/" className="mt-8 inline-block text-brand underline">
        Go to the start page
      </Link>
    </main>
  )
}
