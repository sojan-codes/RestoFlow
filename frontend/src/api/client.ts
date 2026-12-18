import type { components } from './schema'

type Schemas = components['schemas']
export type Health = Schemas['Health']
export type ApplicationForm = Schemas['ApplicationForm']
export type ApplicationStatus = Schemas['ApplicationStatus']

/** Messages for single inputs, by name. */
export type FieldErrors = Record<string, string[]>

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly fields: FieldErrors

  constructor(status: number, code = 'unknown', message?: string, fields: FieldErrors = {}) {
    super(message ?? 'Something went wrong. Please try again.')
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.fields = fields
  }
}

async function request<T>(path: string, init: RequestInit): Promise<T> {
  const response = await fetch(`/api/v1${path}`, {
    credentials: 'same-origin',
    ...init,
    headers: { Accept: 'application/json', ...init.headers },
  })
  const text = await response.text()
  let body: unknown
  try {
    body = text ? JSON.parse(text) : undefined
  } catch {
    body = undefined // For example an HTML error page from a proxy.
  }
  if (!response.ok) {
    const error = (body as { error?: Schemas['ErrorDetail'] } | undefined)?.error
    throw new ApiError(response.status, error?.code, error?.message, error?.fields)
  }
  return body as T
}

export function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  return request<T>(path, { signal })
}

/** Sends JSON, with a fresh CSRF token. The server requires one even from visitors. */
export async function apiPost<T>(path: string, data: unknown): Promise<T> {
  const { csrf_token } = await apiGet<Schemas['CsrfToken']>('/auth/csrf/')
  return request<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf_token },
    body: JSON.stringify(data),
  })
}
