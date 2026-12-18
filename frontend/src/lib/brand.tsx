import {
  Beef,
  CakeSlice,
  Coffee,
  Cookie,
  CupSoda,
  Fish,
  Flame,
  Hamburger,
  IceCreamBowl,
  Leaf,
  Mountain,
  Pizza,
  Salad,
  Soup,
  Utensils,
  Wheat,
  type LucideIcon,
} from 'lucide-react'

/** The name of the platform, in one place. "Bhoj" is Nepali for a feast. */
export const PLATFORM = 'Bhoj'

export function Logo({ light }: { light?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2">
      <svg viewBox="0 0 32 32" className="size-8" aria-hidden>
        <rect width="32" height="32" rx="9" fill={light ? '#ffb31f' : '#0b6b50'} />
        <path
          d="M7 18.5h18a9 9 0 0 1-18 0ZM11 14c0-2 1.6-2 1.6-4M16 14c0-2 1.6-2 1.6-4M21 14c0-2 1.6-2 1.6-4"
          fill={light ? '#0f2a22' : '#ffb31f'}
          stroke={light ? '#0f2a22' : '#ffb31f'}
          strokeWidth="1.6"
          strokeLinecap="round"
          fillRule="evenodd"
        />
      </svg>
      <span className="font-display text-xl font-extrabold tracking-tight">{PLATFORM}</span>
    </span>
  )
}

/** The kinds of food guests browse by. The names are the API's. */
export const CUISINES: Record<string, { label: string; icon: LucideIcon }> = {
  nepali: { label: 'Nepali', icon: Mountain },
  newari: { label: 'Newari', icon: Flame },
  thakali: { label: 'Thakali', icon: Wheat },
  momo: { label: 'Momo', icon: Cookie },
  indian: { label: 'Indian', icon: Soup },
  tibetan: { label: 'Tibetan', icon: Mountain },
  chinese: { label: 'Chinese', icon: Soup },
  japanese: { label: 'Japanese', icon: Fish },
  korean: { label: 'Korean', icon: Flame },
  thai: { label: 'Thai', icon: Leaf },
  italian: { label: 'Italian', icon: Utensils },
  pizza: { label: 'Pizza', icon: Pizza },
  burgers: { label: 'Burgers', icon: Hamburger },
  barbecue: { label: 'Barbecue', icon: Beef },
  seafood: { label: 'Seafood', icon: Fish },
  vegetarian: { label: 'Vegetarian', icon: Salad },
  bakery: { label: 'Bakery', icon: Wheat },
  cafe: { label: 'Café', icon: Coffee },
  desserts: { label: 'Desserts', icon: IceCreamBowl },
  drinks: { label: 'Drinks', icon: CupSoda },
}

export const cuisineLabel = (name: string) => CUISINES[name]?.label ?? name

/**
 * A dish or restaurant without a picture. The same name always gets the same colours, so a
 * list without pictures still looks made on purpose.
 */
export function PicturePlaceholder({ name, className = '' }: { name: string; className?: string }) {
  const seed = [...name].reduce((sum, letter) => (sum * 31 + letter.charCodeAt(0)) >>> 0, 7)
  const [from, to] = [
    ['#0f4a39', '#1b7a5c'],
    ['#7a3b00', '#d98a12'],
    ['#5b1f2f', '#b0475c'],
    ['#1f3f5c', '#4a86b5'],
    ['#4a4312', '#9c8f2c'],
  ][seed % 5]!
  return (
    <div
      aria-hidden
      className={`grid place-items-center overflow-hidden text-white/90 ${className}`}
      style={{ background: `linear-gradient(135deg, ${from}, ${to})` }}
    >
      <span className="font-display text-[clamp(1.25rem,40cqw,4rem)] font-bold">
        {name.trim().charAt(0).toUpperCase() || <CakeSlice />}
      </span>
    </div>
  )
}

export function Picture({
  src,
  name,
  className = '',
  eager,
}: {
  src: string | null | undefined
  name: string
  className?: string
  eager?: boolean
}) {
  if (!src) return <PicturePlaceholder name={name} className={className} />
  return (
    <img
      src={src}
      alt=""
      loading={eager ? 'eager' : 'lazy'}
      decoding="async"
      className={`object-cover ${className}`}
    />
  )
}
