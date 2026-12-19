import { useQuery } from '@tanstack/react-query'

import { apiGet, apiPut, type Schemas } from '../../api/client'
import { AuditLog, kindLabel } from '../../components/AuditLog'
import { Field, Form, fieldErrors } from '../../components/form'
import { Badge, Button, Card, ErrorNotice, Loading, Notice, PageHeader } from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatDateTime } from '../../lib/format'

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
          about: entry.target_type ? kindLabel(entry.target_type) : null,
          from: entry.ip,
        })}
      />
    </>
  )
}

/** Whether what runs beside the app is running: the worker, Redis, the daily cleanup. */
function SystemStatus() {
  const system = useQuery({
    queryKey: ['platform-system'],
    queryFn: ({ signal }) => apiGet<Schemas['SystemStatus']>('/platform/system/', signal),
    refetchInterval: 60_000,
  })
  const data = system.data
  if (!data) return <ErrorNotice error={system.error} />
  const facts: [string, string][] = [
    ['Database', `${data.database_megabytes ?? '–'} MB`],
    [
      'Live updates',
      data.live_events === null ? 'Within one process' : data.live_events ? 'Working' : 'Not working',
    ],
    ['Jobs waiting', String(data.jobs_waiting ?? '–')],
    ['Jobs that failed in a day', String(data.failed_jobs ?? '–')],
    [
      'Last daily cleanup',
      data.last_housekeeping_at ? formatDateTime(data.last_housekeeping_at) : 'Never',
    ],
    ['Free space', data.free_disk_percent == null ? '–' : `${data.free_disk_percent} %`],
  ]
  return (
    <Card className="max-w-2xl">
      <h2 className="mb-4 flex items-center gap-3 text-lg font-bold">
        System
        <Badge tone={data.ok ? 'good' : 'bad'}>{data.ok ? 'All well' : 'Needs attention'}</Badge>
      </h2>
      {data.problems.length > 0 && (
        <div className="mb-4">
          <Notice tone="bad">
            <ul className="space-y-1">
              {data.problems.map((problem) => (
                <li key={problem}>{problem}</li>
              ))}
            </ul>
          </Notice>
        </div>
      )}
      <dl className="grid gap-x-8 sm:grid-cols-2">
        {facts.map(([name, value]) => (
          <div key={name} className="flex justify-between gap-4 border-b border-line py-2">
            <dt className="text-muted">{name}</dt>
            <dd className="tabular font-medium">{value}</dd>
          </div>
        ))}
      </dl>
    </Card>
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
      <SystemStatus />
      {settings.data && (
        <Card className="mt-6 max-w-lg">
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
