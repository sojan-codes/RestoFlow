import { useInfiniteQuery } from '@tanstack/react-query'
import { ReceiptText, ShoppingBag } from 'lucide-react'
import { useState } from 'react'

import { apiGet, withQuery, type Schemas } from '../../api/client'
import {
  Badge,
  Button,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  More,
  PageHeader,
  Table,
} from '../../components/ui'
import { formatDateTime, formatMoney } from '../../lib/format'
import { useBranch, useRestaurant } from '../../lib/restaurant'
import { ORDER_STATUS, useLiveBranch, type Order } from '../../lib/service'
import { OrderPanel } from './ServicePage'

/** Every order of the branch, for looking something up. */
export function OrdersPage() {
  const { restaurant } = useRestaurant()
  const { branch, branchApi } = useBranch()
  const [day, setDay] = useState('')
  const [openId, setOpenId] = useState<string | null>(null)
  useLiveBranch()
  const list = useInfiniteQuery({
    queryKey: ['live', branch.id, 'orders', day],
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['OrderPage']>(
        withQuery(`${branchApi}/orders/`, { day, cursor: pageParam }),
        signal,
      ),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
  })
  const orders = list.data?.pages.flatMap((page) => page.results) ?? []
  const opened = orders.find((order) => order.id === openId)
  return (
    <>
      <PageHeader
        title="Orders"
        intro={branch.name}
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
      {list.data && orders.length === 0 && (
        <Empty icon={ReceiptText} title={day ? 'No orders that day' : 'No orders yet'} />
      )}
      {orders.length > 0 && (
        <Table head={['Order', 'Where', 'Dishes', 'Placed', 'Status', 'Total', '']}>
          {orders.map((order) => (
            <tr key={order.id}>
              <td className="font-bold">No. {order.number}</td>
              <td>
                <Where order={order} />
              </td>
              <td className="max-w-xs text-muted">
                {order.items
                  .filter((item) => item.status !== 'cancelled')
                  .map((item) => `${item.quantity} × ${item.name}`)
                  .join(', ')}
              </td>
              <td className="whitespace-nowrap text-muted">{formatDateTime(order.placed_at)}</td>
              <td>
                <Badge tone={ORDER_STATUS[order.status].tone}>
                  {ORDER_STATUS[order.status].label}
                </Badge>
              </td>
              <td className="whitespace-nowrap">
                {formatMoney(order.total, restaurant.currency)}
              </td>
              <td className="text-right">
                <Button
                  size="small"
                  onClick={() => setOpenId(order.id)}
                  aria-label={`Open order ${order.number}`}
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
        <Dialog title={`Order ${opened.number}`} onClose={() => setOpenId(null)} wide>
          <p className="mb-4 text-muted">
            <Where order={opened} /> · {formatDateTime(opened.placed_at)}
          </p>
          <OrderPanel order={opened} currency={restaurant.currency} />
        </Dialog>
      )}
    </>
  )
}

function Where({ order }: { order: Order }) {
  if (order.kind === 'dine_in') return <>Table {order.table}</>
  return (
    <span className="inline-flex items-center gap-1.5">
      <ShoppingBag className="size-4 text-brand" aria-hidden /> {order.table}
    </span>
  )
}
