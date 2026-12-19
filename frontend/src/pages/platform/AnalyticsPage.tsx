import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Inbox, ReceiptText, Store, UserPlus } from 'lucide-react'
import { useState } from 'react'

import { apiGet, withQuery, type Schemas } from '../../api/client'
import { PeriodPicker } from '../../components/Period'
import { TrendChart } from '../../components/TrendChart'
import { Card, ErrorNotice, Loading, PageHeader, Stat } from '../../components/ui'
import { changeOf, PRESETS, type Period } from '../../lib/period'
import { todayIn } from '../../lib/hours'

const ZONE = 'Asia/Kathmandu'
const count = (value: number) => value.toLocaleString('en-IN')

/** How the platform grows. Counts only: nobody here sees what a restaurant earns. */
export function AnalyticsPage() {
  const [period, setPeriod] = useState<Period>(() => PRESETS.month.days(todayIn(ZONE)))
  const report = useQuery({
    queryKey: ['platform-analytics', period],
    queryFn: ({ signal }) =>
      apiGet<Schemas['PlatformReport']>(withQuery('/platform/analytics/', { ...period }), signal),
    placeholderData: keepPreviousData,
  })
  const data = report.data
  return (
    <>
      <PageHeader
        title="Analytics"
        intro="How the platform is growing, up to yesterday. No restaurant is named here."
      />
      <div className="mb-6">
        <PeriodPicker value={period} onChange={setPeriod} timeZone={ZONE} />
      </div>
      <ErrorNotice error={report.error} />
      {report.isPending && <Loading />}
      {data && (
        <div className={`space-y-6 ${report.isPlaceholderData ? 'opacity-60' : ''}`}>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Stat
              icon={ReceiptText}
              label="Orders"
              value={count(data.total.orders)}
              note={against(data.total.orders, data.previous.orders)}
            />
            <Stat
              icon={Store}
              tone="good"
              label="Restaurants"
              value={count(data.active_restaurants)}
              note={`${data.total.new_restaurants} new, ${data.listed_restaurants} in the marketplace${data.suspended_restaurants ? `, ${data.suspended_restaurants} suspended` : ''}`}
            />
            <Stat
              icon={UserPlus}
              tone="info"
              label="New accounts"
              value={count(data.total.new_accounts)}
              note={`${count(data.accounts)} in total`}
            />
            <Stat
              icon={Inbox}
              tone="warn"
              label="Applications"
              value={count(data.total.applications)}
              note={`${data.waiting_applications} waiting for a decision`}
            />
          </div>
          {/* Two charts, because orders and restaurants have nothing like the same scale. */}
          <Card>
            <h2 className="mb-4 text-lg font-bold">Orders by day</h2>
            <TrendChart
              label="Orders by day"
              days={data.days.map((day) => day.day)}
              series={[
                { name: 'Orders', color: '#0f8a66', values: data.days.map((day) => day.orders) },
              ]}
              format={count}
            />
          </Card>
          <Card>
            <h2 className="mb-4 text-lg font-bold">Restaurants that took orders</h2>
            <TrendChart
              label="Restaurants that took orders, by day"
              days={data.days.map((day) => day.day)}
              series={[
                {
                  name: 'Restaurants',
                  color: '#0f8a66',
                  values: data.days.map((day) => day.restaurants),
                },
              ]}
              format={count}
            />
          </Card>
          <p className="text-muted">
            In these days guests reserved {count(data.total.reservations)} tables and wrote{' '}
            {count(data.total.reviews)} reviews.
          </p>
        </div>
      )}
    </>
  )
}

function against(now: number, before: number) {
  const change = changeOf(now, before)
  return change === null
    ? 'Nothing to compare with'
    : `${change >= 0 ? '+' : '−'}${Math.abs(change)} % against the days before`
}
