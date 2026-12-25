/**
 * Sliders and a curve that are not saved yet, kept for a reload of the page (docs/frontend.md
 * §16.1). They are in the tab's own storage, one entry per preset, and never in another tab. A
 * browser that keeps nothing loses them in a reload, and nothing else changes.
 */
import type { PresetLook } from '@/api/types'
import { LEAST_IN, MOST_IN, MOST_POINTS } from '@/lib/curve'
import { SLIDER_NAMES, SLIDER_RANGE, WHITE } from '@/lib/tone'

/** A look as it stands, and the saved one it started from. */
export interface Kept {
  look: PresetLook
  from: PresetLook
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
    isPoints(found.points)
  )
}

export function keep(id: string, { look, from }: Kept): void {
  try {
    sessionStorage.setItem(KEY + id, JSON.stringify({ look, from }))
  } catch {
    // Full, or turned off. An older draft must not come back in place of this one.
    drop(id)
  }
}

/** What was kept for a preset, or null: also when it is nothing this app wrote. */
export function kept(id: string): Kept | null {
  try {
    const found = JSON.parse(sessionStorage.getItem(KEY + id) ?? 'null') as Partial<Kept> | null
    return isLook(found?.look) && isLook(found.from) ? { look: found.look, from: found.from } : null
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
