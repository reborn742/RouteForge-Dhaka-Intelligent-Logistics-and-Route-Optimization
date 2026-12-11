
export const API_BASE = '/api/v1'

export const TOKEN_STORAGE_KEY = 'routeforge_access_token'

export const AUTH_EXPIRED_EVENT = 'routeforge:auth-expired'

export interface AuthUser {
  id: number
  email: string
  full_name: string
  role: 'admin' | 'dispatcher' | 'operator' | 'viewer'
  is_active: boolean
}

export interface TokenResponse {
  access_token: string
  token_type: 'bearer'
}

export class ApiError extends Error {
  status: number
  detail: unknown

  constructor(status: number, detail: unknown) {
    const message =
      typeof detail === 'string'
        ? detail
        : detail && typeof detail === 'object' && 'detail' in detail
          ? String((detail as { detail: unknown }).detail)
          : `API request failed with status ${status}`

    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

export function getAccessToken(): string | null {
  return sessionStorage.getItem(TOKEN_STORAGE_KEY)
}

export function setAccessToken(token: string): void {
  sessionStorage.setItem(TOKEN_STORAGE_KEY, token)
}

export function clearAccessToken(): void {
  sessionStorage.removeItem(TOKEN_STORAGE_KEY)
}

async function readResponseBody(response: Response): Promise<unknown> {
  if (response.status === 204) {
    return null
  }

  const contentType = response.headers.get('content-type') ?? ''

  if (contentType.includes('application/json')) {
    return response.json()
  }

  return response.text()
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const token = getAccessToken()
  const headers = new Headers(init.headers)

  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  const isFormData = init.body instanceof FormData
  const isUrlEncoded = init.body instanceof URLSearchParams

  if (
    init.body !== undefined &&
    init.body !== null &&
    !isFormData &&
    !isUrlEncoded &&
    !headers.has('Content-Type')
  ) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(
    path.startsWith('http') ? path : `${API_BASE}${path}`,
    {
      ...init,
      headers,
    },
  )

  const body = await readResponseBody(response)

  if (!response.ok) {
    if (response.status === 401 && path !== '/auth/token') {
      window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT))
    }

    throw new ApiError(response.status, body)
  }

  return body as T
}

export function apiGet<T>(path: string): Promise<T> {
  return apiFetch<T>(path, {
    method: 'GET',
  })
}

export function apiPost<T>(
  path: string,
  body?: unknown,
): Promise<T> {
  return apiFetch<T>(path, {
    method: 'POST',
    body:
      body === undefined
        ? undefined
        : body instanceof FormData || body instanceof URLSearchParams
          ? body
          : JSON.stringify(body),
  })
}

export function apiPatch<T>(
  path: string,
  body: unknown,
): Promise<T> {
  return apiFetch<T>(path, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })
}

export function apiDelete<T>(path: string): Promise<T> {
  return apiFetch<T>(path, {
    method: 'DELETE',
  })
}
