import { useQuery } from '@tanstack/react-query'
import { ImageUp, LocateFixed } from 'lucide-react'
import { useState } from 'react'

import { apiGet, apiPost, apiPut, type FieldErrors, type Schemas } from '../../api/client'
import { Checkbox, Field, Form, fieldErrors } from '../../components/form'
import {
  Badge,
  Button,
  Card,
  Dialog,
  ErrorNotice,
  Loading,
  PageHeader,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { CUISINES, Picture } from '../../lib/brand'
import { DAYS, dayText, type Hours } from '../../lib/hours'
import { useRestaurant } from '../../lib/restaurant'
import { BillingSettings } from './BillingPages'

type Branch = Schemas['Branch']

export function SettingsPage() {
  const { api, id } = useRestaurant()
  const settings = useQuery({
    queryKey: ['settings', id],
    queryFn: ({ signal }) => apiGet<Schemas['RestaurantSettings']>(`${api}/settings/`, signal),
  })
  return (
    <>
      <PageHeader title="Settings" />
      <ErrorNotice error={settings.error} />
      {settings.isPending && <Loading />}
      {settings.data && (
        <div className="grid items-start gap-6 xl:grid-cols-[1.6fr_1fr]">
          <SettingsForm settings={settings.data} />
          <Pictures settings={settings.data} />
        </div>
      )}
      <div className="mt-6">
        <BillingSettings />
      </div>
      <Branches />
    </>
  )
}

function SettingsForm({ settings }: { settings: Schemas['RestaurantSettings'] }) {
  const { api, id, restaurant } = useRestaurant()
  const [listed, setListed] = useState(settings.is_listed)
  const [cuisines, setCuisines] = useState<string[]>(settings.cuisines)
  const save = useAction(
    (values: Record<string, string>) =>
      apiPut(`${api}/settings/`, {
        ...values,
        currency: values.currency?.toUpperCase(),
        is_listed: listed,
        cuisines,
      }),
    {
      refresh: [
        ['settings', id],
        ['restaurant', id],
        ['me'],
      ],
      success: 'Settings saved',
    },
  )
  const errors = fieldErrors(save.error)
  return (
    <Card>
      <Form onSubmit={save.mutate} error={save.error}>
        <div className="grid gap-5 sm:grid-cols-2">
          <Field
            name="name"
            label="Restaurant name"
            maxLength={150}
            defaultValue={settings.name}
            errors={errors}
          />
          <Field
            name="currency"
            label="Currency"
            maxLength={3}
            defaultValue={settings.currency}
            hint="Three letters, such as NPR"
            errors={errors}
          />
          <Field
            name="city"
            label="City"
            optional
            maxLength={100}
            defaultValue={settings.city}
            errors={errors}
          />
          <Field
            name="phone"
            label="Phone for guests"
            type="tel"
            optional
            maxLength={30}
            defaultValue={settings.phone}
            errors={errors}
          />
          <Field
            name="email"
            label="Email for guests"
            type="email"
            optional
            defaultValue={settings.email}
            errors={errors}
          />
        </div>
        <Field
          name="description"
          label="About the restaurant"
          optional
          multiline
          maxLength={2000}
          defaultValue={settings.description}
          errors={errors}
        />
        <fieldset>
          <legend className="text-sm font-medium">
            Kinds of food <span className="font-normal text-muted">(up to five)</span>
          </legend>
          <div className="mt-2 flex flex-wrap gap-2">
            {Object.entries(CUISINES).map(([name, { label }]) => {
              const on = cuisines.includes(name)
              return (
                <button
                  key={name}
                  type="button"
                  aria-pressed={on}
                  disabled={!on && cuisines.length >= 5}
                  onClick={() =>
                    setCuisines(on ? cuisines.filter((c) => c !== name) : [...cuisines, name])
                  }
                  className="min-h-9 rounded-full border border-line bg-surface px-3.5 text-sm font-medium transition hover:border-brand disabled:opacity-40 aria-pressed:border-brand aria-pressed:bg-brand aria-pressed:text-white"
                >
                  {label}
                </button>
              )
            })}
          </div>
        </fieldset>
        <Checkbox
          label="Show us in the public list of restaurants"
          hint={
            <>
              Your page at{' '}
              <a
                href={`/r/${restaurant.slug}`}
                className="text-brand underline"
                target="_blank"
                rel="noreferrer"
              >
                /r/{restaurant.slug}
              </a>{' '}
              is always public.
            </>
          }
          checked={listed}
          onChange={(event) => setListed(event.target.checked)}
        />
        <Button type="submit" variant="primary" busy={save.isPending}>
          Save settings
        </Button>
      </Form>
    </Card>
  )
}

function Pictures({ settings }: { settings: Schemas['RestaurantSettings'] }) {
  return (
    <Card>
      <h2 className="text-lg font-bold">Pictures</h2>
      <p className="mt-1 text-sm text-muted">
        The first thing guests see. A photo of your food in daylight works best.
      </p>
      <PictureField
        kind="cover"
        label="Cover"
        src={settings.cover_image}
        className="aspect-[16/9] w-full"
      />
      <PictureField kind="logo" label="Logo" src={settings.logo} className="size-28" />
    </Card>
  )
}

function PictureField(props: {
  kind: 'cover' | 'logo'
  label: string
  src: string | null
  className: string
}) {
  const { api, id, restaurant } = useRestaurant()
  const save = useAction(
    (file: File | null) => {
      const form = new FormData()
      if (file) form.set('image', file)
      return apiPost(`${api}/settings/${props.kind}/`, form)
    },
    { refresh: [['settings', id]], success: `${props.label} saved` },
  )
  return (
    <div className="mt-5">
      <p className="mb-2 text-sm font-medium">{props.label}</p>
      <div className={`@container overflow-hidden rounded-lg ${props.className}`}>
        <Picture src={props.src} name={restaurant.name} className="size-full" />
      </div>
      <div className="mt-2 flex items-center gap-2">
        <label className="inline-flex min-h-9 items-center gap-2 rounded-md border border-line bg-surface px-3 text-sm font-semibold shadow-card focus-within:outline-2 focus-within:outline-brand hover:border-brand/50">
          <ImageUp className="size-4" aria-hidden />
          {save.isPending ? 'Saving…' : `Choose a ${props.label.toLowerCase()}`}
          <input
            type="file"
            accept="image/jpeg,image/png,image/webp"
            className="sr-only"
            onChange={(event) => {
              const file = event.target.files?.[0]
              if (file) save.mutate(file)
              event.target.value = ''
            }}
          />
        </label>
        {props.src && (
          <Button size="small" variant="quiet" onClick={() => save.mutate(null)}>
            Remove
          </Button>
        )}
      </div>
      <ErrorNotice error={save.error} />
    </div>
  )
}

function Branches() {
  const { api, id } = useRestaurant()
  const [editing, setEditing] = useState<Branch | 'new' | null>(null)
  const branches = useQuery({
    queryKey: ['branches', id],
    queryFn: ({ signal }) => apiGet<Schemas['BranchList']>(`${api}/branches/`, signal),
  })
  return (
    <section className="mt-10">
      <div className="mb-4 flex items-center justify-between gap-4">
        <h2 className="text-lg font-semibold">Branches</h2>
        <Button onClick={() => setEditing('new')}>Add a branch</Button>
      </div>
      <ErrorNotice error={branches.error} />
      <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {branches.data?.results.map((branch) => (
          <li key={branch.id}>
            <Card className="h-full">
              <div className="flex items-start justify-between gap-3">
                <h3 className="font-semibold">
                  {branch.name} {!branch.is_active && <Badge tone="bad">Closed</Badge>}{' '}
                  {branch.accepts_pickup && <Badge tone="brand">Pickup</Badge>}
                </h3>
                <Button
                  size="small"
                  onClick={() => setEditing(branch)}
                  aria-label={`Edit ${branch.name}`}
                >
                  Edit
                </Button>
              </div>
              <p className="mt-1 whitespace-pre-line text-muted">{branch.address}</p>
              <dl className="mt-3 text-sm">
                {DAYS.map(([day, label]) => (
                  <div key={day} className="flex justify-between gap-4">
                    <dt className="text-muted">{label}</dt>
                    <dd>{dayText(branch.opening_hours as Hours, day)}</dd>
                  </div>
                ))}
              </dl>
            </Card>
          </li>
        ))}
      </ul>
      {editing && (
        <BranchDialog
          branch={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}
    </section>
  )
}

function BranchDialog({ branch, onClose }: { branch: Branch | null; onClose: () => void }) {
  const { api, id } = useRestaurant()
  const [active, setActive] = useState(branch?.is_active ?? true)
  const [pickup, setPickup] = useState(branch?.accepts_pickup ?? false)
  const [hours, setHours] = useState<Hours>((branch?.opening_hours as Hours | undefined) ?? {})
  const save = useAction(
    (values: Record<string, string>) => {
      const data = {
        name: values.name,
        address: values.address,
        phone: values.phone,
        timezone: values.timezone,
        day_starts_at: values.day_starts_at,
        opening_hours: hours,
        is_active: active,
        accepts_pickup: pickup,
        latitude: values.latitude || null,
        longitude: values.longitude || null,
      }
      return branch
        ? apiPut(`${api}/branches/${branch.id}/`, data)
        : apiPost(`${api}/branches/`, data)
    },
    {
      refresh: [
        ['branches', id],
        ['access', id],
      ],
      success: 'Branch saved',
      onSuccess: onClose,
    },
  )
  const errors = fieldErrors(save.error)

  function setSpan(day: string, index: number, span: [string, string] | null) {
    const spans = [...(hours[day] ?? [])]
    if (span) spans[index] = span
    else spans.splice(index, 1)
    setHours({ ...hours, [day]: spans })
  }

  return (
    <Dialog title={branch ? `Edit ${branch.name}` : 'Add a branch'} onClose={onClose} wide>
      <Form onSubmit={save.mutate} error={save.error}>
        <div className="grid gap-5 sm:grid-cols-2">
          <Field
            name="name"
            label="Name"
            maxLength={150}
            defaultValue={branch?.name}
            errors={errors}
          />
          <Field
            name="phone"
            label="Phone"
            type="tel"
            optional
            maxLength={30}
            defaultValue={branch?.phone}
            errors={errors}
          />
        </div>
        <Field
          name="address"
          label="Address"
          optional
          multiline
          defaultValue={branch?.address}
          errors={errors}
        />
        <fieldset>
          <legend className="font-medium">Opening hours</legend>
          <p className="text-sm text-muted">
            An end before the start means after midnight, such as 18:00 to 01:00.
          </p>
          <div className="mt-2 divide-y divide-line">
            {DAYS.map(([day, label]) => (
              <div key={day} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-2">
                <span className="w-24">{label}</span>
                {(hours[day] ?? []).map(([from, to], index) => (
                  <span key={index} className="flex items-center gap-1">
                    <TimeInput
                      label={`${label}, opens`}
                      value={from}
                      onChange={(value) => setSpan(day, index, [value, to])}
                    />
                    –
                    <TimeInput
                      label={`${label}, closes`}
                      value={to}
                      onChange={(value) => setSpan(day, index, [from, value])}
                    />
                    <Button
                      size="small"
                      variant="quiet"
                      aria-label={`Remove this time on ${label}`}
                      onClick={() => setSpan(day, index, null)}
                    >
                      ×
                    </Button>
                  </span>
                ))}
                {(hours[day] ?? []).length < 4 && (
                  <Button
                    size="small"
                    variant="quiet"
                    aria-label={`Add a time on ${label}`}
                    onClick={() => setSpan(day, (hours[day] ?? []).length, ['10:00', '22:00'])}
                  >
                    {hours[day]?.length ? '+ another time' : 'Closed · add a time'}
                  </Button>
                )}
              </div>
            ))}
          </div>
          <Button
            size="small"
            onClick={() =>
              setHours(Object.fromEntries(DAYS.map(([day]) => [day, hours.mon ?? []])))
            }
          >
            Use Monday&apos;s times for every day
          </Button>
          {errors.opening_hours && (
            <p className="mt-1 text-sm text-bad">{errors.opening_hours.join(' ')}</p>
          )}
        </fieldset>
        <div className="grid gap-5 sm:grid-cols-2">
          <Field
            name="timezone"
            label="Time zone"
            maxLength={64}
            defaultValue={branch?.timezone ?? 'Asia/Kathmandu'}
            errors={errors}
          />
          <Field
            name="day_starts_at"
            label="A new business day starts at"
            type="time"
            defaultValue={(branch?.day_starts_at ?? '04:00').slice(0, 5)}
            hint="Sales before this time count for the day before."
            errors={errors}
          />
        </div>
        <Checkbox
          label="Guests can order ahead and pick it up"
          hint="Only during the opening hours above, and only with an account."
          checked={pickup}
          onChange={(event) => setPickup(event.target.checked)}
        />
        <fieldset>
          <legend className="text-sm font-medium">
            Place on the map{' '}
            <span className="font-normal text-muted">(optional, for “near me”)</span>
          </legend>
          <Coordinates branch={branch} errors={errors} />
        </fieldset>
        {branch && (
          <Checkbox
            label="This branch is open for business"
            hint="Guests cannot see a closed branch. Its records stay."
            checked={active}
            onChange={(event) => setActive(event.target.checked)}
          />
        )}
        <Button type="submit" variant="primary" busy={save.isPending}>
          Save branch
        </Button>
      </Form>
    </Dialog>
  )
}

/** Two numbers, which the browser can fill in while someone is at the restaurant. */
function Coordinates({ branch, errors }: { branch: Branch | null; errors: FieldErrors }) {
  const [place, setPlace] = useState({
    latitude: branch?.latitude ?? '',
    longitude: branch?.longitude ?? '',
  })
  return (
    <div className="mt-2 grid items-end gap-4 sm:grid-cols-[1fr_1fr_auto]">
      {(['latitude', 'longitude'] as const).map((name) => (
        <Field
          key={name}
          name={name}
          label={name === 'latitude' ? 'Latitude' : 'Longitude'}
          type="number"
          step="0.00001"
          optional
          value={place[name]}
          onChange={(event) => setPlace({ ...place, [name]: event.target.value })}
          errors={errors}
        />
      ))}
      <Button
        onClick={() =>
          navigator.geolocation?.getCurrentPosition(({ coords }) =>
            setPlace({
              latitude: coords.latitude.toFixed(5),
              longitude: coords.longitude.toFixed(5),
            }),
          )
        }
      >
        <LocateFixed aria-hidden /> I am there now
      </Button>
    </div>
  )
}

function TimeInput(props: { label: string; value: string; onChange: (value: string) => void }) {
  return (
    <input
      type="time"
      required
      aria-label={props.label}
      value={props.value}
      onChange={(event) => props.onChange(event.target.value)}
      className="min-h-9 rounded-md border border-line bg-surface px-2"
    />
  )
}
