import { FlaskConical } from 'lucide-react'
import type { ReactNode } from 'react'

import type { Schemas } from '../api/client'
import { formatMoney } from '../lib/format'

export type Bill = Schemas['Bill']

/** Wherever pretend money shows up, this says so. Never leave it out. */
export function SimulatedMark({ large }: { large?: boolean }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border-2 border-dashed border-warn bg-warn-soft font-bold text-warn ${large ? 'px-4 py-2 text-lg' : 'px-2 py-0.5 text-sm'}`}
    >
      <FlaskConical className="size-[1.2em]" aria-hidden />
      SIMULATED PAYMENT
    </span>
  )
}

function Row({ label, value, strong }: { label: ReactNode; value: string; strong?: boolean }) {
  return (
    <div className={`flex justify-between gap-4 py-0.5 ${strong ? 'text-xl font-bold' : ''}`}>
      <dt>{label}</dt>
      <dd className="tabular">{value}</dd>
    </div>
  )
}

/** The sums of a bill, the same for staff, guests and receipts. */
export function BillSums({ bill }: { bill: Bill }) {
  const money = (value: string | number) => formatMoney(value, bill.currency)
  const charged = Number(bill.service_charge) > 0 || Number(bill.tax) > 0
  return (
    <dl className="border-t border-line pt-3">
      {(bill.reductions.length > 0 || charged) && (
        <Row label="Subtotal" value={money(bill.subtotal)} />
      )}
      {bill.reductions.map((reduction) => (
        <Row key={reduction.id} label={reduction.name} value={`−${money(reduction.amount)}`} />
      ))}
      {Number(bill.service_charge) > 0 && (
        <Row
          label={`Service charge ${Number(bill.service_charge_rate)}%`}
          value={money(bill.service_charge)}
        />
      )}
      {Number(bill.tax) > 0 && !bill.prices_include_tax && (
        <Row label={`${bill.tax_name} ${Number(bill.tax_rate)}%`} value={money(bill.tax)} />
      )}
      <Row label="Total" value={money(bill.total)} strong />
      {Number(bill.tax) > 0 && bill.prices_include_tax && (
        <Row
          label={`Includes ${bill.tax_name} ${Number(bill.tax_rate)}%`}
          value={money(bill.tax)}
        />
      )}
    </dl>
  )
}

export function BillLines({ bill, people }: { bill: Bill; people?: boolean }) {
  return (
    <ul className="divide-y divide-line/70">
      {bill.lines.map((line) => (
        <li key={line.id} className="flex justify-between gap-4 py-2">
          <span>
            {line.quantity} × {line.name}
            <span className="block text-sm text-muted">
              {[...line.options, people && line.ordered_by].filter(Boolean).join(' · ')}
            </span>
          </span>
          <span className="tabular whitespace-nowrap">{formatMoney(line.amount, bill.currency)}</span>
        </li>
      ))}
    </ul>
  )
}

export const METHOD = { cash: 'Cash', card: 'Card', online: 'Online' }
