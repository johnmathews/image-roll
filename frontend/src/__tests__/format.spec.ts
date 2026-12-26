import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { localDay } from '@/lib/format'

// A zone that is not UTC, wherever the tests run, or a day read in UTC would pass.
process.env.TZ = 'Europe/Amsterdam'

/** Noon in the zone of the test, so the day is the same in every zone. */
const noon = (year: number, month: number, day: number): string =>
  new Date(year, month - 1, day, 12).toISOString()

describe('a day on screen', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date(2026, 11, 26, 12))
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('is the day and a short month, with no zero in front', () => {
    expect(localDay(noon(2026, 12, 24))).toBe('24 Dec')
    expect(localDay(noon(2026, 4, 3))).toBe('3 Apr')
  })

  it('writes every month in three letters', () => {
    const months = Array.from({ length: 12 }, (_, i) => localDay(noon(2026, i + 1, 1)).slice(2))
    expect(months.join(' ')).toBe('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec')
  })

  it('names the year when it is not this one, before or after', () => {
    expect(localDay(noon(2025, 12, 24))).toBe('24 Dec 2025')
    expect(localDay(noon(2027, 1, 9))).toBe('9 Jan 2027')
  })

  it('is the day in the reader’s own zone', () => {
    expect(localDay('2026-12-23T22:59:00Z')).toBe('23 Dec')
    expect(localDay('2026-12-23T23:00:00Z')).toBe('24 Dec')
    expect(localDay('2026-12-31T23:30:00Z')).toBe('1 Jan 2027')
  })
})
