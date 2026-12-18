import { useInfiniteQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiGet, apiPost, withQuery, type Schemas } from '../../api/client'
import { Field, Form, fieldErrors } from '../../components/form'
import {
  Badge,
  Button,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  More,
  PageHeader,
  Table,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatDateTime } from '../../lib/format'

type Application = Schemas['ApplicationReview']

const STATUS = {
  unconfirmed: <Badge>Unconfirmed</Badge>,
  pending: <Badge tone="warn">Waiting for review</Badge>,
  approved: <Badge tone="good">Approved</Badge>,
  rejected: <Badge tone="bad">Rejected</Badge>,
}
const FILTERS = [
  ['pending', 'Waiting'],
  ['approved', 'Approved'],
  ['rejected', 'Rejected'],
  ['', 'All'],
] as const

export function ApplicationsPage() {
  const [status, setStatus] = useState<string>('pending')
  const [opened, setOpened] = useState<Application | null>(null)
  const list = useInfiniteQuery({
    queryKey: ['applications', status],
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['ApplicationPage']>(
        withQuery('/platform/applications/', { status, cursor: pageParam }),
        signal,
      ),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
  })
  const rows = list.data?.pages.flatMap((page) => page.results) ?? []
  return (
    <>
      <PageHeader
        title="Applications"
        intro="The system only proves the email address. Check that the applicant really runs this restaurant."
      />
      <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="Show">
        {FILTERS.map(([value, label]) => (
          <Button
            key={value}
            size="small"
            variant={status === value ? 'primary' : 'secondary'}
            aria-pressed={status === value}
            onClick={() => setStatus(value)}
          >
            {label}
          </Button>
        ))}
      </div>
      <ErrorNotice error={list.error} retry={() => void list.refetch()} />
      {list.isPending && <Loading />}
      {list.data && rows.length === 0 && <Empty title="No applications here" />}
      {rows.length > 0 && (
        <Table head={['Restaurant', 'Applicant', 'Sent', 'Status', '']}>
          {rows.map((entry) => (
            <tr key={entry.id}>
              <td>
                <span className="font-medium">{entry.restaurant_name}</span>
                <span className="block text-sm text-muted">{entry.city}</span>
              </td>
              <td>
                {entry.contact_name}
                <span className="block text-sm text-muted">{entry.email}</span>
              </td>
              <td className="whitespace-nowrap">{formatDateTime(entry.created_at)}</td>
              <td>{STATUS[entry.status]}</td>
              <td className="text-right">
                <Button size="small" onClick={() => setOpened(entry)}>
                  {entry.status === 'pending' ? 'Review' : 'Open'}
                </Button>
              </td>
            </tr>
          ))}
        </Table>
      )}
      <More query={list} />
      {opened && <ReviewDialog application={opened} onClose={() => setOpened(null)} />}
    </>
  )
}

function ReviewDialog({ application, onClose }: { application: Application; onClose: () => void }) {
  const path = `/platform/applications/${application.id}`
  const resend = useAction(() => apiPost(`${path}/resend-invitation/`), {
    success: 'Invitation sent again',
  })
  const facts = [
    ['Applicant', application.contact_name],
    ['Email', application.email],
    ['Phone', application.phone],
    ['City', application.city],
    ['Address', application.address],
    ['Message', application.message],
    ['Decided', application.decided_at && formatDateTime(application.decided_at)],
    ['Reason', application.reason],
  ].filter(([, value]) => value)
  return (
    <Dialog title={application.restaurant_name} onClose={onClose}>
      {STATUS[application.status]}
      <dl className="mt-4 space-y-3">
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt className="text-sm text-muted">{name}</dt>
            <dd className="whitespace-pre-line">{value}</dd>
          </div>
        ))}
      </dl>
      {application.status === 'pending' && <Decision path={path} onClose={onClose} />}
      {application.status === 'approved' && (
        <div className="mt-6 space-y-3 border-t border-line pt-5">
          <ErrorNotice error={resend.error} />
          <Button busy={resend.isPending} onClick={() => resend.mutate()}>
            Send the owner&apos;s invitation again
          </Button>
        </div>
      )}
    </Dialog>
  )
}

function Decision({ path, onClose }: { path: string; onClose: () => void }) {
  const [deciding, setDeciding] = useState<'approve' | 'reject' | null>(null)
  const approving = deciding === 'approve'
  const decide = useAction(
    (values: Record<string, string>) =>
      // An empty web address means: choose one.
      apiPost(`${path}/${deciding}/`, approving && !values.slug ? {} : values),
    {
      refresh: [['applications'], ['platform-restaurants']],
      success: approving ? 'Approved. The owner was invited.' : 'Rejected',
      onSuccess: onClose,
    },
  )
  const errors = fieldErrors(decide.error)
  return (
    <div className="mt-6 border-t border-line pt-5">
      {!deciding && (
        <div className="flex gap-2">
          <Button variant="primary" onClick={() => setDeciding('approve')}>
            Approve…
          </Button>
          <Button variant="danger" onClick={() => setDeciding('reject')}>
            Reject…
          </Button>
        </div>
      )}
      {deciding && (
        <Form key={deciding} onSubmit={decide.mutate} error={decide.error}>
          {approving ? (
            <Field
              name="slug"
              label="Web address"
              optional
              maxLength={60}
              placeholder="himal-kitchen"
              hint="Letters, numbers and hyphens. Leave it empty to use the name."
              errors={errors}
            />
          ) : (
            <Field
              name="reason"
              label="Reason, which the applicant will read"
              multiline
              maxLength={500}
              errors={errors}
            />
          )}
          <div className="flex gap-2">
            <Button type="submit" variant="primary" busy={decide.isPending}>
              {approving ? 'Create the restaurant' : 'Reject and tell them'}
            </Button>
            <Button onClick={() => setDeciding(null)}>Back</Button>
          </div>
        </Form>
      )}
    </div>
  )
}
