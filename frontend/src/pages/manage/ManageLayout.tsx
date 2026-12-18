import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Outlet, useParams } from 'react-router'

import { ApiError, apiGet, type Schemas } from '../../api/client'
import { Shell, type NavGroup } from '../../components/Shell'
import { ButtonLink, Empty, ErrorNotice, Loading } from '../../components/ui'
import {
  can,
  CurrentRestaurant,
  useRestaurant,
  type Access,
  type PermissionName,
} from '../../lib/restaurant'
import type { Me } from '../../lib/session'
import { SignedIn } from '../account/SignIn'

export function ManageLayout() {
  const { restaurantId = '' } = useParams()
  return <SignedIn>{(me) => <Restaurant key={restaurantId} me={me} id={restaurantId} />}</SignedIn>
}

function Restaurant({ me, id }: { me: Me; id: string }) {
  const api = `/restaurants/${id}`
  const stored = `branch:${id}`
  const [chosen, setChosen] = useState(() => localStorage.getItem(stored))
  const restaurant = useQuery({
    queryKey: ['restaurant', id],
    queryFn: ({ signal }) => apiGet<Schemas['Restaurant']>(`${api}/`, signal),
  })
  const access = useQuery({
    queryKey: ['access', id],
    queryFn: ({ signal }) => apiGet<Access>(`${api}/access/`, signal),
    refetchInterval: 60_000, // So a change of someone's role also changes their menu.
  })

  const error = restaurant.error ?? access.error
  if (error instanceof ApiError && error.code === 'restaurant_suspended') {
    const owner = me.restaurants.find((entry) => entry.id === id)?.is_owner
    return (
      <main className="mx-auto max-w-xl px-6 py-16">
        <h1 className="text-2xl font-semibold">This restaurant is suspended</h1>
        <p className="mt-4">
          The platform has suspended it. Its records are kept, but nobody can work with it now.
          Contact the platform for details.
        </p>
        {owner && (
          <ButtonLink to={`/export/${id}`} className="mt-6">
            Export the restaurant&apos;s data
          </ButtonLink>
        )}
      </main>
    )
  }
  // A short interruption must not take away a screen that is in use.
  if (error && (!restaurant.data || !access.data || error instanceof ApiError)) {
    const missing = error instanceof ApiError && error.status === 404
    return (
      <main className="mx-auto max-w-xl px-6 py-16">
        {missing ? (
          <>
            <h1 className="text-2xl font-semibold">Restaurant not found</h1>
            <p className="mt-4">It does not exist, or you do not work there.</p>
            <ButtonLink to="/home" className="mt-6">
              Go to my account
            </ButtonLink>
          </>
        ) : (
          <ErrorNotice
            error={error}
            retry={() => void Promise.all([restaurant.refetch(), access.refetch()])}
          />
        )}
      </main>
    )
  }
  if (!restaurant.data || !access.data) {
    return (
      <main className="px-6 py-10">
        <Loading />
      </main>
    )
  }

  const branches = access.data.branches
  const branch = branches.find((entry) => entry.id === chosen) ?? branches[0] ?? null
  function setBranch(next: string) {
    localStorage.setItem(stored, next) // A kitchen screen stays at its branch after a restart.
    setChosen(next)
  }
  return (
    <CurrentRestaurant
      value={{ me, id, api, restaurant: restaurant.data, access: access.data, branch, setBranch }}
    >
      <ManageShell />
    </CurrentRestaurant>
  )
}

/** A link shows up once the person holds any of its permissions, at the chosen branch. */
type Entry = [path: string, label: string, ...needs: (PermissionName | 'member')[]]
const MENU: { title?: string; atBranch?: boolean; entries: Entry[] }[] = [
  { entries: [['', 'Overview', 'member']] },
  {
    title: 'Today',
    atBranch: true,
    entries: [
      ['tables', 'Tables', 'table.view'],
      ['menu-today', "Today's menu", 'member'],
    ],
  },
  {
    title: 'Team',
    entries: [
      ['staff', 'Staff', 'staff.view'],
      ['roles', 'Roles', 'staff.view'],
    ],
  },
  {
    title: 'Restaurant',
    entries: [
      ['menu', 'Menu and prices', 'menu.edit'],
      ['settings', 'Settings', 'restaurant.settings'],
      ['owners', 'Owners', 'ownership.manage'],
      ['audit-log', 'Audit log', 'audit.view'],
      ['export', 'Data export', 'data.export'],
    ],
  },
]

function ManageShell() {
  const { me, id, restaurant, access, branch, setBranch } = useRestaurant()

  function visible(atBranch: boolean | undefined, need: PermissionName | 'member') {
    if (need === 'member') return !atBranch || !!branch
    return atBranch ? !!branch && can(access, need, branch.id) : can(access, need)
  }

  const groups: NavGroup[] = MENU.map(({ title, atBranch, entries }) => ({
    title,
    links: entries
      .filter(([, , ...needs]) => needs.some((need) => visible(atBranch, need)))
      .map(([path, label]) => ({
        to: path ? `/manage/${id}/${path}` : `/manage/${id}`,
        label,
        end: !path,
      })),
  }))
  return (
    <Shell
      me={me}
      name={restaurant.name}
      groups={groups}
      tools={
        access.branches.length > 1 && (
          <label className="block text-sm text-muted">
            Branch
            <select
              value={branch?.id}
              onChange={(event) => setBranch(event.target.value)}
              className="mt-1 min-h-10 w-full rounded-md border border-line bg-surface px-2 text-base text-ink"
            >
              {access.branches.map((entry) => (
                <option key={entry.id} value={entry.id}>
                  {entry.name}
                </option>
              ))}
            </select>
          </label>
        )
      }
    >
      <Outlet />
    </Shell>
  )
}

/** Around pages about one branch. Changing the branch starts the page afresh. */
export function BranchPage() {
  const { branch } = useRestaurant()
  if (!branch) {
    return (
      <Empty title="You are not assigned to a branch yet">
        Ask an owner or manager to give you a role at a branch.
      </Empty>
    )
  }
  return <Outlet key={branch.id} />
}
