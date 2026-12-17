import { useEffect, useRef, useState } from 'react'

import { staffName } from '../api/client'

import { useCase, useRunCase } from '../api/hooks'
import type { CaseDetail as CaseDetailData, Recommendation } from '../api/types'
import { STEP_NAMES, timeAgo, usd } from '../lib/format'
import { AgentSteps } from './AgentSteps'
import { CaseHistory } from './CaseHistory'
import { ErrorNotice } from './ErrorNotice'
import { RecommendationView } from './RecommendationView'
import { DECIDE_SECTION_ID, DecisionView, ReplyPanel } from './ReplyPanel'
import { StatusBadge } from './StatusBadge'

export function CaseDetail({ caseId, onBack }: { caseId: number; onBack: () => void }) {
  const { data, error, isPending, refetch } = useCase(caseId)
  const run = useRunCase(caseId)
  const started = useRef(false)

  // A request that nobody has looked at yet is analyzed as soon as it is opened.
  useEffect(() => {
    if (data?.status === 'new' && !started.current) {
      started.current = true
      run.mutate()
    }
  }, [data?.status, run])

  const reviewing = run.isPending || data?.status === 'running'

  return (
    <article className="mx-auto max-w-4xl px-6 py-8 lg:px-10">
      <button type="button" onClick={onBack} className="link mb-6 text-sm lg:hidden">
        Back to requests
      </button>

      {isPending && <p className="text-muted">Loading the request…</p>}
      {error && <ErrorNotice error={error} onRetry={() => void refetch()} />}

      {data && (
        <>
          <CaseHeader data={data} />

          <div className="mt-10">
            {reviewing && <Reviewing steps={run.steps} />}
            {!reviewing && run.error && (
              <ErrorNotice error={run.error} onRetry={() => run.mutate()} />
            )}
            {!reviewing && data.recommendation && (
              <div className="animate-[fade-in_180ms_var(--ease-out-soft)]">
                <RecommendationView rec={data.recommendation} />
                {data.decision ? (
                  <DecisionView decision={data.decision} />
                ) : (
                  <ReplyPanel
                    key={data.recommendation.run_id}
                    caseId={data.id}
                    rec={data.recommendation}
                  />
                )}
                <AgentSteps rec={data.recommendation} steps={data.steps} />
                {!data.decision && (
                  <button type="button" className="link mt-4 text-sm" onClick={() => run.mutate()}>
                    Check this request again
                  </button>
                )}
              </div>
            )}
          </div>

          <CaseHistory history={data.history} />

          {!reviewing && data.recommendation && !data.decision && (
            <NextStepBar rec={data.recommendation} />
          )}
        </>
      )}
    </article>
  )
}

function CaseHeader({ data }: { data: CaseDetailData }) {
  return (
    <header>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <StatusBadge status={data.status} />
        <span className="text-[13px] text-muted">Member {data.member_id}</span>
      </div>
      <h1 className="mt-2 font-display text-3xl font-medium tracking-tight text-navy">
        {data.subject}
      </h1>

      <ol className="mt-5 space-y-3">
        {data.messages.map((m, i) => (
          <li
            key={i}
            className={`max-w-[68ch] border-l-[3px] pl-4 ${m.author === 'member' ? 'border-navy' : 'border-navy/20'}`}
          >
            <p className="text-[13px] text-muted">
              {m.author === 'member' ? 'Member' : staffName(m.author_id)}, {timeAgo(m.created_at)}
            </p>
            <p className="mt-0.5 leading-relaxed whitespace-pre-line text-ink">{m.body}</p>
          </li>
        ))}
      </ol>

      {data.accounts.length > 0 && (
        <dl className="mt-6 flex flex-wrap gap-x-8 gap-y-2 text-sm">
          {data.accounts.map((a) => (
            <div key={a.label}>
              <dt className="text-[13px] text-muted">{a.label}</dt>
              <dd className="font-medium text-ink tabular-nums">{usd(a.balance)}</dd>
            </div>
          ))}
        </dl>
      )}
    </header>
  )
}

function Reviewing({ steps }: { steps: string[] }) {
  return (
    <div role="status" aria-live="polite" className="text-ink">
      <p>Reviewing the request: reading the message, checking the account and the refund policy…</p>
      <ol className="mt-4 space-y-1.5 text-sm">
        {steps.map((step, i) => (
          <li
            key={i}
            className="flex animate-[fade-in_150ms_var(--ease-out-soft)] items-center gap-3"
          >
            <span aria-hidden className="size-2 rounded-full bg-navy" />
            {STEP_NAMES[step] ?? step}
          </li>
        ))}
        <li className="flex items-center gap-3 text-muted">
          <span
            aria-hidden
            className="-ml-1 size-4 animate-spin rounded-full border-2 border-navy/20 border-t-navy"
          />
          {steps.length ? 'Working on the next step…' : 'Starting…'}
        </li>
      </ol>
    </div>
  )
}

const NEXT_STEP: Record<Recommendation['outcome'], string> = {
  refund: 'Approve the refund and send the reply',
  no_refund: 'Send the reply that explains why',
  escalate: 'Send it to a supervisor',
  ask_customer: 'Send the question to the member',
  manual_review: 'Look at it yourself and write the reply',
}

/** Keeps the next step in view while Luis reads the evidence; hides once the reply is on screen. */
function NextStepBar({ rec }: { rec: Recommendation }) {
  const [replyInView, setReplyInView] = useState(false)

  useEffect(() => {
    const target = document.getElementById(DECIDE_SECTION_ID)
    if (!target) return
    const observer = new IntersectionObserver(([entry]) => setReplyInView(entry.isIntersecting), {
      threshold: 0.25,
    })
    observer.observe(target)
    return () => observer.disconnect()
  }, [])

  function goToReply() {
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    document
      .getElementById(DECIDE_SECTION_ID)
      ?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' })
  }

  return (
    <div
      aria-hidden={replyInView}
      className={`sticky bottom-0 -mx-6 mt-10 border-t border-navy/10 bg-white/95 px-6 py-3 backdrop-blur transition-[opacity,translate] duration-200 ease-(--ease-out-soft) lg:-mx-10 lg:px-10 ${
        replyInView ? 'pointer-events-none translate-y-2 opacity-0' : ''
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-ink">
          <span className="text-muted">Next step: </span>
          <span className="font-semibold">{NEXT_STEP[rec.outcome]}</span>
        </p>
        <button
          type="button"
          className="btn-primary"
          tabIndex={replyInView ? -1 : 0}
          onClick={goToReply}
        >
          Review the reply
        </button>
      </div>
    </div>
  )
}
