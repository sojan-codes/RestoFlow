import { Eye, ShieldCheck } from 'lucide-react'
import type { ReactNode } from 'react'

import type { Schemas } from '../api/client'
import { formatDateTime } from '../lib/format'
import { Bubbles } from './Talk'
import { Badge } from './ui'

export type Grant = Schemas['AccessGrant']

export const TICKET = {
  open: { label: 'Waiting for support', tone: 'warn' },
  answered: { label: 'Answered', tone: 'good' },
  closed: { label: 'Closed', tone: 'neutral' },
} as const

export const AREA = {
  orders: 'Orders, kitchen and tables',
  bills: 'Bills and payments',
  stock: 'Stock',
  staff: 'Staff and their roles',
}

function state(grant: Grant) {
  if (grant.is_active) return { label: 'Can look now', tone: 'good' } as const
  switch (grant.status) {
    case 'requested':
      return { label: 'Waiting for an owner', tone: 'warn' } as const
    case 'refused':
      return { label: 'Refused', tone: 'bad' } as const
    default:
      return { label: 'Ended', tone: 'neutral' } as const
  }
}

export function TicketTalk({
  messages,
  platform,
}: {
  messages: Schemas['SupportMessage'][]
  /** Whether the person looking works for the platform. */
  platform: boolean
}) {
  return (
    <Bubbles
      className="max-h-[60dvh] min-h-60"
      messages={messages.map((message) => ({
        ...message,
        mine: message.from_platform === platform,
        author: message.from_platform ? `${message.author}, platform support` : message.author,
      }))}
    />
  )
}

export function GrantCard({ grant, children }: { grant: Grant; children?: ReactNode }) {
  const { label, tone } = state(grant)
  return (
    <li className="rounded-lg border border-line bg-surface p-4 shadow-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-2 font-semibold">
          <Eye className="size-5 text-brand" aria-hidden /> {grant.staff}
        </p>
        <Badge tone={tone}>{label}</Badge>
      </div>
      <p className="mt-2">{grant.reason}</p>
      <p className="mt-1 text-sm text-muted">
        {grant.areas.map((area) => AREA[area]).join(', ')}.{' '}
        {grant.is_active && grant.expires_at
          ? `Until ${formatDateTime(grant.expires_at)}.`
          : `For ${grant.hours} ${grant.hours === 1 ? 'hour' : 'hours'}.`}
      </p>
      {grant.issued_by_platform && (
        <p className="mt-2 flex items-center gap-1.5 text-sm text-warn">
          <ShieldCheck className="size-4" aria-hidden /> Allowed by the Platform Owner, not by the
          restaurant
        </p>
      )}
      {children && <div className="mt-3 flex flex-wrap gap-2">{children}</div>}
    </li>
  )
}
