import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { BadgePercent, ReceiptText, TicketPercent } from 'lucide-react'
import { useState } from 'react'

import { apiGet, apiPost, apiPut, withQuery, type Schemas } from '../../api/client'
import { Checkbox, Field, Form, Select, fieldErrors } from '../../components/form'
import { SimulatedMark } from '../../components/Receipt'
import {
  Badge,
  Button,
  Card,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  More,
  Notice,
  PageHeader,
  Table,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatDateTime, formatMoney } from '../../lib/format'
import { useBranch, useRestaurant } from '../../lib/restaurant'
import { useLiveBranch } from '../../lib/service'
import { BillCard } from './BillPanel'

export function BillsPage() {
  const { branch, branchApi } = useBranch()
  const [day, setDay] = useState('')
  const [openId, setOpenId] = useState<string | null>(null)
  useLiveBranch()
  const list = useInfiniteQuery({
    queryKey: ['live', branch.id, 'bill-list', day],
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['BillPage']>(
        withQuery(`${branchApi}/bills/`, { day, cursor: pageParam }),
        signal,
      ),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
  })
  const bills = list.data?.pages.flatMap((page) => page.results) ?? []
  const opened = bills.find((bill) => bill.id === openId)
  return (
    <>
      <PageHeader
        title="Bills"
        intro={`${branch.name}. To make a new bill, open the table under Service.`}
        actions={
          <label className="flex items-center gap-2 text-sm font-semibold">
            Day
            <input
              type="date"
              value={day}
              onChange={(event) => setDay(event.target.value)}
              className="min-h-11 rounded-md border border-line bg-surface px-3 font-normal"
            />
          </label>
        }
      />
      <ErrorNotice error={list.error} retry={() => void list.refetch()} />
      {list.isPending && <Loading />}
      {list.data && bills.length === 0 && (
        <Empty icon={ReceiptText} title={day ? 'No bills that day' : 'No bills yet'} />
      )}
      {bills.length > 0 && (
        <Table head={['Bill', 'Table', 'Made', 'Status', 'Total', '']}>
          {bills.map((bill) => (
            <tr key={bill.id}>
              <td className="font-bold">No. {bill.number}</td>
              <td>{bill.table}</td>
              <td className="whitespace-nowrap text-muted">{formatDateTime(bill.created_at)}</td>
              <td>
                <span className="flex flex-wrap gap-2">
                  <Badge
                    tone={bill.status === 'paid' ? 'good' : bill.status === 'void' ? 'bad' : 'warn'}
                  >
                    {{ open: 'To pay', paid: 'Paid', void: 'Cancelled' }[bill.status]}
                  </Badge>
                  {bill.is_simulated && <SimulatedMark />}
                </span>
              </td>
              <td className="whitespace-nowrap">{formatMoney(bill.total, bill.currency)}</td>
              <td className="text-right">
                <Button
                  size="small"
                  onClick={() => setOpenId(bill.id)}
                  aria-label={`Open bill ${bill.number}`}
                >
                  Open
                </Button>
              </td>
            </tr>
          ))}
        </Table>
      )}
      <More query={list} />
      {opened && (
        <Dialog title={`Table ${opened.table}`} onClose={() => setOpenId(null)} wide>
          <BillCard bill={opened} />
        </Dialog>
      )}
    </>
  )
}

/** Tax, service charge and what receipts say. Part of the settings page. */
export function BillingSettings() {
  const { api, id } = useRestaurant()
  const key = ['billing-settings', id]
  const settings = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiGet<Schemas['BillingSettings']>(`${api}/billing-settings/`, signal),
  })
  if (!settings.data) {
    return settings.error ? <ErrorNotice error={settings.error} /> : <Loading />
  }
  return <BillingForm key={settings.dataUpdatedAt} settings={settings.data} queryKey={key} />
}

function BillingForm({
  settings,
  queryKey,
}: {
  settings: Schemas['BillingSettings']
  queryKey: string[]
}) {
  const { api } = useRestaurant()
  const [included, setIncluded] = useState(settings.prices_include_tax)
  const [demo, setDemo] = useState(settings.demo_payments)
  const save = useAction(
    (values: Record<string, string>) =>
      apiPut(`${api}/billing-settings/`, {
        ...values,
        prices_include_tax: included,
        demo_payments: demo,
      }),
    { refresh: [queryKey], success: 'Billing saved' },
  )
  const errors = fieldErrors(save.error)
  return (
    <Card>
      <h2 className="text-lg font-bold">Bills and receipts</h2>
      <p className="mt-1 mb-5 text-sm text-muted">
        Ask your accountant which taxes and charges apply. Changes count for new bills only.
      </p>
      <Form onSubmit={save.mutate} error={save.error}>
        <div className="grid gap-5 sm:grid-cols-3">
          <Field
            name="tax_name"
            label="Tax"
            optional
            maxLength={30}
            defaultValue={settings.tax_name}
            errors={errors}
          />
          <Field
            name="tax_rate"
            label="Tax rate, %"
            type="number"
            step="0.01"
            min={0}
            max={100}
            defaultValue={settings.tax_rate}
            errors={errors}
          />
          <Field
            name="service_charge_rate"
            label="Service charge, %"
            type="number"
            step="0.01"
            min={0}
            max={100}
            defaultValue={settings.service_charge_rate}
            errors={errors}
          />
        </div>
        <Checkbox
          label="The prices on the menu include the tax"
          checked={included}
          onChange={(event) => setIncluded(event.target.checked)}
        />
        <div className="grid gap-5 sm:grid-cols-2">
          <Field
            name="legal_name"
            label="Name on receipts"
            optional
            maxLength={150}
            defaultValue={settings.legal_name}
            errors={errors}
          />
          <Field
            name="tax_number"
            label="PAN or VAT number"
            optional
            maxLength={50}
            defaultValue={settings.tax_number}
            errors={errors}
          />
        </div>
        <Field
          name="footer"
          label="Last line of a receipt"
          optional
          maxLength={300}
          placeholder="Thank you, come again"
          defaultValue={settings.footer}
          errors={errors}
        />
        <div className="rounded-lg border-2 border-dashed border-warn/50 p-4">
          <Checkbox
            label={
              <span className="flex flex-wrap items-center gap-2 font-semibold">
                Let guests try paying online <SimulatedMark />
              </span>
            }
            hint="For demonstrations only. Nobody is charged and you receive nothing. Switch it off before you serve real guests."
            checked={demo}
            onChange={(event) => setDemo(event.target.checked)}
          />
        </div>
        <Button type="submit" variant="primary" busy={save.isPending}>
          Save billing
        </Button>
      </Form>
    </Card>
  )
}

type Coupon = Schemas['Coupon']
type Discount = Schemas['Discount']
type Editing = { kind: 'discounts'; row?: Discount } | { kind: 'coupons'; row?: Coupon }

export function OffersPage() {
  const { api, id, restaurant } = useRestaurant()
  const [editing, setEditing] = useState<Editing | null>(null)
  const discounts = useQuery({
    queryKey: ['offers', id, 'discounts'],
    queryFn: ({ signal }) => apiGet<Schemas['DiscountList']>(`${api}/discounts/`, signal),
  })
  const coupons = useQuery({
    queryKey: ['offers', id, 'coupons'],
    queryFn: ({ signal }) => apiGet<Schemas['CouponList']>(`${api}/coupons/`, signal),
  })
  const worth = (row: Discount | Coupon) =>
    row.kind === 'percent'
      ? `${Number(row.value)}%`
      : formatMoney(row.value, restaurant.currency)
  return (
    <>
      <PageHeader
        title="Discounts and coupons"
        intro="Staff choose a discount on a bill. Guests enter a coupon code themselves."
      />
      <ErrorNotice error={discounts.error ?? coupons.error} />
      <div className="grid items-start gap-6 xl:grid-cols-2">
        <section>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-lg font-bold">Discounts</h2>
            <Button onClick={() => setEditing({ kind: 'discounts' })}>Add a discount</Button>
          </div>
          {discounts.data?.results.length === 0 && (
            <Empty icon={BadgePercent} title="No discounts yet" />
          )}
          {!!discounts.data?.results.length && (
            <Table head={['Name', 'Worth', '']}>
              {discounts.data.results.map((row) => (
                <tr key={row.id}>
                  <td className="font-semibold">{row.name}</td>
                  <td>{worth(row)}</td>
                  <td className="text-right">
                    <Button size="small" onClick={() => setEditing({ kind: 'discounts', row })}>
                      Edit
                    </Button>
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </section>
        <section>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-lg font-bold">Coupons</h2>
            <Button onClick={() => setEditing({ kind: 'coupons' })}>Add a coupon</Button>
          </div>
          {coupons.data?.results.length === 0 && (
            <Empty icon={TicketPercent} title="No coupons yet" />
          )}
          {!!coupons.data?.results.length && (
            <Table head={['Code', 'Worth', 'Used', '']}>
              {coupons.data.results.map((row) => (
                <tr key={row.id}>
                  <td>
                    <span className="font-mono font-bold">{row.code}</span>
                    <span className="block text-sm text-muted">
                      {[
                        row.name,
                        Number(row.minimum) > 0 &&
                          `from ${formatMoney(row.minimum!, restaurant.currency)}`,
                        row.valid_until && `until ${row.valid_until}`,
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                    </span>
                  </td>
                  <td>{worth(row)}</td>
                  <td>
                    {row.used}
                    {row.usage_limit != null && ` of ${row.usage_limit}`}
                  </td>
                  <td className="text-right">
                    <Button size="small" onClick={() => setEditing({ kind: 'coupons', row })}>
                      Edit
                    </Button>
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </section>
      </div>
      {editing && <OfferDialog editing={editing} onClose={() => setEditing(null)} />}
    </>
  )
}

function OfferDialog({ editing, onClose }: { editing: Editing; onClose: () => void }) {
  const { api, id, restaurant } = useRestaurant()
  const path = `${api}/${editing.kind}/`
  const row = editing.row
  const coupon = editing.kind === 'coupons' ? editing.row : undefined
  const options = { refresh: [['offers', id]], onSuccess: onClose }
  const save = useAction(
    (values: Record<string, string>) => {
      const data: Record<string, unknown> = { ...values }
      if (editing.kind === 'coupons') {
        data.minimum = values.minimum || '0'
        for (const name of ['valid_from', 'valid_until', 'usage_limit']) {
          data[name] = values[name] || null
        }
      }
      return row ? apiPut(`${path}${row.id}/`, data) : apiPost(path, data)
    },
    { ...options, success: 'Saved' },
  )
  const remove = useAction(() => apiPost(`${path}${row?.id}/remove/`), options)
  const errors = fieldErrors(save.error)
  const what = editing.kind === 'coupons' ? 'coupon' : 'discount'
  return (
    <Dialog title={row ? `Edit ${what}` : `Add a ${what}`} onClose={onClose}>
      <Form onSubmit={save.mutate} error={save.error ?? remove.error}>
        {editing.kind === 'coupons' && (
          <Field
            name="code"
            label="Code"
            maxLength={30}
            defaultValue={coupon?.code}
            hint="Letters, numbers and hyphens, such as DASHAIN-20"
            errors={errors}
          />
        )}
        <Field
          name="name"
          label="Name on the bill"
          maxLength={100}
          defaultValue={row?.name}
          errors={errors}
        />
        <div className="grid gap-5 sm:grid-cols-2">
          <Select name="kind" label="Kind" defaultValue={row?.kind ?? 'percent'} errors={errors}>
            <option value="percent">Percent</option>
            <option value="amount">Amount in {restaurant.currency}</option>
          </Select>
          <Field
            name="value"
            label="Worth"
            type="number"
            step="0.01"
            min="0.01"
            defaultValue={row?.value}
            errors={errors}
          />
          {editing.kind === 'coupons' && (
            <>
              <Field
                name="minimum"
                label="Only for bills from"
                type="number"
                step="0.01"
                min={0}
                optional
                defaultValue={coupon?.minimum}
                errors={errors}
              />
              <Field
                name="usage_limit"
                label="How often in total"
                type="number"
                min={1}
                optional
                defaultValue={coupon?.usage_limit ?? undefined}
                errors={errors}
              />
              <Field
                name="valid_from"
                label="From"
                type="date"
                optional
                defaultValue={coupon?.valid_from ?? undefined}
                errors={errors}
              />
              <Field
                name="valid_until"
                label="Until"
                type="date"
                optional
                defaultValue={coupon?.valid_until ?? undefined}
                errors={errors}
              />
            </>
          )}
        </div>
        {row && <Notice>Bills that used it already stay as they are.</Notice>}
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
