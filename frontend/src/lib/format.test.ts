import { describe, expect, it } from 'vitest'

import { outcomeTitle, shortDate, timeAgo, usd } from './format'

describe('format', () => {
  it('formats money the way the bank shows it', () => {
    expect(usd('1400')).toBe('$1,400.00')
    expect(usd('-75.00')).toBe('-$75.00')
  })

  it('reads dates without shifting the day across time zones', () => {
    expect(shortDate('2026-12-14')).toBe('Dec 14')
  })

  it('says how long ago something happened', () => {
    const now = new Date('2026-12-16T12:00:00Z')
    expect(timeAgo('2026-12-16T10:00:00Z', now)).toBe('2 hr. ago')
    expect(timeAgo('2026-12-16T11:59:40Z', now)).toBe('just now')
    expect(timeAgo(null, now)).toBe('')
  })

  it('titles each outcome in plain words', () => {
    expect(outcomeTitle('refund', '35.00')).toBe('Refund $35.00')
    expect(outcomeTitle('ask_customer', null)).toBe('Ask the member which fee they mean')
  })
})
