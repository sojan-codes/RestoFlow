import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useState } from 'react'

import { ApiError, apiGet, apiPost, type Schemas } from '../api/client'

export type Me = Schemas['CurrentUser']

/** The signed-in person. `data` is null for a visitor and undefined while loading. */
export function useMe() {
  return useQuery({
    queryKey: ['me'],
    queryFn: async ({ signal }) => {
      try {
        return await apiGet<Me>('/auth/me/', signal)
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null
        throw error
      }
    },
    staleTime: 60_000,
  })
}

/** Points, reservations and complaints of the signed-in person, at each restaurant. */
export function useOwnPlaces(enabled = true) {
  return useQuery({
    queryKey: ['own-places'],
    queryFn: ({ signal }) => apiGet<Schemas['OwnPlaceList']>('/account/places/', signal),
    select: (data) => data.results,
    enabled,
  })
}

export function useSignOut() {
  const client = useQueryClient()
  return useCallback(async () => {
    await apiPost('/auth/logout/')
    // Nothing the next person at this screen could see may stay in memory.
    client.clear()
    window.location.assign('/login')
  }, [client])
}

/** Where to go after signing in. Only a path on this site, never another website. */
export function safeNext(next: string | null): string | null {
  return next && /^\/(?![/\\])/.test(next) ? next : null
}

export function startPage(me: Me): string {
  const [only, ...others] = me.restaurants
  if (only && others.length === 0 && !me.platform) return `/manage/${only.id}`
  if (me.platform && !only) return '/platform'
  // Someone who works nowhere came to eat.
  return only || me.platform ? '/home' : '/'
}

function tokenFromAddress() {
  return new URLSearchParams(window.location.hash.slice(1)).get('token')
}

/**
 * The token of a link from an email. It is in the part after #, which browsers do not send to
 * servers, and is taken out of the address bar so it is not shared or photographed by accident.
 */
export function useLinkToken(): string | null {
  const [token, setToken] = useState(tokenFromAddress)
  useEffect(() => {
    function take() {
      const found = tokenFromAddress()
      if (!found) return
      setToken(found)
      window.history.replaceState(window.history.state, '', window.location.pathname)
    }
    take()
    // Another link opened in the same tab changes only this part, without loading the page.
    window.addEventListener('hashchange', take)
    return () => window.removeEventListener('hashchange', take)
  }, [])
  return token
}
