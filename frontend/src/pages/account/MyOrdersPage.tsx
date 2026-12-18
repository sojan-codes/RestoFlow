import { useQuery } from '@tanstack/react-query'
import { MapPin, ShoppingBag, Utensils } from 'lucide-react'
import { Link } from 'react-router'

import { apiGet, type Schemas } from '../../api/client'
import { Badge, ButtonLink, Empty, ErrorNotice, Loading, PageHeader } from '../../components/ui'
import { formatDateTime, formatMoney } from '../../lib/format'
import { SignedIn } from './SignIn'

export function MyOrdersPage() {
  return (
    <SignedIn>
      {() => (
        <main className="mx-auto max-w-3xl px-4 py-10 sm:px-6">
          <PageHeader title="My orders" intro="Everything you ordered while signed in." />
          <Visits />
        </main>
      )}
    </SignedIn>
  )
}

function Visits() {
  const visits = useQuery({
    queryKey: ['own-visits'],
    queryFn: ({ signal }) => apiGet<Schemas['OwnVisitList']>('/account/visits/', signal),
    select: (data) => data.results,
  })
  if (visits.isPending) return <Loading />
  if (!visits.data) return <ErrorNotice error={visits.error} retry={() => void visits.refetch()} />
  if (visits.data.length === 0) {
    return (
      <Empty icon={ShoppingBag} title="No orders yet">
        <p>Orders you make while signed in show up here.</p>
        <ButtonLink to="/restaurants" variant="accent" className="mt-5">
          Find something to eat
        </ButtonLink>
      </Empty>
    )
  }
  return (
    <ul className="space-y-4">
      {visits.data.map((visit) => (
        <li key={visit.id} className="rounded-xl border border-line bg-surface p-5 shadow-card">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <Link
                to={`/r/${visit.slug}`}
                className="font-display text-xl font-bold hover:text-brand hover:underline"
              >
                {visit.restaurant}
              </Link>
              <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
                <span className="inline-flex items-center gap-1">
                  <MapPin className="size-4" aria-hidden /> {visit.branch}
                </span>
                <span>{formatDateTime(visit.opened_at)}</span>
              </p>
            </div>
            <Badge
              tone={visit.is_open ? 'good' : 'neutral'}
              icon={visit.kind === 'pickup' ? ShoppingBag : Utensils}
            >
              {visit.kind === 'pickup' ? 'Pickup' : 'At the table'}
            </Badge>
          </div>
          <ul className="mt-4 border-t border-line pt-3">
            {visit.orders
              .flatMap((order) => order.items)
              .filter((item) => item.status !== 'cancelled')
              .map((item) => (
                <li key={item.id} className="flex justify-between gap-4 py-0.5">
                  <span>
                    {item.quantity} × {item.name}
                  </span>
                  <span className="tabular text-muted">
                    {formatMoney(item.total, visit.currency)}
                  </span>
                </li>
              ))}
          </ul>
          <div className="mt-3 flex items-center justify-between border-t border-line pt-3">
            <span className="tabular font-bold">{formatMoney(visit.total, visit.currency)}</span>
            <span className="flex flex-wrap gap-2">
              {visit.receipts.map((token, index) => (
                <ButtonLink key={token} to={`/r/${visit.slug}/receipt/${token}`} size="small">
                  Receipt {visit.receipts.length > 1 && index + 1}
                </ButtonLink>
              ))}
              {visit.is_open && (
                <ButtonLink to={`/r/${visit.slug}/visit`} size="small" variant="accent">
                  Follow this order
                </ButtonLink>
              )}
            </span>
          </div>
        </li>
      ))}
    </ul>
  )
}
