import { CalendarPlus, ChevronDown, MapPin } from 'lucide-react'

import type { Schemas } from '../../api/client'
import type { Offer } from '../../components/DishSheet'
import { Button } from '../../components/ui'
import { DAYS, dayText, type Hours } from '../../lib/hours'
import { ReviewList } from './CarePages'
import { DishCard, MenuList, usePublicMenu } from './MenuPages'

export type Section = Schemas['Section']

interface Context {
  restaurant: Schemas['PublicRestaurant']
  branch: Schemas['PublicBranch']
  onPick: (offer: Offer) => void
  /** Missing when the branch has no opening hours, so nothing can be reserved. */
  onReserve?: () => void
}

/** The parts of a restaurant's page, in the order the restaurant chose. */
export function SiteSections({ sections, ...context }: Context & { sections: Section[] }) {
  return sections.map((section) => (
    // The name is for the preview in the website editor, which moves to the part being edited.
    <div key={section.id} data-part={section.id} className="not-first:has-[[data-menu]]:mt-10">
      <Part section={section} {...context} />
    </div>
  ))
}

function Title({ children }: { children: string }) {
  return children ? <h2 className="text-2xl font-bold tracking-tight">{children}</h2> : null
}

function Part({ section, restaurant, branch, onPick, onReserve }: Context & { section: Section }) {
  const { title = '', body = '', images = [], questions = [] } = section
  switch (section.kind) {
    case 'menu':
      return (
        <div data-menu>
          <MenuList
            slug={restaurant.slug}
            branchId={branch.id}
            currency={restaurant.currency}
            onPick={onPick}
          />
        </div>
      )
    case 'reviews':
      return (
        <ReviewList
          slug={restaurant.slug}
          title={title}
          several={restaurant.branches.length > 1}
        />
      )
    case 'text':
      return (
        <section className="mx-auto mt-12 max-w-prose text-center">
          <Title>{title}</Title>
          <p className="mt-3 text-lg whitespace-pre-line">{body}</p>
        </section>
      )
    case 'picture':
      return (
        <section className="mt-12 grid items-center gap-6 overflow-hidden rounded-xl bg-brand-soft md:grid-cols-2">
          {images[0] && (
            <img
              src={images[0].url}
              alt={images[0].caption ?? ''}
              loading="lazy"
              className="aspect-[4/3] size-full object-cover"
            />
          )}
          <div className="p-6 sm:p-8">
            <Title>{title}</Title>
            <p className="mt-3 whitespace-pre-line">{body}</p>
          </div>
        </section>
      )
    case 'gallery':
      if (images.length === 0) return null
      return (
        <section className="mt-12">
          <Title>{title}</Title>
          <ul className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-3">
            {images.map((image) => (
              <li key={image.id}>
                <figure className="relative overflow-hidden rounded-xl">
                  <img
                    src={image.url}
                    alt={image.caption ?? ''}
                    loading="lazy"
                    className="aspect-[4/3] w-full object-cover"
                  />
                  {image.caption && (
                    <figcaption className="absolute inset-x-0 bottom-0 bg-linear-to-t from-black/75 to-transparent px-3 pt-8 pb-2 text-sm text-white">
                      {image.caption}
                    </figcaption>
                  )}
                </figure>
              </li>
            ))}
          </ul>
        </section>
      )
    case 'highlights':
      return (
        <Highlights section={section} restaurant={restaurant} branch={branch} onPick={onPick} />
      )
    case 'hours':
      return (
        <section className="mt-12 grid gap-6 rounded-xl border border-line bg-surface p-6 shadow-card sm:grid-cols-2 sm:p-8">
          <div>
            <Title>{title || 'Find us'}</Title>
            <p className="mt-3 whitespace-pre-line">{branch.address}</p>
            {branch.phone && <p className="mt-1">{branch.phone}</p>}
            {branch.latitude && branch.longitude && (
              <a
                href={`https://www.openstreetmap.org/?mlat=${branch.latitude}&mlon=${branch.longitude}#map=18/${branch.latitude}/${branch.longitude}`}
                target="_blank"
                rel="noreferrer"
                className="mt-4 inline-flex items-center gap-2 font-semibold text-brand hover:underline"
              >
                <MapPin className="size-5" aria-hidden /> Show it on a map
              </a>
            )}
            {body && <p className="mt-4 whitespace-pre-line text-muted">{body}</p>}
          </div>
          <dl>
            {DAYS.map(([day, label]) => (
              <div
                key={day}
                className="flex justify-between gap-4 border-b border-line py-1.5 last:border-0"
              >
                <dt className="font-medium">{label}</dt>
                <dd className="tabular text-muted">
                  {dayText(branch.opening_hours as Hours, day)}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      )
    case 'questions':
      if (questions.length === 0) return null
      return (
        <section className="mx-auto mt-12 max-w-3xl">
          <Title>{title || 'Good to know'}</Title>
          <div className="mt-4 divide-y divide-line rounded-xl border border-line bg-surface shadow-card">
            {questions.map((entry) => (
              <details key={entry.question} className="group px-5">
                <summary className="flex min-h-14 list-none items-center justify-between gap-3 font-semibold">
                  {entry.question}
                  <ChevronDown
                    className="size-5 shrink-0 text-brand transition group-open:rotate-180"
                    aria-hidden
                  />
                </summary>
                <p className="pb-5 whitespace-pre-line text-muted">{entry.answer}</p>
              </details>
            ))}
          </div>
        </section>
      )
    case 'reserve':
      if (!onReserve) return null
      return (
        <section className="mt-12 flex flex-wrap items-center justify-between gap-5 rounded-xl bg-deep p-6 text-white sm:p-8">
          <div className="max-w-prose">
            <Title>{title || 'Come and eat with us'}</Title>
            {body && <p className="mt-2 whitespace-pre-line text-white/80">{body}</p>}
          </div>
          <Button variant="accent" size="large" onClick={onReserve}>
            <CalendarPlus aria-hidden /> Reserve a table
          </Button>
        </section>
      )
  }
}

/** Dishes the restaurant is proud of. One that this branch does not sell is left out. */
function Highlights({ section, restaurant, branch, onPick }: Context & { section: Section }) {
  const menu = usePublicMenu(restaurant.slug, branch.id)
  const offers = (section.item_ids ?? []).flatMap(
    (id) => menu.data?.items.filter((offer) => offer.id === id) ?? [],
  )
  if (offers.length === 0) return null
  return (
    <section className="mt-12">
      <Title>{section.title || 'What we are known for'}</Title>
      {section.body && <p className="mt-2 text-muted">{section.body}</p>}
      <ul className="mt-4 grid gap-4 sm:grid-cols-2">
        {offers.map((offer) => (
          <li key={offer.id}>
            <DishCard
              offer={offer}
              currency={restaurant.currency}
              count={0}
              onPick={() => onPick(offer)}
            />
          </li>
        ))}
      </ul>
    </section>
  )
}
