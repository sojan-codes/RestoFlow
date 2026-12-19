import { useInfiniteQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiGet, withQuery } from '../api/client'
import { formatDateTime, words } from '../lib/format'
import { permissionLabel } from '../lib/permissions'
import { Empty, ErrorNotice, Loading, More, Table } from './ui'

/** What happened, where the name of the action alone would read like code. */
const ACTION: Record<string, string> = {
  'auth.registered': 'Made an account',
  'auth.login': 'Signed in',
  'auth.login_failed': 'Failed to sign in',
  'auth.login_blocked': 'Sign-in blocked after too many attempts',
  'auth.logout': 'Signed out',
  'auth.password_reset': 'Password reset',
  'auth.password_changed': 'Password changed',
  'auth.confirmation_failed': 'Wrong password when asked again',
  'auth.two_factor_on': 'Two-factor sign-in turned on',
  'auth.two_factor_off': 'Two-factor sign-in turned off',
  'auth.two_factor_reset': 'Two-factor sign-in reset by the operators',
  'auth.recovery_code_used': 'Signed in with a recovery code',
  'access.denied': 'Was refused access',
  'record.added': 'Added',
  'record.changed': 'Changed',
  'record.removed': 'Removed',
}
export const actionLabel = (name: string) => ACTION[name] ?? words(name)

/** Kinds of records whose name in the database nobody outside would understand. */
const KIND: Record<string, string> = {
  tablesession: 'Visit',
  shiftreport: 'Closed day',
  menuitem: 'Dish',
  menucategory: 'Menu category',
  diningtable: 'Table',
  floorlayout: 'Floor plan',
  site: 'Website',
  user: 'Account',
  membership: 'Member',
  dataexport: 'Data export',
  accessgrant: 'Support access',
  loyaltyprogram: 'Loyalty program',
  loyaltyentry: 'Loyalty points',
  chatsettings: 'Chat',
  chatbotrule: 'Chatbot answer',
  billingsettings: 'Tax and receipts',
  restaurantapplication: 'Application',
  ownershipchange: 'Ownership',
}
export const kindLabel = (name: string) => KIND[name] ?? words(name)

export interface AuditRow {
  id: string
  created_at: string
  action: string
  who: string | null
  about: string | null
  from?: string | null
  details: Record<string, unknown>
}

function detail(value: unknown): string {
  if (Array.isArray(value)) return value.map(detail).join(', ') || 'none'
  if (typeof value === 'boolean') return value ? 'yes' : 'no'
  return permissionLabel(String(value)) || 'none'
}

export function AuditLog<Entry>({
  path,
  toRow,
  areas,
}: {
  path: string
  toRow: (entry: Entry) => AuditRow
  /** Actions people can filter by. */
  areas: string[]
}) {
  const [action, setAction] = useState('')
  const log = useInfiniteQuery({
    queryKey: ['audit', path, action],
    queryFn: ({ pageParam, signal }) =>
      apiGet<{ results: Entry[]; next_cursor: string | null }>(
        withQuery(path, { action, cursor: pageParam }),
        signal,
      ),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
  })
  const rows = log.data?.pages.flatMap((page) => page.results.map(toRow)) ?? []
  return (
    <>
      <label className="mb-4 flex max-w-sm items-center gap-3 text-sm font-medium">
        Show
        <select
          value={action}
          onChange={(event) => setAction(event.target.value)}
          className="min-h-10 grow rounded-md border border-line bg-surface px-3 font-normal"
        >
          <option value="">Everything</option>
          {areas.map((name) => (
            <option key={name} value={name}>
              {actionLabel(name)}
            </option>
          ))}
        </select>
      </label>
      <ErrorNotice error={log.error} retry={() => void log.refetch()} />
      {log.isPending && <Loading />}
      {log.data && rows.length === 0 && <Empty title="Nothing recorded here" />}
      {rows.length > 0 && (
        <Table head={['When', 'What', 'By', 'About', 'Details']}>
          {rows.map((row) => (
            <tr key={row.id}>
              <td className="whitespace-nowrap text-muted">{formatDateTime(row.created_at)}</td>
              <td className="font-medium">{actionLabel(row.action)}</td>
              <td>
                {row.who ?? <span className="text-muted">System or visitor</span>}
                {row.from && <span className="block text-sm text-muted">{row.from}</span>}
              </td>
              <td>{row.about}</td>
              <td className="text-sm text-muted">
                {Object.entries(row.details).map(([name, value]) => (
                  <span key={name} className="block">
                    {words(name)}: {detail(value)}
                  </span>
                ))}
              </td>
            </tr>
          ))}
        </Table>
      )}
      <More query={log} />
    </>
  )
}
