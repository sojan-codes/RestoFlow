import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { Eye, LifeBuoy, ShieldAlert } from 'lucide-react'
import { useState } from 'react'

import { apiGet, apiPost, withQuery, type Schemas } from '../../api/client'
import { Checkbox, Field, Form, Select, fieldErrors } from '../../components/form'
import { AREA, GrantCard, TICKET, TicketTalk } from '../../components/Support'
import { Composer } from '../../components/Talk'
import {
  Badge,
  Button,
  ButtonLink,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  More,
  PageHeader,
  Segments,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatDateTime } from '../../lib/format'
import { useMe } from '../../lib/session'
import { usePlatformCan } from './PlatformLayout'

type Ticket = Schemas['PlatformTicket']

export function PlatformSupportPage() {
  const [status, setStatus] = useState<Ticket['status']>('open')
  const [open, setOpen] = useState<Ticket | null>(null)
  const list = useInfiniteQuery({
    queryKey: ['platform-support', 'list', status],
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['PlatformTicketPage']>(
        withQuery('/platform/support/', { status, cursor: pageParam }),
        signal,
      ),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
    refetchInterval: 60_000,
  })
  const rows = list.data?.pages.flatMap((page) => page.results) ?? []
  return (
    <>
      <PageHeader title="Support" intro="Questions from restaurants about the software." />
      <div className="mb-4">
        <Segments
          label="Which"
          value={status}
          onChange={setStatus}
          options={[
            ['open', 'To answer'],
            ['answered', 'Answered'],
            ['closed', 'Closed'],
          ]}
        />
      </div>
      <ErrorNotice error={list.error} />
      {list.isPending && <Loading />}
      {list.data && rows.length === 0 && <Empty icon={LifeBuoy} title="Nothing here" />}
      <ul className="space-y-3">
        {rows.map((ticket) => (
          <li key={ticket.id}>
            <button
              type="button"
              onClick={() => setOpen(ticket)}
              className="flex w-full flex-wrap items-center gap-3 rounded-lg border border-line bg-surface p-4 text-left shadow-card transition hover:border-brand/50"
            >
              <span className="mr-auto">
                <span className="block font-semibold">{ticket.subject}</span>
                <span className="text-sm text-muted">
                  {ticket.restaurant} · {formatDateTime(ticket.updated_at)}
                </span>
              </span>
              <Badge tone={TICKET[ticket.status].tone}>{TICKET[ticket.status].label}</Badge>
            </button>
          </li>
        ))}
      </ul>
      <More query={list} />
      {open && <TicketDialog ticket={open} onClose={() => setOpen(null)} />}
    </>
  )
}

function TicketDialog({ ticket, onClose }: { ticket: Ticket; onClose: () => void }) {
  const me = useMe()
  const allowed = usePlatformCan()
  const [asking, setAsking] = useState<'ask' | 'issue' | null>(null)
  const path = `/platform/support/${ticket.restaurant_id}/${ticket.id}/`
  const all = ['platform-support']
  const detail = useQuery({
    queryKey: [...all, ticket.id],
    queryFn: ({ signal }) => apiGet<Schemas['TicketDetail']>(path, signal),
    refetchInterval: 20_000,
  })
  const reply = useAction((body: string) => apiPost(`${path}reply/`, { body }), { refresh: [all] })
  const act = useAction((step: string) => apiPost(`${path}${step}/`), {
    refresh: [all],
  })
  const grants = detail.data?.grants ?? []
  return (
    <Dialog title={ticket.subject} onClose={onClose} wide>
      <ErrorNotice error={detail.error ?? act.error} />
      {detail.isPending && <Loading />}
      {detail.data && (
        <>
          <p className="text-muted">{ticket.restaurant}</p>
          <div className="my-4 overflow-hidden rounded-lg border border-line bg-canvas">
            <TicketTalk messages={detail.data.messages} platform />
            <Composer
              label="Answer the restaurant"
              maxLength={4000}
              onSend={reply.mutateAsync}
              busy={reply.isPending}
              error={reply.error}
            />
          </div>
          {grants.length > 0 && (
            <ul className="mb-4 space-y-3">
              {grants.map((grant) => (
                <GrantCard key={grant.id} grant={grant}>
                  {grant.is_active && grant.staff === me.data?.full_name && (
                    <>
                      <ButtonLink
                        size="small"
                        variant="primary"
                        to={`/manage/${ticket.restaurant_id}`}
                      >
                        <Eye aria-hidden /> Look at the restaurant
                      </ButtonLink>
                      <Button
                        size="small"
                        busy={act.isPending}
                        onClick={() => act.mutate(`access/${grant.id}/end`)}
                      >
                        I am done
                      </Button>
                    </>
                  )}
                </GrantCard>
              ))}
            </ul>
          )}
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => setAsking('ask')}>
              <Eye aria-hidden /> Ask to look at the restaurant
            </Button>
            {allowed('platform.support.issue') && (
              <Button variant="danger" onClick={() => setAsking('issue')}>
                <ShieldAlert aria-hidden /> Allow without asking
              </Button>
            )}
            {detail.data.ticket.status !== 'closed' && (
              <Button className="ml-auto" onClick={() => act.mutate('close')}>
                Close the ticket
              </Button>
            )}
          </div>
        </>
      )}
      {asking && (
        <GrantDialog
          path={path}
          restaurant={ticket.restaurant}
          issue={asking === 'issue'}
          onClose={() => setAsking(null)}
        />
      )}
    </Dialog>
  )
}

function GrantDialog({
  path,
  restaurant,
  issue,
  onClose,
}: {
  path: string
  restaurant: string
  issue: boolean
  onClose: () => void
}) {
  const [areas, setAreas] = useState<string[]>([])
  const staff = useQuery({
    queryKey: ['platform-staff'],
    queryFn: ({ signal }) => apiGet<Schemas['StaffList']>('/platform/staff/', signal),
    enabled: issue,
    select: (data) =>
      data.results.filter(
        (person) =>
          person.is_active &&
          (person.role === 'owner' || person.permissions.includes('platform.support.handle')),
      ),
  })
  const save = useAction(
    (values: Record<string, string>) =>
      apiPost(`${path}access/${issue ? 'issue/' : ''}`, { ...values, areas }),
    {
      refresh: [['platform-support']],
      success: issue ? 'Allowed. Every owner gets an email.' : 'The owners were asked',
      onSuccess: onClose,
    },
  )
  const errors = fieldErrors(save.error)
  return (
    <Dialog title={issue ? 'Allow without asking' : `Look at ${restaurant}`} onClose={onClose}>
      <Form onSubmit={save.mutate} error={save.error}>
        <p className="text-muted">
          {issue
            ? 'Only when no owner can be reached. Every owner hears of it at once and can end it.'
            : 'An owner decides. You can then look, but change nothing, and they see what you opened.'}
        </p>
        {issue && staff.data && (
          <Select name="staff_id" label="Who may look" errors={errors}>
            {staff.data.map((person) => (
              <option key={person.id} value={person.id}>
                {person.full_name}
              </option>
            ))}
          </Select>
        )}
        <fieldset>
          <legend className="text-sm font-medium">What you need to see</legend>
          {Object.entries(AREA).map(([name, label]) => (
            <Checkbox
              key={name}
              label={label}
              checked={areas.includes(name)}
              onChange={(event) =>
                setAreas(
                  event.target.checked ? [...areas, name] : areas.filter((area) => area !== name),
                )
              }
            />
          ))}
          {errors.areas && <p className="text-sm text-bad">{errors.areas.join(' ')}</p>}
        </fieldset>
        <Select name="hours" label="For how long" defaultValue="4" errors={errors}>
          <option value="1">1 hour</option>
          <option value="4">4 hours</option>
          <option value="24">1 day</option>
          <option value="72">3 days</option>
        </Select>
        <Field name="reason" label="Why" maxLength={300} errors={errors} />
        <Button
          type="submit"
          variant={issue ? 'danger' : 'primary'}
          busy={save.isPending}
          disabled={areas.length === 0}
        >
          {issue ? 'Allow' : 'Ask the owners'}
        </Button>
      </Form>
    </Dialog>
  )
}
