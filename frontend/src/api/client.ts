import type { components } from './schema'

export type Schemas = components['schemas']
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

function parse(text: string): unknown {
  try {
    return text ? JSON.parse(text) : undefined
  } catch {
    return undefined // For example an HTML error page from a proxy.
  }
}

async function send(path: string, init: RequestInit): Promise<Response> {
  const response = await fetch(`/api/v1${path}`, {
    credentials: 'same-origin',
    ...init,
    headers: { Accept: 'application/json', ...init.headers },
  })
  if (!response.ok) {
    const body = parse(await response.text()) as { error?: Schemas['ErrorDetail'] } | undefined
    const error = body?.error
    throw new ApiError(response.status, error?.code, error?.message, error?.fields)
  }
  return response
}

async function request<T>(path: string, init: RequestInit): Promise<T> {
  const response = await send(path, init)
  return parse(await response.text()) as T
}

export function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  return request<T>(path, { signal })
}

async function change<T>(method: string, path: string, data: unknown, headers?: HeadersInit) {
  const { csrf_token } = await apiGet<Schemas['CsrfToken']>('/auth/csrf/')
  const isForm = data instanceof FormData
  return request<T>(path, {
    method,
    headers: {
      'X-CSRFToken': csrf_token,
      // The browser itself sets the type of a form with files, with its separator.
      ...(isForm ? {} : { 'Content-Type': 'application/json' }),
      ...(headers as Record<string, string> | undefined),
    },
    body: isForm ? data : JSON.stringify(data),
  })
}

/** Sends JSON, with a fresh CSRF token. The server requires one even from visitors. */
export function apiPost<T>(path: string, data: unknown = {}, headers?: HeadersInit): Promise<T> {
  return change<T>('POST', path, data, headers)
}

export function apiPut<T>(path: string, data: unknown): Promise<T> {
  return change<T>('PUT', path, data)
}

/** Fetches a file and hands it to the browser to save. */
export async function apiDownload(path: string, fallbackName: string): Promise<void> {
  const response = await send(path, { headers: { Accept: '*/*' } })
  const disposition = response.headers.get('Content-Disposition') ?? ''
  const name = /filename="([^"]+)"/.exec(disposition)?.[1] ?? fallbackName
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  URL.revokeObjectURL(url)
}

/** Adds the filters that have a value to a path. */
export function withQuery(path: string, values: Record<string, string | undefined | null>) {
  const query = new URLSearchParams()
  for (const [name, value] of Object.entries(values)) if (value) query.set(name, value)
  const text = query.toString()
  return text ? `${path}?${text}` : path
}
