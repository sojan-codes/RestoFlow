import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { ME, openApp, refusal, reply, working, type Answers } from '../../testing'

class SilentSocket {
  close() {}
}

beforeEach(() => {
  vi.stubGlobal('WebSocket', SilentSocket)
  window.scrollTo = () => {}
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
})

const BRANCH = {
  id: 'b1',
  name: 'Thamel',
  address: 'Thamel',
  phone: '',
  timezone: 'Asia/Kathmandu',
  opening_hours: Object.fromEntries(
    ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'].map((day) => [day, [['00:00', '23:59']]]),
  ),
  accepts_pickup: false,
  latitude: null,
  longitude: null,
}
const RESTAURANT = {
  name: 'Himal Kitchen',
  slug: 'himal',
  currency: 'NPR',
  city: 'Kathmandu',
  cuisines: ['momo'],
  cover_image: null,
  logo: null,
  profile: { description: '', phone: '', email: '' },
  branches: [BRANCH],
  takes_reservations: true,
  site: {
    brand_color: '#7a1f2b',
    accent_color: '#ffb31f',
    font: 'modern',
    sections: [{ id: 'menu', kind: 'menu', is_visible: true }],
  },
}
const MOMO = {
  id: 'momo',
  category_id: 'c1',
  name: 'Momo',
  description: '',
  image: null,
  price: '200.00',
  is_available: true,
  option_groups: [
    {
      id: 'g1',
      name: 'Style',
      min_choices: 1,
      max_choices: 1,
      options: [
        { id: 'steamed', name: 'Steamed', price_change: '0.00' },
        { id: 'fried', name: 'Fried', price_change: '30.00' },
      ],
    },
  ],
}
const TEA = { ...MOMO, id: 'tea', name: 'Tea', is_available: false, option_groups: [] }
const VISIT = {
  kind: 'dine_in',
  table: '7',
  branch_id: 'b1',
  branch_name: 'Thamel',
  my_name: 'Asha',
  people: ['Asha'],
  cart: [],
  orders: [],
  total: '0.00',
  open_calls: [],
}
const CART = [
  {
    id: 'row',
    item_id: 'momo',
    name: 'Momo',
    options: ['Fried'],
    unit_price: '230.00',
    is_available: true,
    quantity: 2,
    note: '',
    added_by: 'Asha',
    is_mine: true,
  },
]

function guest(more: Answers = {}): Answers {
  return {
    'GET /auth/me/': () => refusal(401, 'not_authenticated'),
    'GET /public/himal/': RESTAURANT,
    'GET /public/himal/menu/': { categories: [{ id: 'c1', name: 'Food', position: 0 }], items: [MOMO, TEA] },
    'GET /public/himal/session/': VISIT,
    ...more,
  }
}

test('a dish is sent with its choices, and never with a price', async () => {
  const { sent } = openApp('/r/himal/visit', {
    ...guest(),
    'POST /public/himal/cart/': () => reply(201, { ...VISIT, cart: CART }),
  })
  fireEvent.click(await screen.findByRole('button', { name: /^Momo/ }))
  const sheet = within(await screen.findByRole('dialog'))
  fireEvent.click(sheet.getByLabelText(/Fried/))
  fireEvent.click(sheet.getByRole('button', { name: 'More' }))
  const add = sheet.getByRole('button', { name: /Add to the order/ })
  expect(add.textContent).toContain('Rs 460')
  fireEvent.click(add)
  await waitFor(() =>
    expect(sent).toContainEqual({
      call: 'POST /public/himal/cart/',
      data: { item_id: 'momo', options: ['fried'], quantity: 2, note: '' },
    }),
  )
})

test('a sold-out dish cannot be pressed', async () => {
  openApp('/r/himal/visit', guest())
  const tea = await screen.findByRole<HTMLButtonElement>('button', { name: /^Tea/ })
  expect(tea.disabled).toBe(true)
})

test('pressing again after a failure repeats the same key, a new order gets a new one', async () => {
  let broken = true
  openApp('/r/himal/visit', {
    ...guest({ 'GET /public/himal/session/': { ...VISIT, cart: CART } }),
    'POST /public/himal/orders/': () =>
      broken ? refusal(500, 'server_error') : reply(201, { ...VISIT, cart: CART }),
  })
  const keys = () =>
    vi
      .mocked(fetch)
      .mock.calls.filter(([url]) => (url as string).endsWith('/himal/orders/'))
      .map(([, init]) => (init!.headers as Record<string, string>)['Idempotency-Key'])
  const send = async (count: number) => {
    const button = await screen.findByRole('button', { name: /Send to the kitchen/ })
    await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(false))
    fireEvent.click(button)
    await waitFor(() => expect(keys()).toHaveLength(count))
  }
  await send(1)
  expect(await screen.findByRole('alert')).toBeTruthy()
  broken = false
  await send(2)
  expect(keys()[0]).toBe(keys()[1])
  await send(3)
  expect(keys()[2]).not.toBe(keys()[1])
})

test('someone who is only looking does not ask the server about a visit', async () => {
  const { sent } = openApp('/r/himal', guest())
  await screen.findByText(/scan the code on your table/)
  expect(sent.map((entry) => entry.call)).not.toContain('GET /public/himal/session/')
})

test('the kitchen shows what to cook and moves an order on', async () => {
  const order = {
    id: 'o1',
    number: 12,
    session_id: 's1',
    kind: 'dine_in',
    table: '7',
    waiter: null,
    status: 'accepted',
    priority: 1,
    version: 2,
    note: 'Birthday',
    placed_at: new Date().toISOString(),
    started_at: null,
    ready_at: null,
    served_at: null,
    total: '460.00',
    items: [
      {
        id: 'i1',
        name: 'Momo',
        unit_price: '230.00',
        quantity: 2,
        total: '460.00',
        note: 'No onions',
        status: 'waiting',
        cancel_reason: '',
        options: [{ name: 'Fried', price_change: '30.00' }],
        ordered_by: 'Asha',
        is_mine: false,
      },
    ],
  }
  const { sent } = openApp('/manage/r1/kitchen', {
    ...working(['kitchen.view', 'kitchen.update']),
    'GET /auth/me/': ME,
    'GET /restaurants/r1/branches/b1/kitchen/': { results: [order] },
    'POST /restaurants/r1/branches/b1/kitchen/orders/o1/start/': order,
  })
  expect(await screen.findByText('Table 7')).toBeTruthy()
  for (const text of ['Urgent', 'Birthday', 'No onions', 'Fried']) {
    expect(screen.getByText(text)).toBeTruthy()
  }
  fireEvent.click(screen.getByRole('button', { name: 'Start cooking' }))
  await waitFor(() =>
    expect(sent.map((entry) => entry.call)).toContain(
      'POST /restaurants/r1/branches/b1/kitchen/orders/o1/start/',
    ),
  )
})

const WITH_REVIEWS = {
  ...RESTAURANT,
  site: {
    ...RESTAURANT.site,
    sections: [...RESTAURANT.site.sections, { id: 'r', kind: 'reviews', is_visible: true }],
  },
}

test('a reviews section without reviews says so instead of vanishing', async () => {
  openApp('/r/himal', {
    'GET /public/himal/': WITH_REVIEWS,
    'GET /public/himal/reviews/': { results: [], next_cursor: null },
  })
  const section = await screen.findByRole('region', { name: 'What guests say' })
  expect(await within(section).findByText(/No reviews yet/)).toBeTruthy()
})

test('a reviews section that could not load offers to try again', async () => {
  openApp('/r/himal', {
    'GET /public/himal/': WITH_REVIEWS,
    'GET /public/himal/reviews/': () => refusal(400, 'invalid', 'Broken'),
  })
  const section = await screen.findByRole('region', { name: 'What guests say' })
  expect(await within(section).findByText(/Broken/)).toBeTruthy()
})
