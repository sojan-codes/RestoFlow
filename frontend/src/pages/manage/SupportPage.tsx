import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { LifeBuoy, Plus } from 'lucide-react'
import { useState } from 'react'

import { apiGet, apiPost, withQuery, type Schemas } from '../../api/client'
import { Field, Form, fieldErrors } from '../../components/form'
import { GrantCard, TICKET, TicketTalk } from '../../components/Support'
import { Composer } from '../../components/Talk'
import {
  Badge,
  Button,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  More,
  PageHeader,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatDateTime } from '../../lib/format'
import { useCan, useRestaurant } from '../../lib/restaurant'

type Detail = Schemas['TicketDetail']

export function SupportPage() {
  const { api, id } = useRestaurant()
  const allowed = useCan()
  const [open, setOpen] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)
  const key = ['support', id]
  const list = useInfiniteQuery({
    queryKey: [...key, 'list'],
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['TicketPage']>(withQuery(`${api}/support/`, { cursor: pageParam }), signal),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
  })
  const ask = useAction(
    (values: Record<string, string>) => apiPost<Detail>(`${api}/support/`, values),
    {
      refresh: [key],
      success: 'Your question is on its way',
      onSuccess: ({ ticket }) => {
        setAdding(false)
        setOpen(ticket.id)
      },
    },
  )
  const rows = list.data?.pages.flatMap((page) => page.results) ?? []
  return (
    <>
      <PageHeader
        title="Help from the platform"
        intro="Questions about the software. For questions about your guests or staff, ask your team."
        actions={
          <Button variant="primary" onClick={() => setAdding(true)}>
            <Plus aria-hidden /> Ask a question
          </Button>
        }
      />
      {allowed('restaurant.settings') && <Grants refresh={key} />}
      <ErrorNotice error={list.error} />
      {list.isPending && <Loading />}
      {list.data && rows.length === 0 && <Empty icon={LifeBuoy} title="No questions yet" />}
      <ul className="space-y-3">
        {rows.map((ticket) => (
          <li key={ticket.id}>
            <button
              type="button"
              onClick={() => setOpen(ticket.id)}
              className="flex w-full flex-wrap items-center gap-3 rounded-lg border border-line bg-surface p-4 text-left shadow-card transition hover:border-brand/50"
            >
              <span className="mr-auto">
                <span className="block font-semibold">{ticket.subject}</span>
                <span className="text-sm text-muted">{formatDateTime(ticket.updated_at)}</span>
              </span>
              <Badge tone={TICKET[ticket.status].tone}>{TICKET[ticket.status].label}</Badge>
            </button>
          </li>
        ))}
      </ul>
      <More query={list} />
      {adding && (
        <Dialog title="Ask a question" onClose={() => setAdding(false)}>
          <Form onSubmit={ask.mutate} error={ask.error}>
            <Field
              name="subject"
              label="What is it about"
              maxLength={150}
              errors={fieldErrors(ask.error)}
            />
            <Field
              name="body"
              label="Your question"
              multiline
              maxLength={4000}
              hint="Please do not write passwords, or names and numbers of guests."
              errors={fieldErrors(ask.error)}
            />
            <Button type="submit" variant="primary" busy={ask.isPending}>
              Send
            </Button>
          </Form>
        </Dialog>
      )}
      {open && <TicketDialog id={open} refresh={key} onClose={() => setOpen(null)} />}
    </>
  )
}

function TicketDialog({
  id,
  refresh,
  onClose,
}: {
  id: string
  refresh: string[]
  onClose: () => void
}) {
  const { api } = useRestaurant()
  const path = `${api}/support/${id}/`
  const detail = useQuery({
    queryKey: [...refresh, id],
    queryFn: ({ signal }) => apiGet<Detail>(path, signal),
    refetchInterval: 20_000,
  })
  const reply = useAction((body: string) => apiPost(`${path}reply/`, { body }), {
    refresh: [refresh],
  })
  const close = useAction(() => apiPost(`${path}close/`), {
    refresh: [refresh],
    success: 'Closed. Writing again opens it.',
    onSuccess: onClose,
  })
  return (
    <Dialog title={detail.data?.ticket.subject ?? 'Question'} onClose={onClose} wide>
      <ErrorNotice error={detail.error ?? close.error} />
      {detail.isPending && <Loading />}
      {detail.data && (
        <div className="-m-5 bg-canvas">
          <TicketTalk messages={detail.data.messages} platform={false} />
          {detail.data.ticket.status !== 'closed' && (
            <p className="px-4 pb-3 text-center">
              <Button size="small" busy={close.isPending} onClick={() => close.mutate()}>
                This is solved
              </Button>
            </p>
          )}
          <Composer
            label="Write to support"
            maxLength={4000}
            onSend={reply.mutateAsync}
            busy={reply.isPending}
            error={reply.error}
          />
        </div>
      )}
    </Dialog>
  )
}

/** Who of the platform may look at this restaurant. Only owners see and decide this. */
function Grants({ refresh }: { refresh: string[] }) {
  const { api } = useRestaurant()
  const list = useQuery({
    queryKey: [...refresh, 'access'],
    queryFn: ({ signal }) =>
      apiGet<Schemas['AccessGrantPage']>(`${api}/support-access/?limit=20`, signal),
    refetchInterval: 60_000,
  })
  const act = useAction(
    ({ id, step }: { id: string; step: 'approve' | 'refuse' | 'end' }) =>
      apiPost(`${api}/support-access/${id}/${step}/`),
    { refresh: [refresh], success: 'Saved' },
  )
  const rows = list.data?.results.filter((grant) => grant.is_active || grant.status === 'requested')
  if (!rows?.length) return <ErrorNotice error={list.error} />
  return (
    <section className="mb-8">
      <h2 className="text-lg font-bold">Looking at your restaurant</h2>
      <p className="mb-3 text-muted">
        Support can only look, never change anything, and the audit log shows what they opened.
      </p>
      <ErrorNotice error={act.error} />
      <ul className="grid gap-3 lg:grid-cols-2">
        {rows.map((grant) => (
          <GrantCard key={grant.id} grant={grant}>
            {grant.is_active ? (
              <Button
                size="small"
                variant="danger"
                busy={act.isPending}
                onClick={() => act.mutate({ id: grant.id, step: 'end' })}
              >
                End it now
              </Button>
            ) : (
              <>
                <Button
                  size="small"
                  variant="primary"
                  busy={act.isPending}
                  onClick={() => act.mutate({ id: grant.id, step: 'approve' })}
                >
                  Allow
                </Button>
                <Button size="small" onClick={() => act.mutate({ id: grant.id, step: 'refuse' })}>
                  Refuse
                </Button>
              </>
            )}
          </GrantCard>
        ))}
      </ul>
    </section>
  )
}
