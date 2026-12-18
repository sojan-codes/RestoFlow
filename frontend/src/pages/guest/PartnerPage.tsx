import {
  BarChart3,
  ChefHat,
  ClipboardCheck,
  QrCode,
  Store,
  UsersRound,
} from 'lucide-react'

import { ButtonLink } from '../../components/ui'
import { PLATFORM } from '../../lib/brand'

const PARTS = [
  [Store, 'A page that sells', 'Your menu with pictures and prices, found by people nearby.'],
  [QrCode, 'Orders from the table', 'Guests scan, choose and order together. Nothing to install.'],
  [ChefHat, 'A calm kitchen', 'Every order on one screen, urgent ones first, with nothing lost.'],
  [UsersRound, 'Your team, your rules', 'Roles for each branch, so everyone sees what they need.'],
  [BarChart3, 'Numbers you can use', 'See what sells and how each branch is doing.'],
  [ClipboardCheck, 'Everything in one place', 'Tables, staff, stock and bills, without paper.'],
] as const

const STEPS = [
  ['Apply', 'Tell us about your restaurant. It takes about three minutes.'],
  ['We check it', 'A person reads every application and writes back to you.'],
  ['Set up', 'Add your menu and tables, print the codes, and invite your team.'],
] as const

/** For owners. Apart from the public site's main path on purpose. */
export function PartnerPage() {
  return (
    <main>
      <section className="bg-deep text-white">
        <div className="mx-auto max-w-5xl px-4 py-16 sm:px-6 sm:py-24">
          <p className="font-semibold text-accent">For restaurants</p>
          <h1 className="mt-2 max-w-3xl text-4xl leading-tight font-extrabold tracking-tight sm:text-5xl">
            Fill your tables, and keep the kitchen calm
          </h1>
          <p className="mt-4 max-w-xl text-lg text-white/75">
            {PLATFORM} brings guests to your menu and runs the work behind it, on the phones and
            computers you already have.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <ButtonLink to="/apply" variant="accent" size="large">
              Register your restaurant
            </ButtonLink>
            <ButtonLink to="/login" size="large" className="text-ink">
              Sign in to your restaurant
            </ButtonLink>
          </div>
        </div>
      </section>
      <div className="mx-auto max-w-5xl px-4 sm:px-6">
        <ul className="grid gap-x-10 gap-y-9 py-16 sm:grid-cols-2 lg:grid-cols-3">
          {PARTS.map(([Icon, title, text]) => (
            <li key={title}>
              <Icon className="size-8 text-brand" strokeWidth={1.7} aria-hidden />
              <h2 className="mt-3 text-lg font-bold">{title}</h2>
              <p className="mt-1 text-muted">{text}</p>
            </li>
          ))}
        </ul>
        <section className="rounded-xl bg-accent-soft p-6 sm:p-10">
          <h2 className="text-2xl font-bold">How to join</h2>
          <ol className="mt-6 grid gap-8 sm:grid-cols-3">
            {STEPS.map(([title, text], index) => (
              <li key={title}>
                <span className="grid size-10 place-items-center rounded-full bg-accent font-display text-lg font-bold text-[#2a1c00]">
                  {index + 1}
                </span>
                <h3 className="mt-3 font-bold">{title}</h3>
                <p className="mt-1">{text}</p>
              </li>
            ))}
          </ol>
          <ButtonLink to="/apply" variant="primary" size="large" className="mt-8">
            Start your application
          </ButtonLink>
        </section>
      </div>
    </main>
  )
}
