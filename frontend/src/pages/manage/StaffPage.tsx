import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiGet, apiPost, withQuery, type FieldErrors, type Schemas } from '../../api/client'
import { Field, Form, Select, fieldErrors } from '../../components/form'
import {
  Badge,
  Button,
  Dialog,
  ErrorNotice,
  Loading,
  More,
  Notice,
  PageHeader,
  Table,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { PERMISSION, grouped, permissionLabel } from '../../lib/permissions'
import { useCan, useRestaurant, useRoles } from '../../lib/restaurant'

type Member = Schemas['Member']

const STATUS = {
  active: <Badge tone="good">Active</Badge>,
  invited: <Badge tone="info">Invited</Badge>,
  suspended: <Badge tone="bad">Suspended</Badge>,
  removed: <Badge>Removed</Badge>,
}

const place = (branch: Schemas['NamedBranch'] | null) => branch?.name ?? 'Every branch'

/** "" stands for every branch, which the API wants as null. */
const branchId = (value?: string) => value || null

export function StaffPage() {
  const { api, id } = useRestaurant()
  const allowed = useCan()
  const [inviting, setInviting] = useState(false)
  const [openId, setOpenId] = useState<string | null>(null)
  const members = useInfiniteQuery({
    queryKey: ['members', id],
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['MemberPage']>(withQuery(`${api}/members/`, { cursor: pageParam }), signal),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
  })
  const rows = members.data?.pages.flatMap((page) => page.results) ?? []
  const opened = rows.find((member) => member.id === openId)
  return (
    <>
      <PageHeader
        title="Staff"
        intro="People join by accepting an invitation from their own account."
        actions={
          allowed('staff.manage') && (
            <Button variant="primary" onClick={() => setInviting(true)}>
              Invite someone
            </Button>
          )
        }
      />
      <ErrorNotice error={members.error} retry={() => void members.refetch()} />
      {members.isPending && <Loading />}
      {members.data && (
        <Table head={['Person', 'Roles', 'Status', '']}>
          {rows.map((member) => (
            <tr key={member.id}>
              <td>
                <span className="font-medium">{member.full_name || member.email}</span>
                {member.full_name && (
                  <span className="block text-sm text-muted">{member.email}</span>
                )}
              </td>
              <td>
                {member.is_owner && 'Owner'}
                {member.assignments.map((held) => (
                  <span key={held.id} className="block">
                    {held.role.name}
                    <span className="text-muted"> · {place(held.branch)}</span>
                  </span>
                ))}
                {member.overrides.length > 0 && (
                  <span className="block text-sm text-muted">
                    {member.overrides.length === 1
                      ? '1 exception'
                      : `${member.overrides.length} exceptions`}
                  </span>
                )}
              </td>
              <td>{STATUS[member.status]}</td>
              <td className="text-right">
                {!member.is_owner && allowed('staff.manage') && (
                  <Button
                    size="small"
                    onClick={() => setOpenId(member.id)}
                    aria-label={`Manage ${member.full_name || member.email}`}
                  >
                    Manage
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
      <More query={members} />
      {inviting && <InviteDialog onClose={() => setInviting(false)} />}
      {opened && <MemberDialog member={opened} onClose={() => setOpenId(null)} />}
    </>
  )
}

function RoleSelect({ errors }: { errors: FieldErrors }) {
  const roles = useRoles()
  return (
    <Select name="role_id" label="Role" errors={errors}>
      {roles.data?.map((role) => (
        <option key={role.id} value={role.id}>
          {role.name}
        </option>
      ))}
    </Select>
  )
}

function BranchSelect({ errors }: { errors: FieldErrors }) {
  const { access } = useRestaurant()
  // Something at every branch can be given only by someone who manages staff at every branch.
  const everywhere = access.is_owner || access.everywhere.includes('staff.manage')
  const places = access.branches.filter((branch) => branch.permissions.includes('staff.manage'))
  return (
    <Select name="branch_id" label="Branch" errors={errors} canBeEmpty={everywhere}>
      {places.map((branch) => (
        <option key={branch.id} value={branch.id}>
          {branch.name}
        </option>
      ))}
      {everywhere && <option value="">Every branch</option>}
    </Select>
  )
}

function InviteDialog({ onClose }: { onClose: () => void }) {
  const { api, id } = useRestaurant()
  const invite = useAction(
    (values: Record<string, string>) =>
      apiPost(`${api}/members/`, {
        email: values.email,
        assignments: [{ role_id: values.role_id, branch_id: branchId(values.branch_id) }],
      }),
    { refresh: [['members', id]], success: 'Invitation sent', onSuccess: onClose },
  )
  const errors = fieldErrors(invite.error)
  return (
    <Dialog title="Invite someone" onClose={onClose}>
      <Form onSubmit={invite.mutate} error={invite.error}>
        <Field
          name="email"
          label="Their email"
          type="email"
          maxLength={254}
          hint="They need an account with exactly this address. The link works for 7 days."
          errors={errors}
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <RoleSelect errors={errors} />
          <BranchSelect errors={errors} />
        </div>
        <Button type="submit" variant="primary" busy={invite.isPending}>
          Send invitation
        </Button>
      </Form>
    </Dialog>
  )
}

function MemberDialog({ member, onClose }: { member: Member; onClose: () => void }) {
  const { api, id } = useRestaurant()
  const path = `${api}/members/${member.id}`
  const refresh = [['members', id]]
  const name = member.full_name || member.email
  const act = useAction((action: string) => apiPost(`${path}/${action}/`), { refresh })
  const addRole = useAction(
    (values: Record<string, string>) =>
      apiPost(`${path}/roles/`, { role_id: values.role_id, branch_id: branchId(values.branch_id) }),
    { refresh, success: 'Role added' },
  )
  const roleErrors = fieldErrors(addRole.error)

  return (
    <Dialog title={name} onClose={onClose} wide>
      <div className="space-y-8">
        <ErrorNotice error={act.error} />
        <section>
          <h3 className="font-semibold">Roles</h3>
          {member.assignments.length === 0 && (
            <p className="mt-2 text-muted">No role, so no access to any branch.</p>
          )}
          <ul className="mt-2 divide-y divide-line">
            {member.assignments.map((held) => (
              <li key={held.id} className="flex items-center justify-between gap-4 py-2">
                <span>
                  {held.role.name}
                  <span className="text-muted"> · {place(held.branch)}</span>
                </span>
                <Button
                  size="small"
                  variant="danger"
                  busy={act.isPending}
                  onClick={() => act.mutate(`roles/${held.id}/remove`)}
                  aria-label={`Take away ${held.role.name} at ${place(held.branch)}`}
                >
                  Take away
                </Button>
              </li>
            ))}
          </ul>
          <Form onSubmit={addRole.mutate} error={addRole.error} className="mt-3 space-y-3">
            <div className="grid gap-4 sm:grid-cols-2">
              <RoleSelect errors={roleErrors} />
              <BranchSelect errors={roleErrors} />
            </div>
            <Button type="submit" size="small" busy={addRole.isPending}>
              Add role
            </Button>
          </Form>
        </section>
        {member.status !== 'invited' && (
          <Exceptions
            member={member}
            remove={(override) => act.mutate(`overrides/${override}/remove`)}
          />
        )}
        <section className="flex flex-wrap gap-3 border-t border-line pt-5">
          {member.status === 'active' && (
            <Button busy={act.isPending} onClick={() => act.mutate('suspend')}>
              Suspend for now
            </Button>
          )}
          {member.status === 'suspended' && (
            <Button busy={act.isPending} onClick={() => act.mutate('reinstate')}>
              Give access back
            </Button>
          )}
          <RemoveMember member={member} onDone={onClose} />
        </section>
      </div>
    </Dialog>
  )
}

function RemoveMember({ member, onDone }: { member: Member; onDone: () => void }) {
  const { api, id } = useRestaurant()
  const [asking, setAsking] = useState(false)
  const invited = member.status === 'invited'
  const name = member.full_name || member.email
  const remove = useAction(() => apiPost(`${api}/members/${member.id}/remove/`), {
    refresh: [['members', id]],
    success: invited ? 'Invitation cancelled' : `${name} was removed`,
    onSuccess: onDone,
  })
  if (!asking) {
    return (
      <Button variant="danger" onClick={() => setAsking(true)}>
        {invited ? 'Cancel invitation' : 'Remove from the team'}
      </Button>
    )
  }
  return (
    <Notice tone="bad">
      <p>
        {invited
          ? 'The invitation stops working.'
          : `${name} loses all access at once, and gets nothing back if invited again.`}
      </p>
      <ErrorNotice error={remove.error} />
      <div className="mt-3 flex gap-2">
        <Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
          {invited ? 'Yes, cancel it' : 'Yes, remove'}
        </Button>
        <Button onClick={() => setAsking(false)}>Keep</Button>
      </div>
    </Notice>
  )
}

function Exceptions({ member, remove }: { member: Member; remove: (id: string) => void }) {
  const { api, id } = useRestaurant()
  const tier = member.assignments.some((held) => held.role.tier === 'manager')
    ? 'manager'
    : 'employee'
  const list = useQuery({
    queryKey: ['permissions', id],
    queryFn: ({ signal }) => apiGet<Schemas['PermissionList']>(`${api}/permissions/`, signal),
  })
  const names = list.data?.results.filter((p) => p.allowed_in.includes(tier)).map((p) => p.name)
  const add = useAction(
    (values: Record<string, string>) =>
      apiPost(`${api}/members/${member.id}/overrides/`, {
        permission: values.permission,
        effect: values.effect,
        branch_id: branchId(values.branch_id),
      }),
    { refresh: [['members', id]], success: 'Exception saved' },
  )
  const errors = fieldErrors(add.error)
  return (
    <section>
      <h3 className="font-semibold">Exceptions for this person</h3>
      <p className="text-sm text-muted">
        Allow or refuse one thing, whatever their roles say. Refusing always wins.
      </p>
      <ul className="mt-2 divide-y divide-line">
        {member.overrides.map((override) => (
          <li key={override.id} className="flex items-center justify-between gap-4 py-2">
            <span>
              <Badge tone={override.effect === 'allow' ? 'good' : 'bad'}>
                {override.effect === 'allow' ? 'Allowed' : 'Refused'}
              </Badge>{' '}
              {permissionLabel(override.permission)}
              <span className="text-muted">
                {' · '}
                {place(override.branch)}
                {override.set_by_owner && ' · set by an owner'}
              </span>
            </span>
            <Button size="small" onClick={() => remove(override.id)}>
              Undo
            </Button>
          </li>
        ))}
      </ul>
      <Form onSubmit={add.mutate} error={add.error} className="mt-3 space-y-3">
        <div className="grid gap-4 sm:grid-cols-3">
          <Select name="effect" label="Do what" errors={errors}>
            <option value="allow">Allow</option>
            <option value="deny">Refuse</option>
          </Select>
          <Select name="permission" label="Permission" errors={errors}>
            {grouped(names ?? []).map(([title, found]) => (
              <optgroup key={title} label={title}>
                {found.map((name) => (
                  <option key={name} value={name}>
                    {PERMISSION[name]}
                  </option>
                ))}
              </optgroup>
            ))}
          </Select>
          <BranchSelect errors={errors} />
        </div>
        <Button type="submit" size="small" busy={add.isPending}>
          Add exception
        </Button>
      </Form>
    </section>
  )
}
