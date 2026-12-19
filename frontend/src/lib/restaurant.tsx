import { useQuery } from '@tanstack/react-query'
import { createContext, useContext } from 'react'

import { apiGet, type Schemas } from '../api/client'
import type { Me } from './session'

export type Access = Schemas['OwnAccess']
export type PermissionName = Schemas['RestaurantPermissionEnum']

export interface RestaurantContext {
  me: Me
  id: string
  /** Start of every API path of this restaurant. */
  api: string
  restaurant: Schemas['Restaurant']
  access: Access
  /** The branch chosen in the menu. Null when the person works at none. */
  branch: Access['branches'][number] | null
  setBranch: (id: string) => void
}

export const CurrentRestaurant = createContext<RestaurantContext | null>(null)

export function useRestaurant() {
  const current = useContext(CurrentRestaurant)
  if (!current) throw new Error('Only for pages of a restaurant')
  return current
}

/** Whether something is worth showing. The API decides again whether it is really allowed. */
export function can(access: Access, permission: PermissionName, branchId?: string) {
  if (access.is_owner || access.everywhere.includes(permission)) return true
  return access.branches.some(
    (branch) => (!branchId || branch.id === branchId) && branch.permissions.includes(permission),
  )
}

/** For what all branches share. The API refuses someone who may do it at some of them only. */
export function canEverywhere(access: Access, permission: PermissionName) {
  return access.is_owner || access.everywhere.includes(permission)
}

export function useCan() {
  const { access } = useRestaurant()
  return (permission: PermissionName, branchId?: string) => can(access, permission, branchId)
}

/** False for platform support, who may look at some areas but do not work here. */
export function useIsMember() {
  const { me, id } = useRestaurant()
  return me.restaurants.some((entry) => entry.id === id)
}

/** For pages about one branch. Use inside <BranchPage>, which handles having none. */
export function useBranch() {
  const { api, branch } = useRestaurant()
  if (!branch) throw new Error('Only for pages of a branch')
  return {
    branch,
    branchApi: `${api}/branches/${branch.id}`,
    allowed: (permission: PermissionName) => branch.permissions.includes(permission),
  }
}

export function useRoles() {
  const { api, id } = useRestaurant()
  return useQuery({
    queryKey: ['roles', id],
    queryFn: ({ signal }) => apiGet<Schemas['RoleList']>(`${api}/roles/`, signal),
    select: (data) => data.results,
  })
}
