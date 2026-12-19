import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useState } from 'react'

import { apiGet, apiPost, type Schemas } from '../api/client'
import { useAction } from './action'
import { useLive, type LiveEvent } from './live'
import { useBranch } from './restaurant'

export type Session = Schemas['Session']
export type Order = Schemas['Order']
export type OrderItem = Schemas['OrderItem']

/** Everything below starts with this key, so one event refreshes all of it. */
const live = (branchId: string) => ['live', branchId]

/** Lists that change by the minute. The socket refreshes them, and a timer is the safety net. */
function useLiveList<T>(name: string, path: string, enabled: boolean) {
  const { branch, branchApi } = useBranch()
  return useQuery({
    queryKey: [...live(branch.id), name],
    queryFn: ({ signal }) => apiGet<{ results: T[] }>(`${branchApi}/${path}/`, signal),
    select: (data) => data.results,
    enabled,
    refetchInterval: 45_000,
  })
}

export function useSessions() {
  return useLiveList<Session>('sessions', 'sessions', useBranch().allowed('order.view'))
}
export function useKitchen() {
  return useLiveList<Order>('kitchen', 'kitchen', useBranch().allowed('kitchen.view'))
}
export function useWaiterCalls() {
  return useLiveList<Schemas['WaiterCall']>(
    'calls',
    'waiter-calls',
    useBranch().allowed('order.view'),
  )
}

/** Keeps the lists of this branch fresh while a page is open. */
export function useLiveBranch(onEvent?: (event: LiveEvent) => void) {
  const { branch, branchApi } = useBranch()
  const client = useQueryClient()
  const handle = useCallback(
    (event: LiveEvent) => {
      if (event.type === 'access.updated' || event.type === 'closed') {
        void client.invalidateQueries({ queryKey: ['access'] })
      }
      if (event.type === 'notification.new') {
        // These lists have no event of their own. A notice comes with every new entry.
        for (const key of ['notifications', 'manage-reviews', 'complaints', 'reservations']) {
          void client.invalidateQueries({ queryKey: [key] })
        }
        return
      }
      void client.invalidateQueries({ queryKey: live(branch.id) })
      if (event.type.startsWith('session') || event.type.startsWith('table')) {
        void client.invalidateQueries({ queryKey: ['tables', branch.id] })
      }
      onEvent?.(event)
    },
    [branch.id, client, onEvent],
  )
  return useLive(`/ws${branchApi}/`, handle)
}

/** One press that changes an order, a visit or a call. */
export function useStep(success?: string, onSuccess?: () => void) {
  const { branch, branchApi } = useBranch()
  return useAction(
    ({ path, data }: { path: string; data?: unknown }) => apiPost(`${branchApi}/${path}/`, data),
    { refresh: [live(branch.id), ['tables', branch.id]], success, onSuccess },
  )
}

/** The current time, so that waiting times on the screen keep counting. */
export function useNow(every = 15_000) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), every)
    return () => window.clearInterval(timer)
  }, [every])
  return now
}

export function minutesSince(moment: string, now: number) {
  return Math.max(0, Math.floor((now - new Date(moment).getTime()) / 60_000))
}

export function waited(minutes: number) {
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`
}

export const ORDER_STATUS = {
  placed: { label: 'New', tone: 'warn' },
  accepted: { label: 'Accepted', tone: 'info' },
  preparing: { label: 'Cooking', tone: 'info' },
  ready: { label: 'Ready to serve', tone: 'good' },
  served: { label: 'Served', tone: 'neutral' },
  completed: { label: 'Completed', tone: 'neutral' },
  cancelled: { label: 'Cancelled', tone: 'bad' },
} as const

export const OPEN_STATUSES: Order['status'][] = ['placed', 'accepted', 'preparing', 'ready']
