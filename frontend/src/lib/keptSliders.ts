/**
 * Sliders, a curve and black and white points that are not saved yet, kept for a reload of the
 * page (docs/frontend.md §16.1). They are in the tab's own storage, one entry per preset, and
 * never in another tab. A browser that keeps nothing loses them in a reload, and nothing else
 * changes.
 */
import type { PresetLook } from '@/api/types'
import { LEAST_IN, MOST_IN, MOST_POINTS } from '@/lib/curve'
import { END_POINTS, END_POINT_RANGE, SLIDER_NAMES, SLIDER_RANGE, WHITE } from '@/lib/tone'

/** A look as it stands, and the saved one it started from. */
export interface Kept {
  look: PresetLook
  from: PresetLook
  /** What was on its way to the server then. The page went before the answer, so it may be saved. */
  sent?: PresetLook
}

const KEY = 'image-roll-look:'
/** Where the release before the curve kept its sliders. Nothing reads them. */
const OLD_KEY = 'image-roll-sliders:'

const isWhole = (value: unknown, least: number, most: number): value is number =>
  Number.isInteger(value) && (value as number) >= least && (value as number) <= most

const isLevel = (value: unknown): boolean => value === null || isWhole(value, 0, WHITE)

/** A list of points as the server takes one: tones in rise, and tones out never fall. */
const isPoints = (value: unknown): boolean =>
  Array.isArray(value) &&
  value.length <= MOST_POINTS &&
  value.every((point: unknown, at) => {
    if (!Array.isArray(point) || point.length !== 2) return false
    const [x, y] = point as unknown[]
    if (!isWhole(x, LEAST_IN, MOST_IN) || !isWhole(y, 0, WHITE)) return false
    const before = value[at - 1] as [number, number] | undefined
    return before === undefined || (x > before[0] && y >= before[1])
  })

function isLook(value: unknown): value is PresetLook {
  if (typeof value !== 'object' || value === null) return false
  const found = value as Record<string, unknown>
  return (
    SLIDER_NAMES.every((name) => isWhole(found[name], SLIDER_RANGE.min, SLIDER_RANGE.max)) &&
    isLevel(found.darkest) &&
    isLevel(found.lightest) &&
    isPoints(found.points) &&
    END_POINTS.every((name) => isWhole(found[name], END_POINT_RANGE.min, END_POINT_RANGE.max))
  )
}

/** A draft of the release before the black and white points has neither: they were off. */
const whole = (value: unknown): unknown =>
  typeof value === 'object' && value !== null ? { black_point: 0, white_point: 0, ...value } : value

export function keep(id: string, { look, from, sent }: Kept): void {
  try {
    sessionStorage.setItem(KEY + id, JSON.stringify({ look, from, sent }))
  } catch {
    // Full, or turned off. An older draft must not come back in place of this one.
    drop(id)
  }
}

/** What was kept for a preset, or null: also when it is nothing this app wrote. */
export function kept(id: string): Kept | null {
  try {
    const found = JSON.parse(sessionStorage.getItem(KEY + id) ?? 'null') as Partial<Kept> | null
    const [look, from] = [whole(found?.look), whole(found?.from)]
    if (!isLook(look) || !isLook(from)) return null
    return isLook(found?.sent) ? { look, from, sent: found.sent } : { look, from }
  } catch {
    return null
  }
}

export function drop(id: string): void {
  try {
    sessionStorage.removeItem(KEY + id)
  } catch {
    // Nothing was kept either.
  }
}

export function dropAll(): void {
  try {
    for (const key of Object.keys(sessionStorage)) {
      if (key.startsWith(KEY) || key.startsWith(OLD_KEY)) sessionStorage.removeItem(key)
    }
  } catch {
    // Nothing was kept either.
  }
}
