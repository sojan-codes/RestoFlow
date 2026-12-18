import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiGet, apiPost, type Schemas } from '../../api/client'
import { Field, Form, fieldErrors } from '../../components/form'
import {
  Badge,
  Button,
  Card,
  Dialog,
  ErrorNotice,
  Loading,
  Notice,
  PageHeader,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatDateTime } from '../../lib/format'
import { useRestaurant } from '../../lib/restaurant'

type Owner = Schemas['Owner']
type Change = Schemas['OwnershipChange']
type Asking = { kind: 'invite' | 'transfer' } | { kind: 'remove'; owner: Owner }

const KIND: Record<Schemas['OwnershipKindEnum'], string> = {
  first: 'First owner invited',
  add: 'Adding an owner',
  transfer: 'Transferring ownership',
  remove: 'Removing an owner',
  recovery: 'Recovery started by the platform',
}

function progress(change: Change) {
  if (change.status === 'unconfirmed') return 'waiting for the link in the email to be opened'
  if (change.not_before && new Date(change.not_before) > new Date()) {
    return `can take effect from ${formatDateTime(change.not_before)}`
  }
  return `waiting for them to accept, until ${formatDateTime(change.expires_at)}`
}

export function OwnersPage() {
  const { api, id, me } = useRestaurant()
  const [asking, setAsking] = useState<Asking | null>(null)
  const query = useQuery({
    queryKey: ['owners', id],
    queryFn: ({ signal }) => apiGet<Schemas['Owners']>(`${api}/owners/`, signal),
  })
  const cancel = useAction((change: string) => apiPost(`${api}/owners/changes/${change}/cancel/`), {
    refresh: [['owners', id]],
    success: 'Cancelled. All owners were told.',
  })
  const owners = query.data?.owners ?? []
  return (
    <>
      <PageHeader
        title="Owners"
        intro="Owners are equal and control everything. Each change needs your password and a link sent to your email."
        actions={
          <>
            <Button onClick={() => setAsking({ kind: 'transfer' })}>Transfer my ownership</Button>
            <Button variant="primary" onClick={() => setAsking({ kind: 'invite' })}>
              Add an owner
            </Button>
          </>
        }
      />
      <ErrorNotice error={query.error ?? cancel.error} />
      {query.isPending && <Loading />}
      {query.data?.changes.map((change) => (
        <div key={change.id} className="mb-4">
          <Notice tone="warn">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <p className="font-medium">{KIND[change.kind]}</p>
                <p>
                  {change.email || owners.find((o) => o.id === change.target_id)?.full_name}
                  {' · '}
                  {progress(change)}
                </p>
              </div>
              <Button busy={cancel.isPending} onClick={() => cancel.mutate(change.id)}>
                Stop this
              </Button>
            </div>
          </Notice>
        </div>
      ))}
      {owners.length > 0 && (
        <Card>
          <ul className="divide-y divide-line">
            {owners.map((owner) => (
              <li
                key={owner.id}
                className="flex flex-wrap items-center justify-between gap-4 py-3"
              >
                <div>
                  <p className="font-medium">
                    {owner.full_name} {owner.email === me.email && <Badge>You</Badge>}
                  </p>
                  <p className="text-sm text-muted">{owner.email}</p>
                </div>
                {owners.length > 1 && (
                  <Button
                    variant="danger"
                    size="small"
                    onClick={() => setAsking({ kind: 'remove', owner })}
                  >
                    {owner.email === me.email ? 'Step down' : 'Remove'}
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}
      {asking && <OwnerDialog asking={asking} onClose={() => setAsking(null)} />}
    </>
  )
}

const TITLE = {
  invite: 'Add an owner',
  transfer: 'Transfer my ownership',
  remove: 'Remove an owner',
}

function OwnerDialog({ asking, onClose }: { asking: Asking; onClose: () => void }) {
  const { api, id, restaurant } = useRestaurant()
  const [sent, setSent] = useState(false)
  const path = asking.kind === 'remove' ? `${asking.owner.id}/remove` : asking.kind
  const ask = useAction(
    (values: Record<string, string>) => apiPost(`${api}/owners/${path}/`, values),
    { refresh: [['owners', id]], onSuccess: () => setSent(true) },
  )
  const errors = fieldErrors(ask.error)
  if (sent) {
    return (
      <Dialog title="Check your email" onClose={onClose}>
        <p>We sent you a link. Open it within 24 hours to go ahead. Nothing has changed yet.</p>
        <Button className="mt-5" onClick={onClose}>
          Close
        </Button>
      </Dialog>
    )
  }
  return (
    <Dialog title={TITLE[asking.kind]} onClose={onClose}>
      <Form onSubmit={ask.mutate} error={ask.error}>
        <p>
          {asking.kind === 'invite' &&
            'The new owner will control everything, and could also remove you.'}
          {asking.kind === 'transfer' &&
            'Once the new owner accepts, you lose all access to this restaurant.'}
          {asking.kind === 'remove' && `${asking.owner.full_name} will lose all access.`}
        </p>
        {asking.kind !== 'remove' && (
          <Field
            name="email"
            label="Email of the new owner"
            type="email"
            maxLength={254}
            errors={errors}
          />
        )}
        <Field
          name="confirm_name"
          label={`Type the restaurant's name: ${restaurant.name}`}
          autoComplete="off"
          maxLength={150}
          errors={errors}
        />
        <Button type="submit" variant="primary" busy={ask.isPending}>
          Continue
        </Button>
      </Form>
    </Dialog>
  )
}
