import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { configure, render } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { vi } from 'vitest'

import { ActionProvider } from './lib/action'
import { routes } from './routes'

configure({ asyncUtilTimeout: 5000 }) // The first visit to a staff area also loads its code.

type Answer = unknown | ((data: unknown) => Response)
export type Answers = Record<string, Answer>

export function reply(status: number, body?: unknown) {
  return new Response(body === undefined ? null : JSON.stringify(body), { status })
}

export function refusal(status: number, code: string, message = 'No.') {
  return reply(status, { error: { code, message } })
}

/**
 * Opens the real app at an address, with made-up answers from the API by "METHOD /path".
 * Returns what was sent, so a test can look at it. Anything not listed answers 404.
 */
export function openApp(address: string, answers: Answers) {
  const sent: { call: string; data: unknown }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string, init: RequestInit = {}) => {
      const path = url.replace('/api/v1', '').split('?')[0]!
      const call = `${init.method ?? 'GET'} ${path}`
      if (path === '/auth/csrf/') return Promise.resolve(reply(200, { csrf_token: 'csrf' }))
      if (path === '/site-info/' && !answers['GET /site-info/']) {
        return Promise.resolve(reply(200, { is_single: false, slug: null, name: null }))
      }
      const data: unknown = typeof init.body === 'string' ? JSON.parse(init.body) : init.body
      sent.push({ call, data })
      const answer = answers[call]
      if (answer === undefined) return Promise.resolve(refusal(404, 'not_found'))
      const response: unknown = typeof answer === 'function' ? answer(data) : reply(200, answer)
      return Promise.resolve(response)
    }),
  )
  const router = createMemoryRouter(routes, { initialEntries: [address] })
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <ActionProvider>
        <RouterProvider router={router} />
      </ActionProvider>
    </QueryClientProvider>,
  )
  return { sent, router }
}

export const ME = {
  id: 'me',
  email: 'asha@example.com',
  full_name: 'Asha',
  has_two_factor: false,
  needs_two_factor: false,
  platform: null,
  restaurants: [
    { id: 'r1', name: 'Himal Kitchen', slug: 'himal', status: 'active', is_owner: false },
  ],
}

/** The answers every page of a restaurant needs, for someone with these permissions. */
export function working(permissions: string[], more: Answers = {}): Answers {
  return {
    'GET /auth/me/': ME,
    'GET /restaurants/r1/': {
      id: 'r1',
      name: 'Himal Kitchen',
      slug: 'himal',
      status: 'active',
      currency: 'NPR',
    },
    'GET /restaurants/r1/access/': {
      is_owner: false,
      is_manager: false,
      everywhere: [],
      features: ['website', 'floor_plans', 'reservations', 'loyalty', 'chat', 'reports'],
      branches: [{ id: 'b1', name: 'Thamel', permissions }],
    },
    ...more,
  }
}
