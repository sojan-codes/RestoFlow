import { useQuery } from '@tanstack/react-query'
import {
  BookOpenText,
  Bot,
  Boxes,
  CalendarCheck,
  CalendarDays,
  CalendarHeart,
  ChartNoAxesCombined,
  ChefHat,
  ClipboardList,
  ConciergeBell,
  Crown,
  Gift,
  Globe,
  HandCoins,
  HardDriveDownload,
  LayoutDashboard,
  LayoutGrid,
  LifeBuoy,
  ListTodo,
  MessageSquareWarning,
  MessagesSquare,
  QrCode,
  ReceiptText,
  ScrollText,
  Settings,
  ShieldCheck,
  Smile,
  Star,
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
import { ButtonLink, Empty, ErrorNotice, Loading, Notice } from '../../components/ui'
import {
  can,
  canEverywhere,
  CurrentRestaurant,
  useIsMember,
  useRestaurant,
  type Access,
  type PermissionName,
} from '../../lib/restaurant'
import type { Me } from '../../lib/session'
import { TwoFactorGate } from '../account/Security'
import { SignedIn } from '../account/SignIn'

export function ManageLayout() {
  const { restaurantId = '' } = useParams()
  return (
    <SignedIn>
      {(me) => {
        const place = me.restaurants.find((entry) => entry.id === restaurantId)
        // Owners need it, and platform support whom they let in. The API insists as well.
        if (me.needs_two_factor && (place?.is_owner || (!place && me.platform))) {
          return <TwoFactorGate />
        }
        return <Restaurant key={restaurantId} me={me} id={restaurantId} />
      }}
    </SignedIn>
  )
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
      value={{
        me,
        id,
        api,
        restaurant: restaurant.data,
        access: access.data,
        branch,
        setBranch,
      }}
    >
      <ManageShell />
    </CurrentRestaurant>
  )
}

/** 'member' is for everyone inside, 'staff' only for those who work here. */
type Need = PermissionName | 'member' | 'staff'

/**
 * A link shows up once the person holds any of its permissions: at the chosen branch, or at every
 * branch for what the branches share, such as the menu.
 */
type Entry = [path: string, label: string, icon: LucideIcon, ...needs: Need[]]
const MENU: { title?: string; atBranch?: boolean; entries: Entry[] }[] = [
  {
    entries: [
      ['', 'Overview', LayoutDashboard, 'member'],
      ['reports', 'Reports', ChartNoAxesCombined, 'report.finance', 'report.staff'],
    ],
  },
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
    title: 'Guests',
    atBranch: true,
    entries: [
      ['reservations', 'Reservations', CalendarHeart, 'reservation.manage'],
      ['messages', 'Guest messages', MessagesSquare, 'conversation.handle'],
      ['reviews', 'Reviews', Star, 'review.manage'],
      ['complaints', 'Complaints', MessageSquareWarning, 'complaint.manage'],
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
      ['floor-plan', 'Floor plans', LayoutGrid, 'floor.edit'],
      ['website', 'Website', Globe, 'site.edit'],
      ['offers', 'Discounts and coupons', TicketPercent, 'discount.manage'],
      ['loyalty', 'Loyalty points', Gift, 'loyalty.manage'],
      ['chatbot', 'Chatbot', Bot, 'conversation.takeover'],
    ],
  },
  {
    title: 'Team',
    atBranch: true,
    entries: [
      ['team-chat', 'Team chat', Smile, 'staff'],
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
      ['support', 'Help', LifeBuoy, 'support.request'],
    ],
  },
]

/** What a plan of the platform can leave out. See Plan.Feature in the backend. */
const FEATURE: Record<string, Access['features'][number]> = {
  reports: 'reports',
  reservations: 'reservations',
  messages: 'chat',
  chatbot: 'chat',
  loyalty: 'loyalty',
  'floor-plan': 'floor_plans',
  website: 'website',
}

function ManageShell() {
  const { me, id, restaurant, access, branch, setBranch } = useRestaurant()

  const isMember = useIsMember()

  function visible(atBranch: boolean | undefined, path: string, need: Need) {
    const feature = FEATURE[path]
    if (feature && !access.features.includes(feature)) return false
    if (need === 'staff') return isMember && !!branch
    if (need === 'member') return !atBranch || !!branch
    if (atBranch || path === 'tables' || path === 'floor-plan') return !!branch && can(access, need, branch.id)
    // These also work for someone who may see only some of the branches.
    if (need === 'staff.view' || need.startsWith('report.')) return can(access, need)
    return canEverywhere(access, need)
  }

  const groups: NavGroup[] = MENU.map(({ title, atBranch, entries }) => ({
    title,
    links: entries
      .filter(([path, , , ...needs]) => needs.some((need) => visible(atBranch, path, need)))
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
      bell={isMember && <NotificationBell />}
      caption={
        !isMember
          ? 'Platform support, only looking'
          : access.is_owner
            ? 'Owner'
            : access.is_manager
              ? 'Manager'
              : 'Team'
      }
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
      {!isMember && (
        <div className="mb-6">
          <Notice tone="warn">
            You are looking as platform support. You can change nothing, and the owner sees which
            pages you open.
          </Notice>
        </div>
      )}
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
