/**
 * How many pixels of a picture have each tone, for the graph of a preset's curve
 * (docs/frontend.md §16.2). The bars are counted from a sample of each picture, for a graph 256px
 * wide shows no more, and what is clipped from all of its pixels (`lib/pictureTones.ts`).
 */
import type { PresetLook } from '@/api/types'

import { clippedIn } from './clipping'
import type { PictureTones } from './pictureTones'
import { type Ends, NO_LOOK, WHITE, painted } from './tone'

/** The bars of the histogram, from dark to light. */
export const BINS = 64

export interface Histogram {
  bins: number[]
  /** All pixels, and those that are clipped to black and to white (`lib/clipping.ts`). */
  all: number
  black: number
  white: number
}

const sum = (counts: Uint32Array, wanted: readonly boolean[]): number =>
  counts.reduce((total, pixels, tone) => (wanted[tone] ? total + pixels : total), 0)

/** Counts the tones of these pictures, with a look on them. Each has its own black and white. */
export const count = (pictures: readonly PictureTones[], look: PresetLook = NO_LOOK): Histogram =>
  countPainted(pictures, (ends) => painted(look, ends))

/** Counts them with any paint: what each of the 256 tones becomes on a photo with these ends. */
export function countPainted(
  pictures: readonly PictureTones[],
  paint: (ends: Ends) => readonly number[],
): Histogram {
  const found: Histogram = { bins: new Array<number>(BINS).fill(0), all: 0, black: 0, white: 0 }
  for (const { ends, sample, all, highest } of pictures) {
    const to = paint(ends)
    for (let i = 0; i < sample.length; i += 3) {
      const light = 0.3 * to[sample[i]!]! + 0.59 * to[sample[i + 1]!]! + 0.11 * to[sample[i + 2]!]!
      const bin = Math.floor((light * BINS) / (WHITE + 1))
      found.bins[bin] = found.bins[bin]! + 1
    }
    // A table never falls. So the highest of a pixel's three tones says both: at the foot all three
    // are there, and at the top one is at least.
    const clipped = clippedIn(to)
    found.all += all
    found.black += sum(highest, clipped.black)
    found.white += sum(highest, clipped.white)
  }
  return found
}

/** The height that fills the graph. Two bars may stand out of it: one flat wall hides no photo. */
export const topOf = ({ bins }: Histogram): number => [...bins].sort((a, b) => b - a)[2] || 1

/**
 * The outline of a histogram in a box of 256 by 256, dark tones at the left. The square root
 * keeps small counts in sight. Closed it is an area, open a line.
 */
export function outline({ bins }: Histogram, top: number, closed: boolean): string {
  const last = bins.length - 1
  const dots = bins.map((pixels, at) => {
    const x = at === 0 ? 0 : at === last ? 256 : ((at + 0.5) * 256) / bins.length
    const y = 256 - Math.min(1, Math.sqrt(pixels / top)) * 236
    return `${x.toFixed(1)} ${y.toFixed(1)}`
  })
  return closed ? `M0 256L${dots.join('L')}L256 256Z` : `M${dots.join('L')}`
}
