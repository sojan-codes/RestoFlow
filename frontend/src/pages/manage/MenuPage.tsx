import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { apiGet, apiPost, apiPut, type Schemas } from '../../api/client'
import { Field, Form, Select, fieldErrors } from '../../components/form'
import { Button, Dialog, Empty, ErrorNotice, Loading, PageHeader } from '../../components/ui'
import { useAction } from '../../lib/action'
import { PicturePlaceholder } from '../../lib/brand'
import { formatMoney } from '../../lib/format'
import { useRestaurant } from '../../lib/restaurant'
import { RecipeDialog } from './StockPages'

type Category = Schemas['MenuCategory']
type Item = Schemas['MenuItem']
type Group = Schemas['OptionGroup']

export function MenuPage() {
  const { api, id, restaurant } = useRestaurant()
  const [category, setCategory] = useState<Category | 'new' | null>(null)
  const [item, setItem] = useState<Item | { category_id: string } | null>(null)
  const categories = useQuery({
    queryKey: ['menu', id, 'categories'],
    queryFn: ({ signal }) =>
      apiGet<Schemas['MenuCategoryList']>(`${api}/menu/categories/`, signal),
    select: (data) => data.results,
  })
  const items = useQuery({
    queryKey: ['menu', id, 'items'],
    queryFn: ({ signal }) => apiGet<Schemas['MenuItemList']>(`${api}/menu/items/`, signal),
    select: (data) => data.results,
  })
  const order = useAction(
    (ids: string[]) => apiPost(`${api}/menu/categories/order/`, { ids }),
    { refresh: [['menu', id]] },
  )

  function move(index: number, by: number) {
    const ids = categories.data!.map((entry) => entry.id)
    const [moved] = ids.splice(index, 1)
    ids.splice(index + by, 0, moved!)
    order.mutate(ids)
  }

  return (
    <>
      <PageHeader
        title="Menu"
        intro="The same for every branch. A branch can have its own prices and sell out of a dish."
        actions={
          <Button variant="primary" onClick={() => setCategory('new')}>
            Add a category
          </Button>
        }
      />
      <ErrorNotice error={categories.error ?? items.error ?? order.error} />
      {(categories.isPending || items.isPending) && <Loading />}
      {categories.data?.length === 0 && (
        <Empty title="Start with a category">Such as Starters, Momo or Drinks.</Empty>
      )}
      <div className="space-y-8">
        {categories.data?.map((entry, index) => {
          const dishes = items.data?.filter((dish) => dish.category_id === entry.id) ?? []
          return (
            <section key={entry.id}>
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <h2 className="mr-auto text-lg font-semibold">{entry.name}</h2>
                <Button
                  size="small"
                  variant="quiet"
                  disabled={index === 0 || order.isPending}
                  onClick={() => move(index, -1)}
                  aria-label={`Move ${entry.name} up`}
                >
                  ↑
                </Button>
                <Button
                  size="small"
                  variant="quiet"
                  disabled={index === categories.data.length - 1 || order.isPending}
                  onClick={() => move(index, 1)}
                  aria-label={`Move ${entry.name} down`}
                >
                  ↓
                </Button>
                <Button
                  size="small"
                  onClick={() => setCategory(entry)}
                  aria-label={`Edit ${entry.name}`}
                >
                  Edit
                </Button>
                <Button size="small" onClick={() => setItem({ category_id: entry.id })}>
                  Add a dish
                </Button>
              </div>
              <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
                {dishes.length === 0 && <li className="px-5 py-4 text-muted">No dishes yet.</li>}
                {dishes.map((dish) => (
                  <li key={dish.id}>
                    <button
                      type="button"
                      onClick={() => setItem(dish)}
                      className="flex w-full items-center gap-4 px-5 py-3 text-left hover:bg-canvas"
                    >
                      {dish.image ? (
                        <img src={dish.image} alt="" className="size-12 shrink-0 rounded-md object-cover" />
                      ) : (
                        <span className="@container size-12 shrink-0">
                          <PicturePlaceholder name={dish.name} className="size-full rounded-md" />
                        </span>
                      )}
                      <span className="min-w-0 grow">
                        <span className="block font-medium">{dish.name}</span>
                        <span className="block truncate text-sm text-muted">
                          {[
                            dish.description,
                            dish.option_groups?.map((group) => group.name).join(', '),
                          ]
                            .filter(Boolean)
                            .join(' · ')}
                        </span>
                      </span>
                      <span className="whitespace-nowrap">
                        {formatMoney(dish.price, restaurant.currency)}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )
        })}
      </div>
      {category && (
        <CategoryDialog
          category={category === 'new' ? null : category}
          next={categories.data?.length ?? 0}
          onClose={() => setCategory(null)}
        />
      )}
      {item && (
        <ItemDialog
          item={'id' in item ? item : null}
          categoryId={item.category_id}
          categories={categories.data ?? []}
          onClose={() => setItem(null)}
        />
      )}
    </>
  )
}

function CategoryDialog(props: { category: Category | null; next: number; onClose: () => void }) {
  const { category, onClose } = props
  const { api, id } = useRestaurant()
  const path = `${api}/menu/categories/`
  const options = { refresh: [['menu', id]], onSuccess: onClose }
  const save = useAction((values: Record<string, string>) => {
    const data = { name: values.name, position: category?.position ?? props.next }
    return category ? apiPut(`${path}${category.id}/`, data) : apiPost(path, data)
  }, options)
  const remove = useAction(() => apiPost(`${path}${category?.id}/remove/`), options)
  return (
    <Dialog title={category ? 'Edit category' : 'Add a category'} onClose={onClose}>
      <Form onSubmit={save.mutate} error={save.error ?? remove.error}>
        <Field
          name="name"
          label="Name"
          maxLength={100}
          defaultValue={category?.name}
          errors={fieldErrors(save.error)}
        />
        <div className="flex justify-between gap-3">
          <Button type="submit" variant="primary" busy={save.isPending}>
            Save
          </Button>
          {category && (
            <Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
              Remove
            </Button>
          )}
        </div>
      </Form>
    </Dialog>
  )
}

function ItemDialog(props: {
  item: Item | null
  categoryId: string
  categories: Category[]
  onClose: () => void
}) {
  const { item, onClose } = props
  const { api, id, restaurant } = useRestaurant()
  const path = `${api}/menu/items/`
  const [groups, setGroups] = useState<Group[]>(item?.option_groups ?? [])
  const [file, setFile] = useState<File | null>(null)
  const [recipe, setRecipe] = useState(false)
  const options = { refresh: [['menu', id]], onSuccess: onClose }
  const save = useAction(
    async (values: Record<string, string>) => {
      const data = {
        name: values.name,
        description: values.description,
        price: values.price,
        category_id: values.category_id,
        position: item?.position ?? 0,
        option_groups: groups,
      }
      const saved = item
        ? await apiPut<Item>(`${path}${item.id}/`, data)
        : await apiPost<Item>(path, data)
      if (file) {
        const form = new FormData()
        form.set('image', file)
        await apiPost(`${path}${saved.id}/image/`, form)
      }
    },
    { ...options, success: 'Dish saved' },
  )
  const act = useAction((what: string) => apiPost(`${path}${item?.id}/${what}/`), options)
  const errors = fieldErrors(save.error)

  return (
    <Dialog title={item ? item.name : 'Add a dish'} onClose={onClose} wide>
      <Form onSubmit={save.mutate} error={save.error ?? act.error}>
        <div className="grid gap-5 sm:grid-cols-2">
          <Field
            name="name"
            label="Name"
            maxLength={150}
            defaultValue={item?.name}
            errors={errors}
          />
          <Field
            name="price"
            label={`Price in ${restaurant.currency}`}
            type="number"
            min={0}
            step="0.01"
            inputMode="decimal"
            defaultValue={item?.price}
            errors={errors}
          />
          <Select
            name="category_id"
            label="Category"
            defaultValue={props.categoryId}
            errors={errors}
          >
            {props.categories.map((category) => (
              <option key={category.id} value={category.id}>
                {category.name}
              </option>
            ))}
          </Select>
          <div>
            <label className="text-sm font-medium" htmlFor="dish-image">
              Picture <span className="font-normal text-muted">(optional)</span>
            </label>
            <input
              id="dish-image"
              type="file"
              accept="image/jpeg,image/png,image/webp"
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              className="mt-2 block w-full text-sm"
            />
            {errors.image && <p className="mt-1 text-sm text-bad">{errors.image.join(' ')}</p>}
            {item?.image && !file && (
              <Button
                size="small"
                variant="quiet"
                className="mt-1"
                onClick={() => act.mutate('image/remove')}
              >
                Remove the current picture
              </Button>
            )}
          </div>
        </div>
        <Field
          name="description"
          label="Description"
          optional
          multiline
          maxLength={1000}
          defaultValue={item?.description}
          errors={errors}
        />
        <OptionGroups groups={groups} onChange={setGroups} />
        {errors.option_groups && (
          <p className="text-sm text-bad">{errors.option_groups.join(' ')}</p>
        )}
        <div className="flex justify-between gap-3">
          <span className="flex flex-wrap gap-2">
            <Button type="submit" variant="primary" busy={save.isPending}>
              Save dish
            </Button>
            {item && <Button onClick={() => setRecipe(true)}>Recipe</Button>}
          </span>
          {item && (
            <Button variant="danger" busy={act.isPending} onClick={() => act.mutate('remove')}>
              Remove from the menu
            </Button>
          )}
        </div>
      </Form>
      {recipe && item && (
        <RecipeDialog itemId={item.id} name={item.name} onClose={() => setRecipe(false)} />
      )}
    </Dialog>
  )
}

const INPUT = 'min-h-10 rounded-md border border-line bg-surface px-2'

/** Choices such as a size or extras. Rows without an ID are new. */
function OptionGroups({
  groups,
  onChange,
}: {
  groups: Group[]
  onChange: (groups: Group[]) => void
}) {
  function change(index: number, values: Partial<Group>) {
    onChange(groups.map((group, i) => (i === index ? { ...group, ...values } : group)))
  }
  return (
    <fieldset>
      <legend className="font-medium">Choices for the guest</legend>
      <div className="mt-2 space-y-4">
        {groups.map((group, index) => (
          <div key={group.id ?? index} className="rounded-md border border-line p-4">
            <div className="flex flex-wrap items-end gap-3">
              <label className="grow text-sm">
                Name of the choice
                <input
                  required
                  maxLength={100}
                  value={group.name}
                  placeholder="Size"
                  onChange={(event) => change(index, { name: event.target.value })}
                  className={`${INPUT} mt-1 block w-full`}
                />
              </label>
              <label className="text-sm">
                At least
                <input
                  type="number"
                  min={0}
                  max={20}
                  value={group.min_choices}
                  onChange={(event) => change(index, { min_choices: Number(event.target.value) })}
                  className={`${INPUT} mt-1 block w-20`}
                />
              </label>
              <label className="text-sm">
                At most
                <input
                  type="number"
                  min={1}
                  max={20}
                  value={group.max_choices}
                  onChange={(event) => change(index, { max_choices: Number(event.target.value) })}
                  className={`${INPUT} mt-1 block w-20`}
                />
              </label>
              <Button
                size="small"
                variant="danger"
                onClick={() => onChange(groups.filter((_, i) => i !== index))}
              >
                Remove
              </Button>
            </div>
            <ul className="mt-3 space-y-2">
              {group.options.map((option, position) => {
                const set = (values: Partial<typeof option>) =>
                  change(index, {
                    options: group.options.map((o, i) =>
                      i === position ? { ...o, ...values } : o,
                    ),
                  })
                return (
                  <li key={option.id ?? position} className="flex items-center gap-2">
                    <input
                      required
                      maxLength={100}
                      aria-label={`Option ${position + 1} of ${group.name}`}
                      placeholder="Large"
                      value={option.name}
                      onChange={(event) => set({ name: event.target.value })}
                      className={`${INPUT} min-w-0 grow`}
                    />
                    <input
                      type="number"
                      step="0.01"
                      required
                      aria-label={`Price change of option ${position + 1} of ${group.name}`}
                      value={option.price_change}
                      onChange={(event) => set({ price_change: event.target.value })}
                      className={`${INPUT} w-28`}
                    />
                    <Button
                      size="small"
                      variant="quiet"
                      aria-label={`Remove option ${position + 1} of ${group.name}`}
                      disabled={group.options.length === 1}
                      onClick={() =>
                        change(index, { options: group.options.filter((_, i) => i !== position) })
                      }
                    >
                      ×
                    </Button>
                  </li>
                )
              })}
            </ul>
            <Button
              size="small"
              variant="quiet"
              className="mt-2"
              onClick={() =>
                change(index, { options: [...group.options, { name: '', price_change: '0' }] })
              }
            >
              + Option
            </Button>
          </div>
        ))}
      </div>
      <Button
        size="small"
        className="mt-3"
        onClick={() =>
          onChange([
            ...groups,
            {
              name: '',
              min_choices: 1,
              max_choices: 1,
              options: [{ name: '', price_change: '0' }],
            },
          ])
        }
      >
        Add a choice
      </Button>
    </fieldset>
  )
}
