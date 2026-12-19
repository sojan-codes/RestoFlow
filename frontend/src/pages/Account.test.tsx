import { cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'

import { safeNext } from '../lib/session'
import { ME, openApp, refusal, reply, working } from '../testing'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

async function type(label: string | RegExp, value: string) {
  fireEvent.change(await screen.findByLabelText(label), { target: { value } })
}

test('a visitor signs in and lands where they wanted to go', async () => {
  let signedIn = false
  const { router } = openApp('/manage/r1', {
    ...working(['staff.view']),
    'GET /auth/me/': () => (signedIn ? reply(200, ME) : refusal(401, 'not_authenticated')),
    'POST /auth/login/': () => {
      signedIn = true
      return reply(200, ME)
    },
  })
  await screen.findByRole('heading', { name: 'Sign in' })
  await type('Email', 'asha@example.com')
  await type('Password', 'correct horse battery')
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(await screen.findByRole('heading', { name: /Asha$/ })).toBeTruthy()
  expect(router.state.location.pathname).toBe('/manage/r1')
})

test('a wrong password says so', async () => {
  openApp('/login', {
    'GET /auth/me/': () => refusal(401, 'not_authenticated'),
    'POST /auth/login/': () =>
      refusal(401, 'invalid_credentials', 'The email or password is not correct.'),
  })
  await screen.findByRole('heading', { name: 'Sign in' })
  await type('Email', 'asha@example.com')
  await type('Password', 'wrong')
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
  expect((await screen.findByRole('alert')).textContent).toContain('not correct')
})

test.each([
  ['/manage/r1?x=1', '/manage/r1?x=1'],
  ['https://evil.example', null],
  ['//evil.example', null],
  ['/\\evil.example', null],
  ['javascript:alert(1)', null],
  [null, null],
])('after signing in, %s leads to %s', (next, expected) => {
  expect(safeNext(next)).toBe(expected)
})

test('the menu shows only what the person may use', async () => {
  openApp('/manage/r1', working(['staff.view']))
  expect(await screen.findByRole('link', { name: 'Staff' })).toBeTruthy()
  for (const hidden of ['Owners', 'Audit log', 'Data export']) {
    expect(screen.queryByRole('link', { name: hidden })).toBeNull()
  }
})

test('a suspended restaurant offers the export only to its owner', async () => {
  const suspended = () => refusal(403, 'restaurant_suspended')
  const answers = {
    'GET /restaurants/r1/': suspended,
    'GET /restaurants/r1/access/': suspended,
  }
  openApp('/manage/r1', { ...answers, 'GET /auth/me/': ME })
  await screen.findByRole('heading', { name: 'This restaurant is suspended' })
  expect(screen.queryByRole('link', { name: /Export/ })).toBeNull()
  cleanup()
  const owner = { ...ME, restaurants: [{ ...ME.restaurants[0], is_owner: true }] }
  openApp('/manage/r1', { ...answers, 'GET /auth/me/': owner })
  expect(await screen.findByRole('link', { name: /Export/ })).toBeTruthy()
})

test('a sensitive action asks for the password once and then goes on', async () => {
  window.history.replaceState(null, '', '/ownership/accept#token=abc')
  let confirmed = false
  const { sent } = openApp('/ownership/accept', {
    'GET /auth/me/': ME,
    'POST /auth/ownership/accept/': () =>
      confirmed
        ? reply(200, { id: 'r2', name: 'Patan House', slug: 'patan' })
        : refusal(403, 'password_confirmation_required'),
    'POST /auth/confirm-password/': () => {
      confirmed = true
      return reply(204)
    },
  })
  fireEvent.click(await screen.findByRole('button', { name: 'Accept ownership' }))
  await screen.findByRole('dialog')
  await type('Password', 'correct horse battery')
  fireEvent.click(screen.getByRole('button', { name: 'Continue' }))
  expect(await screen.findByRole('heading', { name: /owner of Patan House/ })).toBeTruthy()
  expect(window.location.hash).toBe('')
  expect(sent.filter((s) => s.call.endsWith('/ownership/accept/'))).toEqual([
    { call: 'POST /auth/ownership/accept/', data: { token: 'abc' } },
    { call: 'POST /auth/ownership/accept/', data: { token: 'abc' } },
  ])
})

test('closing the password window stops the action without an error', async () => {
  window.history.replaceState(null, '', '/ownership/accept#token=abc')
  openApp('/ownership/accept', {
    'GET /auth/me/': ME,
    'POST /auth/ownership/accept/': () => refusal(403, 'password_confirmation_required'),
  })
  fireEvent.click(await screen.findByRole('button', { name: 'Accept ownership' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Close' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(screen.queryByRole('alert')).toBeNull()
  expect(screen.getByRole('button', { name: 'Accept ownership' })).toBeTruthy()
})

test('an invitation for every branch is sent as null, never left out', async () => {
  const manager = {
    is_owner: true,
    is_manager: false,
    everywhere: ['staff.manage', 'staff.view'],
    features: [],
    branches: [{ id: 'b1', name: 'Thamel', permissions: ['staff.manage', 'staff.view'] }],
  }
  const role = { id: 'role1', name: 'Waiter', tier: 'employee', permissions: [], may_give: [] }
  const { sent } = openApp('/manage/r1/staff', {
    ...working([]),
    'GET /restaurants/r1/access/': manager,
    'GET /restaurants/r1/members/': { results: [], next_cursor: null },
    'GET /restaurants/r1/roles/': { results: [role] },
    'POST /restaurants/r1/members/': () => reply(201, {}),
  })
  fireEvent.click(await screen.findByRole('button', { name: 'Invite someone' }))
  await screen.findByRole('option', { name: 'Waiter' })
  await type('Their email', 'new@example.com')
  await type('Branch', '')
  fireEvent.click(screen.getByRole('button', { name: 'Send invitation' }))
  await waitFor(() =>
    expect(sent).toContainEqual({
      call: 'POST /restaurants/r1/members/',
      data: { email: 'new@example.com', assignments: [{ role_id: 'role1', branch_id: null }] },
    }),
  )
})
