import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { CaseHistory } from './CaseHistory'

describe('CaseHistory', () => {
  it('lists each entry in order', () => {
    render(
      <CaseHistory
        history={[
          {
            actor: 'agent',
            action: 'agent.recommended',
            summary: 'The assistant recommended: refund $35.00.',
            created_at: '2026-12-16T15:00:00Z',
          },
          {
            actor: 'S001',
            action: 'decision.approve',
            summary: 'Staff S001 approved the recommendation.',
            created_at: '2026-12-16T15:02:00Z',
          },
        ]}
      />,
    )

    const items = screen.getAllByRole('listitem')
    expect(items).toHaveLength(2)
    expect(items[0]).toHaveTextContent('The assistant recommended: refund $35.00.')
    expect(items[1]).toHaveTextContent('Staff S001 approved the recommendation.')
  })

  it('renders nothing without entries', () => {
    const { container } = render(<CaseHistory history={[]} />)
    expect(container).toBeEmptyDOMElement()
  })
})
