import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link, useParams } from 'react-router'

import { ApiError, apiGet, withQuery, type Schemas } from '../../api/client'
import { Badge, ButtonLink, Empty, ErrorNotice, Loading } from '../../components/ui'
import { formatMoney } from '../../lib/format'
import { WithRestaurant } from './RestaurantPages'

export type Offer = Schemas['Offer']

export function usePublicMenu(slug: string, branchId: string) {
  return useQuery({
    queryKey: ['public-menu', slug, branchId],
    queryFn: ({ signal }) =>
      apiGet<Schemas['PublicMenu']>(
        withQuery(`/public/${slug}/menu/`, { branch: branchId }),
        signal,
      ),
    refetchInterval: 60_000, // So a dish that sells out disappears from the choice.
  })
}

/** The menu of a branch. `action` draws what can be done with a dish, such as ordering it. */
export function MenuList({
  slug,
  branchId,
  currency,
  action,
}: {
  slug: string
  branchId: string
  currency: string
  action?: (offer: Offer) => ReactNode
}) {
  const menu = usePublicMenu(slug, branchId)
  if (menu.isPending) return <Loading label="Loading the menu…" />
  if (!menu.data) return <ErrorNotice error={menu.error} retry={() => void menu.refetch()} />
  if (menu.data.items.length === 0) return <Empty title="The menu is not ready yet" />
  return (
    <>
      {menu.data.categories.length > 1 && (
        <nav
          aria-label="Categories"
          className="sticky top-0 z-10 -mx-5 flex gap-2 overflow-x-auto border-b border-line bg-canvas px-5 py-3"
        >
          {menu.data.categories.map((category) => (
            <a
              key={category.id}
              href={`#c-${category.id}`}
              className="rounded-full border border-line bg-surface px-4 py-2 whitespace-nowrap hover:border-brand"
            >
              {category.name}
            </a>
          ))}
        </nav>
      )}
      {menu.data.categories.map((category) => (
        <section key={category.id} id={`c-${category.id}`} className="scroll-mt-20 pt-8">
          <h2 className="font-display text-2xl font-semibold">{category.name}</h2>
          <ul className="mt-2 divide-y divide-line">
            {menu.data.items
              .filter((offer) => offer.category_id === category.id)
              .map((offer) => (
                <li key={offer.id} className="flex gap-4 py-4">
                  <div className="min-w-0 grow">
                    <h3 className={offer.is_available ? 'font-medium' : 'text-muted'}>
                      {offer.name}
                    </h3>
                    {offer.description && (
                      <p className="mt-0.5 text-sm text-muted">{offer.description}</p>
                    )}
                    <p className="mt-1">{formatMoney(offer.price, currency)}</p>
                    {!offer.is_available ? (
                      <div className="mt-2">
                        <Badge>Sold out</Badge>
                      </div>
                    ) : (
                      action?.(offer)
                    )}
                  </div>
                  {offer.image && (
                    <img
                      src={offer.image}
                      alt=""
                      loading="lazy"
                      className={`size-24 shrink-0 rounded-md object-cover ${offer.is_available ? '' : 'opacity-50 grayscale'}`}
                    />
                  )}
                </li>
              ))}
          </ul>
        </section>
      ))}
    </>
  )
}

export function BranchMenuGuestPage() {
  const { branchId = '' } = useParams()
  return (
    <WithRestaurant>
      {(restaurant) => {
        const branch = restaurant.branches.find((entry) => entry.id === branchId)
        return (
          <main className="mx-auto max-w-2xl px-5 py-8">
            <Link to={`/r/${restaurant.slug}`} className="text-brand underline">
              {restaurant.name}
            </Link>
            <h1 className="mt-2 text-2xl font-semibold">Menu{branch && ` · ${branch.name}`}</h1>
            <p className="mb-4 text-muted">To order, scan the code on your table.</p>
            <MenuList
              slug={restaurant.slug}
              branchId={branchId}
              currency={restaurant.currency}
            />
          </main>
        )
      }}
    </WithRestaurant>
  )
}

/** Opened by scanning the code on a table. */
export function TablePage() {
  const { slug = '', token = '' } = useParams()
  const table = useQuery({
    queryKey: ['public-table', slug, token],
    queryFn: ({ signal }) =>
      apiGet<Schemas['PublicTable']>(`/public/${slug}/tables/${token}/`, signal),
  })
  return (
    <WithRestaurant>
      {(restaurant) => {
        if (table.isPending) return <Loading />
        if (!table.data) {
          const replaced = table.error instanceof ApiError && table.error.status === 404
          return (
            <main className="mx-auto max-w-xl px-5 py-16">
              {replaced ? (
                <>
                  <h1 className="text-2xl font-semibold">This code no longer works</h1>
                  <p className="mt-3">
                    It was replaced. Please ask the staff, or scan the code on your table again.
                  </p>
                  <ButtonLink to={`/r/${slug}`} className="mt-6">
                    Open {restaurant.name}
                  </ButtonLink>
                </>
              ) : (
                <ErrorNotice error={table.error} retry={() => void table.refetch()} />
              )}
            </main>
          )
        }
        return (
          <main className="mx-auto max-w-2xl px-5 py-8">
            <p className="text-muted">
              {restaurant.name} · {table.data.branch_name}
            </p>
            <h1 className="text-2xl font-semibold">Table {table.data.label}</h1>
            <MenuList
              slug={slug}
              branchId={table.data.branch_id}
              currency={restaurant.currency}
            />
          </main>
        )
      }}
    </WithRestaurant>
  )
}
