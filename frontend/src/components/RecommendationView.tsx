import type { ReactNode } from 'react'

import type { Check, Recommendation } from '../api/types'
import { outcomeTitle } from '../lib/format'
import { FeeDay } from './FeeDay'

export function RecommendationView({ rec }: { rec: Recommendation }) {
  return (
    <>
      <section aria-labelledby="recommendation">
        <p className="text-sm text-muted">Suggested decision</p>
        <h2
          id="recommendation"
          className="mt-1 font-display text-4xl font-medium tracking-tight text-navy"
        >
          {outcomeTitle(rec.outcome, rec.amount)}
        </h2>
        <p className="mt-2 max-w-[68ch] leading-relaxed text-ink/85">{reasonText(rec)}</p>

        {rec.flags.map((flag) => (
          <Note key={flag} tone="warn" title="This message tried to give instructions">
            {flag}
          </Note>
        ))}
        {rec.review_reasons.map((reason) => (
          <Note key={reason} tone="info" title="Why this needs your review">
            {reason}
          </Note>
        ))}
      </section>

      {(rec.fee || rec.checks.length > 0 || rec.policy) && (
        <section aria-labelledby="evidence" className="mt-10">
          <h3 id="evidence" className="text-lg font-semibold text-navy">
            What we found
          </h3>
          {rec.fee && (
            <div className="mt-3">
              <FeeDay fee={rec.fee} />
            </div>
          )}
          {rec.checks.length > 0 && <Checks checks={rec.checks} />}
          {rec.policy && (
            <blockquote className="mt-6 border-l-[3px] border-navy/25 pl-4">
              <p className="max-w-[68ch] text-[15px] leading-relaxed text-ink/85">
                {rec.policy.quote}
              </p>
              <footer className="mt-1.5 text-[13px] text-muted">Policy: {rec.policy.title}</footer>
            </blockquote>
          )}
        </section>
      )}
    </>
  )
}

// The backend writes the reason for staff, starting with the decision itself; the title
// above already says it, so drop the repeated opening sentence.
function reasonText(rec: Recommendation): string {
  return rec.reason.replace(/^(Refund \$[\d,.]+[.,]|Don't refund\.)\s*/, '')
}

function Checks({ checks }: { checks: Check[] }) {
  return (
    <ul className="mt-6 divide-y divide-navy/8 border-y border-navy/8">
      {checks.map((check) => (
        <li key={check.label} className="flex gap-3 py-2.5 text-sm">
          <span
            aria-hidden
            className={`mt-0.5 grid size-5 shrink-0 place-items-center rounded-full ${
              check.passed ? 'bg-ok/12 text-ok' : 'bg-terracotta/12 text-terracotta-dark'
            }`}
          >
            <svg
              viewBox="0 0 16 16"
              className="size-3"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.2"
            >
              {check.passed ? <path d="M3.5 8.5l3 3 6-7" /> : <path d="M4.5 4.5l7 7m0-7l-7 7" />}
            </svg>
          </span>
          <div>
            <p className="font-medium text-ink">
              {check.label}
              <span className="sr-only">{check.passed ? ': yes' : ': no'}</span>
            </p>
            <p className="text-muted">{check.detail}</p>
          </div>
        </li>
      ))}
    </ul>
  )
}

export function Note({
  tone,
  title,
  children,
}: {
  tone: 'warn' | 'info'
  title: string
  children: ReactNode
}) {
  return (
    <div
      className={`mt-4 max-w-[68ch] border-l-[3px] px-4 py-2.5 text-sm ${
        tone === 'warn' ? 'border-warn bg-warn/8' : 'border-navy/40 bg-clay/60'
      }`}
    >
      <p className="font-semibold text-ink">{title}</p>
      <p className="mt-0.5 text-ink/80">{children}</p>
    </div>
  )
}
