import type { Schemas } from '../../api/client'
import { AuditLog } from '../../components/AuditLog'
import { PageHeader } from '../../components/ui'
import { words } from '../../lib/format'
import { useRestaurant } from '../../lib/restaurant'

const ACTIONS = [
  'member.invited',
  'member.joined',
  'member.suspended',
  'member.reinstated',
  'member.removed',
  'member.role_added',
  'member.role_removed',
  'member.override_set',
  'member.override_removed',
  'role.created',
  'role.changed',
  'role.removed',
  'ownership.requested',
  'ownership.added',
  'ownership.removed',
  'ownership.transferred',
  'export.requested',
  'export.downloaded',
  'bill.voided',
  'payment.refunded',
  'visit.left_unpaid',
  'record.added',
  'record.changed',
  'record.removed',
  'salary.set',
  'salary.paid',
  'support.access_requested',
  'support.access_granted',
  'support.access_refused',
  'support.access_ended',
  'support.access_used',
  'access.denied',
]

export function AuditLogPage() {
  const { api } = useRestaurant()
  return (
    <>
      <PageHeader
        title="Audit log"
        intro="Who changed what. Nobody can edit or delete these records."
      />
      <AuditLog<Schemas['RestaurantAuditEntry']>
        path={`${api}/audit-log/`}
        areas={ACTIONS}
        toRow={(entry) => ({
          ...entry,
          who: entry.actor,
          about: entry.target_name ?? (entry.target_type && words(entry.target_type)),
        })}
      />
    </>
  )
}
