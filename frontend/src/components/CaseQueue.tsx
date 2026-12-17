import { useState } from 'react'

import { useCases, useStats } from '../api/hooks'
import type { CaseSummary } from '../api/types'
import { timeAgo, usd } from '../lib/format'
import { ErrorNotice } from './ErrorNotice'
import { StatusBadge } from './StatusBadge'

type View = 'open' | 'decided'

const isOpen = (c: CaseSummary) => c.status !== 'decided' && c.status !== 'closed'

export function CaseQueue({
  selectedId,
  onSelect,
}: {
  selectedId: number | null
  onSelect: (id: number) => void
}) {
  const [view, setView] = useState<View>('open')
  const { data, error, isPending, refetch } = useCases()

  const open = data?.filter(isOpen) ?? []
  const decided = data?.filter((c) => !isOpen(c)) ?? []
  const shown = view === 'open' ? open : decided

  return (
    <div className="flex flex-col">
      <div className="sticky top-0 z-10 border-b border-navy/10 bg-clay px-4 pt-4 pb-3">
        <div role="tablist" aria-label="Requests" className="flex gap-1 rounded-md bg-navy/6 p-1">
          {(['open', 'decided'] as const).map((v) => (
            <button
              key={v}
              role="tab"
              type="button"
              aria-selected={view === v}
              onClick={() => setView(v)}
              className={`focus-ring flex-1 rounded px-3 py-1.5 text-sm transition-colors duration-150 ${
                view === v
                  ? 'bg-white font-semibold text-navy shadow-sm'
                  : 'text-muted hover:text-ink'
              }`}
            >
              {v === 'open' ? 'To do' : 'Decided'}{' '}
              <span className="tabular-nums">{v === 'open' ? open.length : decided.length}</span>
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="p-4">
          <ErrorNotice error={error} onRetry={() => void refetch()} />
        </div>
      )}

      {isPending && <p className="p-6 text-sm text-muted">Loading requests…</p>}

      {data && shown.length === 0 && (
        <p className="p-6 text-sm text-muted">
          {view === 'open' ? 'Nothing left to review.' : 'No decisions yet.'}
        </p>
      )}

      <ul>
        {shown.map((c) => (
          <li key={c.id}>
            <QueueItem item={c} selected={c.id === selectedId} onSelect={() => onSelect(c.id)} />
          </li>
        ))}
      </ul>

      <CostFooter />
    </div>
  )
}

/** What the assistant has cost so far, so the saving from cheaper models is visible. */
function CostFooter() {
  const { data } = useStats()
  if (!data || data.analyses === 0) return null
  const cost = (value: string) => `$${Number(value).toFixed(4)}`
  return (
    <p className="mx-4 mt-6 mb-4 border-t border-navy/10 pt-3 text-[13px] text-muted">
      {data.analyses} {data.analyses === 1 ? 'analysis' : 'analyses'} so far,{' '}
      {cost(data.total_cost_usd)} in model costs ({cost(data.average_cost_usd)} each on average).
    </p>
  )
}

function QueueItem({
  item,
  selected,
  onSelect,
}: {
  item: CaseSummary
  selected: boolean
  onSelect: () => void
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-current={selected ? 'true' : undefined}
      className={`focus-ring block w-full border-b border-l-[3px] border-b-navy/8 px-4 py-3.5 text-left transition-colors duration-150 ${
        selected ? 'border-l-navy bg-white' : 'border-l-transparent hover:bg-white/60'
      }`}
    >
      <div className="flex items-baseline justify-between gap-3">
        <p className="truncate font-semibold text-ink">{item.subject}</p>
        <p className="shrink-0 text-xs text-muted">{timeAgo(item.last_message_at)}</p>
      </div>
      <p className="mt-0.5 text-[13px] text-muted">Member {item.member_id}</p>
      <p className="mt-1.5 line-clamp-2 text-sm text-ink/75">{item.last_message}</p>
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
        <StatusBadge status={item.status} />
        {item.outcome === 'refund' && item.amount && (
          <span className="text-[13px] font-medium text-navy tabular-nums">
            Refund {usd(item.amount)}
          </span>
        )}
        {item.flagged && (
          <span className="text-[13px] font-medium text-warn">Odd instructions</span>
        )}
      </div>
    </button>
  )
}
