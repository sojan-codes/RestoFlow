import { Link } from 'react-router'

import { Badge, Button, ButtonLink, Empty, PageHeader } from '../../components/ui'
import { useSignOut } from '../../lib/session'
import { SignedIn } from './SignIn'

/** Where a person chooses between the places they have access to. */
export function HomePage() {
  const signOut = useSignOut()
  return (
    <SignedIn>
      {(me) => (
        <main className="mx-auto max-w-2xl px-6 py-12">
          <PageHeader
            title={`Hello, ${me.full_name}`}
            intro={me.email}
            actions={<Button onClick={() => void signOut()}>Sign out</Button>}
          />
          {me.platform && (
            <Link
              to="/platform"
              className="mb-6 block rounded-lg border border-line bg-surface p-5 hover:border-brand"
            >
              <span className="font-medium">Platform administration</span>
              <span className="block text-muted">Applications, restaurants and settings</span>
            </Link>
          )}
          <h2 className="mb-3 text-lg font-semibold">Your restaurants</h2>
          {me.restaurants.length === 0 ? (
            <Empty title="You do not work at a restaurant here yet">
              <p>
                If you were invited, open the link in that email. To bring your own restaurant, send
                an application.
              </p>
              <ButtonLink to="/apply" className="mt-4">
                Apply for a restaurant
              </ButtonLink>
            </Empty>
          ) : (
            <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
              {me.restaurants.map((restaurant) => (
                <li key={restaurant.id}>
                  <Link
                    to={`/manage/${restaurant.id}`}
                    className="flex items-center justify-between gap-4 px-5 py-4 hover:bg-canvas"
                  >
                    <span className="font-medium">{restaurant.name}</span>
                    <span className="flex gap-2">
                      {restaurant.status === 'suspended' && <Badge tone="bad">Suspended</Badge>}
                      <Badge>{restaurant.is_owner ? 'Owner' : 'Team'}</Badge>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
          <p className="mt-8">
            <Link to="/forgot-password" className="text-brand underline">
              Change my password
            </Link>
          </p>
        </main>
      )}
    </SignedIn>
  )
}
