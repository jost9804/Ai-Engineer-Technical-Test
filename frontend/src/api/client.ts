export const API_BASE = import.meta.env.VITE_API_BASE ?? '/api'

// There is no login in this exercise; every request says which staff member is acting.
export const STAFF_ID = 'S001'

/** An error the backend explained. `message` is written for staff and safe to show. */
export class ApiError extends Error {
  readonly status: number
  readonly requestId: string | null

  constructor(message: string, status: number, requestId: string | null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.requestId = requestId
  }
}

export async function request<T>(
  path: string,
  init: RequestInit & { headers?: Record<string, string> } = {},
): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', 'X-Staff-Id': STAFF_ID, ...init.headers },
    })
  } catch {
    throw new ApiError("Can't reach the server. Check your connection and try again.", 0, null)
  }

  const body: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const data = (body ?? {}) as { message?: string; request_id?: string }
    throw new ApiError(
      data.message ?? 'Something went wrong. Try again in a moment.',
      response.status,
      data.request_id ?? response.headers.get('X-Request-ID'),
    )
  }
  return body as T
}
