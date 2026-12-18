import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router'

import { ApiError, apiPost, type Schemas } from '../../api/client'
import { Field, Form, fieldErrors } from '../../components/form'
import { PublicPage } from '../../components/PublicPage'
import { Button, ButtonLink, ErrorNotice, Loading, Notice } from '../../components/ui'
import { useAction } from '../../lib/action'
import { useLinkToken, useMe, useSignOut } from '../../lib/session'
import { SignInForm } from './SignIn'

const PASSWORD_HINT = 'At least 10 characters. A few unrelated words work well.'

/** Asks for an email address and then says to look at the mailbox. */
function EmailRequestPage(props: {
  title: string
  intro: string
  path: string
  button: string
  sent: string
}) {
  const send = useMutation({
    mutationFn: (values: Record<string, string>) => apiPost(props.path, values),
  })
  if (send.isSuccess) {
    return (
      <PublicPage title="Check your email">
        <p role="status">{props.sent}</p>
        <p className="mt-4 text-muted">
          Nothing there after a few minutes? Look in the spam folder, or{' '}
          <button type="button" className="text-brand underline" onClick={send.reset}>
            try again
          </button>
          .
        </p>
      </PublicPage>
    )
  }
  return (
    <PublicPage title={props.title}>
      <p className="mb-6 text-muted">{props.intro}</p>
      <Form onSubmit={send.mutate} error={send.error}>
        <Field
          name="email"
          label="Email"
          type="email"
          autoComplete="email"
          maxLength={254}
          errors={fieldErrors(send.error)}
        />
        <Button type="submit" variant="primary" busy={send.isPending}>
          {props.button}
        </Button>
      </Form>
      <p className="mt-6">
        <Link to="/login" className="text-brand underline">
          Back to sign in
        </Link>
      </p>
    </PublicPage>
  )
}

export function RegisterPage() {
  return (
    <EmailRequestPage
      title="Create an account"
      intro="First we check your email address. You choose a password after that."
      path="/auth/register/"
      button="Send me a link"
      sent="We sent you an email. Open the link in it within 24 hours to finish your account."
    />
  )
}

export function ForgotPasswordPage() {
  return (
    <EmailRequestPage
      title="Choose a new password"
      intro="Enter your email address, and we will send you a link."
      path="/auth/password-reset/"
      button="Send me a link"
      sent="If this address has an account, we sent it a link. It works for one hour."
    />
  )
}

function BadLink({ again, label }: { again: string; label: string }) {
  return (
    <PublicPage title="This link does not work">
      <p role="alert">
        It may be old, used already, or incomplete. Open the newest link from your email. If you
        reloaded this page, open the link again.
      </p>
      <ButtonLink to={again} className="mt-6">
        {label}
      </ButtonLink>
    </PublicPage>
  )
}

const isBadLink = (error: unknown) => error instanceof ApiError && error.code === 'invalid_link'

export function RegisterConfirmPage() {
  const token = useLinkToken()
  const create = useMutation({
    mutationFn: (values: Record<string, string>) =>
      apiPost('/auth/register/confirm/', { ...values, token }),
  })
  if (!token || isBadLink(create.error)) return <BadLink again="/register" label="Start again" />
  if (create.isSuccess) {
    return (
      <PublicPage title="Your account is ready">
        <p>You can sign in now. If you were invited to a restaurant, open that link again after.</p>
        <ButtonLink to="/login" variant="primary" className="mt-6">
          Sign in
        </ButtonLink>
      </PublicPage>
    )
  }
  const errors = fieldErrors(create.error)
  return (
    <PublicPage title="Finish your account">
      <Form onSubmit={create.mutate} error={create.error}>
        <Field name="full_name" label="Your name" autoComplete="name" maxLength={150} errors={errors} />
        <Field
          name="password"
          label="Password"
          type="password"
          autoComplete="new-password"
          maxLength={128}
          hint={PASSWORD_HINT}
          errors={errors}
        />
        <Button type="submit" variant="primary" busy={create.isPending}>
          Create account
        </Button>
      </Form>
    </PublicPage>
  )
}

export function ResetPasswordPage() {
  const token = useLinkToken()
  const client = useQueryClient()
  const reset = useMutation({
    mutationFn: (values: Record<string, string>) =>
      apiPost('/auth/password-reset/confirm/', { ...values, token }),
    onSuccess: () => client.clear(), // Every session has ended, also this one.
  })
  if (!token || isBadLink(reset.error)) {
    return <BadLink again="/forgot-password" label="Send a new link" />
  }
  if (reset.isSuccess) {
    return (
      <PublicPage title="Your password has changed">
        <p>We signed you out on every device.</p>
        <ButtonLink to="/login" variant="primary" className="mt-6">
          Sign in
        </ButtonLink>
      </PublicPage>
    )
  }
  return (
    <PublicPage title="Choose a new password">
      <Form onSubmit={reset.mutate} error={reset.error}>
        <Field
          name="password"
          label="New password"
          type="password"
          autoComplete="new-password"
          maxLength={128}
          hint={PASSWORD_HINT}
          errors={fieldErrors(reset.error)}
        />
        <Button type="submit" variant="primary" busy={reset.isPending}>
          Save password
        </Button>
      </Form>
    </PublicPage>
  )
}

/**
 * Links that need the right account. Someone who is not signed in signs in on this page, so
 * the link stays in use. Nothing happens until they press the button.
 */
function AccountLinkPage(props: {
  title: string
  text: string
  button: string
  path: string
  done: (result: unknown) => { title: string; text: string; to: string; label: string }
}) {
  const token = useLinkToken()
  const me = useMe()
  const signOut = useSignOut()
  const navigate = useNavigate()
  const go = useAction(() => apiPost<unknown>(props.path, { token }), { refresh: [['me']] })

  if (!token || isBadLink(go.error)) {
    return <BadLink again="/home" label="Go to my account" />
  }
  if (go.isSuccess) {
    const done = props.done(go.data)
    return (
      <PublicPage title={done.title}>
        <p>{done.text}</p>
        <Button variant="primary" className="mt-6" onClick={() => void navigate(done.to)}>
          {done.label}
        </Button>
      </PublicPage>
    )
  }
  if (me.isPending) return <PublicPage title={props.title}><Loading /></PublicPage>
  if (!me.data) {
    return (
      <PublicPage title={props.title}>
        <div className="mb-6">
          <Notice>
            Sign in with the account of the address that got this email. Without one, create an
            account first and then open this link again.
          </Notice>
        </div>
        <SignInForm />
      </PublicPage>
    )
  }
  return (
    <PublicPage title={props.title}>
      <p>{props.text}</p>
      <p className="mt-4 text-muted">
        You are signed in as {me.data.email}.{' '}
        <button type="button" className="text-brand underline" onClick={() => void signOut()}>
          Use another account
        </button>
      </p>
      <div className="mt-6 space-y-4">
        <ErrorNotice error={go.error} />
        <Button variant="primary" busy={go.isPending} onClick={() => go.mutate()}>
          {props.button}
        </Button>
      </div>
    </PublicPage>
  )
}

const joined = (result: unknown) => result as Schemas['JoinedRestaurant']

export function JoinPage() {
  return (
    <AccountLinkPage
      title="Join a restaurant"
      text="You were invited to work at a restaurant on this platform."
      button="Join the team"
      path="/auth/invitations/accept/"
      done={(result) => ({
        title: `Welcome to ${joined(result).name}`,
        text: 'You are now part of the team.',
        to: `/manage/${joined(result).id}`,
        label: 'Open the restaurant',
      })}
    />
  )
}

export function OwnershipConfirmPage() {
  return (
    <AccountLinkPage
      title="Confirm a change of ownership"
      text="You asked to change who owns your restaurant. Confirm only if this was really you."
      button="Yes, go ahead"
      path="/auth/ownership/confirm/"
      done={(result) => {
        const removed = (result as Schemas['OwnershipChange']).kind === 'remove'
        return {
          title: 'Confirmed',
          text: removed
            ? 'That person is no longer an owner. All owners were told by email.'
            : 'We invited the new owner. Nothing changes until they accept, and any owner can still cancel it.',
          to: '/home',
          label: 'Continue',
        }
      }}
    />
  )
}

export function OwnershipAcceptPage() {
  return (
    <AccountLinkPage
      title="Become an owner"
      text="An owner has complete control of the restaurant, including its staff, money and data."
      button="Accept ownership"
      path="/auth/ownership/accept/"
      done={(result) => ({
        title: `You are now an owner of ${joined(result).name}`,
        text: 'You can set up your restaurant and invite your team.',
        to: `/manage/${joined(result).id}`,
        label: 'Open the restaurant',
      })}
    />
  )
}
