import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import {
  Boxes,
  ClipboardCheck,
  History,
  PackageCheck,
  Plus,
  Trash2,
  TriangleAlert,
  Truck,
} from 'lucide-react'
import { useState } from 'react'

import { apiGet, apiPost, apiPut, withQuery, type Schemas } from '../../api/client'
import { Field, Form, Select, fieldErrors } from '../../components/form'
import {
  Badge,
  Button,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  More,
  PageHeader,
  Segments,
  Stat,
  Table,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatDateTime, formatMoney } from '../../lib/format'
import { useBranch, canEverywhere, useRestaurant } from '../../lib/restaurant'

type Stock = Schemas['Stock']
type Purchase = Schemas['Purchase']
type Supplier = Schemas['Supplier']

/** "1000.000" as "1,000". Stock has up to three decimals, most of them zero. */
export const amount = (value: string | number) =>
  Number(value).toLocaleString('en-IN', { maximumFractionDigits: 3 })

/** "85 pieces", "1 piece", "3 kg". */
const withUnit = (value: string | number, unit: string) =>
  `${amount(value)} ${unit === 'piece' && Number(value) !== 1 ? 'pieces' : unit}`

const REASON = {
  purchase: { label: 'Delivery', tone: 'good' },
  sale: { label: 'Cooked', tone: 'neutral' },
  waste: { label: 'Lost', tone: 'bad' },
  count: { label: 'Counted', tone: 'info' },
} as const

export function StockPage() {
  const { api, access } = useRestaurant()
  const { branch, branchApi, allowed } = useBranch()
  const [view, setView] = useState<'levels' | 'history'>('levels')
  const [changing, setChanging] = useState<Stock | null>(null)
  const [adding, setAdding] = useState(false)
  const key = ['stock', branch.id]
  const stock = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiGet<Schemas['StockList']>(`${branchApi}/stock/`, signal),
    refetchInterval: 60_000,
  })
  const add = useAction((values: Record<string, string>) => apiPost(`${api}/ingredients/`, values), {
    refresh: [['stock']],
    success: 'Ingredient added',
    onSuccess: () => setAdding(false),
  })
  const rows = stock.data?.results ?? []
  const low = rows.filter((row) => row.is_low)
  const adjust = allowed('stock.adjust')
  // Ingredients are shared by every branch, so adding one takes the right at all of them.
  const mayAdd = access.is_owner || access.everywhere.includes('stock.adjust')
  return (
    <>
      <PageHeader
        title="Stock"
        intro={`${branch.name}. Dishes with a recipe take their ingredients off by themselves.`}
        actions={
          mayAdd && (
            <Button variant="primary" onClick={() => setAdding(true)}>
              <Plus aria-hidden /> Add an ingredient
            </Button>
          )
        }
      />
      <ErrorNotice error={stock.error} retry={() => void stock.refetch()} />
      {stock.isPending && <Loading />}
      {stock.data && rows.length > 0 && (
        <div className="mb-6 grid gap-4 sm:grid-cols-2">
          <Stat icon={Boxes} label="Ingredients" value={rows.length} />
          <Stat
            icon={TriangleAlert}
            tone={low.length ? 'bad' : 'good'}
            label="Running low"
            value={low.length}
            note={low.map((row) => row.name).join(', ') || 'Everything is above its limit'}
          />
        </div>
      )}
      <div className="mb-4">
        <Segments
          label="View"
          value={view}
          onChange={setView}
          options={[
            ['levels', 'On the shelf'],
            ['history', 'History'],
          ]}
        />
      </div>
      {view === 'history' && <Movements />}
      {view === 'levels' && stock.data && rows.length === 0 && (
        <Empty icon={Boxes} title="No ingredients yet">
          Add what you buy, then say in each dish&apos;s recipe how much of it a portion needs.
        </Empty>
      )}
      {view === 'levels' && rows.length > 0 && (
        <Table head={['Ingredient', 'On the shelf', 'Warn at', '']}>
          {[...low, ...rows.filter((row) => !row.is_low)].map((row) => (
            <tr key={row.ingredient_id}>
              <td className="font-semibold">
                {row.name} {row.is_low && <Badge tone="bad">Low</Badge>}
              </td>
              <td>
                <span className={Number(row.quantity) < 0 ? 'font-semibold text-bad' : ''}>
                  {withUnit(row.quantity, row.unit)}
                </span>
                {Number(row.quantity) < 0 && (
                  <span className="block text-sm text-muted">Please count it again</span>
                )}
              </td>
              <td className="text-muted">
                {row.low_stock_at === null ? 'Never' : withUnit(row.low_stock_at, row.unit)}
              </td>
              <td className="text-right">
                {adjust && (
                  <Button
                    size="small"
                    onClick={() => setChanging(row)}
                    aria-label={`Change the stock of ${row.name}`}
                  >
                    Change
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
      {changing && <StockDialog row={changing} onClose={() => setChanging(null)} />}
      {adding && (
        <Dialog title="Add an ingredient" onClose={() => setAdding(false)}>
          <Form onSubmit={add.mutate} error={add.error}>
            <Field name="name" label="Name" maxLength={100} errors={fieldErrors(add.error)} />
            <Select name="unit" label="Counted in">
              <option value="g">Grams</option>
              <option value="kg">Kilograms</option>
              <option value="ml">Millilitres</option>
              <option value="l">Litres</option>
              <option value="piece">Pieces</option>
            </Select>
            <Button type="submit" variant="primary" busy={add.isPending}>
              Add
            </Button>
          </Form>
        </Dialog>
      )}
    </>
  )
}

function StockDialog({ row, onClose }: { row: Stock; onClose: () => void }) {
  const { branch, branchApi } = useBranch()
  const [kind, setKind] = useState<'count' | 'waste' | 'limit'>('count')
  const path = `${branchApi}/stock/${row.ingredient_id}`
  const save = useAction(
    (values: Record<string, string>) =>
      kind === 'limit'
        ? apiPost(`${path}/limit/`, { low_stock_at: values.quantity || null })
        : apiPost(`${path}/change/`, { kind, quantity: values.quantity, note: values.note }),
    { refresh: [['stock', branch.id]], success: 'Stock saved', onSuccess: onClose },
  )
  const errors = fieldErrors(save.error)
  const label = {
    count: `How much is there now, in ${row.unit}`,
    waste: `How much was lost, in ${row.unit}`,
    limit: `Warn from this amount down, in ${row.unit}`,
  }[kind]
  return (
    <Dialog title={row.name} onClose={onClose}>
      <p className="mb-4 text-muted">
        The books say {withUnit(row.quantity, row.unit)}.
      </p>
      <Segments
        label="What happened"
        value={kind}
        onChange={setKind}
        options={[
          ['count', 'I counted'],
          ['waste', 'Something was lost'],
          ['limit', 'Warning'],
        ]}
      />
      <div className="mt-5">
        <Form key={kind} onSubmit={save.mutate} error={save.error}>
          <Field
            name="quantity"
            label={label}
            type="number"
            step="0.001"
            min={0}
            optional={kind === 'limit'}
            defaultValue={kind === 'limit' ? (row.low_stock_at ?? '') : ''}
            hint={kind === 'limit' ? 'Leave it empty for no warning.' : undefined}
            errors={{ ...errors, quantity: errors.quantity ?? errors.low_stock_at! }}
          />
          {kind !== 'limit' && (
            <Field
              name="note"
              label={kind === 'waste' ? 'What happened' : 'Note'}
              optional={kind === 'count'}
              maxLength={200}
              errors={errors}
            />
          )}
          <Button type="submit" variant="primary" busy={save.isPending}>
            <ClipboardCheck aria-hidden /> Save
          </Button>
        </Form>
      </div>
    </Dialog>
  )
}

function Movements() {
  const { branch, branchApi } = useBranch()
  const list = useInfiniteQuery({
    queryKey: ['stock', branch.id, 'movements'],
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['StockMovementPage']>(
        withQuery(`${branchApi}/stock/movements/`, { cursor: pageParam }),
        signal,
      ),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
  })
  const rows = list.data?.pages.flatMap((page) => page.results) ?? []
  if (list.isPending) return <Loading />
  if (list.error) return <ErrorNotice error={list.error} />
  if (rows.length === 0) return <Empty icon={History} title="Nothing has moved yet" />
  return (
    <>
      <Table head={['When', 'Ingredient', 'Change', 'Then', 'Why', 'Who']}>
        {rows.map((row) => (
          <tr key={row.id}>
            <td className="whitespace-nowrap text-muted">{formatDateTime(row.created_at)}</td>
            <td className="font-semibold">{row.ingredient}</td>
            <td className={Number(row.change) < 0 ? 'text-bad' : 'text-good'}>
              {Number(row.change) > 0 && '+'}
              {withUnit(row.change, row.unit)}
            </td>
            <td>{amount(row.balance)}</td>
            <td>
              <Badge tone={REASON[row.reason].tone}>{REASON[row.reason].label}</Badge>
              {row.note && <span className="block text-sm text-muted">{row.note}</span>}
            </td>
            <td className="text-muted">{row.actor}</td>
          </tr>
        ))}
      </Table>
      <More query={list} />
    </>
  )
}

const PURCHASE = {
  ordered: <Badge tone="warn">On the way</Badge>,
  received: <Badge tone="good">Received</Badge>,
  cancelled: <Badge>Cancelled</Badge>,
}

export function PurchasesPage() {
  const { access, restaurant } = useRestaurant()
  const { branch, branchApi } = useBranch()
  const [adding, setAdding] = useState(false)
  const [suppliers, setSuppliers] = useState(false)
  const key = ['purchases', branch.id]
  const list = useInfiniteQuery({
    queryKey: key,
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['PurchasePage']>(
        withQuery(`${branchApi}/purchases/`, { cursor: pageParam }),
        signal,
      ),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
  })
  const step = useAction(
    ({ id, what }: { id: string; what: 'receive' | 'cancel' }) =>
      apiPost(`${branchApi}/purchases/${id}/${what}/`),
    { refresh: [key, ['stock', branch.id]], success: 'Purchase updated' },
  )
  const rows = list.data?.pages.flatMap((page) => page.results) ?? []
  return (
    <>
      <PageHeader
        title="Purchases"
        intro="Goods go into stock, and count as spending, when you mark them as received."
        actions={
          <>
            {canEverywhere(access, 'supplier.manage') && (
              <Button onClick={() => setSuppliers(true)}>Suppliers</Button>
            )}
            <Button variant="primary" onClick={() => setAdding(true)}>
              <Truck aria-hidden /> New purchase
            </Button>
          </>
        }
      />
      <ErrorNotice error={list.error ?? step.error} />
      {list.isPending && <Loading />}
      {list.data && rows.length === 0 && <Empty icon={Truck} title="No purchases yet" />}
      <ul className="space-y-4">
        {rows.map((purchase) => (
          <li
            key={purchase.id}
            className="rounded-lg border border-line bg-surface p-5 shadow-card"
          >
            <div className="flex flex-wrap items-start gap-3">
              <div className="mr-auto">
                <p className="font-display text-lg font-bold">{purchase.supplier}</p>
                <p className="text-sm text-muted">
                  {[formatDateTime(purchase.created_at), purchase.reference]
                    .filter(Boolean)
                    .join(' · ')}
                </p>
              </div>
              {PURCHASE[purchase.status]}
              <span className="tabular text-lg font-bold">
                {formatMoney(purchase.total, restaurant.currency)}
              </span>
            </div>
            <p className="mt-2 text-muted">
              {purchase.lines
                .map((line) => `${line.name} ${withUnit(line.quantity, line.unit)}`)
                .join(', ')}
            </p>
            {purchase.note && <p className="mt-1">{purchase.note}</p>}
            {purchase.status === 'ordered' && (
              <div className="mt-4 flex flex-wrap gap-2">
                <Button
                  variant="primary"
                  size="small"
                  busy={step.isPending}
                  onClick={() => step.mutate({ id: purchase.id, what: 'receive' })}
                >
                  <PackageCheck aria-hidden /> It has arrived
                </Button>
                <Button
                  size="small"
                  variant="danger"
                  onClick={() => step.mutate({ id: purchase.id, what: 'cancel' })}
                >
                  Cancel
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
      <More query={list} />
      {adding && <PurchaseDialog refresh={key} onClose={() => setAdding(false)} />}
      {suppliers && <SuppliersDialog onClose={() => setSuppliers(false)} />}
    </>
  )
}

interface Line {
  ingredient_id: string
  quantity: string
  unit_cost: string
}

function PurchaseDialog({ refresh, onClose }: { refresh: string[]; onClose: () => void }) {
  const { restaurant } = useRestaurant()
  const { branch, branchApi } = useBranch()
  const [lines, setLines] = useState<Line[]>([{ ingredient_id: '', quantity: '', unit_cost: '' }])
  const options = useQuery({
    queryKey: ['purchase-options', branch.id],
    queryFn: ({ signal }) =>
      apiGet<Schemas['PurchaseOptions']>(`${branchApi}/purchases/options/`, signal),
  })
  const save = useAction(
    (values: Record<string, string>) =>
      apiPost<Purchase>(`${branchApi}/purchases/`, {
        supplier_id: values.supplier_id,
        reference: values.reference,
        note: values.note,
        lines,
      }),
    { refresh: [refresh], success: 'Purchase saved', onSuccess: onClose },
  )
  const errors = fieldErrors(save.error)
  const total = lines.reduce((sum, l) => sum + Number(l.quantity) * Number(l.unit_cost), 0)
  const set = (index: number, values: Partial<Line>) =>
    setLines(lines.map((line, i) => (i === index ? { ...line, ...values } : line)))
  const input = 'min-h-11 w-full rounded-md border border-line bg-surface px-2'
  if (!options.data) {
    return (
      <Dialog title="New purchase" onClose={onClose} wide>
        {options.error ? <ErrorNotice error={options.error} /> : <Loading />}
      </Dialog>
    )
  }
  const { suppliers, ingredients } = options.data
  return (
    <Dialog title="New purchase" onClose={onClose} wide>
      {suppliers.length === 0 || ingredients.length === 0 ? (
        <Empty icon={Truck} title="Something is missing first">
          A purchase needs at least one supplier and one ingredient.
        </Empty>
      ) : (
        <Form onSubmit={save.mutate} error={save.error}>
          <div className="grid gap-5 sm:grid-cols-2">
            <Select name="supplier_id" label="Supplier" errors={errors}>
              {suppliers.map((supplier) => (
                <option key={supplier.id} value={supplier.id}>
                  {supplier.name}
                </option>
              ))}
            </Select>
            <Field
              name="reference"
              label="Invoice number"
              optional
              maxLength={60}
              errors={errors}
            />
          </div>
          <fieldset>
            <legend className="mb-2 font-semibold">What you buy</legend>
            <ul className="space-y-3">
              {lines.map((line, index) => {
                const unit = ingredients.find((i) => i.id === line.ingredient_id)?.unit
                return (
                  <li
                    key={index}
                    className="grid grid-cols-[1fr_1fr_auto] items-end gap-2 sm:grid-cols-[2fr_1fr_1fr_auto]"
                  >
                    <label className="text-sm max-sm:col-span-3">
                      Ingredient
                      <select
                        required
                        value={line.ingredient_id}
                        onChange={(event) => set(index, { ingredient_id: event.target.value })}
                        className={input}
                      >
                        <option value="">Choose…</option>
                        {ingredients.map((ingredient) => (
                          <option key={ingredient.id} value={ingredient.id}>
                            {ingredient.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="text-sm">
                      Amount {unit && `in ${unit}`}
                      <input
                        type="number"
                        required
                        step="0.001"
                        min="0.001"
                        value={line.quantity}
                        onChange={(event) => set(index, { quantity: event.target.value })}
                        className={input}
                      />
                    </label>
                    <label className="text-sm">
                      Price per {unit ?? 'unit'}
                      <input
                        type="number"
                        required
                        step="0.01"
                        min={0}
                        value={line.unit_cost}
                        onChange={(event) => set(index, { unit_cost: event.target.value })}
                        className={input}
                      />
                    </label>
                    <Button
                      variant="quiet"
                      disabled={lines.length === 1}
                      aria-label={`Remove line ${index + 1}`}
                      onClick={() => setLines(lines.filter((_, i) => i !== index))}
                    >
                      <Trash2 aria-hidden />
                    </Button>
                  </li>
                )
              })}
            </ul>
            <Button
              size="small"
              className="mt-3"
              onClick={() =>
                setLines([...lines, { ingredient_id: '', quantity: '', unit_cost: '' }])
              }
            >
              <Plus aria-hidden /> Another ingredient
            </Button>
          </fieldset>
          <Field name="note" label="Note" optional maxLength={300} errors={errors} />
          <p className="flex justify-between text-lg font-bold">
            Total{' '}
            <span className="tabular">{formatMoney(total.toFixed(2), restaurant.currency)}</span>
          </p>
          <Button type="submit" variant="primary" busy={save.isPending}>
            Save purchase
          </Button>
        </Form>
      )}
    </Dialog>
  )
}

function SuppliersDialog({ onClose }: { onClose: () => void }) {
  const { api, id } = useRestaurant()
  const path = `${api}/suppliers/`
  const key = ['suppliers', id]
  const [editing, setEditing] = useState<Supplier | 'new' | null>(null)
  const list = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiGet<Schemas['SupplierList']>(path, signal),
  })
  const options = {
    refresh: [key, ['purchase-options']],
    onSuccess: () => setEditing(null),
  }
  const row = editing === 'new' ? null : editing
  const save = useAction(
    (values: Record<string, string>) =>
      row ? apiPut(`${path}${row.id}/`, values) : apiPost(path, values),
    { ...options, success: 'Supplier saved' },
  )
  const remove = useAction(() => apiPost(`${path}${row?.id}/remove/`), options)
  const errors = fieldErrors(save.error)
  if (editing) {
    return (
      <Dialog title={row ? row.name : 'Add a supplier'} onClose={() => setEditing(null)}>
        <Form onSubmit={save.mutate} error={save.error ?? remove.error}>
          <Field
            name="name"
            label="Company"
            maxLength={150}
            defaultValue={row?.name}
            errors={errors}
          />
          <Field
            name="contact_name"
            label="Contact"
            optional
            maxLength={150}
            defaultValue={row?.contact_name}
            errors={errors}
          />
          <div className="grid gap-5 sm:grid-cols-2">
            <Field
              name="phone"
              label="Phone"
              type="tel"
              optional
              maxLength={30}
              defaultValue={row?.phone}
              errors={errors}
            />
            <Field
              name="email"
              label="Email"
              type="email"
              optional
              defaultValue={row?.email}
              errors={errors}
            />
          </div>
          <Field
            name="note"
            label="Note"
            optional
            multiline
            maxLength={1000}
            defaultValue={row?.note}
            errors={errors}
          />
          <div className="flex justify-between gap-3">
            <Button type="submit" variant="primary" busy={save.isPending}>
              Save
            </Button>
            {row && (
              <Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
                Remove
              </Button>
            )}
          </div>
        </Form>
      </Dialog>
    )
  }
  return (
    <Dialog title="Suppliers" onClose={onClose}>
      <ErrorNotice error={list.error} />
      {list.isPending && <Loading />}
      <ul className="divide-y divide-line">
        {list.data?.results.map((supplier) => (
          <li key={supplier.id}>
            <button
              type="button"
              onClick={() => setEditing(supplier)}
              className="w-full rounded-md px-2 py-3 text-left hover:bg-canvas"
            >
              <span className="font-semibold">{supplier.name}</span>
              <span className="block text-sm text-muted">
                {[supplier.contact_name, supplier.phone].filter(Boolean).join(' · ')}
              </span>
            </button>
          </li>
        ))}
      </ul>
      {list.data?.results.length === 0 && <p className="text-muted">No suppliers yet.</p>}
      <Button className="mt-4" onClick={() => setEditing('new')}>
        <Plus aria-hidden /> Add a supplier
      </Button>
    </Dialog>
  )
}

type Recipe = Schemas['Recipe']
type RecipeLine = Schemas['RecipeLine']

/** How much of each ingredient one portion takes, and what each choice adds. */
export function RecipeDialog({
  itemId,
  name,
  onClose,
}: {
  itemId: string
  name: string
  onClose: () => void
}) {
  const { api, id } = useRestaurant()
  const recipe = useQuery({
    queryKey: ['recipe', itemId],
    queryFn: ({ signal }) => apiGet<Recipe>(`${api}/recipes/${itemId}/`, signal),
    gcTime: 0,
  })
  const ingredients = useQuery({
    queryKey: ['ingredients', id],
    queryFn: ({ signal }) => apiGet<Schemas['IngredientList']>(`${api}/ingredients/`, signal),
  })
  const error = recipe.error ?? ingredients.error
  return (
    <Dialog title={`Recipe of ${name}`} onClose={onClose} wide>
      <ErrorNotice error={error} />
      {!error && (!recipe.data || !ingredients.data) && <Loading />}
      {recipe.data && ingredients.data && (
        <RecipeForm
          itemId={itemId}
          recipe={recipe.data}
          ingredients={ingredients.data.results}
          onClose={onClose}
        />
      )}
    </Dialog>
  )
}

function RecipeForm({
  itemId,
  recipe,
  ingredients,
  onClose,
}: {
  itemId: string
  recipe: Recipe
  ingredients: Schemas['Ingredient'][]
  onClose: () => void
}) {
  const { api } = useRestaurant()
  const [lines, setLines] = useState(recipe.lines)
  const [options, setOptions] = useState(recipe.options ?? [])
  const save = useAction(
    () =>
      apiPut(`${api}/recipes/${itemId}/`, {
        lines,
        options: options.map((option) => ({ option_id: option.option_id, lines: option.lines })),
      }),
    { refresh: [['recipe', itemId]], success: 'Recipe saved', onSuccess: onClose },
  )
  if (ingredients.length === 0) {
    return <Empty icon={Boxes} title="Add ingredients under Stock first" />
  }
  return (
    <Form onSubmit={() => save.mutate()} error={save.error}>
      <RecipeLines
        title="One portion"
        lines={lines}
        ingredients={ingredients}
        onChange={setLines}
      />
      {options.map((option, index) => (
        <RecipeLines
          key={option.option_id}
          title={`“${option.name}” adds`}
          lines={option.lines}
          ingredients={ingredients}
          onChange={(next) =>
            setOptions(options.map((o, i) => (i === index ? { ...o, lines: next } : o)))
          }
        />
      ))}
      <Button type="submit" variant="primary" busy={save.isPending}>
        Save recipe
      </Button>
    </Form>
  )
}

function RecipeLines({
  title,
  lines,
  ingredients,
  onChange,
}: {
  title: string
  lines: RecipeLine[]
  ingredients: Schemas['Ingredient'][]
  onChange: (lines: RecipeLine[]) => void
}) {
  const left = ingredients.filter((i) => !lines.some((line) => line.ingredient_id === i.id))
  const input = 'min-h-10 rounded-md border border-line bg-surface px-2'
  return (
    <fieldset>
      <legend className="font-semibold">{title}</legend>
      <ul className="mt-2 space-y-2">
        {lines.map((line, index) => {
          const ingredient = ingredients.find((i) => i.id === line.ingredient_id)
          return (
            <li key={line.ingredient_id} className="flex items-center gap-2">
              <span className="grow">{ingredient?.name ?? 'Removed ingredient'}</span>
              <input
                type="number"
                required
                step="0.001"
                min="0.001"
                aria-label={`Amount of ${ingredient?.name}`}
                value={line.quantity}
                onChange={(event) =>
                  onChange(
                    lines.map((l, i) => (i === index ? { ...l, quantity: event.target.value } : l)),
                  )
                }
                className={`${input} w-28`}
              />
              <span className="w-12 text-muted">{ingredient?.unit}</span>
              <Button
                size="small"
                variant="quiet"
                aria-label={`Remove ${ingredient?.name}`}
                onClick={() => onChange(lines.filter((_, i) => i !== index))}
              >
                <Trash2 aria-hidden />
              </Button>
            </li>
          )
        })}
      </ul>
      {left.length > 0 && (
        <select
          value=""
          aria-label={`Add an ingredient to: ${title}`}
          onChange={(event) =>
            onChange([...lines, { ingredient_id: event.target.value, quantity: '' }])
          }
          className={`${input} mt-2`}
        >
          <option value="">+ Add an ingredient</option>
          {left.map((ingredient) => (
            <option key={ingredient.id} value={ingredient.id}>
              {ingredient.name}
            </option>
          ))}
        </select>
      )}
    </fieldset>
  )
}
