import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, parseEvent, streamEvents } from './client'

function sse(...chunks: string[]): Response {
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(new TextEncoder().encode(chunk))
      controller.close()
    },
  })
  return new Response(body, { headers: { 'Content-Type': 'text/event-stream' } })
}

afterEach(() => vi.unstubAllGlobals())

describe('parseEvent', () => {
  it('reads the event name and JSON data', () => {
    expect(parseEvent('event: step\ndata: {"step": "classify"}')).toEqual({
      event: 'step',
      data: { step: 'classify' },
    })
  })
})

describe('streamEvents', () => {
  it('reports each step and resolves with the result, even across split chunks', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        sse(
          'event: step\ndata: {"step": "classify"}\n\nevent: st',
          'ep\ndata: {"step": "finish"}\n\n',
          'event: done\ndata: {"outcome": "refund"}\n\n',
        ),
      ),
    )
    const events: string[] = []

    const result = await streamEvents('/cases/1/run/stream', (event, data) =>
      events.push(event === 'step' ? (data as { step: string }).step : event),
    )

    expect(events).toEqual(['classify', 'finish', 'done'])
    expect(result).toEqual({ outcome: 'refund' })
  })

  it('turns an error event into an ApiError with the request ID', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        sse('event: error\ndata: {"message": "The analysis failed.", "request_id": "r1"}\n\n'),
      ),
    )

    const error = await streamEvents('/x', () => {}).catch((e: unknown) => e)

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ message: 'The analysis failed.', requestId: 'r1' })
  })

  it('uses the JSON error when the run could not start', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        Response.json({ message: 'This case is already being analyzed.' }, { status: 409 }),
      ),
    )

    await expect(streamEvents('/x', () => {})).rejects.toMatchObject({
      status: 409,
      message: 'This case is already being analyzed.',
    })
  })

  it('says the connection was lost when the stream ends early', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => sse('event: step\ndata: {"step": "classify"}\n\n')),
    )

    await expect(streamEvents('/x', () => {})).rejects.toMatchObject({ status: 0 })
  })
})
