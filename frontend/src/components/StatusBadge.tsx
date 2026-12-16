import type { CaseStatus } from '../api/types'
import { STATUS_LABELS } from '../lib/format'

const DOT: Record<CaseStatus, string> = {
  new: 'bg-muted/50',
  running: 'bg-navy animate-pulse',
  ready: 'bg-navy',
  needs_review: 'bg-warn',
  needs_info: 'bg-warn',
  decided: 'bg-ok',
  closed: 'bg-muted/50',
}

export function StatusBadge({ status }: { status: CaseStatus }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-[13px] text-ink/80">
      <span aria-hidden className={`size-2 rounded-full ${DOT[status]}`} />
      {STATUS_LABELS[status]}
    </span>
  )
}
