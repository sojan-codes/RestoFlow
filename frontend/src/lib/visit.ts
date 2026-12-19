import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback } from 'react'

import { ApiError, apiGet, type Schemas } from '../api/client'
import { useLive, type LiveEvent } from './live'
import { randomId } from './random'

export type Visit = Schemas['GuestSession']
export type Order = Schemas['Order']
export type OrderItem = Schemas['OrderItem']

const key = (slug: string) => ['visit', slug]

// The secret itself is in a cookie that scripts cannot see. This only remembers that there is
// one, so that people who are just looking do not ask the server about a visit.
const flag = (slug: string) => `visit:${slug}`

/** The visit this browser takes part in, at a table or for pickup. Null when there is none. */
export function useVisit(slug: string, { always = false } = {}) {
  return useQuery({
    queryKey: key(slug),
    queryFn: async ({ signal }) => {
      try {
        return await apiGet<Visit>(`/public/${slug}/session/`, signal)
      } catch (error) {
        if (error instanceof ApiError && error.code === 'session_ended') {
          localStorage.removeItem(flag(slug))
          return null
        }
        throw error
      }
    },
    enabled: always || localStorage.getItem(flag(slug)) !== null,
    // The socket tells us of changes. This is for when it cannot.
    refetchInterval: 30_000,
    staleTime: 5_000,
  })
}

/** Keeps the visit up to date while its page is open. */
export function useLiveVisit(slug: string, active: boolean) {
  const client = useQueryClient()
  const onEvent = useCallback(
    (event: LiveEvent) => {
      void client.invalidateQueries({ queryKey: key(slug) })
      if (event.type === 'order.placed') {
        void client.invalidateQueries({ queryKey: ['public-menu', slug] })
      }
    },
    [client, slug],
  )
  return useLive(active ? `/ws/public/${slug}/session/` : null, onEvent)
}

/** Every change of the visit answers with the whole visit, so nothing is loaded twice. */
export function useStoreVisit(slug: string) {
  const client = useQueryClient()
  return useCallback(
    (visit: Visit) => {
      localStorage.setItem(flag(slug), '1')
      client.setQueryData(key(slug), visit)
    },
    [client, slug],
  )
}

/** A random value that makes a repeated request harmless. */
export function newKey() {
  return randomId()
}

export const STEPS = [
  ['placed', 'Sent'],
  ['accepted', 'Accepted'],
  ['preparing', 'Cooking'],
  ['ready', 'Ready'],
  ['served', 'Served'],
] as const

export function stepOf(status: Order['status']) {
  if (status === 'completed') return STEPS.length - 1
  return STEPS.findIndex(([name]) => name === status)
}
