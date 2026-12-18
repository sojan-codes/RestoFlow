import { Clock, MapPin, ShoppingBag, Star } from 'lucide-react'
import { Link } from 'react-router'

import type { Schemas } from '../api/client'
import { Picture, cuisineLabel } from '../lib/brand'
import { formatMoney } from '../lib/format'
import { Skeleton } from './ui'

export type Listing = Schemas['Listing']

export function RestaurantCard({ listing }: { listing: Listing }) {
  const kinds = listing.cuisines.slice(0, 3).map(cuisineLabel).join(' · ')
  return (
    <Link
      to={`/r/${listing.slug}?branch=${listing.id}`}
      className="group block overflow-hidden rounded-xl border border-line bg-surface shadow-card transition duration-200 hover:-translate-y-0.5 hover:shadow-raised"
    >
      <div className="@container relative aspect-[16/10] overflow-hidden">
        <Picture
          src={listing.cover_image}
          name={listing.name}
          className={`size-full transition duration-500 group-hover:scale-105 ${listing.is_open ? '' : 'saturate-50'}`}
        />
        <div className="absolute inset-x-3 top-3 flex flex-wrap gap-2">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-sm font-semibold shadow-card ${listing.is_open ? 'bg-white text-good' : 'bg-deep text-white'}`}
          >
            <Clock className="size-3.5" aria-hidden />
            {listing.is_open ? 'Open now' : 'Closed now'}
          </span>
          {listing.accepts_pickup && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-accent px-2.5 py-1 text-sm font-semibold text-[#2a1c00] shadow-card">
              <ShoppingBag className="size-3.5" aria-hidden />
              Pickup
            </span>
          )}
        </div>
      </div>
      <div className="p-4">
        <div className="flex items-start justify-between gap-3">
          <h3 className="font-display text-lg leading-snug font-bold">
            {listing.name}
            <span className="font-medium text-muted"> · {listing.branch_name}</span>
          </h3>
          {listing.rating && (
            <span className="inline-flex shrink-0 items-center gap-1 rounded-md bg-accent-soft px-2 py-0.5 text-sm font-bold text-warn">
              <Star className="size-3.5 fill-current" aria-hidden />
              {Number(listing.rating).toFixed(1)}
              <span className="sr-only">out of 5</span>
            </span>
          )}
        </div>
        <p className="mt-1 text-muted">{kinds}</p>
        <p className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
          {listing.city && (
            <span className="inline-flex items-center gap-1">
              <MapPin className="size-4" aria-hidden />
              {listing.city}
              {listing.distance_km !== null && `, ${listing.distance_km} km away`}
            </span>
          )}
          {listing.typical_price && (
            <span>Dishes around {formatMoney(listing.typical_price, listing.currency)}</span>
          )}
        </p>
      </div>
    </Link>
  )
}

export function RestaurantGrid({ listings }: { listings: Listing[] | undefined }) {
  return (
    <ul className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
      {listings
        ? listings.map((listing) => (
            <li key={listing.id} className="animate-rise">
              <RestaurantCard listing={listing} />
            </li>
          ))
        : Array.from({ length: 4 }, (_, index) => (
            <li key={index} className="overflow-hidden rounded-xl border border-line bg-surface">
              <Skeleton className="aspect-[16/10] rounded-none" />
              <div className="space-y-3 p-4">
                <Skeleton className="h-5 w-2/3" />
                <Skeleton className="h-4 w-1/2" />
              </div>
            </li>
          ))}
    </ul>
  )
}
