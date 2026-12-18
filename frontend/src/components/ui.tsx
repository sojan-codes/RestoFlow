import { useEffect, useId, useRef, type ButtonHTMLAttributes, type ReactNode } from 'react'
import { Link, type LinkProps } from 'react-router'

import { ApiError } from '../api/client'

type Tone = 'neutral' | 'good' | 'bad' | 'warn' | 'info' | 'brand'

const BUTTON = {
  primary: 'bg-brand text-white hover:brightness-95',
  secondary: 'border border-line bg-surface hover:bg-canvas',
  danger: 'border border-bad/40 bg-surface text-bad hover:bg-bad-soft',
  quiet: 'text-brand hover:bg-brand-soft',
}
const SIZE = {
  small: 'min-h-9 px-3 text-sm',
  normal: 'min-h-11 px-4',
  large: 'min-h-14 px-6 text-lg',
}
interface Look {
  variant?: keyof typeof BUTTON
  size?: keyof typeof SIZE
}

function look({ variant = 'secondary', size = 'normal' }: Look, extra = '') {
  return `inline-flex items-center justify-center gap-2 rounded-md font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-55 ${BUTTON[variant]} ${SIZE[size]} ${extra}`
}

export function Button({
  variant,
  size,
  busy,
  className,
  disabled,
  type = 'button',
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & Look & { busy?: boolean }) {
  return (
    <button
      type={type}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={look({ variant, size }, className)}
      {...rest}
    />
  )
}

export function ButtonLink({ variant, size, className, ...rest }: LinkProps & Look) {
  return <Link className={look({ variant, size }, className as string)} {...rest} />
}

const TONE: Record<Tone, string> = {
  neutral: 'bg-canvas text-muted border-line',
  good: 'bg-good-soft text-good border-good/25',
  bad: 'bg-bad-soft text-bad border-bad/25',
  warn: 'bg-warn-soft text-warn border-warn/25',
  info: 'bg-info-soft text-info border-info/25',
  brand: 'bg-brand-soft text-brand border-brand/25',
}

export function Badge({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-sm whitespace-nowrap ${TONE[tone]}`}
    >
      {children}
    </span>
  )
}

export function Notice({ tone = 'info', children }: { tone?: Tone; children: ReactNode }) {
  return <div className={`rounded-md border px-4 py-3 ${TONE[tone]}`}>{children}</div>
}

/** Shows what went wrong. Nothing when there is no error. */
export function ErrorNotice({ error, retry }: { error: unknown; retry?: () => void }) {
  if (!error) return null
  return (
    <div role="alert" className={`rounded-md border px-4 py-3 ${TONE.bad}`}>
      {messageOf(error)}
      {retry && (
        <button type="button" className="ml-3 font-medium underline" onClick={retry}>
          Try again
        </button>
      )}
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
    <section className={`rounded-lg border border-line bg-surface p-5 ${className}`}>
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
  return (
    <header className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div className="max-w-2xl">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {intro && <p className="mt-1 text-muted">{intro}</p>}
      </div>
      {actions && <div className="no-print flex flex-wrap gap-2">{actions}</div>}
    </header>
  )
}

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <p role="status" className="py-8 text-muted">
      {label}
    </p>
  )
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-line bg-surface px-6 py-10 text-center">
      <p className="font-medium">{title}</p>
      {children && <div className="mx-auto mt-2 max-w-md text-muted">{children}</div>}
    </div>
  )
}

export function Table({ head, children }: { head: ReactNode[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-line bg-surface">
      {/* On a phone each row becomes a block, so nothing is hidden off the screen. */}
      <table className="w-full text-left max-sm:block">
        <thead className="border-b border-line text-sm text-muted max-sm:sr-only">
          <tr>
            {head.map((cell, index) => (
              <th key={index} scope="col" className="px-4 py-3 font-medium whitespace-nowrap">
                {cell}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line max-sm:block [&_td]:px-4 [&_td]:py-3 [&_td]:align-top max-sm:[&_td]:block max-sm:[&_td]:py-1 max-sm:[&_td]:text-left max-sm:[&_td:empty]:hidden max-sm:[&_tr]:block max-sm:[&_tr]:py-3">
          {children}
        </tbody>
      </table>
    </div>
  )
}

/** A window over the page. The browser keeps the focus inside and closes it with Escape. */
export function Dialog({
  title,
  onClose,
  children,
  wide,
}: {
  title: string
  onClose: () => void
  children: ReactNode
  wide?: boolean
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
      className={`m-auto max-h-[92dvh] w-[calc(100%-2rem)] overflow-y-auto rounded-lg border border-line bg-surface p-0 text-ink ${wide ? 'max-w-3xl' : 'max-w-lg'}`}
    >
      <div className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
        <h2 id={id} className="text-lg font-semibold">
          {title}
        </h2>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close"
          className="-mt-1 -mr-2 size-9 rounded-md text-xl leading-none text-muted hover:bg-canvas"
        >
          ×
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
