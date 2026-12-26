/**
 * The curve of one photo, which lies on top of its preset's (components/ToneCurve/README.md, "One
 * photo's curve"). A point is stored by the tone after the preset's curve, for that is where it
 * acts, and the graph shows it at the tone before. So here the two become one another.
 */
import type { CurvePoint, EditDocument, PresetLook } from '@/api/types'

import { GAP, LEAST_IN, MOST_IN, MOST_POINTS } from './curve'
import { type Curve, WHITE, curveAlone, lay, readAt } from './tone'

/** A whole tone, with a half going up. */
const wholeTone = (y: number): number => Math.floor(y * WHITE + 0.5)

/** What the preset's curve makes of each of the 256 tones. */
export const presetTones = (preset: PresetLook): number[] => {
  const curve = curveAlone(preset)
  return Array.from({ length: WHITE + 1 }, (_, tone) => readAt(curve, tone / WHITE) * WHITE)
}

/** The preset's curve and the photo's on top of it, as the graph draws it. */
export const bothCurves = (preset: PresetLook, own: Curve): number[] => lay(curveAlone(preset), own)

/** The stored tone of a point that stands at `x` in the graph. */
export const storedAt = (preset: PresetLook, x: number): number =>
  wholeTone(readAt(curveAlone(preset), x / WHITE))

/**
 * Where a stored tone stands in the graph: the tone that the preset's curve brings nearest to it.
 * Of several equally near, as where that curve is flat, it is the middle one, the lower of two.
 */
export function shownAt(preset: PresetLook, stored: number): number {
  const far = presetTones(preset).map((tone) => Math.abs(tone - stored))
  const least = Math.min(...far)
  const near = far.flatMap((distance, tone) => (distance - least < 1e-9 ? [tone] : []))
  return near[Math.floor((near.length - 1) / 2)]!
}

/** Whether the preset's curve gives a tone at all. A point on another one has nothing to act on. */
export function givesTone(preset: PresetLook, stored: number): boolean {
  const curve = curveAlone(preset)
  return stored >= wholeTone(curve[0]!) && stored <= wholeTone(curve.at(-1)!)
}

/** Where a hand put a point, by its stored tone, while the view is open. */
export type Typed = ReadonlyMap<number, number>

/** The points and the two ends from left to right, where they stand in the graph. */
export function photoSpots(preset: PresetLook, own: Curve, typed: Typed = new Map()): CurvePoint[] {
  const both = bothCurves(preset, own)
  return [
    [0, wholeTone(both[0]!)],
    ...own.points.map(([stored, out]): CurvePoint => {
      const kept = typed.get(stored)
      const holds = kept !== undefined && storedAt(preset, kept) === stored
      return [holds ? kept : shownAt(preset, stored), out]
    }),
    [WHITE, wholeTone(both.at(-1)!)],
  ]
}

const between = (value: number, low: number, high: number): number =>
  Math.min(high, Math.max(low, Math.round(value)))

/** The curve as it would be, and where in the graph the point of the hand stands. */
export interface Placed {
  curve: Curve
  /** The point's stored tone and the tone it stands at. Null for an end. */
  typed: readonly [stored: number, shown: number] | null
}

const curveOf = ({ darkest, lightest, points }: Curve): Curve => ({ darkest, lightest, points })

/**
 * The nearest tone to `x` where the point may stand: 10 from its neighbours as shown, from 2 to 253
 * as stored, and higher than the point before and lower than the one after. Null when no tone is.
 */
function nearestRoom(
  preset: PresetLook,
  x: number,
  [low, high]: readonly [number, number],
  [above, below]: readonly [number, number],
): number | null {
  const tones = presetTones(preset).map((tone) => Math.floor(tone + 0.5))
  const wanted = between(x, low, high)
  for (let off = 0; off <= WHITE; off += 1)
    for (const tone of [wanted - off, wanted + off]) {
      if (tone < low || tone > high) continue
      const stored = tones[tone]!
      if (stored >= LEAST_IN && stored <= MOST_IN && stored > above && stored < below) return tone
    }
  return null
}

/**
 * One point moved to `x` and `y` in the graph, as far as its neighbours let it. An end moves up and
 * down only. One that comes back to where the preset has it is the preset's again.
 */
export function photoMoved(
  preset: PresetLook,
  own: Curve,
  typed: Typed,
  at: number,
  x: number,
  y: number,
): Placed {
  const all = photoSpots(preset, own, typed)
  const last = all.length - 1
  const out = between(y, all[at - 1]?.[1] ?? 0, all[at + 1]?.[1] ?? WHITE)
  if (at === 0 || at === last) {
    const name = at === 0 ? 'darkest' : 'lightest'
    const free = photoSpots(preset, { ...curveOf(own), [name]: null })
    const itself = free[at]![1] === out
    return { curve: { ...curveOf(own), [name]: itself ? null : out }, typed: null }
  }
  const [here] = all[at]!
  const [stored] = own.points[at - 1]!
  // Two points that were stored closer than the gap may stay where they are.
  const low = Math.min(here, all[at - 1]![0] + GAP)
  const high = Math.max(here, all[at + 1]![0] - GAP)
  const above = own.points[at - 2]?.[0] ?? -1
  const below = own.points[at]?.[0] ?? WHITE + 1
  const shown =
    Math.round(x) === here ? here : (nearestRoom(preset, x, [low, high], [above, below]) ?? here)
  const kept = shown === here ? stored : storedAt(preset, shown)
  const points = [...own.points]
  points[at - 1] = [kept, out]
  return { curve: { ...curveOf(own), points }, typed: [kept, shown] }
}

/** A new point on the curve: at the tone asked for, or in the middle of the widest gap. */
export function photoAdded(
  preset: PresetLook,
  own: Curve,
  typed: Typed,
  x?: number,
): (Placed & { at: number }) | null {
  if (own.points.length >= MOST_POINTS) return null
  const all = photoSpots(preset, own, typed)
  const gaps = all.slice(1).map(([right], i) => right - all[i]![0])
  const widest = gaps.indexOf(Math.max(...gaps))
  const tone = Math.round(x ?? all[widest]![0] + gaps[widest]! / 2)
  if (all.some(([other]) => Math.abs(other - tone) < GAP)) return null
  const at = all.filter(([other]) => other < tone).length
  const stored = storedAt(preset, tone)
  if (stored < LEAST_IN || stored > MOST_IN) return null
  if (stored <= (own.points[at - 2]?.[0] ?? -1)) return null
  if (stored >= (own.points[at - 1]?.[0] ?? WHITE + 1)) return null
  const out = wholeTone(readAt(bothCurves(preset, own), tone / WHITE))
  const points = [...own.points]
  points.splice(at - 1, 0, [stored, out])
  return { curve: { ...curveOf(own), points }, at, typed: [stored, tone] }
}

/** The photo's own part of the curve in a document. */
export const ownCurve = ({ darkest, lightest, points }: EditDocument): Curve => ({
  darkest,
  lightest,
  points,
})
