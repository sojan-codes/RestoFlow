import {
  ChartNoAxesCombined,
  Inbox,
  Layers,
  LifeBuoy,
  ScrollText,
  Settings,
  Store,
  UsersRound,
  type LucideIcon,
} from 'lucide-react'
import { createContext, useContext } from 'react'
import { Navigate, Outlet } from 'react-router'

import type { Schemas } from '../../api/client'
import { Shell } from '../../components/Shell'
import { ButtonLink } from '../../components/ui'
import { TwoFactorGate } from '../account/Security'
import { SignedIn } from '../account/SignIn'

type PlatformPermission = Schemas['PlatformPermissionEnum']

const LINKS: [path: string, label: string, icon: LucideIcon, needs: PlatformPermission][] = [
  ['applications', 'Applications', Inbox, 'platform.application.review'],
  ['restaurants', 'Restaurants', Store, 'platform.restaurant.view'],
  ['support', 'Support', LifeBuoy, 'platform.support.handle'],
  ['analytics', 'Analytics', ChartNoAxesCombined, 'platform.analytics.view'],
  ['plans', 'Plans', Layers, 'platform.settings.manage'],
  ['staff', 'Platform staff', UsersRound, 'platform.staff.manage'],
  ['audit-log', 'Audit log', ScrollText, 'platform.audit.view'],
  ['settings', 'Settings', Settings, 'platform.settings.manage'],
]

const Permissions = createContext<string[]>([])

export function usePlatformCan() {
  const permissions = useContext(Permissions)
  return (permission: PlatformPermission) => permissions.includes(permission)
}

export function PlatformLayout() {
  return (
    <SignedIn>
      {(me) => {
        if (!me.platform) {
          return (
            <main className="mx-auto max-w-xl px-6 py-16">
              <h1 className="text-2xl font-semibold">This area is for platform staff</h1>
              <ButtonLink to="/home" className="mt-6">
                Go to my account
              </ButtonLink>
            </main>
          )
        }
        if (me.needs_two_factor) return <TwoFactorGate />
        const permissions = me.platform.permissions
        const links = LINKS.filter(([, , , needs]) => permissions.includes(needs)).map(
          ([path, label, icon]) => ({ to: `/platform/${path}`, label, icon }),
        )
        return (
          <Permissions value={permissions}>
            <Shell
              me={me}
              name="Platform"
              caption="Administration"
              groups={[{ links }]}
            >
              <Outlet />
            </Shell>
          </Permissions>
        )
      }}
    </SignedIn>
  )
}

/** Opens the first page this person may see. */
export function PlatformStart() {
  const allowed = usePlatformCan()
  const first = LINKS.find(([, , , needs]) => allowed(needs))
  if (first) return <Navigate to={`/platform/${first[0]}`} replace />
  return <p>You have no permissions yet. Ask the Platform Owner.</p>
}
