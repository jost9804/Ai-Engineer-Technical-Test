import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { refundRecommendation } from '../test/fixtures'
import { RecommendationView } from './RecommendationView'

describe('RecommendationView', () => {
  it('leads with the decision and does not repeat it in the reason', () => {
    render(<RecommendationView rec={refundRecommendation} />)

    expect(screen.getByRole('heading', { name: 'Refund $35.00' })).toBeInTheDocument()
    expect(screen.getByText(/^A \$60.00 payment posted before/)).toBeInTheDocument()
  })

  it('shows the fee day in posting order with the fee marked', () => {
    render(<RecommendationView rec={refundRecommendation} />)

    const rows = within(screen.getByRole('table')).getAllByRole('row').slice(1)
    expect(rows.map((r) => (r as HTMLTableRowElement).cells[1].textContent)).toEqual([
      'ACH DEBIT CITY POWER & LIGHT',
      'COURTESY PAY FEE',
      'PAYROLL DIRECT DEPOSIT ACME LOGISTICS',
    ])
    expect(rows[1].className).toContain('bg-terracotta')
    expect(
      screen.getByText('Posted the other way round, the account never goes below $0.'),
    ).toBeInTheDocument()
  })

  it('quotes the policy and flags odd instructions', () => {
    render(
      <RecommendationView
        rec={{ ...refundRecommendation, flags: ['Instructions were ignored.'] }}
      />,
    )

    expect(screen.getByText(/Policy: Courtesy Pay fee refund eligibility/)).toBeInTheDocument()
    expect(screen.getByText('This message tried to give instructions')).toBeInTheDocument()
  })
})
