import { useQuery } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { Navigate, useParams, useSearchParams } from 'react-router'

import { apiGet, withQuery, type Schemas } from '../../api/client'
import type { Offer } from '../../components/DishSheet'
import { Badge, Empty, ErrorNotice, Skeleton } from '../../components/ui'
import { Picture } from '../../lib/brand'
import { formatMoney } from '../../lib/format'

export function usePublicMenu(slug: string, branchId: string) {
  return useQuery({
    queryKey: ['public-menu', slug, branchId],
    queryFn: ({ signal }) =>
      apiGet<Schemas['PublicMenu']>(
        withQuery(`/public/${slug}/menu/`, { branch: branchId }),
        signal,
      ),
    enabled: !!branchId,
    refetchInterval: 60_000, // So a dish that sells out disappears from the choice.
  })
}

/** The menu of a branch. Pressing a dish opens it, whether or not it can be ordered here. */
export function MenuList({
  slug,
  branchId,
  currency,
  onPick,
  inOrder,
}: {
  slug: string
  branchId: string
  currency: string
  onPick: (offer: Offer) => void
  /** How many of a dish are in the order already. */
  inOrder?: (offer: Offer) => number
}) {
  const menu = usePublicMenu(slug, branchId)
  if (menu.isPending) {
    return (
      <div className="grid gap-4 pt-6 sm:grid-cols-2" role="status" aria-label="Loading the menu">
        {Array.from({ length: 6 }, (_, index) => (
          <Skeleton key={index} className="h-32 rounded-xl" />
        ))}
      </div>
    )
  }
  if (!menu.data) return <ErrorNotice error={menu.error} retry={() => void menu.refetch()} />
  if (menu.data.items.length === 0) return <Empty title="The menu is not ready yet" />
  return (
    <>
      {menu.data.categories.length > 1 && (
        <nav
          aria-label="Categories"
          className="sticky top-16 z-20 -mx-4 flex gap-1 overflow-x-auto border-b border-line bg-canvas/95 px-4 py-2 backdrop-blur sm:mx-0 sm:px-0"
        >
          {menu.data.categories.map((category) => (
            <a
              key={category.id}
              href={`#c-${category.id}`}
              className="rounded-full px-4 py-2 font-semibold whitespace-nowrap text-muted transition hover:bg-brand-soft hover:text-brand"
            >
              {category.name}
            </a>
          ))}
        </nav>
      )}
      {menu.data.categories.map((category) => (
        <section key={category.id} id={`c-${category.id}`} className="scroll-mt-32 pt-8">
          <h2 className="text-2xl font-bold tracking-tight">{category.name}</h2>
          <ul className="mt-4 grid gap-4 sm:grid-cols-2">
            {menu.data.items
              .filter((offer) => offer.category_id === category.id)
              .map((offer) => (
                <li key={offer.id}>
                  <DishCard
                    offer={offer}
                    currency={currency}
                    count={inOrder?.(offer) ?? 0}
                    onPick={() => onPick(offer)}
                  />
                </li>
              ))}
          </ul>
        </section>
      ))}
    </>
  )
}

export function DishCard({
  offer,
  currency,
  count,
  onPick,
}: {
  offer: Offer
  currency: string
  count: number
  onPick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onPick}
      disabled={!offer.is_available}
      className="group flex h-full w-full gap-4 rounded-xl border border-line bg-surface p-3 text-left shadow-card transition enabled:hover:border-brand/50 enabled:hover:shadow-raised disabled:opacity-65"
    >
      <span className="flex min-w-0 grow flex-col py-1 pl-1">
        <span className="text-lg leading-snug font-semibold">{offer.name}</span>
        {offer.description && (
          <span className="mt-1 line-clamp-2 text-sm text-muted">{offer.description}</span>
        )}
        <span className="mt-auto flex items-center gap-3 pt-2">
          <span className="tabular font-semibold">{formatMoney(offer.price, currency)}</span>
          {!offer.is_available && <Badge>Sold out</Badge>}
        </span>
      </span>
      <span className="@container relative size-28 shrink-0">
        <Picture
          src={offer.image}
          name={offer.name}
          className={`size-full rounded-lg ${offer.is_available ? '' : 'grayscale'}`}
        />
        {offer.is_available && (
          <span
            className={`absolute -right-1 -bottom-1 grid size-10 place-items-center rounded-full font-bold shadow-raised transition group-hover:scale-110 ${count ? 'bg-brand text-white' : 'bg-accent text-[#2a1c00]'}`}
          >
            {count || <Plus className="size-5" aria-hidden />}
            {count > 0 && <span className="sr-only">in your order</span>}
          </span>
        )}
      </span>
    </button>
  )
}

/** The address of an earlier version of the site, which may be bookmarked or shared. */
export function OldMenuAddress() {
  const { slug = '', branchId = '' } = useParams()
  return <Navigate to={`/r/${slug}?branch=${branchId}`} replace />
}

export function useBranchChoice(branches: Schemas['PublicBranch'][]) {
  const [params, setParams] = useSearchParams()
  const wanted = params.get('branch')
  const branch = branches.find((entry) => entry.id === wanted) ?? branches[0] ?? null
  return [branch, (id: string) => setParams({ branch: id }, { replace: true })] as const
}
