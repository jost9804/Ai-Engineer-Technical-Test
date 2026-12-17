import { useId, useRef, useState } from 'react'

import { staffName } from '../api/client'
import { useDecideCase } from '../api/hooks'
import type { DecisionAction, DecisionResult, Recommendation } from '../api/types'
import { usd } from '../lib/format'
import { ErrorNotice } from './ErrorNotice'

export const DECIDE_SECTION_ID = 'decide'

function primaryLabel(rec: Recommendation): string {
  if (rec.outcome === 'refund' && rec.amount) return `Refund ${usd(rec.amount)} and send`
  if (rec.outcome === 'escalate') return 'Send to a supervisor'
  return 'Send reply'
}

export function ReplyPanel({ caseId, rec }: { caseId: number; rec: Recommendation }) {
  const decide = useDecideCase(caseId)
  const [editing, setEditing] = useState(!rec.draft)
  const [reply, setReply] = useState(rec.draft ?? '')
  const [rejecting, setRejecting] = useState(false)
  const [note, setNote] = useState('')
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const replyId = useId()

  const edited = reply.trim() !== (rec.draft ?? '').trim()
  const busy = decide.isPending

  function submit(action: DecisionAction) {
    decide.mutate({
      action,
      reply: action === 'reject' ? undefined : reply.trim(),
      note: note.trim() || undefined,
      idempotencyKey: crypto.randomUUID(),
    })
  }

  function startEditing() {
    setEditing(true)
    requestAnimationFrame(() => textareaRef.current?.focus())
  }

  if (decide.data) return <DecisionView decision={decide.data} />

  return (
    <section id={DECIDE_SECTION_ID} aria-labelledby={replyId} className="mt-10 scroll-mt-6">
      <h3 id={replyId} className="text-lg font-semibold text-navy">
        Reply to the member
      </h3>
      {rec.draft_note && <p className="mt-1 text-sm text-muted">{rec.draft_note}</p>}

      <textarea
        ref={textareaRef}
        aria-label="Reply to the member"
        value={reply}
        onChange={(e) => setReply(e.target.value)}
        readOnly={!editing}
        rows={7}
        placeholder="Write the reply the member will receive."
        className={`focus-ring mt-3 w-full max-w-[72ch] resize-y rounded-md border px-3.5 py-3 text-[15px] leading-relaxed transition-colors duration-150 ${
          editing ? 'border-navy/40 bg-white' : 'border-navy/12 bg-clay/40 text-ink/90'
        }`}
      />

      {decide.error && (
        <div className="mt-3 max-w-[72ch]">
          <ErrorNotice error={decide.error} />
        </div>
      )}

      {rejecting ? (
        <div className="mt-4 max-w-[72ch] rounded-md border border-navy/12 p-4">
          <label htmlFor={`${replyId}-note`} className="text-sm font-medium text-ink">
            Why are you rejecting it? <span className="font-normal text-muted">(optional)</span>
          </label>
          <input
            id={`${replyId}-note`}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            className="focus-ring mt-1.5 h-10 w-full rounded-md border border-navy/20 px-3 text-sm"
          />
          <p className="mt-2 text-[13px] text-muted">
            No refund is posted and no reply is sent. The case moves to Decided.
          </p>
          <div className="mt-3 flex gap-2">
            <button
              type="button"
              className="btn-secondary"
              disabled={busy}
              onClick={() => submit('reject')}
            >
              {busy ? 'Rejecting…' : 'Reject recommendation'}
            </button>
            <button type="button" className="btn-quiet" onClick={() => setRejecting(false)}>
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <button
            type="button"
            className="btn-primary"
            disabled={busy || !reply.trim()}
            onClick={() => submit(editing && edited ? 'edit' : 'approve')}
          >
            {busy ? 'Saving…' : primaryLabel(rec)}
          </button>
          {!editing && (
            <button type="button" className="btn-secondary" onClick={startEditing}>
              Edit reply
            </button>
          )}
          <button type="button" className="btn-quiet" onClick={() => setRejecting(true)}>
            Reject
          </button>
        </div>
      )}
    </section>
  )
}

export function DecisionView({ decision }: { decision: DecisionResult }) {
  return (
    <section aria-label="Decision" className="mt-10 max-w-[72ch]">
      <div role="status" className="border-l-[3px] border-ok bg-ok/8 px-4 py-3">
        <p className="font-semibold text-ink">{decision.message}</p>
        <p className="mt-0.5 text-[13px] text-muted">
          Decided by {staffName(decision.staff_id)},{' '}
          {new Date(decision.decided_at).toLocaleString('en-US', {
            dateStyle: 'medium',
            timeStyle: 'short',
          })}
        </p>
        {decision.note && <p className="mt-1 text-sm text-ink/80">Note: {decision.note}</p>}
      </div>
      {decision.final_reply && (
        <>
          <h3 className="mt-6 text-lg font-semibold text-navy">Reply sent</h3>
          <p className="mt-2 text-[15px] leading-relaxed whitespace-pre-line text-ink/85">
            {decision.final_reply}
          </p>
        </>
      )}
    </section>
  )
}
