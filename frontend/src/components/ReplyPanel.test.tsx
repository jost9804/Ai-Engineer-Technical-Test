import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { Recommendation } from '../api/types'
import { refundRecommendation } from '../test/fixtures'
import { ReplyPanel } from './ReplyPanel'

const decision = {
  case_id: 1,
  action: 'approve',
  final_reply: refundRecommendation.draft,
  note: null,
  staff_id: 'S001',
  refund: {
    transaction_id: 99,
    amount: '35.00',
    posting_ref: '20261216-0001',
    account_label: 'Everyday Checking ••0001',
  },
  message: 'Refund of $35.00 posted to Everyday Checking ••0001. The reply was sent to the member.',
  decided_at: '2026-12-16T15:00:00Z',
}

const fetchMock = vi.fn()

beforeEach(() => {
  fetchMock.mockResolvedValue(new Response(JSON.stringify(decision), { status: 200 }))
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  vi.unstubAllGlobals()
  fetchMock.mockReset()
})

function renderPanel(rec: Recommendation = refundRecommendation) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <ReplyPanel caseId={1} rec={rec} />
    </QueryClientProvider>,
  )
}

function sentRequest() {
  const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
  return {
    url,
    body: JSON.parse(init.body as string) as Record<string, unknown>,
    headers: init.headers as Record<string, string>,
  }
}

describe('ReplyPanel', () => {
  it('approves the drafted reply in one click, with an idempotency key', async () => {
    renderPanel()

    await userEvent.click(screen.getByRole('button', { name: 'Refund $35.00 and send' }))

    const { url, body, headers } = sentRequest()
    expect(url).toBe('/api/cases/1/decision')
    expect(body.action).toBe('approve')
    expect(headers['Idempotency-Key']).toMatch(/^[0-9a-f-]{36}$/)
    expect(await screen.findByText(decision.message)).toBeInTheDocument()
  })

  it('sends an edit when the reply was changed', async () => {
    renderPanel()

    await userEvent.click(screen.getByRole('button', { name: 'Edit reply' }))
    const textbox = screen.getByRole('textbox', { name: 'Reply to the member' })
    await userEvent.clear(textbox)
    await userEvent.type(textbox, 'Hi Maria, all done.')
    await userEvent.click(screen.getByRole('button', { name: 'Refund $35.00 and send' }))

    expect(sentRequest().body).toMatchObject({ action: 'edit', reply: 'Hi Maria, all done.' })
  })

  it('asks for a reply when there is no draft', () => {
    renderPanel({ ...refundRecommendation, draft: null, draft_note: 'No draft: model is down.' })

    expect(screen.getByText('No draft: model is down.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Refund $35.00 and send' })).toBeDisabled()
  })

  it('shows the server message when the decision fails', async () => {
    fetchMock.mockResolvedValue(
      new Response(
        JSON.stringify({ message: 'This case was already decided.', request_id: 'req-9' }),
        { status: 409 },
      ),
    )
    renderPanel()

    await userEvent.click(screen.getByRole('button', { name: 'Refund $35.00 and send' }))

    expect(await screen.findByText('This case was already decided.')).toBeInTheDocument()
    expect(screen.getByText('Reference req-9')).toBeInTheDocument()
  })
})
