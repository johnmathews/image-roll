/**
 * Which tones a look clips, for the line under the curve and for the grey picture that shows them
 * (docs/frontend.md §16.3, ADR-0042). A pixel is clipped to white when any of its red, green and
 * blue stands at the highest tone the look can give: that colour has no detail left. It is clipped
 * to black only when all three stand at the lowest, for a strong colour often has one at 0. What
 * the finished picture had clipped already counts too: nobody can tell the two apart.
 */
import type { PresetLook } from '@/api/types'

import { type Ends, WHITE, painted } from './tone'

/** The two greys that every tone that is not clipped lies between, 3:1 from black and white. */
export const GREYS = { dark: 100, light: 140 } as const
/** How much of the brightness each colour has. */
export const BRIGHTNESS = [0.2126, 0.7152, 0.0722] as const

/** Which of the 256 tones of a channel are clipped, in their order. */
export interface Clipped {
  black: boolean[]
  white: boolean[]
}

/** Whether each tone ends at the lowest or at the highest one that a look gives. */
export const clippedTones = (look: PresetLook, ends: Ends | null): Clipped =>
  clippedIn(painted(look, ends))

/** The same from what each of the 256 tones becomes, in whole tones that never fall. */
export function clippedIn(tones: readonly number[]): Clipped {
  const low = tones[0]!
  const high = tones[WHITE]!
  return {
    black: tones.map((tone) => tone === low),
    // A look that makes one tone of all of them has no white of its own.
    white: tones.map((tone) => tone === high && high !== low),
  }
}

const matrix = (weights: readonly number[], plus: number): string => {
  const row = [...weights, 0, plus].join(' ')
  return `${row} ${row} ${row} 0 0 0 1 0`
}
const share = (GREYS.light - GREYS.dark) / WHITE

/** The filter's colour matrices: the grey, and "one colour at least". */
export const MATRICES = {
  grey: matrix(
    BRIGHTNESS.map((weight) => weight * share),
    GREYS.dark / WHITE,
  ),
  any: matrix([1, 1, 1], 0),
} as const

/** The two tables of the filter: 1 where a tone is not clipped to black, and 1 where it is white. */
export function clippingTables(
  look: PresetLook,
  ends: Ends | null,
): { kept: string; white: string } {
  const { black, white } = clippedTones(look, ends)
  return {
    kept: black.map((is) => (is ? 0 : 1)).join(' '),
    white: white.map((is) => (is ? 1 : 0)).join(' '),
  }
}
