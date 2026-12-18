import { useQuery } from '@tanstack/react-query'
import {
  BookOpenText,
  Boxes,
  CalendarCheck,
  CalendarDays,
  ChefHat,
  ClipboardList,
  ConciergeBell,
  Crown,
  HandCoins,
  HardDriveDownload,
  LayoutDashboard,
  ListTodo,
  QrCode,
  ReceiptText,
  ScrollText,
  Settings,
  ShieldCheck,
  TicketPercent,
  Truck,
  UsersRound,
  UtensilsCrossed,
  Wallet,
  type LucideIcon,
} from 'lucide-react'
import { useState } from 'react'
import { Outlet, useParams } from 'react-router'

import { ApiError, apiGet, type Schemas } from '../../api/client'
import { NotificationBell } from '../../components/Notifications'
import { Shell, ShellSelect, type NavGroup } from '../../components/Shell'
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
type Entry = [
  path: string,
  label: string,
  icon: LucideIcon,
  ...needs: (PermissionName | 'member')[],
]
const MENU: { title?: string; atBranch?: boolean; entries: Entry[] }[] = [
  { entries: [['', 'Overview', LayoutDashboard, 'member']] },
  {
    title: 'Today',
    atBranch: true,
    entries: [
      ['service', 'Service', ConciergeBell, 'order.view'],
      ['kitchen', 'Kitchen', ChefHat, 'kitchen.view'],
      ['orders', 'Orders', ClipboardList, 'order.view'],
      ['bills', 'Bills', ReceiptText, 'bill.view'],
      ['menu-today', "Today's menu", UtensilsCrossed, 'member'],
    ],
  },
  {
    title: 'Stock and money',
    atBranch: true,
    entries: [
      ['stock', 'Stock', Boxes, 'stock.view'],
      ['purchases', 'Purchases', Truck, 'purchase.manage'],
      ['expenses', 'Expenses', HandCoins, 'expense.manage'],
      ['close-day', 'Close the day', CalendarCheck, 'report.shift'],
    ],
  },
  {
    title: 'Set up',
    entries: [
      ['menu', 'Menu and prices', BookOpenText, 'menu.edit'],
      ['tables', 'Tables and QR codes', QrCode, 'table.manage'],
      ['offers', 'Discounts and coupons', TicketPercent, 'discount.manage'],
    ],
  },
  {
    title: 'Team',
    atBranch: true,
    entries: [
      ['shifts', 'Shifts', CalendarDays, 'shift.manage'],
      ['tasks', 'Tasks', ListTodo, 'task.manage'],
    ],
  },
  {
    title: 'People',
    entries: [
      ['staff', 'Staff', UsersRound, 'staff.view'],
      ['roles', 'Roles', ShieldCheck, 'staff.view'],
      ['pay', 'Pay', Wallet, 'salary.manage'],
    ],
  },
  {
    title: 'Restaurant',
    entries: [
      ['settings', 'Settings', Settings, 'restaurant.settings'],
      ['owners', 'Owners', Crown, 'ownership.manage'],
      ['audit-log', 'Audit log', ScrollText, 'audit.view'],
      ['export', 'Data export', HardDriveDownload, 'data.export'],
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
      .filter(([, , , ...needs]) => needs.some((need) => visible(atBranch, need)))
      .map(([path, label, icon]) => ({
        to: path ? `/manage/${id}/${path}` : `/manage/${id}`,
        label,
        icon,
        end: !path,
      })),
  }))
  return (
    <Shell
      me={me}
      name={restaurant.name}
      groups={groups}
      bell={<NotificationBell />}
      caption={access.is_owner ? 'Owner' : access.is_manager ? 'Manager' : 'Team'}
      tools={
        access.branches.length > 1 && (
          <ShellSelect label="Branch" value={branch?.id} onChange={setBranch}>
            {access.branches.map((entry) => (
              <option key={entry.id} value={entry.id}>
                {entry.name}
              </option>
            ))}
          </ShellSelect>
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
