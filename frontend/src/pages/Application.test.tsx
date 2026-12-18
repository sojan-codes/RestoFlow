import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'

import { ApplicationPage } from './ApplicationPage'
import { ApplyPage } from './ApplyPage'

/** Answers the CSRF request, and the form or status request with what is given. */
function show(page: ReactElement, status: number, body?: unknown) {
  const fetchMock = vi.fn((url: string, init: RequestInit) => {
    void init
    return Promise.resolve(
      url.endsWith('/auth/csrf/')
        ? new Response(JSON.stringify({ csrf_token: 'csrf' }))
        : new Response(body === undefined ? null : JSON.stringify(body), { status }),
    )
  })
  vi.stubGlobal('fetch', fetchMock)
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{page}</MemoryRouter>
    </QueryClientProvider>,
  )
  return fetchMock
}

function fillAndSend() {
  for (const [label, value] of [
    ['Restaurant name', 'Himal Kitchen'],
    ['Your name', 'Asha'],
    ['Email', 'asha@example.com'],
    ['City', 'Kathmandu'],
  ] as const) {
    fireEvent.change(screen.getByLabelText(label), { target: { value } })
  }
  fireEvent.click(screen.getByRole('button', { name: 'Send application' }))
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

test('sends the form with a CSRF token and then asks to check the email', async () => {
  const fetchMock = show(<ApplyPage />, 202)
  fillAndSend()
  expect(await screen.findByRole('heading', { name: 'Check your email' })).toBeTruthy()
  const [url, init] = fetchMock.mock.calls[1]!
  expect(url).toBe('/api/v1/applications/')
  expect(init.headers).toMatchObject({ 'X-CSRFToken': 'csrf' })
  expect(JSON.parse(init.body as string)).toMatchObject({
    restaurant_name: 'Himal Kitchen',
    email: 'asha@example.com',
  })
})

test('shows which field is wrong and keeps what was typed', async () => {
  const fields = { email: ['Enter a valid email address.'] }
  show(<ApplyPage />, 400, { error: { code: 'invalid', message: 'Not valid.', fields } })
  fillAndSend()
  expect(await screen.findByText('Enter a valid email address.')).toBeTruthy()
  const email = screen.getByLabelText<HTMLInputElement>('Email')
  expect(email.getAttribute('aria-invalid')).toBe('true')
  expect(email.value).toBe('asha@example.com')
})

test('explains when there were too many attempts', async () => {
  show(<ApplyPage />, 429, { error: { code: 'throttled', message: 'Too many attempts.' } })
  fillAndSend()
  expect((await screen.findByRole('alert')).textContent).toBe('Too many attempts.')
})

test('reads the token after #, removes it from the address, and shows the status', async () => {
  window.history.replaceState(null, '', '/application#token=abc')
  const fetchMock = show(<ApplicationPage />, 200, {
    restaurant_name: 'Himal Kitchen',
    status: 'rejected',
    reason: 'We need your registration number.',
  })
  expect(await screen.findByRole('heading', { name: 'Not approved' })).toBeTruthy()
  expect(screen.getByText('We need your registration number.')).toBeTruthy()
  expect(window.location.hash).toBe('')
  expect(JSON.parse(fetchMock.mock.calls[1]![1].body as string)).toEqual({ token: 'abc' })
})

test('says when the link is missing or not valid', async () => {
  show(<ApplicationPage />, 400)
  expect(screen.getByRole('heading', { name: 'This link does not work' })).toBeTruthy()
  cleanup()
  window.history.replaceState(null, '', '/application#token=bad')
  show(<ApplicationPage />, 400, { error: { code: 'invalid_link', message: 'Not valid.' } })
  expect(await screen.findByRole('heading', { name: 'This link does not work' })).toBeTruthy()
})
