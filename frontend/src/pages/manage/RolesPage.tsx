import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiGet, apiPost, apiPut, type Schemas } from '../../api/client'
import { Checkbox, Field, Form, Select, fieldErrors } from '../../components/form'
import {
  Badge,
  Button,
  Card,
  Dialog,
  ErrorNotice,
  Loading,
  PageHeader,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { PERMISSION, grouped } from '../../lib/permissions'
import { useRestaurant, useRoles } from '../../lib/restaurant'

type Role = Schemas['Role']

export function RolesPage() {
  const { access } = useRestaurant()
  const roles = useRoles()
  const [editing, setEditing] = useState<Role | 'new' | null>(null)
  // Roles apply at every branch, so changing them needs the permission at every branch.
  const mayEdit = access.is_owner || access.everywhere.includes('role.manage')
  return (
    <>
      <PageHeader
        title="Roles"
        intro="A role is a set of permissions. Changing it changes everyone who has it, at once."
        actions={
          mayEdit && (
            <Button variant="primary" onClick={() => setEditing('new')}>
              New role
            </Button>
          )
        }
      />
      <ErrorNotice error={roles.error} retry={() => void roles.refetch()} />
      {roles.isPending && <Loading />}
      <ul className="grid gap-4 xl:grid-cols-2">
        {roles.data?.map((role) => (
          <li key={role.id}>
            <Card className="h-full">
              <div className="flex items-start justify-between gap-4">
                <h2 className="font-semibold">
                  {role.name} {role.tier === 'manager' && <Badge tone="brand">Manager role</Badge>}
                </h2>
                {mayEdit && (access.is_owner || role.tier === 'employee') && (
                  <Button
                    size="small"
                    onClick={() => setEditing(role)}
                    aria-label={`Edit ${role.name}`}
                  >
                    Edit
                  </Button>
                )}
              </div>
              {role.permissions.length === 0 && (
                <p className="mt-3 text-muted">No permissions yet.</p>
              )}
              <dl className="mt-3 space-y-2 text-sm">
                {grouped(role.permissions).map(([title, names]) => (
                  <div key={title}>
                    <dt className="font-medium">{title}</dt>
                    <dd className="text-muted">
                      {names.map((name) => PERMISSION[name]).join(', ')}
                    </dd>
                  </div>
                ))}
              </dl>
            </Card>
          </li>
        ))}
      </ul>
      {editing && (
        <RoleDialog role={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />
      )}
    </>
  )
}

function toggled(set: Set<string>, name: string, on: boolean) {
  const next = new Set(set)
  if (on) next.add(name)
  else next.delete(name)
  return next
}

function RoleDialog({ role, onClose }: { role: Role | null; onClose: () => void }) {
  const { api, id, access } = useRestaurant()
  const [tier, setTier] = useState<string>(role?.tier ?? 'employee')
  const [held, setHeld] = useState(() => new Set(role?.permissions))
  const [given, setGiven] = useState(() => new Set(role?.may_give))
  const list = useQuery({
    queryKey: ['permissions', id],
    queryFn: ({ signal }) => apiGet<Schemas['PermissionList']>(`${api}/permissions/`, signal),
  })
  const names =
    list.data?.results.filter((p) => p.allowed_in.includes(tier)).map((p) => p.name) ?? []
  const refresh = [
    ['roles', id],
    ['members', id],
    ['access', id],
  ]
  const save = useAction(
    (values: Record<string, string>) => {
      const permissions = names.filter((name) => held.has(name))
      const may_give = tier === 'manager' ? permissions.filter((name) => given.has(name)) : []
      const data = { name: values.name, permissions, may_give }
      return role
        ? apiPut(`${api}/roles/${role.id}/`, data)
        : apiPost(`${api}/roles/`, { ...data, tier })
    },
    { refresh, success: 'Role saved', onSuccess: onClose },
  )
  const remove = useAction(() => apiPost(`${api}/roles/${role?.id}/remove/`), {
    refresh,
    success: 'Role deleted',
    onSuccess: onClose,
  })
  const errors = fieldErrors(save.error)
  const problems = [...(errors.permissions ?? []), ...(errors.may_give ?? [])]

  return (
    <Dialog title={role ? `Edit ${role.name}` : 'New role'} onClose={onClose} wide>
      <Form onSubmit={save.mutate} error={save.error}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field name="name" label="Name" maxLength={60} defaultValue={role?.name} errors={errors} />
          {!role && access.is_owner && (
            <Select name="tier" label="Kind" value={tier} onChange={setTier}>
              <option value="employee">Employee</option>
              <option value="manager">Manager, who can manage employees</option>
            </Select>
          )}
        </div>
        {list.isPending && <Loading />}
        {grouped(names).map(([title, found]) => (
          <fieldset key={title}>
            <legend className="font-semibold">{title}</legend>
            <div className={tier === 'manager' ? '' : 'sm:columns-2'}>
              {found.map((name) => (
                <div key={name} className="flex items-center justify-between gap-4">
                  <Checkbox
                    label={PERMISSION[name]}
                    checked={held.has(name)}
                    onChange={(event) => setHeld(toggled(held, name, event.target.checked))}
                  />
                  {tier === 'manager' && held.has(name) && (
                    <Checkbox
                      label={<span className="text-sm text-muted">May pass on</span>}
                      aria-label={`May pass on: ${PERMISSION[name]}`}
                      checked={given.has(name)}
                      onChange={(event) => setGiven(toggled(given, name, event.target.checked))}
                    />
                  )}
                </div>
              ))}
            </div>
          </fieldset>
        ))}
        {problems.length > 0 && <p className="text-sm text-bad">{problems.join(' ')}</p>}
        <ErrorNotice error={remove.error} />
        <div className="flex flex-wrap justify-between gap-3">
          <Button type="submit" variant="primary" busy={save.isPending}>
            Save role
          </Button>
          {role && (
            <Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
              Delete role
            </Button>
          )}
        </div>
      </Form>
    </Dialog>
  )
}
