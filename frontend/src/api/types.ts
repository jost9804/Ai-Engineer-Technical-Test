// Mirrors the backend response models (services/case_service.py, agents/schemas.py).

export type CaseStatus =
  'new' | 'running' | 'ready' | 'needs_review' | 'needs_info' | 'decided' | 'closed'

export type Outcome = 'refund' | 'no_refund' | 'escalate' | 'ask_customer' | 'manual_review'

export type DecisionAction = 'approve' | 'edit' | 'reject'

export interface CaseSummary {
  id: number
  member_id: string
  subject: string
  status: CaseStatus
  outcome: Outcome | null
  amount: string | null
  reason: string | null
  flagged: boolean
  last_message: string
  last_message_at: string | null
  updated_at: string
}

export interface Check {
  label: string
  passed: boolean
  detail: string
}

export interface TxView {
  date: string
  description: string
  amount: string
  balance_after: string
  posting_ref: string
  is_fee: boolean
}

export interface FeeView {
  date: string
  account_label: string
  total_fee: string
  opening_balance: string
  lowest_balance: string
  lowest_balance_if_deposits_first: string
  caused_by_posting_order: boolean
  explanation: string
  transactions: TxView[]
}

export interface Classification {
  intent: 'fee_refund' | 'other'
  language: 'en' | 'es'
  fee_date: string | null
  first_name: string | null
  suspicious_instructions: boolean
  confidence: number
}

export interface Recommendation {
  run_id: string
  outcome: Outcome
  amount: string | null
  reason: string
  policy: { slug: string; title: string; quote: string } | null
  checks: Check[]
  fee: FeeView | null
  classification: Classification | null
  flags: string[]
  review_reasons: string[]
  draft: string | null
  draft_note: string | null
  cost_usd: string
  latency_ms: number
}

export interface DecisionResult {
  case_id: number
  action: DecisionAction
  final_reply: string | null
  note: string | null
  staff_id: string
  refund: {
    transaction_id: number
    amount: string
    posting_ref: string
    account_label: string
  } | null
  message: string
  decided_at: string
}

export interface MessageView {
  author: 'member' | 'staff'
  author_id: string
  body: string
  created_at: string
}

export interface AccountView {
  label: string
  type: string
  is_primary: boolean
  balance: string
  available: string
}

export interface StepView {
  step: string
  status: string
  latency_ms: number | null
  input_tokens: number | null
  output_tokens: number | null
  cache_read_tokens: number | null
  cost_usd: string | null
  error: string | null
}

export interface Stats {
  analyses: number
  total_cost_usd: string
  average_cost_usd: string
  cache_read_tokens: number
}

export interface HistoryEntry {
  actor: string
  action: string
  summary: string
  created_at: string
}

export interface CaseDetail {
  id: number
  member_id: string
  subject: string
  status: CaseStatus
  conversation_status: string
  reason: string | null
  messages: MessageView[]
  accounts: AccountView[]
  recommendation: Recommendation | null
  decision: DecisionResult | null
  steps: StepView[]
  history: HistoryEntry[]
  created_at: string
  updated_at: string
}

export interface DecisionInput {
  action: DecisionAction
  reply?: string
  note?: string
}
