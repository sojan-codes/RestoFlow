import { Link } from 'react-router'

import { Badge, Card, Empty, PageHeader } from '../../components/ui'
import { useCan, useRestaurant } from '../../lib/restaurant'

export function OverviewPage() {
  const { id, me, restaurant, access } = useRestaurant()
  const allowed = useCan()
  const role = access.is_owner ? 'Owner' : access.is_manager ? 'Manager' : 'Team member'
  return (
    <>
      <PageHeader title={`Hello, ${me.full_name}`} intro={`${role} at ${restaurant.name}`} />
      {access.branches.length === 0 ? (
        <Empty title="You are not assigned to a branch yet">
          Ask an owner or manager to give you a role at a branch.
        </Empty>
      ) : (
        <Card>
          <h2 className="font-semibold">Where you work</h2>
          <ul className="mt-3 flex flex-wrap gap-2">
            {access.branches.map((branch) => (
              <li key={branch.id}>
                <Badge>{branch.name}</Badge>
              </li>
            ))}
          </ul>
        </Card>
      )}
      {allowed('staff.manage') && (
        <p className="mt-6">
          <Link to={`/manage/${id}/staff`} className="text-brand underline">
            Invite someone to the team
          </Link>
        </p>
      )}
    </>
  )
}
