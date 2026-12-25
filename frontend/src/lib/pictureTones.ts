/**
 * What the app reads from the pixels of one photo's reduced picture, once (docs/frontend.md §16.3):
 * where its tones end, for the black and white points, a small sample for the histogram, and what
 * it takes to count the clipped pixels of the whole picture under any look.
 */
import { BRIGHTNESS } from './clipping'
import { type Ends, WHITE } from './tone'

/** The red, green, blue and alpha of each pixel, as a canvas gives them. */
export type Pixels = Uint8ClampedArray

export interface PictureTones {
  ends: Ends
  /** Some of the pixels, spread evenly, as red, green and blue. */
  sample: Uint8Array
  /** All pixels, and how many have each tone as the highest and as the lowest of their three. */
  all: number
  highest: Uint32Array
  lowest: Uint32Array
}

/** A photo's darkest and lightest tones are this share of its pixels (ADR-0042). */
const SHARE = 0.001
/** About so many pixels of a row go to the sample. */
const WIDE = 96

/**
 * Where the tones end: the lowest whole tone with 0.1% of the pixels at it or under it, and the
 * highest with 0.1% at it or over it. `count` has the pixels of each tone of brightness.
 */
function endsOf(count: Uint32Array, all: number): Ends {
  const least = all * SHARE
  let dark = 0
  for (let sum = count[0]!; sum < least; sum += count[dark]!) dark += 1
  let light: number = WHITE
  for (let sum = count[WHITE]!; sum < least; sum += count[light]!) light -= 1
  return { dark, light }
}

export function read(pixels: Pixels, width: number): PictureTones {
  const all = pixels.length / 4
  const brightness = new Uint32Array(WHITE + 1)
  const highest = new Uint32Array(WHITE + 1)
  const lowest = new Uint32Array(WHITE + 1)
  const [ofRed, ofGreen, ofBlue] = BRIGHTNESS
  for (let i = 0; i < pixels.length; i += 4) {
    const r = pixels[i]!
    const g = pixels[i + 1]!
    const b = pixels[i + 2]!
    const light = Math.floor(ofRed * r + ofGreen * g + ofBlue * b + 0.5)
    brightness[light] = brightness[light]! + 1
    const high = r > g ? (r > b ? r : b) : g > b ? g : b
    const low = r < g ? (r < b ? r : b) : g < b ? g : b
    highest[high] = highest[high]! + 1
    lowest[low] = lowest[low]! + 1
  }
  // Every pixel of the sample is one of the picture's own. A mean of several would hide a tone.
  const step = Math.max(1, Math.round(width / WIDE))
  const sample: number[] = []
  for (let y = 0; y * width < all; y += step) {
    for (let x = 0; x < width; x += step) {
      const i = (y * width + x) * 4
      sample.push(pixels[i]!, pixels[i + 1]!, pixels[i + 2]!)
    }
  }
  return { ends: endsOf(brightness, all), sample: Uint8Array.from(sample), all, highest, lowest }
}
