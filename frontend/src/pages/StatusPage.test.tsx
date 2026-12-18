import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { StatusPage } from './StatusPage'

class FakeSocket {
  static last: FakeSocket
  onmessage: ((event: { data: string }) => void) | null = null
  onclose: (() => void) | null = null
  close = vi.fn()
  constructor(readonly url: string) {
    FakeSocket.last = this
  }
}

function renderPage(status: number, body: unknown) {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status })))
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <StatusPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => vi.stubGlobal('WebSocket', FakeSocket))
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('shows both checks working, and stays so after the server closes the socket', async () => {
  renderPage(200, { status: 'ok', database: true })
  act(() => {
    FakeSocket.last.onmessage?.({ data: JSON.stringify({ type: 'health', status: 'ok' }) })
    FakeSocket.last.onclose?.()
  })
  await waitFor(() => expect(screen.getAllByText('Working')).toHaveLength(2))
})

test('shows failures when the API returns 503 and the socket closes without a reply', async () => {
  renderPage(503, { status: 'unavailable', database: false })
  act(() => FakeSocket.last.onclose?.())
  await waitFor(() => expect(screen.getAllByText('Not working')).toHaveLength(2))
})
