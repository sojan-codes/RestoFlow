import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'

import { ApiError, apiPost, type ApplicationStatus } from '../api/client'

const STATUS: Record<ApplicationStatus['status'], { title: string; text: string }> = {
  unconfirmed: { title: 'Not confirmed yet', text: 'Open the link in your email to confirm.' },
  pending: {
    title: 'We are reviewing your application',
    text: 'Your email address is confirmed. We will write to you when we have decided.',
  },
  approved: {
    title: 'Approved',
    text: 'We sent you another email with a link for becoming the owner of your restaurant.',
  },
  rejected: { title: 'Not approved', text: 'You are welcome to apply again.' },
}

/** Opened from the link in the email. Opening it also confirms the application. */
export function ApplicationPage() {
  // The token is in the part after #, which browsers do not send to servers.
  const [token] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get('token'))

  useEffect(() => {
    // Take it out of the address bar, so it is not shared or photographed by accident.
    if (token) window.history.replaceState(window.history.state, '', window.location.pathname)
  }, [token])

  const application = useQuery({
    queryKey: ['application', token],
    queryFn: () => apiPost<ApplicationStatus>('/applications/status/', { token }),
    enabled: token !== null,
    retry: false,
  })

  if (token && application.isPending) {
    return <main className="mx-auto max-w-xl px-6 py-16 text-muted">Checking…</main>
  }
  if (!application.data) {
    const error = application.error
    const badLink = !error || (error instanceof ApiError && error.status === 400)
    return (
      <main className="mx-auto max-w-xl px-6 py-16">
        <h1 className="text-2xl font-semibold">
          {badLink ? 'This link does not work' : 'We could not check your application'}
        </h1>
        <p role="alert" className="mt-4">
          {badLink
            ? 'Please open the newest link from your email. If you reloaded this page, open the link again.'
            : error.message}
        </p>
        <Link to="/apply" className="mt-6 inline-block text-brand underline">
          Send a new application
        </Link>
      </main>
    )
  }

  const { restaurant_name, status, reason } = application.data
  return (
    <main className="mx-auto max-w-xl px-6 py-16">
      <p className="text-muted">{restaurant_name}</p>
      <h1 className="mt-1 text-2xl font-semibold">{STATUS[status].title}</h1>
      <p className="mt-4">{STATUS[status].text}</p>
      {reason && <p className="mt-4 rounded-md border border-line bg-surface p-4">{reason}</p>}
    </main>
  )
}
