/**
 * How many pixels of a picture have each tone, for the graph of a preset's curve
 * (docs/frontend.md §16.2). It is counted here from pictures that the page shows anyway, made
 * very small: a graph 256px wide shows no more.
 */
import type { PresetLook } from '@/api/types'

import { WHITE, isPlain, readAt, table } from './tone'

/** The bars of the histogram, from dark to light. */
export const BINS = 64

/** The red, green, blue and alpha of each pixel, as a canvas gives them. */
export type Pixels = Uint8ClampedArray

export interface Histogram {
  bins: number[]
  /** All pixels, and those that are pure black and pure white. */
  all: number
  black: number
  white: number
}

/** Counts the tones of these pictures, with a look on them. */
export function count(pictures: readonly Pixels[], look: PresetLook | null): Histogram {
  const plain = look === null || isPlain(look)
  const values = plain ? null : table(look)
  const to = Uint8Array.from({ length: WHITE + 1 }, (_, tone) =>
    values === null ? tone : Math.round(readAt(values, tone / WHITE) * WHITE),
  )
  const found: Histogram = { bins: new Array<number>(BINS).fill(0), all: 0, black: 0, white: 0 }
  for (const pixels of pictures) {
    for (let i = 0; i < pixels.length; i += 4) {
      const r = to[pixels[i]!]!
      const g = to[pixels[i + 1]!]!
      const b = to[pixels[i + 2]!]!
      const light = 0.3 * r + 0.59 * g + 0.11 * b
      const bin = Math.floor((light * BINS) / (WHITE + 1))
      found.bins[bin] = found.bins[bin]! + 1
      found.all += 1
      if (r + g + b === 0) found.black += 1
      else if (r + g + b === 3 * WHITE) found.white += 1
    }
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
