import type { CaseStatus, Outcome } from '../api/types'

const usdFormat = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })

export function usd(amount: string | number): string {
  return usdFormat.format(Number(amount))
}

export function shortDate(isoDate: string): string {
  const [year, month, day] = isoDate.slice(0, 10).split('-').map(Number)
  return new Date(year, month - 1, day).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
  })
}

const relative = new Intl.RelativeTimeFormat('en', { numeric: 'auto', style: 'short' })

export function timeAgo(iso: string | null, now: Date = new Date()): string {
  if (!iso) return ''
  const minutes = Math.round((new Date(iso).getTime() - now.getTime()) / 60_000)
  if (Math.abs(minutes) < 1) return 'just now'
  if (Math.abs(minutes) < 60) return relative.format(minutes, 'minute')
  const hours = Math.round(minutes / 60)
  if (Math.abs(hours) < 24) return relative.format(hours, 'hour')
  return relative.format(Math.round(hours / 24), 'day')
}

export const STATUS_LABELS: Record<CaseStatus, string> = {
  new: 'Not reviewed',
  running: 'Reviewing…',
  ready: 'Ready to decide',
  needs_review: 'Needs your review',
  needs_info: 'Ask the member',
  decided: 'Decided',
  closed: 'Closed',
}

export function outcomeTitle(outcome: Outcome, amount: string | null): string {
  switch (outcome) {
    case 'refund':
      return `Refund ${usd(amount ?? 0)}`
    case 'no_refund':
      return "Don't refund"
    case 'escalate':
      return `Send to a supervisor (${usd(amount ?? 0)})`
    case 'ask_customer':
      return 'Ask the member which fee they mean'
    case 'manual_review':
      return 'Review this one yourself'
  }
}

/** Agent steps in words staff understand. */
export const STEP_NAMES: Record<string, string> = {
  classify: 'Read the message',
  gather_evidence: 'Load accounts and transactions',
  analyze_fee: 'Check the fee day',
  apply_policy: 'Apply the refund policy',
  draft_reply: 'Write the reply',
  manual_review: 'Hand over to staff',
  finish: 'Save the recommendation',
}
