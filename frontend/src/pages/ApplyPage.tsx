import { useMutation } from '@tanstack/react-query'
import { useEffect, useId, useRef, type FormEvent } from 'react'
import { Link } from 'react-router'

import { ApiError, apiPost, type ApplicationForm, type FieldErrors } from '../api/client'

interface FieldProps {
  name: keyof ApplicationForm
  label: string
  errors: FieldErrors
  type?: string
  autoComplete?: string
  maxLength: number
  optional?: boolean
  multiline?: boolean
}

function Field({ name, label, errors, optional, multiline, ...input }: FieldProps) {
  const id = useId()
  const problems = errors[name]
  const shared = {
    id,
    name,
    required: !optional,
    'aria-invalid': problems ? true : undefined,
    'aria-describedby': problems ? `${id}-error` : undefined,
    className:
      'mt-1 w-full rounded-md border border-line bg-surface px-3 py-2 focus:outline-2 focus:outline-brand aria-invalid:border-bad',
  }
  return (
    <div>
      <label htmlFor={id} className="text-sm font-medium">
        {label} {optional && <span className="font-normal text-muted">(optional)</span>}
      </label>
      {multiline ? (
        <textarea {...shared} maxLength={input.maxLength} rows={4} />
      ) : (
        <input {...shared} {...input} />
      )}
      {problems && (
        <p id={`${id}-error`} className="mt-1 text-sm text-bad">
          {problems.join(' ')}
        </p>
      )}
    </div>
  )
}

export function ApplyPage() {
  const heading = useRef<HTMLHeadingElement>(null)
  const submit = useMutation({
    mutationFn: (data: Record<string, FormDataEntryValue>) => apiPost('/applications/', data),
  })
  const error = submit.error
  const errors = error instanceof ApiError ? error.fields : {}
  const hasFieldErrors = Object.keys(errors).length > 0

  useEffect(() => {
    if (submit.isSuccess) heading.current?.focus() // So screen readers announce the change.
  }, [submit.isSuccess])

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    submit.mutate(Object.fromEntries(new FormData(event.currentTarget)))
  }

  if (submit.isSuccess) {
    return (
      <main className="mx-auto max-w-xl px-6 py-16">
        <h1 ref={heading} tabIndex={-1} className="text-2xl font-semibold outline-none">
          Check your email
        </h1>
        <p className="mt-4">
          We sent you a link. Open it within 7 days to confirm your application. We review it after
          that.
        </p>
        <p className="mt-2 text-muted">Keep the email. The same link shows your status later.</p>
      </main>
    )
  }

  return (
    <main className="mx-auto max-w-xl px-6 py-16">
      <h1 className="text-2xl font-semibold">Apply for your restaurant</h1>
      <p className="mt-2 text-muted">
        Tell us about your restaurant. We review every application before it can join.
      </p>
      <form onSubmit={onSubmit} className="mt-8 space-y-5">
        <Field name="restaurant_name" label="Restaurant name" maxLength={150} errors={errors} />
        <Field
          name="contact_name"
          label="Your name"
          autoComplete="name"
          maxLength={150}
          errors={errors}
        />
        <Field
          name="email"
          label="Email"
          type="email"
          autoComplete="email"
          maxLength={254}
          errors={errors}
        />
        <Field
          name="phone"
          label="Phone"
          type="tel"
          autoComplete="tel"
          maxLength={30}
          optional
          errors={errors}
        />
        <Field
          name="city"
          label="City"
          autoComplete="address-level2"
          maxLength={100}
          errors={errors}
        />
        <Field
          name="address"
          label="Address"
          autoComplete="street-address"
          maxLength={300}
          optional
          errors={errors}
        />
        <Field
          name="message"
          label="Anything else we should know"
          maxLength={1000}
          optional
          multiline
          errors={errors}
        />
        {error && (
          <p role="alert" className="text-bad">
            {hasFieldErrors ? 'Please correct the marked fields.' : error.message}
          </p>
        )}
        <button
          type="submit"
          disabled={submit.isPending}
          className="rounded-md bg-brand px-5 py-2.5 font-medium text-white disabled:opacity-60"
        >
          {submit.isPending ? 'Sending…' : 'Send application'}
        </button>
      </form>
      <Link to="/" className="mt-8 inline-block text-brand underline">
        Back to the start page
      </Link>
    </main>
  )
}
