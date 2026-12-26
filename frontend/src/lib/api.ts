// Thin fetch wrapper for the Tessera API.
// - Same-origin requests, so the session cookie (HttpOnly) is sent automatically.
// - Writes carry the CSRF token the server gave us in /api/auth/me.

export const BASE_DOMAIN: string = import.meta.env.VITE_BASE_DOMAIN ?? 'tessera.localhost'

export function isPublicSite(hostname = window.location.hostname): boolean {
  return hostname.toLowerCase() === BASE_DOMAIN.toLowerCase()
}

export function companyUrl(slug: string, path = '/'): string {
  const { protocol, port } = window.location
  return `${protocol}//${slug}.${BASE_DOMAIN}${port ? `:${port}` : ''}${path}`
}

let csrfToken = ''
export function setCsrfToken(token: string): void {
  csrfToken = token
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

function messageFrom(body: unknown, fallback: string): string {
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === 'string') return detail
    // FastAPI validation errors: [{msg: "..."}]
    if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg).replace(/^Value error, /, '')
  }
  return fallback
}

export async function api<T>(path: string, options: { method?: string; body?: unknown } = {}): Promise<T> {
  const method = options.method ?? 'GET'
  const headers: Record<string, string> = {}
  if (options.body !== undefined) headers['content-type'] = 'application/json'
  if (method !== 'GET' && csrfToken) headers['x-csrf-token'] = csrfToken

  const resp = await fetch(path, {
    method,
    headers,
    credentials: 'same-origin',
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  })
  const text = await resp.text()
  const body = text ? JSON.parse(text) : null
  if (!resp.ok) throw new ApiError(resp.status, messageFrom(body, `Request failed (${resp.status})`))
  return body as T
}
