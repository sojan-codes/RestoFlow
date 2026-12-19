import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiGet, apiPost, apiPut, type Schemas } from '../../api/client'
import { Checkbox, Field, Form, Select, fieldErrors } from '../../components/form'
import {
  Badge,
  Button,
  Dialog,
  ErrorNotice,
  Loading,
  PageHeader,
  Table,
} from '../../components/ui'
import { useAction } from '../../lib/action'

type Staff = Schemas['Staff']

const ROLE = { owner: 'Platform Owner', admin: 'Administrator', support: 'Support' }
/** What an administrator can be given. Everything else belongs to the Platform Owner. */
const GRANTS: Record<string, string> = {
  'platform.application.review': 'Review applications',
  'platform.restaurant.view': 'See restaurant accounts',
  'platform.restaurant.manage': 'Suspend and reinstate restaurants',
  'platform.analytics.view': 'See platform analytics',
  'platform.audit.view': 'Read the platform audit log',
  'platform.support.handle': 'Handle support requests',
}
const FOR_SUPPORT = ['platform.restaurant.view', 'platform.support.handle']

const choices = (role: string) =>
  Object.keys(GRANTS).filter((name) => role === 'admin' || FOR_SUPPORT.includes(name))

export function PlatformStaffPage() {
  const [editing, setEditing] = useState<Staff | 'new' | null>(null)
  const staff = useQuery({
    queryKey: ['platform-staff'],
    queryFn: ({ signal }) => apiGet<Schemas['StaffList']>('/platform/staff/', signal),
  })
  return (
    <>
      <PageHeader
        title="Platform staff"
        intro="They work for the platform, and see inside a restaurant only when its owner lets them."
        actions={
          <Button variant="primary" onClick={() => setEditing('new')}>
            Appoint someone
          </Button>
        }
      />
      <ErrorNotice error={staff.error} retry={() => void staff.refetch()} />
      {staff.isPending && <Loading />}
      {staff.data && (
        <Table head={['Person', 'Role', 'May', '']}>
          {staff.data.results.map((person) => (
            <tr key={person.id}>
              <td>
                <span className="font-medium">{person.full_name}</span>
                <span className="block text-sm text-muted">{person.email}</span>
              </td>
              <td>
                {ROLE[person.role]} {!person.is_active && <Badge>Removed</Badge>}
              </td>
              <td className="text-sm text-muted">
                {person.role === 'owner'
                  ? 'Everything'
                  : person.permissions.map((name) => GRANTS[name] ?? name).join(', ')}
              </td>
              <td className="text-right">
                {person.role !== 'owner' && person.is_active && (
                  <Button size="small" onClick={() => setEditing(person)}>
                    Change
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
      {editing && (
        <StaffDialog person={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />
      )}
    </>
  )
}

function StaffDialog({ person, onClose }: { person: Staff | null; onClose: () => void }) {
  const [role, setRole] = useState<string>(person?.role ?? 'admin')
  const [held, setHeld] = useState<string[]>(person?.permissions ?? [])
  const options = { refresh: [['platform-staff']], onSuccess: onClose }
  const save = useAction(
    (values: Record<string, string>) => {
      const permissions = choices(role).filter((name) => held.includes(name))
      return person
        ? apiPut(`/platform/staff/${person.id}/`, { role, permissions })
        : apiPost('/platform/staff/', { email: values.email, role, permissions })
    },
    { ...options, success: 'Saved' },
  )
  const remove = useAction(() => apiPost(`/platform/staff/${person?.id}/remove/`), {
    ...options,
    success: 'Removed from the platform staff',
  })
  const errors = fieldErrors(save.error)
  return (
    <Dialog title={person ? person.full_name : 'Appoint someone'} onClose={onClose}>
      <Form onSubmit={save.mutate} error={save.error}>
        {!person && (
          <Field
            name="email"
            label="Their email"
            type="email"
            maxLength={254}
            hint="They need an account already."
            errors={errors}
          />
        )}
        <Select name="role" label="Role" value={role} onChange={setRole} errors={errors}>
          <option value="admin">Administrator</option>
          <option value="support">Support</option>
        </Select>
        <fieldset>
          <legend className="text-sm font-medium">What they may do</legend>
          {choices(role).map((name) => (
            <Checkbox
              key={name}
              label={GRANTS[name]}
              checked={held.includes(name)}
              onChange={(event) =>
                setHeld(event.target.checked ? [...held, name] : held.filter((p) => p !== name))
              }
            />
          ))}
          {errors.permissions && (
            <p className="text-sm text-bad">{errors.permissions.join(' ')}</p>
          )}
        </fieldset>
        <ErrorNotice error={remove.error} />
        <div className="flex flex-wrap justify-between gap-3">
          <Button type="submit" variant="primary" busy={save.isPending}>
            Save
          </Button>
          {person && (
            <Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
              Remove from staff
            </Button>
          )}
        </div>
      </Form>
    </Dialog>
  )
}
