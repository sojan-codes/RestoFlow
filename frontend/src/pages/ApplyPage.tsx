import { useMutation } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { Link } from 'react-router'

import { apiPost } from '../api/client'
import { Field, Form, fieldErrors } from '../components/form'
import { Button } from '../components/ui'

export function ApplyPage() {
  const heading = useRef<HTMLHeadingElement>(null)
  const submit = useMutation({
    mutationFn: (data: Record<string, string>) => apiPost('/applications/', data),
  })
  const errors = fieldErrors(submit.error)

  useEffect(() => {
    if (submit.isSuccess) heading.current?.focus() // So screen readers announce the change.
  }, [submit.isSuccess])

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
      <Form onSubmit={submit.mutate} error={submit.error} className="mt-8 space-y-5">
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
        <Button type="submit" variant="primary" busy={submit.isPending}>
          {submit.isPending ? 'Sending…' : 'Send application'}
        </Button>
      </Form>
      <Link to="/" className="mt-8 inline-block text-brand underline">
        Back to the start page
      </Link>
    </main>
  )
}
