import type { CSSProperties, ReactNode } from 'react'

import type { Schemas } from '../api/client'

export type Theme = Pick<Schemas['PublicSite'], 'brand_color' | 'accent_color' | 'font'>

const FONTS: Record<Theme['font'], string | undefined> = {
  modern: undefined, // The platform's own.
  classic: "Georgia, 'Times New Roman', serif",
  round: "ui-rounded, 'Arial Rounded MT Bold', 'Trebuchet MS', sans-serif",
}

/** A restaurant's colours, as the variables the whole design system reads. See index.css. */
export function themeStyle({ brand_color: brand, accent_color: accent, font }: Theme) {
  const mix = (color: string, share: number, other: string) =>
    `color-mix(in oklab, ${color} ${share}%, ${other})`
  return {
    '--color-brand': brand,
    '--color-brand-strong': mix(brand, 80, 'black'),
    '--color-brand-soft': mix(brand, 12, 'white'),
    '--color-accent': accent,
    '--color-accent-strong': mix(accent, 88, 'black'),
    '--color-accent-soft': mix(accent, 18, 'white'),
    '--color-deep': mix(brand, 38, '#0b110e'),
    ...(FONTS[font] && { '--font-display': FONTS[font] }),
  } as CSSProperties
}

/** Everything inside wears the colours of the restaurant. */
export function Themed({ theme, children }: { theme: Theme; children: ReactNode }) {
  return <div style={themeStyle(theme)}>{children}</div>
}
