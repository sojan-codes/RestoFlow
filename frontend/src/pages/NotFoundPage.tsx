import { Link } from 'react-router'

export function NotFoundPage() {
  return (
    <main className="mx-auto max-w-xl px-6 py-16">
      <h1 className="text-2xl font-semibold">Page not found</h1>
      <Link to="/" className="mt-4 inline-block text-brand underline">
        Go to the start page
      </Link>
    </main>
  )
}
