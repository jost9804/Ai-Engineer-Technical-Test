import type { Recommendation, StepView } from '../api/types'

const STEP_NAMES: Record<string, string> = {
  classify: 'Read the message',
  gather_evidence: 'Load accounts and transactions',
  analyze_fee: 'Check the fee day',
  apply_policy: 'Apply the refund policy',
  draft_reply: 'Write the reply',
  manual_review: 'Hand over to staff',
  finish: 'Save the recommendation',
}

const STATUS_NAMES: Record<string, string> = {
  ok: 'Done',
  fallback: 'Used a fallback',
  skipped: 'Skipped',
  rejected: 'Draft discarded',
  error: 'Failed',
}

const LANGUAGES: Record<string, string> = { en: 'English', es: 'Spanish' }

function cost(value: string | null): string {
  return value ? `$${Number(value).toFixed(4)}` : ''
}

export function AgentSteps({ rec, steps }: { rec: Recommendation; steps: StepView[] }) {
  const c = rec.classification
  return (
    <details className="group mt-12 border-t border-navy/10 pt-4">
      <summary className="focus-ring cursor-pointer list-none rounded text-sm font-medium text-navy">
        <span className="inline-block transition-transform duration-150 group-open:rotate-90">
          ›
        </span>{' '}
        See how this was decided
      </summary>

      <div className="mt-4 max-w-[72ch] text-sm">
        <p className="text-muted">
          {c
            ? `Read as ${c.intent === 'fee_refund' ? 'a fee refund request' : 'something other than a fee refund'} in ${LANGUAGES[c.language]}, ${Math.round(c.confidence * 100)}% sure.`
            : 'The message could not be read automatically, so only the account checks ran.'}{' '}
          Took {(rec.latency_ms / 1000).toFixed(1)} s and cost {cost(rec.cost_usd) || '$0'}.
        </p>

        <ol className="mt-3 divide-y divide-navy/8 border-y border-navy/8">
          {steps.map((step, i) => (
            <li key={`${step.step}-${i}`} className="grid grid-cols-[1.5rem_1fr_auto] gap-2 py-2">
              <span className="text-muted tabular-nums">{i + 1}</span>
              <div>
                <p className="text-ink">{STEP_NAMES[step.step] ?? step.step}</p>
                <p className={step.status === 'ok' ? 'text-muted' : 'text-warn'}>
                  {STATUS_NAMES[step.status] ?? step.status}
                  {step.error ? `: ${step.error}` : ''}
                </p>
              </div>
              <p className="text-right text-muted tabular-nums">
                {step.latency_ms ?? 0} ms
                {step.cost_usd && <span className="block">{cost(step.cost_usd)}</span>}
              </p>
            </li>
          ))}
        </ol>
      </div>
    </details>
  )
}
