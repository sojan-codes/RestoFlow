import { useQuery } from '@tanstack/react-query'

import { apiGet, apiPut, type Schemas } from '../../api/client'
import { AuditLog } from '../../components/AuditLog'
import { Field, Form, fieldErrors } from '../../components/form'
import { Button, Card, ErrorNotice, Loading, PageHeader } from '../../components/ui'
import { useAction } from '../../lib/action'
import { words } from '../../lib/format'

const ACTIONS = [
  'auth.login',
  'auth.login_failed',
  'auth.login_blocked',
  'auth.password_reset',
  'access.denied',
  'platform.staff_appointed',
  'platform.staff_changed',
  'platform.staff_removed',
  'platform.setting_changed',
  'application.approved',
  'application.rejected',
  'restaurant.suspended',
  'restaurant.reinstated',
  'ownership.recovery_started',
  'ownership.recovery_cancelled',
  'ownership.transferred',
]

export function PlatformAuditLogPage() {
  return (
    <>
      <PageHeader
        title="Audit log"
        intro="Sign-ins and the work of platform staff. Events inside restaurants are not here."
      />
      <AuditLog<Schemas['AuditLog']>
        path="/platform/audit-log/"
        areas={ACTIONS}
        toRow={(entry) => ({
          ...entry,
          who: entry.actor?.email ?? null,
          about: entry.target_type ? words(entry.target_type) : null,
          from: entry.ip,
        })}
      />
    </>
  )
}

export function PlatformSettingsPage() {
  const key = ['platform-settings']
  const settings = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiGet<Schemas['PlatformSettings']>('/platform/settings/', signal),
  })
  const save = useAction(
    (values: Record<string, string>) =>
      apiPut('/platform/settings/', {
        audit_retention_months: Number(values.audit_retention_months),
      }),
    { refresh: [key], success: 'Settings saved' },
  )
  return (
    <>
      <PageHeader title="Settings" />
      <ErrorNotice error={settings.error} />
      {settings.isPending && <Loading />}
      {settings.data && (
        <Card className="max-w-lg">
          <Form onSubmit={save.mutate} error={save.error}>
            <Field
              name="audit_retention_months"
              label="Months to keep audit records"
              type="number"
              min={24}
              max={120}
              defaultValue={settings.data.audit_retention_months}
              hint="At least 24, at most 120."
              errors={fieldErrors(save.error)}
            />
            <Button type="submit" variant="primary" busy={save.isPending}>
              Save
            </Button>
          </Form>
        </Card>
      )}
    </>
  )
}
