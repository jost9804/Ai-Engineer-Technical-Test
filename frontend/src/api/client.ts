export const API_BASE = import.meta.env.VITE_API_BASE ?? '/api'

// There is no login in this exercise; every request says which staff member is acting.
export const STAFF_ID = 'S001'

// Demo staff directory. In production this comes from the staff sign-in.
const STAFF_NAMES: Record<string, string> = { S001: 'Luis' }

export function staffName(id: string): string {
  return STAFF_NAMES[id] ?? 'A staff member'
}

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

  if (!response.ok) throw await toApiError(response)
  return (await response.json()) as T
}

async function toApiError(response: Response): Promise<ApiError> {
  const data = ((await response.json().catch(() => null)) ?? {}) as {
    message?: string
    request_id?: string
  }
  return new ApiError(
    data.message ?? 'Something went wrong. Try again in a moment.',
    response.status,
    data.request_id ?? response.headers.get('X-Request-ID'),
  )
}

/**
 * POST to an endpoint that answers with server-sent events. Calls `onEvent` for every
 * event and resolves with the data of the `done` event. An `error` event becomes an ApiError.
 */
export async function streamEvents<T>(
  path: string,
  onEvent: (event: string, data: unknown) => void,
): Promise<T> {
  const lost = () =>
    new ApiError('The connection was lost. Refresh to see the latest status.', 0, null)
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method: 'POST',
      headers: { Accept: 'text/event-stream', 'X-Staff-Id': STAFF_ID },
    })
  } catch {
    throw new ApiError("Can't reach the server. Check your connection and try again.", 0, null)
  }
  if (!response.ok || !response.body) throw await toApiError(response)

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    let chunk: ReadableStreamReadResult<string>
    try {
      chunk = await reader.read()
    } catch {
      throw lost()
    }
    if (chunk.done) throw lost()
    buffer += chunk.value
    let end: number
    while ((end = buffer.indexOf('\n\n')) >= 0) {
      const { event, data } = parseEvent(buffer.slice(0, end))
      buffer = buffer.slice(end + 2)
      onEvent(event, data)
      if (event === 'done') return data as T
      if (event === 'error') {
        const error = data as { message: string; request_id?: string }
        throw new ApiError(error.message, 500, error.request_id ?? null)
      }
    }
  }
}

export function parseEvent(block: string): { event: string; data: unknown } {
  let event = 'message'
  const data: string[] = []
  for (const line of block.split('\n')) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
  }
  return { event, data: data.length ? JSON.parse(data.join('\n')) : null }
}
