import { useMutation, useQueryClient, type QueryKey } from '@tanstack/react-query'
import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'

import { ApiError, apiPost } from '../api/client'
import { Field, Form, fieldErrors } from '../components/form'
import { Button, Dialog } from '../components/ui'

/** The person closed the password window. Not an error worth showing. */
class Cancelled extends Error {}

interface Helpers {
  /** Asks for the password, and resolves once the server has accepted it. */
  confirmPassword: () => Promise<void>
  /** Shows a short message for a few seconds. */
  say: (message: string) => void
}

const Context = createContext<Helpers | null>(null)

export function ActionProvider({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState('')
  const [asking, setAsking] = useState<{ done: () => void; cancel: () => void } | null>(null)
  const timer = useRef<number>(undefined)

  const say = useCallback((text: string) => {
    window.clearTimeout(timer.current)
    setMessage(text)
    timer.current = window.setTimeout(() => setMessage(''), 5000)
  }, [])
  const confirmPassword = useCallback(
    () =>
      new Promise<void>((resolve, reject) => {
        setAsking({
          done: () => {
            setAsking(null)
            resolve()
          },
          cancel: () => {
            setAsking(null)
            reject(new Cancelled())
          },
        })
      }),
    [],
  )
  const helpers = useMemo(() => ({ say, confirmPassword }), [say, confirmPassword])

  return (
    <Context value={helpers}>
      {children}
      {asking && <PasswordDialog onDone={asking.done} onClose={asking.cancel} />}
      <div role="status" className="no-print pointer-events-none fixed inset-x-4 bottom-6 z-50">
        {message && (
          <p className="mx-auto w-fit max-w-md rounded-md bg-ink px-4 py-3 text-white shadow-lg">
            {message}
          </p>
        )}
      </div>
    </Context>
  )
}

function PasswordDialog({ onDone, onClose }: { onDone: () => void; onClose: () => void }) {
  const confirm = useMutation({
    mutationFn: (values: Record<string, string>) => apiPost('/auth/confirm-password/', values),
    onSuccess: onDone,
  })
  return (
    <Dialog title="Confirm it is you" onClose={onClose}>
      <p className="mb-4 text-muted">This is a sensitive action, so please enter your password.</p>
      <Form onSubmit={confirm.mutate} error={confirm.error}>
        <Field
          name="password"
          label="Password"
          type="password"
          autoComplete="current-password"
          maxLength={128}
          autoFocus
          errors={fieldErrors(confirm.error)}
        />
        <Button type="submit" variant="primary" busy={confirm.isPending}>
          Continue
        </Button>
      </Form>
    </Dialog>
  )
}

export function useHelpers() {
  const helpers = useContext(Context)
  if (!helpers) throw new Error('ActionProvider is missing')
  return helpers
}

interface Options<R> {
  /** Lists to load again afterwards. */
  refresh?: QueryKey[]
  success?: string
  onSuccess?: (result: R) => void
}

/**
 * Something that changes data. If the server wants the password first, it asks for it and then
 * repeats the request.
 */
export function useAction<V = void, R = unknown>(
  run: (values: V) => Promise<R>,
  { refresh = [], success, onSuccess }: Options<R> = {},
) {
  const client = useQueryClient()
  const { confirmPassword, say } = useHelpers()
  const mutation = useMutation<R, Error, V>({
    mutationFn: async (values) => {
      try {
        return await run(values)
      } catch (error) {
        if (!(error instanceof ApiError) || error.code !== 'password_confirmation_required') {
          throw error
        }
        await confirmPassword()
        return run(values)
      }
    },
    onSuccess: async (result) => {
      if (success) say(success)
      onSuccess?.(result)
      await Promise.all(refresh.map((queryKey) => client.invalidateQueries({ queryKey })))
    },
  })
  return { ...mutation, error: mutation.error instanceof Cancelled ? null : mutation.error }
}
