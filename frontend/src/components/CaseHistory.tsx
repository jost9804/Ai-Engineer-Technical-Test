import type { HistoryEntry } from '../api/types'

const timeFormat = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
  hour: 'numeric',
  minute: '2-digit',
})

/** Who did what on this case, oldest first, from the audit log. */
export function CaseHistory({ history }: { history: HistoryEntry[] }) {
  if (history.length === 0) return null
  return (
    <section aria-labelledby="history-title" className="mt-10 max-w-[72ch]">
      <h2 id="history-title" className="text-sm font-medium text-navy">
        History
      </h2>
      <ol className="mt-3 space-y-2 border-l-2 border-navy/10 pl-4 text-sm">
        {history.map((entry, i) => (
          <li key={i}>
            <time dateTime={entry.created_at} className="text-muted tabular-nums">
              {timeFormat.format(new Date(entry.created_at))}
            </time>
            <p className="text-ink">{entry.summary}</p>
          </li>
        ))}
      </ol>
    </section>
  )
}
