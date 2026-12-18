import { ButtonLink } from '../components/ui'
import { startPage, useMe } from '../lib/session'

const PARTS = [
  ['Guests', 'scan the code on their table, read the menu and order from their own phone.'],
  ['The kitchen', 'sees each order as it comes in, and marks it ready when it is.'],
  ['Waiters', 'see which tables need them, take orders and bring the bill.'],
  ['Owners', 'see every branch in one place: staff, stock, money and reports.'],
] as const

export function StartPage() {
  const me = useMe()
  return (
    <div className="min-h-dvh">
      <header className="mx-auto flex max-w-5xl items-center justify-between px-6 py-5">
        <p className="font-display text-lg font-semibold">Restaurant Platform</p>
        {me.data ? (
          <ButtonLink to={startPage(me.data)}>Open my account</ButtonLink>
        ) : (
          <ButtonLink to="/login">Sign in</ButtonLink>
        )}
      </header>
      <main>
        <div className="mx-auto max-w-5xl px-6 py-16 sm:py-24">
          <h1 className="max-w-3xl font-display text-4xl leading-tight font-semibold text-balance sm:text-6xl">
            Run the whole restaurant from one place
          </h1>
          <p className="mt-6 max-w-xl text-lg text-muted">
            Menus, tables, orders, kitchen, bills, staff and stock. It works in the browser, on the
            phones and computers you already have.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <ButtonLink to="/apply" variant="primary" size="large">
              Apply for your restaurant
            </ButtonLink>
            <ButtonLink to="/restaurants" size="large">
              Find a restaurant
            </ButtonLink>
          </div>
        </div>
        <div className="border-t border-line bg-surface">
          <dl className="mx-auto grid max-w-5xl gap-x-12 gap-y-8 px-6 py-16 sm:grid-cols-2">
            {PARTS.map(([who, what]) => (
              <div key={who}>
                <dt className="font-display text-xl font-semibold">{who}</dt>
                <dd className="mt-1 text-muted">{what}</dd>
              </div>
            ))}
          </dl>
        </div>
      </main>
    </div>
  )
}
