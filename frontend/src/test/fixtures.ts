import type { Recommendation } from '../api/types'

export const refundRecommendation: Recommendation = {
  run_id: 'run-1',
  outcome: 'refund',
  amount: '35.00',
  reason:
    'Refund $35.00. A $60.00 payment posted before a $1,400.00 deposit from the same day. If the deposit had posted first, the balance would have stayed above $0.',
  policy: {
    slug: 'fee-refund-eligibility',
    title: 'Courtesy Pay fee refund eligibility',
    quote: 'A Courtesy Pay (overdraft) fee can be refunded when the fee was caused by the order…',
  },
  checks: [
    { label: 'Fee caused by posting order', passed: true, detail: 'Deposit posted last.' },
    { label: 'Refunds in the last 12 months', passed: true, detail: '0 of 2 used' },
  ],
  fee: {
    date: '2026-12-14',
    account_label: 'Everyday Checking ••0001',
    total_fee: '35.00',
    opening_balance: '20.00',
    lowest_balance: '-75.00',
    lowest_balance_if_deposits_first: '20.00',
    caused_by_posting_order: true,
    explanation: 'A $60.00 payment posted before a $1,400.00 deposit from the same day.',
    transactions: [
      {
        date: '2026-12-14',
        description: 'ACH DEBIT CITY POWER & LIGHT',
        amount: '-60.00',
        balance_after: '-40.00',
        posting_ref: '20261214-0001',
        is_fee: false,
      },
      {
        date: '2026-12-14',
        description: 'COURTESY PAY FEE',
        amount: '-35.00',
        balance_after: '-75.00',
        posting_ref: '20261214-0002',
        is_fee: true,
      },
      {
        date: '2026-12-14',
        description: 'PAYROLL DIRECT DEPOSIT ACME LOGISTICS',
        amount: '1400.00',
        balance_after: '1325.00',
        posting_ref: '20261214-0003',
        is_fee: false,
      },
    ],
  },
  classification: null,
  flags: [],
  review_reasons: [],
  draft: 'Hi Maria, we refunded the $35.00 fee.\n\nMember Services',
  draft_note: null,
  cost_usd: '0.0031',
  latency_ms: 1200,
}
