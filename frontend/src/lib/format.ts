/** How figures are written on screen (voice.md: always figures, and days as "26 Dec"). */

/** "1 shot", "3 shots". */
export function count(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`
}

/** A score from 0 to 100 as a whole number. */
export const wholeScore = (score: number): number => Math.round(score)

/** A signal's score from 0 to 1 as a whole number from 0 to 100. */
export const signalScore = (score: number): number => Math.round(score * 100)

/** The time of day from a camera's local timestamp: "14:02". Null when there is none. */
export function clock(captureTime: string | null): string | null {
  const match = captureTime === null ? null : /T(\d{2}:\d{2})/.exec(captureTime)
  return match?.[1] ?? null
}

/** Written out, because a browser's own short months differ: en-GB says "Sept". */
const MONTHS = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ')

/**
 * The day of an instant the server gave in UTC, in the reader's own zone: "26 Dec", and
 * "26 Dec 2025" when it is not in this year.
 */
export function localDay(iso: string): string {
  const at = new Date(iso)
  const day = `${at.getDate()} ${MONTHS[at.getMonth()]}`
  const year = at.getFullYear()
  return year === new Date().getFullYear() ? day : `${day} ${year}`
}

/** The time of day of an instant the server gave in UTC, in the reader's own zone: "14:02". */
export function localClock(iso: string): string {
  const at = new Date(iso)
  const two = (n: number): string => String(n).padStart(2, '0')
  return `${two(at.getHours())}:${two(at.getMinutes())}`
}

/** A video's length: "0:42", "1:15", "1:02:03". */
export function videoLength(seconds: number): string {
  const whole = Math.max(0, Math.round(seconds))
  const hours = Math.floor(whole / 3600)
  const minutes = Math.floor((whole % 3600) / 60)
  const rest = String(whole % 60).padStart(2, '0')
  return hours > 0 ? `${hours}:${String(minutes).padStart(2, '0')}:${rest}` : `${minutes}:${rest}`
}

/** A file's size in the units a file manager shows: "37.2 MB", "240 kB". */
export function fileSize(bytes: number): string {
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(1)} GB`
  if (bytes >= 1e6) return `${(bytes / 1e6).toFixed(1)} MB`
  if (bytes >= 1e3) return `${Math.round(bytes / 1e3)} kB`
  return `${bytes} B`
}

/**
 * A file's format as the tag on the photo names it (`format_label` in the API): every RAW
 * format reads "RAW", a JPEG reads "JPG", anything else is its format in capitals.
 */
export function fileLabel(file: { kind: string; format: string }): string {
  if (file.kind === 'raw') return 'RAW'
  return file.format === 'jpeg' ? 'JPG' : file.format.toUpperCase()
}

/** "sharpness" as a label: "Sharpness". */
export const sentenceCase = (word: string): string =>
  word.slice(0, 1).toUpperCase() + word.slice(1).replaceAll('_', ' ')
