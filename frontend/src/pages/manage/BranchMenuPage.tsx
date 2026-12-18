import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiGet, apiPost, type Schemas } from '../../api/client'
import { Field, Form, fieldErrors } from '../../components/form'
import {
  Badge,
  Button,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  PageHeader,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatMoney } from '../../lib/format'
import { useBranch, useRestaurant } from '../../lib/restaurant'

type Offer = Schemas['BranchOffer']

export function useBranchMenu() {
  const { branch, branchApi } = useBranch()
  return useQuery({
    queryKey: ['branch-menu', branch.id],
    queryFn: ({ signal }) => apiGet<Schemas['BranchMenu']>(`${branchApi}/menu/`, signal),
  })
}

/** What this branch sells today: sold-out dishes and its own prices. */
export function BranchMenuPage() {
  const { restaurant } = useRestaurant()
  const { branch, branchApi, allowed } = useBranch()
  const [pricing, setPricing] = useState<Offer | null>(null)
  const menu = useBranchMenu()
  const refresh = [['branch-menu', branch.id]]
  const mark = useAction(
    (offer: Offer) =>
      apiPost(`${branchApi}/menu/items/${offer.id}/availability/`, {
        is_available: !offer.is_available,
      }),
    { refresh },
  )
  return (
    <>
      <PageHeader
        title="Today's menu"
        intro={`What ${branch.name} sells now. Guests see a change at once.`}
      />
      <ErrorNotice error={menu.error ?? mark.error} />
      {menu.isPending && <Loading />}
      {menu.data?.items.length === 0 && <Empty title="The menu is still empty" />}
      <div className="space-y-8">
        {menu.data?.categories.map((category) => {
          const offers = menu.data.items.filter((offer) => offer.category_id === category.id)
          if (offers.length === 0) return null
          return (
            <section key={category.id}>
              <h2 className="mb-2 text-lg font-semibold">{category.name}</h2>
              <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
                {offers.map((offer) => (
                  <li key={offer.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
                    <span className="mr-auto">
                      <span className={offer.is_available ? 'font-medium' : 'text-muted'}>
                        {offer.name}
                      </span>{' '}
                      {!offer.is_available && <Badge tone="bad">Sold out</Badge>}
                      <span className="block text-sm text-muted">
                        {formatMoney(offer.price, restaurant.currency)}
                        {offer.price_override !== null &&
                          ` here, ${formatMoney(offer.menu_price, restaurant.currency)} on the menu`}
                      </span>
                    </span>
                    {allowed('menu.edit') && (
                      <Button
                        size="small"
                        onClick={() => setPricing(offer)}
                        aria-label={`Price of ${offer.name} here`}
                      >
                        Price here
                      </Button>
                    )}
                    {allowed('menu.availability') && (
                      <Button
                        size="small"
                        variant={offer.is_available ? 'secondary' : 'primary'}
                        busy={mark.isPending && mark.variables?.id === offer.id}
                        onClick={() => mark.mutate(offer)}
                        aria-label={`${offer.is_available ? 'Mark as sold out' : 'Sell again'}: ${offer.name}`}
                      >
                        {offer.is_available ? 'Mark as sold out' : 'Sell again'}
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )
        })}
      </div>
      {pricing && <PriceDialog offer={pricing} onClose={() => setPricing(null)} />}
    </>
  )
}

function PriceDialog({ offer, onClose }: { offer: Offer; onClose: () => void }) {
  const { restaurant } = useRestaurant()
  const { branch, branchApi } = useBranch()
  const save = useAction(
    (price: string | null) =>
      apiPost(`${branchApi}/menu/items/${offer.id}/price/`, { price_override: price }),
    { refresh: [['branch-menu', branch.id]], success: 'Price saved', onSuccess: onClose },
  )
  return (
    <Dialog title={`${offer.name} at ${branch.name}`} onClose={onClose}>
      <Form onSubmit={(values) => save.mutate(values.price_override!)} error={save.error}>
        <Field
          name="price_override"
          label={`Price here, in ${restaurant.currency}`}
          type="number"
          min={0}
          step="0.01"
          defaultValue={offer.price}
          errors={fieldErrors(save.error)}
        />
        <div className="flex flex-wrap gap-3">
          <Button type="submit" variant="primary" busy={save.isPending}>
            Save
          </Button>
          {offer.price_override !== null && (
            <Button busy={save.isPending} onClick={() => save.mutate(null)}>
              Use the menu&apos;s price
            </Button>
          )}
        </div>
      </Form>
    </Dialog>
  )
}
