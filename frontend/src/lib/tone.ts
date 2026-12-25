/**
 * The curve of a preset's sliders (ADR-0039, which holds the formula). It works on the finished
 * picture's values as the file holds them, each colour by itself, so one table serves all three.
 * The browser draws it as an SVG filter (`ToneFilter.vue`): nothing renders a picture again while
 * a slider moves.
 */
import type { PresetSliders } from '@/api/types'

export type SliderName = keyof PresetSliders

export const SLIDER_NAMES: readonly SliderName[] = ['shadows', 'midtone_contrast', 'highlights']

/** Each slider goes this far to either side of 0. The server refuses more. */
export const SLIDER_RANGE = { min: -100, max: 100, step: 1 } as const

export const ZERO: PresetSliders = Object.freeze({ shadows: 0, midtone_contrast: 0, highlights: 0 })

export const sameSliders = (one: PresetSliders, other: PresetSliders): boolean =>
  SLIDER_NAMES.every((name) => one[name] === other[name])

/** True when they change nothing. "No preset" has none at all. */
export const isZero = (sliders: PresetSliders | null | undefined): boolean =>
  sliders == null || sameSliders(sliders, ZERO)

/** "+20", "−25" with a true minus, "0". */
export const signed = (value: number): string =>
  value > 0 ? `+${value}` : value < 0 ? `−${-value}` : '0'

/** The table's steps: 65 points, so 64 pieces. */
const PIECES = 64
/** Where the shadows and the highlights are lifted or lowered, how widely, and by how much. */
const DARK = 0.24
const LIGHT = 0.78
const WIDTH = 0.12
const LIFT = 0.09
/** The middle greys that contrast spreads, and by how much. */
const FROM = 0.2
const TO = 0.76
const SPREAD = 0.035

/** The curve's height at 65 evenly spaced points, from 0 to 1, never falling. */
export function tone({ shadows, midtone_contrast, highlights }: PresetSliders): number[] {
  const around = (x: number, middle: number): number =>
    LIFT * Math.exp(-(((x - middle) / WIDTH) ** 2) / 2)
  let top = 0
  return Array.from({ length: PIECES + 1 }, (_, at) => {
    const x = at / PIECES
    let y = x + (shadows * around(x, DARK)) / 100 + (highlights * around(x, LIGHT)) / 100
    if (x > FROM && x < TO) {
      y -= (midtone_contrast * SPREAD * Math.sin((2 * Math.PI * (x - FROM)) / (TO - FROM))) / 100
    }
    top = Math.max(top, Math.min(1, Math.max(0, y)))
    return top
  })
}

/** The curve as the filter takes it. Four places are finer than any screen shows. */
export const tableOf = (sliders: PresetSliders): string =>
  tone(sliders)
    .map((y) => y.toFixed(4))
    .join(' ')

/**
 * The filter's name has the values in it, so a move changes the picture's own style and never only
 * the inside of a filter it points at. A test can read from the style which sliders a picture has.
 */
export const filterId = (sliders: PresetSliders): string =>
  `tone-${SLIDER_NAMES.map((name) => String(sliders[name]).replace('-', 'm')).join('-')}`

/** The style of a picture with these sliders. Its page has one ToneFilter with the same values. */
export const toneStyle = (
  sliders: PresetSliders | null | undefined,
): { filter: string } | undefined =>
  sliders == null || isZero(sliders) ? undefined : { filter: `url(#${filterId(sliders)})` }
