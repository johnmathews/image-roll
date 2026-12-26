/**
 * The hours in which the server's disks sleep (docs/api.md §4.22 and §4.23). A question that reads
 * the dataset wakes them, so a page that follows some work asks nothing until they are over.
 */

/** After their end, so that the server's clock has passed them too, and its work has begun. */
export const AFTER_QUIET_MS = 60_000
/** When the server still has them and this browser's clock says that they are over: one is wrong. */
export const STILL_QUIET_MS = 15 * 60_000

/**
 * From when the server may be asked again, after an answer that came at `now` with this
 * `waits_until`. Null when it may be at any time.
 */
export function awakeFrom(until: string | null, now: number): number | null {
  if (until === null) return null
  const end = Date.parse(until) + AFTER_QUIET_MS
  return end > now ? end : now + STILL_QUIET_MS
}
