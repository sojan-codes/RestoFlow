import {
  CircleAlert,
  CircleCheck,
  Info,
  LoaderCircle,
  TriangleAlert,
  X,
  type LucideIcon,
} from 'lucide-react'
import {
  useEffect,
  useId,
  useRef,
  type ButtonHTMLAttributes,
  type CSSProperties,
  type ReactNode,
} from 'react'
import { Link, type LinkProps } from 'react-router'

import { ApiError } from '../api/client'
import { usePageTitle } from '../hooks/usePageTitle'

export type Tone = 'neutral' | 'good' | 'bad' | 'warn' | 'info' | 'brand'

const BUTTON = {
  primary: 'bg-brand text-white shadow-card hover:bg-brand-strong',
  // For the one thing a guest should do next.
  accent: 'bg-accent text-[#2a1c00] shadow-card hover:bg-accent-strong',
  secondary: 'border border-line bg-surface shadow-card hover:border-brand/50 hover:bg-brand-soft/40',
  danger: 'border border-bad/30 bg-surface text-bad hover:bg-bad-soft',
  quiet: 'text-brand hover:bg-brand-soft',
}
const SIZE = {
  small: 'min-h-9 rounded-md px-3 text-sm',
  normal: 'min-h-11 rounded-md px-4',
  large: 'min-h-14 rounded-lg px-6 text-lg',
}
interface Look {
  variant?: keyof typeof BUTTON
  size?: keyof typeof SIZE
}

function look({ variant = 'secondary', size = 'normal' }: Look, extra = '') {
  return `inline-flex items-center justify-center gap-2 font-semibold transition duration-150 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50 [&_svg]:size-[1.15em] [&_svg]:shrink-0 ${BUTTON[variant]} ${SIZE[size]} ${extra}`
}

export function Button({
  variant,
  size,
  busy,
  className,
  disabled,
  type = 'button',
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & Look & { busy?: boolean }) {
  return (
    <button
      type={type}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={look({ variant, size }, className)}
      {...rest}
    >
      {busy && <LoaderCircle className="animate-spin" aria-hidden />}
      {children}
    </button>
  )
}

export function ButtonLink({ variant, size, className, ...rest }: LinkProps & Look) {
  return <Link className={look({ variant, size }, className as string)} {...rest} />
}

const TONE: Record<Tone, string> = {
  neutral: 'bg-canvas text-muted ring-line',
  good: 'bg-good-soft text-good ring-good/20',
  bad: 'bg-bad-soft text-bad ring-bad/20',
  warn: 'bg-warn-soft text-warn ring-warn/20',
  info: 'bg-info-soft text-info ring-info/20',
  brand: 'bg-brand-soft text-brand ring-brand/20',
}

export function Badge({
  tone = 'neutral',
  icon: Icon,
  children,
}: {
  tone?: Tone
  icon?: LucideIcon
  children: ReactNode
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-sm font-medium whitespace-nowrap ring-1 ring-inset ${TONE[tone]}`}
    >
      {Icon && <Icon className="size-3.5" aria-hidden />}
      {children}
    </span>
  )
}

const NOTICE_ICON: Record<Tone, LucideIcon> = {
  neutral: Info,
  good: CircleCheck,
  bad: CircleAlert,
  warn: TriangleAlert,
  info: Info,
  brand: Info,
}

export function Notice({ tone = 'info', children }: { tone?: Tone; children: ReactNode }) {
  const Icon = NOTICE_ICON[tone]
  return (
    <div className={`flex gap-3 rounded-lg px-4 py-3 ring-1 ring-inset ${TONE[tone]}`}>
      <Icon className="mt-0.5 size-5 shrink-0" aria-hidden />
      <div className="min-w-0 grow">{children}</div>
    </div>
  )
}

/** Shows what went wrong. Nothing when there is no error. */
export function ErrorNotice({ error, retry }: { error: unknown; retry?: () => void }) {
  if (!error) return null
  return (
    <div role="alert" className="my-3">
      <Notice tone="bad">
        {messageOf(error)}
        {retry && (
          <button type="button" className="ml-3 font-semibold underline" onClick={retry}>
            Try again
          </button>
        )}
      </Notice>
    </div>
  )
}

export function messageOf(error: unknown): string {
  if (error instanceof ApiError) {
    const general = error.fields.non_field_errors?.join(' ')
    return general ?? error.message
  }
  return 'We could not reach the server. Check your connection and try again.'
}

export function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <section className={`rounded-lg border border-line bg-surface p-5 shadow-card ${className}`}>
      {children}
    </section>
  )
}

export function PageHeader({
  title,
  intro,
  actions,
}: {
  title: string
  intro?: ReactNode
  actions?: ReactNode
}) {
  usePageTitle(title)
  return (
    <header className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div className="max-w-2xl">
        <h1 className="text-[1.7rem] leading-tight font-bold tracking-tight">{title}</h1>
        {intro && <p className="mt-1 text-muted">{intro}</p>}
      </div>
      {actions && <div className="no-print flex flex-wrap gap-2">{actions}</div>}
    </header>
  )
}

/** One number that matters, with what it is and, if useful, what it means. */
export function Stat({
  label,
  value,
  note,
  icon: Icon,
  tone = 'brand',
}: {
  label: string
  value: ReactNode
  note?: ReactNode
  icon?: LucideIcon
  tone?: Tone
}) {
  return (
    <div className="rounded-lg border border-line bg-surface p-5 shadow-card">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm font-medium text-muted">{label}</p>
        {Icon && (
          <span className={`grid size-9 place-items-center rounded-md ${TONE[tone]}`}>
            <Icon className="size-5" aria-hidden />
          </span>
        )}
      </div>
      <p className="tabular mt-2 font-display text-3xl font-bold tracking-tight">{value}</p>
      {note && <p className="mt-1 text-sm text-muted">{note}</p>}
    </div>
  )
}

/** A choice between a few views of the same thing. */
export function Segments<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string
  options: readonly (readonly [T, ReactNode])[]
  value: T
  onChange: (value: T) => void
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className="inline-flex max-w-full gap-1 overflow-x-auto rounded-lg border border-line bg-surface p-1 shadow-card"
    >
      {options.map(([name, text]) => (
        <button
          key={name}
          type="button"
          aria-pressed={value === name}
          onClick={() => onChange(name)}
          className="min-h-9 rounded-md px-3.5 text-sm font-semibold whitespace-nowrap text-muted transition-colors hover:text-ink aria-pressed:bg-brand aria-pressed:text-white"
        >
          {text}
        </button>
      ))}
    </div>
  )
}

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <p role="status" className="flex items-center gap-3 py-8 text-muted">
      <LoaderCircle className="size-5 animate-spin text-brand" aria-hidden />
      {label}
    </p>
  )
}

/** Holds the place of something that is loading, so the page does not jump. */
export function Skeleton({ className = '' }: { className?: string }) {
  return <div aria-hidden className={`animate-pulse rounded-md bg-line/70 ${className}`} />
}

export function Empty({
  title,
  icon: Icon,
  children,
}: {
  title: string
  icon?: LucideIcon
  children?: ReactNode
}) {
  return (
    <div className="rounded-lg border border-dashed border-line bg-surface px-6 py-12 text-center">
      {Icon && (
        <span className="mx-auto mb-4 grid size-12 place-items-center rounded-full bg-brand-soft text-brand">
          <Icon className="size-6" aria-hidden />
        </span>
      )}
      <p className="font-display text-lg font-semibold">{title}</p>
      {children && <div className="mx-auto mt-2 max-w-md text-muted">{children}</div>}
    </div>
  )
}

export function Table({ head, children }: { head: ReactNode[]; children: ReactNode }) {
  // On a phone the head is not there, so each value says its own name. See .stacked in index.css.
  const names = Object.fromEntries(
    head.flatMap((cell, index) => {
      const named = index > 0 && typeof cell === 'string' && cell
      return [
        [`--head-${index + 1}`, named ? JSON.stringify(cell) : 'none'],
        [`--indent-${index + 1}`, named ? '7rem' : '0rem'],
      ]
    }),
  )
  return (
    <div className="overflow-x-auto rounded-lg border border-line bg-surface shadow-card">
      {/* On a phone each row becomes a block, so nothing is hidden off the screen. */}
      <table className="stacked w-full text-left max-sm:block" style={names as CSSProperties}>
        <thead className="border-b border-line bg-canvas/60 text-sm text-muted max-sm:sr-only">
          <tr>
            {head.map((cell, index) => (
              <th key={index} scope="col" className="px-4 py-3 font-semibold whitespace-nowrap">
                {cell}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line max-sm:block [&_td]:px-4 [&_td]:py-3 [&_td]:align-top max-sm:[&_td]:block max-sm:[&_td]:py-1 max-sm:[&_td]:text-left max-sm:[&_td:empty]:hidden [&_tr]:transition-colors [&_tr]:hover:bg-canvas/60 max-sm:[&_tr]:block max-sm:[&_tr]:py-3">
          {children}
        </tbody>
      </table>
    </div>
  )
}

/**
 * A window over the page. The browser keeps the focus inside and closes it with Escape. On a
 * phone it comes up from the bottom, where the thumb is.
 */
export function Dialog({
  title,
  onClose,
  children,
  wide,
  picture,
}: {
  title: string
  onClose: () => void
  children: ReactNode
  wide?: boolean
  picture?: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const id = useId()
  useEffect(() => {
    const dialog = ref.current
    if (!dialog || dialog.open) return
    if (typeof dialog.showModal === 'function') dialog.showModal()
    else dialog.setAttribute('open', '') // The test environment has no modal dialogs.
  }, [])
  return (
    <dialog
      ref={ref}
      aria-labelledby={id}
      onCancel={(event) => {
        event.preventDefault() // React decides whether it is open.
        onClose()
      }}
      onClick={(event) => event.target === ref.current && onClose()}
      className={`max-h-[92dvh] w-full overflow-y-auto bg-surface p-0 text-ink shadow-raised max-sm:m-0 max-sm:mt-auto max-sm:max-w-none max-sm:animate-sheet max-sm:rounded-t-xl sm:m-auto sm:w-[calc(100%-2rem)] sm:animate-rise sm:rounded-xl ${wide ? 'sm:max-w-3xl' : 'sm:max-w-lg'}`}
    >
      {picture}
      <div className="sticky top-0 z-10 flex items-start justify-between gap-4 border-b border-line bg-surface px-5 py-4">
        <h2 id={id} className="text-xl font-bold tracking-tight">
          {title}
        </h2>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close"
          className="-mt-1 -mr-2 grid size-10 shrink-0 place-items-center rounded-full text-muted hover:bg-canvas hover:text-ink"
        >
          <X className="size-5" aria-hidden />
        </button>
      </div>
      <div className="p-5">{children}</div>
    </dialog>
  )
}

/** "Load more" under a list that comes in pages. */
export function More({
  query,
}: {
  query: { hasNextPage: boolean; isFetchingNextPage: boolean; fetchNextPage: () => unknown }
}) {
  if (!query.hasNextPage) return null
  return (
    <div className="mt-4 text-center">
      <Button busy={query.isFetchingNextPage} onClick={() => void query.fetchNextPage()}>
        Show more
      </Button>
    </div>
  )
}
