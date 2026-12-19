import { lazy, Suspense } from 'react'

import type { Schemas } from '../../api/client'
import type { Look, Room } from '../../lib/floor'
import { Loading } from '../ui'

// Drawing libraries are large, so they are loaded only when somebody looks at a plan.
const Plan = lazy(() => import('./Plan'))
const Scene = lazy(() => import('./Scene'))

export interface Editing {
  chosen: string | null
  onChoose: (id: string | null) => void
  onChange: (thing: Room['objects'][number]) => void
}

/** A floor plan from above, or in 3D. */
export function FloorView({
  flat,
  editing,
  ...shared
}: {
  flat: boolean
  room: Room
  tables: Schemas['DiningTable'][]
  look?: (table: Schemas['DiningTable']) => Look
  onPick?: (table: Schemas['DiningTable']) => void
  editing?: Editing
  label: string
}) {
  return (
    <Suspense fallback={<Loading label="Opening the plan…" />}>
      {flat ? <Plan {...shared} editing={editing} /> : <Scene {...shared} />}
    </Suspense>
  )
}
