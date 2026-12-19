import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiGet, apiPost, withQuery, type Schemas } from '../../api/client'
import { Checkbox, Field, Form, fieldErrors } from '../../components/form'
import {
  Badge,
  Button,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  More,
  Notice,
  PageHeader,
  Table,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatDate, formatDateTime, words } from '../../lib/format'
import { ChoosePlanDialog } from './PlansPage'
import { usePlatformCan } from './PlatformLayout'

type Restaurant = Schemas['PlatformRestaurant']
interface DialogProps {
  restaurant: Restaurant
  onClose: () => void
}

export function RestaurantsPage() {
  const allowed = usePlatformCan()
  const [opened, setOpened] = useState<{ what: 'status' | 'recovery' | 'plan'; restaurant: Restaurant }>()
  const list = useInfiniteQuery({
    queryKey: ['platform-restaurants'],
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['PlatformRestaurantPage']>(
        withQuery('/platform/restaurants/', { cursor: pageParam }),
        signal,
      ),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
  })
  const rows = list.data?.pages.flatMap((page) => page.results) ?? []
  const close = () => setOpened(undefined)
  return (
    <>
      <PageHeader
        title="Restaurants"
        intro="Account details only. What happens inside a restaurant is not visible here."
      />
      <ErrorNotice error={list.error} retry={() => void list.refetch()} />
      {list.isPending && <Loading />}
      {list.data && rows.length === 0 && <Empty title="No restaurants yet" />}
      {rows.length > 0 && (
        <Table head={['Name', 'Web address', 'Since', 'Plan', 'Status', '']}>
          {rows.map((restaurant) => (
            <tr key={restaurant.id}>
              <td className="font-medium">{restaurant.name}</td>
              <td className="text-muted">/r/{restaurant.slug}</td>
              <td className="whitespace-nowrap">{formatDate(restaurant.created_at)}</td>
              <td className={restaurant.plan ? '' : 'text-muted'}>
                {restaurant.plan ?? 'No limits'}
              </td>
              <td>
                {restaurant.status === 'active' ? (
                  <Badge tone="good">Active</Badge>
                ) : (
                  <Badge tone="bad">Suspended</Badge>
                )}
              </td>
              <td>
                <div className="flex flex-wrap justify-end gap-2">
                  {allowed('platform.ownership.recover') && (
                    <Button size="small" onClick={() => setOpened({ what: 'recovery', restaurant })}>
                      Recovery
                    </Button>
                  )}
                  {allowed('platform.restaurant.manage') && (
                    <Button size="small" onClick={() => setOpened({ what: 'plan', restaurant })}>
                      Plan
                    </Button>
                  )}
                  {allowed('platform.restaurant.manage') && (
                    <Button size="small" onClick={() => setOpened({ what: 'status', restaurant })}>
                      {restaurant.status === 'active' ? 'Suspend' : 'Reinstate'}
                    </Button>
                  )}
                </div>
              </td>
            </tr>
          ))}
        </Table>
      )}
      <More query={list} />
      {opened?.what === 'status' && <StatusDialog restaurant={opened.restaurant} onClose={close} />}
      {opened?.what === 'plan' && <ChoosePlanDialog restaurant={opened.restaurant} onClose={close} />}
      {opened?.what === 'recovery' && (
        <RecoveryDialog restaurant={opened.restaurant} onClose={close} />
      )}
    </>
  )
}

function StatusDialog({ restaurant, onClose }: DialogProps) {
  const active = restaurant.status === 'active'
  const action = active ? 'suspend' : 'reinstate'
  const change = useAction(
    (values: Record<string, string>) =>
      apiPost(`/platform/restaurants/${restaurant.id}/${action}/`, values),
    {
      refresh: [['platform-restaurants']],
      success: active ? 'Suspended' : 'Reinstated',
      onSuccess: onClose,
    },
  )
  return (
    <Dialog title={`${words(action)} ${restaurant.name}`} onClose={onClose}>
      <Form onSubmit={change.mutate} error={change.error}>
        <p>
          {active
            ? 'Nobody at the restaurant can work with it until it is reinstated. Nothing is deleted, and owners can still export their data. Owners are told by email.'
            : 'Everyone at the restaurant can work again. Owners are told by email.'}
        </p>
        {active && (
          <Field
            name="reason"
            label="Reason, for the audit log"
            maxLength={500}
            errors={fieldErrors(change.error)}
          />
        )}
        <Button type="submit" variant={active ? 'danger' : 'primary'} busy={change.isPending}>
          {words(action)}
        </Button>
      </Form>
    </Dialog>
  )
}

const METHODS: Record<Schemas['MethodsEnum'], string> = {
  business_registration: 'Business registration',
  government_id: 'Government ID',
  known_phone_number: 'Call to a phone number known from before',
  in_person: 'In person',
  video_call: 'Video call',
}

function RecoveryDialog({ restaurant, onClose }: DialogProps) {
  const path = `/platform/restaurants/${restaurant.id}/recoveries/`
  const key = ['recoveries', restaurant.id]
  const list = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiGet<Schemas['RecoveryList']>(path, signal),
  })
  const cancel = useAction((id: string) => apiPost(`${path}${id}/cancel/`), {
    refresh: [key],
    success: 'Recovery cancelled',
  })
  const running = list.data?.results.find((entry) => entry.status === 'waiting')
  return (
    <Dialog title={`Recover ownership of ${restaurant.name}`} onClose={onClose} wide>
      <ErrorNotice error={list.error ?? cancel.error} />
      {list.isPending && <Loading />}
      {running && (
        <Notice tone="warn">
          <p>
            A recovery for {running.email} is running. It can take effect from{' '}
            {running.not_before && formatDateTime(running.not_before)} and ends on{' '}
            {formatDateTime(running.expires_at)}.
          </p>
          <Button
            className="mt-3"
            busy={cancel.isPending}
            onClick={() => cancel.mutate(running.id)}
          >
            Cancel it
          </Button>
        </Notice>
      )}
      {list.data && !running && <RecoveryForm path={path} name={restaurant.name} refresh={key} />}
      {!!list.data?.results.length && (
        <section className="mt-8">
          <h3 className="font-semibold">All recoveries</h3>
          <ul className="mt-2 text-muted">
            {list.data.results.map((entry) => (
              <li key={entry.id}>
                {formatDate(entry.created_at)}: {words(entry.status)}
              </li>
            ))}
          </ul>
        </section>
      )}
    </Dialog>
  )
}

function RecoveryForm({ path, name, refresh }: { path: string; name: string; refresh: string[] }) {
  const [methods, setMethods] = useState<string[]>([])
  const [replaces, setReplaces] = useState(false)
  const start = useAction(
    ({ email, case: reference, confirm_name }: Record<string, string>) =>
      apiPost(path, { email, case: reference, confirm_name, methods, replaces_owners: replaces }),
    { refresh: [refresh], success: 'Recovery started. All owners were told.' },
  )
  const errors = fieldErrors(start.error)
  return (
    <Form onSubmit={start.mutate} error={start.error}>
      <p className="text-muted">
        Only for an owner who has lost both their account and their mailbox. Nothing happens for 7
        days, and current owners can stop it.
      </p>
      <Field
        name="email"
        label="Email of their new account"
        type="email"
        maxLength={254}
        errors={errors}
      />
      <fieldset>
        <legend className="text-sm font-medium">
          How you verified the person, in at least two ways
        </legend>
        {Object.entries(METHODS).map(([value, label]) => (
          <Checkbox
            key={value}
            label={label}
            checked={methods.includes(value)}
            onChange={(event) =>
              setMethods(
                event.target.checked ? [...methods, value] : methods.filter((m) => m !== value),
              )
            }
          />
        ))}
        {errors.methods && <p className="text-sm text-bad">{errors.methods.join(' ')}</p>}
      </fieldset>
      <Field
        name="case"
        label="Reference to the file with the evidence"
        maxLength={60}
        hint="No personal details here."
        errors={errors}
      />
      <Checkbox
        label="All current owners lose their access"
        checked={replaces}
        onChange={(event) => setReplaces(event.target.checked)}
      />
      <Field
        name="confirm_name"
        label={`Type the restaurant's name: ${name}`}
        autoComplete="off"
        maxLength={150}
        errors={errors}
      />
      <Button type="submit" variant="primary" busy={start.isPending}>
        Start the recovery
      </Button>
    </Form>
  )
}
