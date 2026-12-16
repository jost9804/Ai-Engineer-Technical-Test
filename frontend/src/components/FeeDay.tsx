import type { FeeView } from '../api/types'
import { shortDate, usd } from '../lib/format'

/**
 * The fee day, in the order the bank posted it, plus the same day replayed with the
 * deposit first. This comparison is the whole argument for (or against) a refund.
 */
export function FeeDay({ fee }: { fee: FeeView }) {
  return (
    <div>
      <p className="text-sm text-muted">
        {fee.account_label}, {shortDate(fee.date)}. Opening balance{' '}
        <span className="text-ink tabular-nums">{usd(fee.opening_balance)}</span>.
      </p>

      <table className="mt-3 w-full text-sm">
        <caption className="sr-only">Transactions on the fee day, in posting order</caption>
        <thead>
          <tr className="border-b border-navy/15 text-left text-[13px] text-muted">
            <th scope="col" className="py-2 pr-3 font-normal">
              Order
            </th>
            <th scope="col" className="py-2 pr-3 font-normal">
              Description
            </th>
            <th scope="col" className="py-2 pr-3 text-right font-normal">
              Amount
            </th>
            <th scope="col" className="py-2 text-right font-normal">
              Balance
            </th>
          </tr>
        </thead>
        <tbody>
          {fee.transactions.map((tx) => {
            const negative = Number(tx.balance_after) < 0
            return (
              <tr
                key={tx.posting_ref}
                className={`border-b border-navy/8 ${tx.is_fee ? 'bg-terracotta/7' : ''}`}
              >
                <td
                  className={`border-l-[3px] py-2.5 pr-3 pl-2 text-muted tabular-nums ${
                    tx.is_fee ? 'border-l-terracotta' : 'border-l-transparent'
                  }`}
                >
                  {Number(tx.posting_ref.slice(-4))}
                </td>
                <td className={`py-2.5 pr-3 ${tx.is_fee ? 'font-semibold text-ink' : ''}`}>
                  {tx.description}
                </td>
                <td
                  className={`py-2.5 pr-3 text-right tabular-nums ${tx.is_fee ? 'font-semibold text-terracotta-dark' : ''}`}
                >
                  {usd(tx.amount)}
                </td>
                <td
                  className={`py-2.5 text-right tabular-nums ${negative ? 'font-semibold text-terracotta-dark' : ''}`}
                >
                  {usd(tx.balance_after)}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>

      <BalanceComparison fee={fee} />
    </div>
  )
}

function BalanceComparison({ fee }: { fee: FeeView }) {
  const rows = [
    { label: 'Lowest balance, as posted', value: Number(fee.lowest_balance) },
    {
      label: 'Lowest balance, deposits first',
      value: Number(fee.lowest_balance_if_deposits_first),
    },
  ]
  const scale = Math.max(...rows.map((r) => Math.abs(r.value)), 1)

  return (
    <figure className="mt-5">
      <figcaption className="text-sm text-ink">
        {fee.caused_by_posting_order
          ? 'Posted the other way round, the account never goes below $0.'
          : 'Even with the deposits first, the account still goes below $0.'}
      </figcaption>
      <div className="mt-3 space-y-2.5">
        {rows.map((row) => {
          const width = `${(Math.abs(row.value) / scale) * 50}%`
          const below = row.value < 0
          return (
            <div
              key={row.label}
              className="grid grid-cols-[minmax(0,13rem)_1fr] items-center gap-3"
            >
              <p className="text-[13px] text-muted">
                {row.label}{' '}
                <span
                  className={`font-semibold tabular-nums ${below ? 'text-terracotta-dark' : 'text-ink'}`}
                >
                  {usd(row.value)}
                </span>
              </p>
              <div className="relative h-3" aria-hidden>
                <div className="absolute inset-y-[-4px] left-1/2 w-px bg-navy/40" />
                <div
                  className={`absolute inset-y-0 rounded-sm ${below ? 'bg-terracotta' : 'bg-navy'}`}
                  style={below ? { right: '50%', width } : { left: '50%', width }}
                />
              </div>
            </div>
          )
        })}
        <p className="grid grid-cols-[minmax(0,13rem)_1fr] gap-3 text-xs text-muted" aria-hidden>
          <span />
          <span className="text-center">$0</span>
        </p>
      </div>
    </figure>
  )
}
