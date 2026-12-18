import { KeyRound, LogOut, ReceiptText, Store } from 'lucide-react'

import { Button, ButtonLink, Card, PageHeader } from '../../components/ui'
import { useSignOut } from '../../lib/session'
import { SignedIn } from './SignIn'

/** A person's own account, whether they eat here, work here, or both. */
export function AccountPage() {
  const signOut = useSignOut()
  return (
    <SignedIn>
      {(me) => (
        <main className="mx-auto max-w-3xl px-4 py-10 sm:px-6">
          <PageHeader title="Your account" />
          <Card>
            <div className="flex items-center gap-4">
              <span className="grid size-16 place-items-center rounded-full bg-brand font-display text-2xl font-bold text-white">
                {me.full_name.charAt(0).toUpperCase()}
              </span>
              <div className="min-w-0">
                <p className="truncate font-display text-xl font-bold">{me.full_name}</p>
                <p className="truncate text-muted">{me.email}</p>
              </div>
            </div>
            <div className="mt-6 flex flex-wrap gap-2 border-t border-line pt-5">
              <ButtonLink to="/my-orders">
                <ReceiptText aria-hidden /> My orders
              </ButtonLink>
              <ButtonLink to="/forgot-password">
                <KeyRound aria-hidden /> Change password
              </ButtonLink>
              {(me.platform || me.restaurants.length > 0) && (
                <ButtonLink to="/home">
                  <Store aria-hidden /> My workplaces
                </ButtonLink>
              )}
              <Button variant="danger" onClick={() => void signOut()}>
                <LogOut aria-hidden /> Sign out
              </Button>
            </div>
          </Card>
        </main>
      )}
    </SignedIn>
  )
}
