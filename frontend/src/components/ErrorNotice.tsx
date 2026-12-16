import { ApiError } from '../api/client'

export function ErrorNotice({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message =
    error instanceof ApiError ? error.message : 'Something went wrong. Try again in a moment.'
  const requestId = error instanceof ApiError ? error.requestId : null

  return (
    <div role="alert" className="border-l-4 border-terracotta bg-terracotta/8 px-4 py-3 text-sm">
      <p className="text-ink">{message}</p>
      <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-muted">
        {requestId && <span>Reference {requestId}</span>}
        {onRetry && (
          <button type="button" onClick={onRetry} className="link">
            Try again
          </button>
        )}
      </div>
    </div>
  )
}
