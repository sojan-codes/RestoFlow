import { useQuery } from '@tanstack/react-query'
import { Layers } from 'lucide-react'
import { useState } from 'react'

import { apiGet, apiPost, apiPut, type Schemas } from '../../api/client'
import { Checkbox, Field, Form, Select, fieldErrors } from '../../components/form'
import {
  Badge,
  Button,
  Card,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  PageHeader,
} from '../../components/ui'
import { useAction } from '../../lib/action'

type Plan = Schemas['Plan']
type Feature = Plan['features'][number]

const FEATURE: Record<Feature, string> = {
  website: 'Own colours and sections on the public page',
  floor_plans: 'Drawing floor plans',
  reservations: 'Reservations',
  loyalty: 'Loyalty points',
  chat: 'Chatbot and chat with guests',
  reports: 'Reports',
}

export function usePlans() {
  return useQuery({
    queryKey: ['plans'],
    queryFn: ({ signal }) => apiGet<Schemas['PlanList']>('/platform/plans/', signal),
    select: (data) => data.results,
  })
}

/** What restaurants may use on this platform. Nothing is charged here. */
export function PlansPage() {
  const plans = usePlans()
  const [editing, setEditing] = useState<Plan | 'new' | null>(null)
  return (
    <>
      <PageHeader
        title="Plans"
        intro="What a restaurant may use. Without a plan there are no limits. Nothing is charged here."
        actions={
          <Button variant="primary" onClick={() => setEditing('new')}>
            Add a plan
          </Button>
        }
      />
      <ErrorNotice error={plans.error} />
      {plans.isPending && <Loading />}
      {plans.data?.length === 0 && (
        <Empty icon={Layers} title="No plans yet">
          Every restaurant can use everything.
        </Empty>
      )}
      <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {plans.data?.map((plan) => (
          <li key={plan.id}>
            <Card className="flex h-full flex-col">
              <div className="flex items-start justify-between gap-3">
                <h2 className="text-xl font-bold">{plan.name}</h2>
                {plan.is_default && <Badge tone="brand">For new restaurants</Badge>}
              </div>
              <p className="mt-1 text-muted">
                {plan.max_branches === 1
                  ? '1 branch'
                  : `${plan.max_branches ?? 'Any number of'} branches`}
                , {plan.max_members ?? 'any number of'} people
              </p>
              <ul className="my-4 space-y-1">
                {(Object.keys(FEATURE) as Feature[]).map((name) => (
                  <li
                    key={name}
                    className={plan.features.includes(name) ? '' : 'text-muted line-through'}
                  >
                    {FEATURE[name]}
                    {!plan.features.includes(name) && <span className="sr-only"> (not included)</span>}
                  </li>
                ))}
              </ul>
              <div className="mt-auto flex items-center justify-between border-t border-line pt-4">
                <span className="text-sm text-muted">
                  {plan.restaurants} {plan.restaurants === 1 ? 'restaurant' : 'restaurants'}
                </span>
                <Button size="small" onClick={() => setEditing(plan)}>
                  Edit
                </Button>
              </div>
            </Card>
          </li>
        ))}
      </ul>
      {editing && (
        <PlanDialog plan={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />
      )}
    </>
  )
}

function PlanDialog({ plan, onClose }: { plan: Plan | null; onClose: () => void }) {
  const [features, setFeatures] = useState<Feature[]>(
    () => plan?.features ?? (Object.keys(FEATURE) as Feature[]),
  )
  const [isDefault, setDefault] = useState(plan?.is_default ?? false)
  const options = { refresh: [['plans'], ['platform-restaurants']], onSuccess: onClose }
  const save = useAction((values: Record<string, string>) => {
    const data = {
      name: values.name,
      max_branches: values.max_branches ? Number(values.max_branches) : null,
      max_members: values.max_members ? Number(values.max_members) : null,
      features,
      is_default: isDefault,
    }
    return plan
      ? apiPut(`/platform/plans/${plan.id}/`, data)
      : apiPost('/platform/plans/add/', data)
  }, options)
  const remove = useAction(() => apiPost(`/platform/plans/${plan?.id}/remove/`), options)
  const errors = fieldErrors(save.error)
  return (
    <Dialog title={plan ? `Plan ${plan.name}` : 'Add a plan'} onClose={onClose}>
      <Form onSubmit={save.mutate} error={save.error ?? remove.error}>
        <Field name="name" label="Name" maxLength={60} defaultValue={plan?.name} errors={errors} />
        <div className="grid grid-cols-2 gap-4">
          <Field
            name="max_branches"
            label="Branches"
            type="number"
            min={1}
            optional
            defaultValue={plan?.max_branches ?? ''}
            hint="Empty for no limit"
            errors={errors}
          />
          <Field
            name="max_members"
            label="People"
            type="number"
            min={1}
            optional
            defaultValue={plan?.max_members ?? ''}
            hint="Empty for no limit"
            errors={errors}
          />
        </div>
        <fieldset>
          <legend className="text-sm font-medium">Includes</legend>
          {(Object.keys(FEATURE) as Feature[]).map((name) => (
            <Checkbox
              key={name}
              label={FEATURE[name]}
              checked={features.includes(name)}
              onChange={(event) =>
                setFeatures(
                  event.target.checked ? [...features, name] : features.filter((f) => f !== name),
                )
              }
            />
          ))}
        </fieldset>
        <Checkbox
          label="Give it to new restaurants"
          checked={isDefault}
          onChange={(event) => setDefault(event.target.checked)}
        />
        <div className="flex justify-between gap-3">
          <Button type="submit" variant="primary" busy={save.isPending}>
            Save
          </Button>
          {plan && (
            <Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
              Remove
            </Button>
          )}
        </div>
      </Form>
    </Dialog>
  )
}

export function ChoosePlanDialog({
  restaurant,
  onClose,
}: {
  restaurant: Schemas['PlatformRestaurant']
  onClose: () => void
}) {
  const plans = usePlans()
  const save = useAction(
    ({ plan_id }: Record<string, string>) =>
      apiPost(`/platform/restaurants/${restaurant.id}/plan/`, { plan_id: plan_id || null }),
    {
      refresh: [['platform-restaurants'], ['plans']],
      success: 'Plan changed',
      onSuccess: onClose,
    },
  )
  return (
    <Dialog title={`Plan of ${restaurant.name}`} onClose={onClose}>
      {plans.isPending && <Loading />}
      {plans.data && (
        <Form onSubmit={save.mutate} error={save.error}>
          <Select
            name="plan_id"
            label="Plan"
            canBeEmpty
            defaultValue={restaurant.plan_id ?? ''}
            hint="What the restaurant made before stays, even if the new plan allows less."
          >
            <option value="">No plan, no limits</option>
            {plans.data.map((plan) => (
              <option key={plan.id} value={plan.id}>
                {plan.name}
              </option>
            ))}
          </Select>
          <Button type="submit" variant="primary" busy={save.isPending}>
            Save
          </Button>
        </Form>
      )}
    </Dialog>
  )
}
