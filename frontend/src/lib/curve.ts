/**
 * What a hand may do to a preset's curve (docs/frontend.md §16.2), in whole tones from 0 to 255:
 * where its points stand, how far one moves, and where a new one goes. `lib/tone.ts` has the
 * line itself. Nothing here keeps anything: each function gives the look as it would be.
 */
import type { CurvePoint, PresetLook } from '@/api/types'

import { WHITE, curveAlone, readAt } from './tone'

/** Points between the two ends. The server refuses more. */
export const MOST_POINTS = 5
/** The tones in that a point can have. Nearer an end the curve has no room for it. */
export const LEAST_IN = 2
export const MOST_IN = WHITE - 2
/** The least distance between two points from left to right, so that both can be taken. */
export const GAP = 10

/** Every point of the curve from left to right: the dark end, those between, the light end. */
export const spots = ({ darkest, lightest, points }: PresetLook): CurvePoint[] => [
  [0, darkest ?? 0],
  ...points,
  [WHITE, lightest ?? WHITE],
]

export const isEnd = (look: PresetLook, at: number): boolean =>
  at === 0 || at === look.points.length + 1

const between = (value: number, low: number, high: number): number =>
  Math.min(high, Math.max(low, Math.round(value)))

/**
 * One point moved as far as its neighbours let it, so tones never change places. An end moves up
 * and down only, and back at its own tone it has no level any more.
 */
export function moved(look: PresetLook, at: number, x: number, y: number): PresetLook {
  const all = spots(look)
  const [here] = all[at]!
  const out = between(y, all[at - 1]?.[1] ?? 0, all[at + 1]?.[1] ?? WHITE)
  if (at === 0) return { ...look, darkest: out === 0 ? null : out }
  if (at === all.length - 1) return { ...look, lightest: out === WHITE ? null : out }
  // Two points that were saved closer than the gap may stay where they are.
  const low = Math.min(here, all[at - 1]![0] + GAP)
  const high = Math.max(here, all[at + 1]![0] - GAP)
  const points = [...look.points]
  points[at - 1] = [between(x, low, high), out]
  return { ...look, points }
}

/**
 * A new point on the curve: at the tone asked for, or in the middle of the widest gap. Null when
 * there is no room for it. Its own tone stays as it is. The curve bends anew through all points,
 * so beside others it can move the tones between them, by up to 23 of 255.
 */
export function added(look: PresetLook, x?: number): { look: PresetLook; at: number } | null {
  if (look.points.length >= MOST_POINTS) return null
  const all = spots(look)
  const gaps = all.slice(1).map(([right], i) => right - all[i]![0])
  const widest = gaps.indexOf(Math.max(...gaps))
  const tone = Math.round(x ?? all[widest]![0] + gaps[widest]! / 2)
  if (all.some(([other]) => Math.abs(other - tone) < GAP)) return null
  const at = all.filter(([other]) => other < tone).length
  const points = [...look.points]
  points.splice(at - 1, 0, [tone, Math.round(readAt(curveAlone(look), tone / WHITE) * WHITE)])
  return { look: { ...look, points }, at }
}

export const removed = (look: PresetLook, at: number): PresetLook => ({
  ...look,
  points: look.points.filter((_, i) => i !== at - 1),
})

/** The curve as a straight line, with the sliders as they stand. */
export const straight = (look: PresetLook): PresetLook => ({
  ...look,
  darkest: null,
  lightest: null,
  points: [],
})
