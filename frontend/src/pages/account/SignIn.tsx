import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router'

import { ApiError, apiPost } from '../../api/client'
import { Field, Form, fieldErrors } from '../../components/form'
import { PublicPage } from '../../components/PublicPage'
import { Button, ErrorNotice, Loading } from '../../components/ui'
import { safeNext, startPage, useMe, type Me } from '../../lib/session'

export function SignInForm({ onDone }: { onDone?: (me: Me) => void }) {
  const client = useQueryClient()
  const [asksCode, setAsksCode] = useState(false)
  const signIn = useMutation({
    mutationFn: (values: Record<string, string>) => apiPost<Me>('/auth/login/', values),
    onSuccess: (me) => {
      client.setQueryData(['me'], me)
      onDone?.(me)
    },
    onError: (error) => {
      // The password was right. The fields stay filled in while the code is typed.
      if (error instanceof ApiError && error.code === 'code_required') setAsksCode(true)
    },
  })
  const errors = fieldErrors(signIn.error)
  const first = signIn.error instanceof ApiError && signIn.error.code === 'code_required'
  return (
    <>
      <Form onSubmit={signIn.mutate} error={first ? null : signIn.error}>
        <Field
          name="email"
          label="Email"
          type="email"
          autoComplete="username"
          maxLength={254}
          errors={errors}
        />
        <Field
          name="password"
          label="Password"
          type="password"
          autoComplete="current-password"
          maxLength={128}
          errors={errors}
        />
        {asksCode && (
          <Field
            name="code"
            label="Code from your authenticator app"
            autoComplete="one-time-code"
            maxLength={20}
            autoFocus
            hint="No phone at hand? Use one of your recovery codes."
            errors={errors}
          />
        )}
        <Button type="submit" variant="primary" busy={signIn.isPending} className="w-full">
          Sign in
        </Button>
      </Form>
      <div className="mt-6 space-y-2">
        <p>
          <Link to="/forgot-password" className="text-brand underline">
            I forgot my password
          </Link>
        </p>
        <p>
          No account yet?{' '}
          <Link to="/register" className="text-brand underline">
            Create one
          </Link>
        </p>
      </div>
    </>
  )
}

export function SignInPage() {
  const me = useMe()
  const navigate = useNavigate()
  const next = safeNext(useSearchParams()[0].get('next'))
  if (me.isPending) return <PublicPage title="Sign in"><Loading /></PublicPage>
  if (me.data) return <Navigate to={next ?? startPage(me.data)} replace />
  return (
    <PublicPage title="Sign in">
      <ErrorNotice error={me.error} retry={() => void me.refetch()} />
      <SignInForm onDone={(person) => void navigate(next ?? startPage(person), { replace: true })} />
    </PublicPage>
  )
}

/** Shows the page only to someone signed in, and otherwise goes to sign-in and back. */
export function SignedIn({ children }: { children: (me: Me) => ReactNode }) {
  const me = useMe()
  const { pathname, search } = useLocation()
  if (me.data === null) {
    return <Navigate to={`/login?next=${encodeURIComponent(pathname + search)}`} replace />
  }
  if (me.data) return children(me.data)
  return (
    <main className="px-6 py-10">
      {me.error ? (
        <ErrorNotice error={me.error} retry={() => void me.refetch()} />
      ) : (
        <Loading />
      )}
    </main>
  )
}
