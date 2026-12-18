import { useId, type FormEvent, type InputHTMLAttributes, type ReactNode } from 'react'

import { ApiError, type FieldErrors } from '../api/client'
import { ErrorNotice } from './ui'

const CONTROL =
  'mt-1 w-full min-h-11 rounded-md border border-line bg-surface px-3 py-2 focus:outline-2 focus:outline-brand aria-invalid:border-bad'

export function fieldErrors(error: unknown): FieldErrors {
  return error instanceof ApiError ? error.fields : {}
}

interface Common {
  name: string
  label: string
  errors?: FieldErrors
  optional?: boolean
  hint?: ReactNode
}

function Wrapper({
  id,
  label,
  optional,
  hint,
  problems,
  children,
}: Pick<Common, 'label' | 'optional' | 'hint'> & {
  id: string
  problems?: string[]
  children: ReactNode
}) {
  return (
    <div>
      <label htmlFor={id} className="text-sm font-medium">
        {label} {optional && <span className="font-normal text-muted">(optional)</span>}
      </label>
      {children}
      {hint && (
        <p id={`${id}-hint`} className="mt-1 text-sm text-muted">
          {hint}
        </p>
      )}
      {problems && (
        <p id={`${id}-error`} className="mt-1 text-sm text-bad">
          {problems.join(' ')}
        </p>
      )}
    </div>
  )
}

function useControl({ name, errors, optional, hint }: Common) {
  const id = useId()
  const problems = errors?.[name]
  const described = [hint && `${id}-hint`, problems && `${id}-error`].filter(Boolean).join(' ')
  const shared = {
    id,
    name,
    required: !optional,
    'aria-invalid': problems ? (true as const) : undefined,
    'aria-describedby': described || undefined,
    className: CONTROL,
  }
  return { id, problems, shared }
}

type InputProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'name' | 'required'>

export function Field({ multiline, ...props }: Common & InputProps & { multiline?: boolean }) {
  const { name, label, errors, optional, hint, ...input } = props
  const { id, problems, shared } = useControl({ name, label, errors, optional, hint })
  return (
    <Wrapper {...{ id, label, optional, hint, problems }}>
      {multiline ? (
        <textarea
          {...shared}
          maxLength={input.maxLength}
          defaultValue={input.defaultValue}
          placeholder={input.placeholder}
          rows={4}
        />
      ) : (
        <input {...shared} {...input} />
      )}
    </Wrapper>
  )
}

export function Select({
  children,
  value,
  defaultValue,
  onChange,
  canBeEmpty,
  ...common
}: Common & {
  /** When "" is a choice with a meaning, such as every branch. */
  canBeEmpty?: boolean
  children: ReactNode
  value?: string
  defaultValue?: string
  onChange?: (value: string) => void
}) {
  const { id, problems, shared } = useControl(common)
  return (
    <Wrapper id={id} problems={problems} {...common}>
      <select
        {...shared}
        required={shared.required && !canBeEmpty}
        value={value}
        defaultValue={defaultValue}
        onChange={onChange && ((event) => onChange(event.target.value))}
      >
        {children}
      </select>
    </Wrapper>
  )
}

export function Checkbox({
  label,
  hint,
  ...input
}: { label: ReactNode; hint?: ReactNode } & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label className="flex items-start gap-3 py-1">
      <input type="checkbox" className="mt-1 size-4.5 shrink-0 accent-brand" {...input} />
      <span>
        {label}
        {hint && <span className="block text-sm text-muted">{hint}</span>}
      </span>
    </label>
  )
}

/** A form that hands over its values by name. Empty optional inputs are empty text. */
export function Form({
  onSubmit,
  error,
  children,
  className = 'space-y-5',
}: {
  onSubmit: (values: Record<string, string>) => void
  error?: unknown
  children: ReactNode
  className?: string
}) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    event.stopPropagation() // A form in a dialog must not also send the one around it.
    onSubmit(Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>)
  }
  const marked = Object.keys(fieldErrors(error)).some((name) => name !== 'non_field_errors')
  return (
    <form onSubmit={submit} className={className}>
      {children}
      {marked ? (
        <p role="alert" className="text-bad">
          Please correct the marked fields.
          <UnshownErrors error={error} />
        </p>
      ) : (
        <ErrorNotice error={error} />
      )}
    </form>
  )
}

/** Errors about nested values have no input of their own, so they are listed. */
function UnshownErrors({ error }: { error: unknown }) {
  const nested = Object.entries(fieldErrors(error)).filter(([name]) => name.includes('.'))
  if (nested.length === 0) return null
  return <> {nested.map(([, messages]) => messages.join(' ')).join(' ')}</>
}
