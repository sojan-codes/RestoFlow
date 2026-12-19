import { useQuery } from '@tanstack/react-query'

import { apiGet, type Schemas } from '../api/client'

/** Whether this is the shared marketplace, or the website of a single restaurant. */
export function useSiteInfo() {
  return useQuery({
    queryKey: ['site-info'],
    queryFn: ({ signal }) => apiGet<Schemas['SiteInfo']>('/site-info/', signal),
    staleTime: Infinity, // It changes only when the server is set up anew.
  })
}
