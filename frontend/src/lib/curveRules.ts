/**
 * How the curve in the graph (`components/ToneCurve.vue`) takes a hand's moves. A preset's curve is
 * the whole line. One photo's lies on top of its preset's, so its points stand elsewhere than they
 * are stored, and `photoRules` turns the one into the other (`lib/photoCurve.ts`).
 */
import type { CurvePoint, PresetLook } from '@/api/types'

import { added, moved, spots } from './curve'
import {
  type Placed,
  type Typed,
  bothCurves,
  photoAdded,
  photoMoved,
  photoSpots,
} from './photoCurve'
import { curveAlone } from './tone'

export interface CurveRules {
  /** Where the points and the two ends stand in the graph, from left to right. */
  spots: (look: PresetLook) => CurvePoint[]
  /** A point moved to a place in the graph, as far as it can go. */
  moved: (look: PresetLook, at: number, x: number, y: number) => PresetLook
  /** A new point, at a tone or in the widest gap. Null without room. */
  added: (look: PresetLook, x?: number) => { look: PresetLook; at: number } | null
  /** The line at 257 evenly spaced tones, from 0 to 1. */
  line: (look: PresetLook) => readonly number[]
}

export const PRESET_RULES: CurveRules = { spots, moved, added, line: curveAlone }

/** The tone that a hand gave a point stays its place while the view is open, whatever it rounds to. */
const places = new WeakMap<PresetLook, readonly [stored: number, shown: number]>()

/** The typed tones with the one that a move just gave. */
export function typedWith(typed: Typed, look: PresetLook): Typed {
  const place = places.get(look)
  return place === undefined ? typed : new Map(typed).set(...place)
}

export function photoRules(preset: PresetLook, typed: Typed): CurveRules {
  const kept = (look: PresetLook, { curve, typed: place }: Placed): PresetLook => {
    const now = { ...look, ...curve }
    if (place !== null) places.set(now, place)
    return now
  }
  return {
    spots: (look) => photoSpots(preset, look, typedWith(typed, look)),
    moved: (look, at, x, y) => kept(look, photoMoved(preset, look, typed, at, x, y)),
    added: (look, x) => {
      const made = photoAdded(preset, look, typed, x)
      return made === null ? null : { look: kept(look, made), at: made.at }
    },
    line: (look) => bothCurves(preset, look),
  }
}
