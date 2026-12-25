/**
 * What a preset's look does to the tones of a picture: its three sliders (ADR-0039) and after
 * them its curve (ADR-0041). The two records hold the formula. It works on the finished picture's
 * values as the file holds them, each colour by itself, so one table serves all three. The
 * browser draws it as an SVG filter (`ToneFilter.vue`): nothing renders a picture again while a
 * slider or a point moves.
 */
import type { PresetLook, PresetSliders } from '@/api/types'

export type SliderName = keyof PresetSliders

export const SLIDER_NAMES: readonly SliderName[] = ['shadows', 'midtone_contrast', 'highlights']

/** Each slider goes this far to either side of 0. The server refuses more. */
export const SLIDER_RANGE = { min: -100, max: 100, step: 1 } as const

/** The lightest tone. The darkest is 0. */
export const WHITE = 255

/** The look that changes nothing. */
export const NO_LOOK: PresetLook = Object.freeze({
  shadows: 0,
  midtone_contrast: 0,
  highlights: 0,
  darkest: null,
  lightest: null,
  points: [],
})

export const hasCurve = ({ darkest, lightest, points }: PresetLook): boolean =>
  darkest !== null || lightest !== null || points.length > 0

/** Whether two looks have the same points and levels, whatever their sliders. */
export const sameCurve = (one: PresetLook, other: PresetLook): boolean =>
  one.darkest === other.darkest &&
  one.lightest === other.lightest &&
  one.points.length === other.points.length &&
  one.points.every(([x, y], at) => x === other.points[at]![0] && y === other.points[at]![1])

export const sameLook = (one: PresetLook, other: PresetLook): boolean =>
  SLIDER_NAMES.every((name) => one[name] === other[name]) && sameCurve(one, other)

/** True for a look that changes nothing. "No preset" has none at all. */
export const isPlain = (look: PresetLook | null | undefined): boolean =>
  look == null || sameLook(look, NO_LOOK)

/** "+20", "−25" with a true minus, "0". */
export const signed = (value: number): string =>
  value > 0 ? `+${value}` : value < 0 ? `−${-value}` : '0'

/** The sliders' table: 65 values, so 64 pieces. */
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

/** What the sliders do: the tones out at 65 evenly spaced tones in, from 0 to 1, never falling. */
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

/** The whole table: 257 values, so four for each piece of the sliders' one. */
const FINER = 4
const STEPS = PIECES * FINER
/** A point this near an end of what the sliders leave has no room on the curve. */
const EDGE = 0.004

type Knot = readonly [x: number, y: number]

const clip = (y: number): number => Math.min(1, Math.max(0, y))

/** How steep the curve is at its end, from the two pieces there, the outer one first. */
const endSlope = (w0: number, w1: number, d0: number, d1: number): number =>
  d0 === 0 ? 0 : Math.max(0, ((2 * w0 + w1) * d0 - w0 * d1) / (w0 + w1))

/**
 * A monotone cubic through knots that rise from left to right and never fall (Fritsch and
 * Butland): it never overshoots, so tones never change places.
 */
export function through(knots: readonly Knot[]): (x: number) => number {
  const last = knots.length - 1
  const wide = knots.slice(1).map(([x], i) => x - knots[i]![0])
  const steep = knots.slice(1).map(([, y], i) => (y - knots[i]![1]) / wide[i]!)
  const slopes = knots.map((_, i) => {
    if (last === 1) return steep[0]!
    if (i === 0) return endSlope(wide[0]!, wide[1]!, steep[0]!, steep[1]!)
    if (i === last) {
      return endSlope(wide[last - 1]!, wide[last - 2]!, steep[last - 1]!, steep[last - 2]!)
    }
    const [w0, w1, d0, d1] = [wide[i - 1]!, wide[i]!, steep[i - 1]!, steep[i]!]
    if (d0 === 0 || d1 === 0) return 0
    return (3 * (w0 + w1)) / ((2 * w1 + w0) / d0 + (w1 + 2 * w0) / d1)
  })
  return (x) => {
    if (x <= knots[0]![0]) return knots[0]![1]
    if (x >= knots[last]![0]) return knots[last]![1]
    let i = 0
    while (x > knots[i + 1]![0]) i += 1
    const w = wide[i]!
    const t = (x - knots[i]![0]) / w
    const back = 1 - t
    return (
      (1 + 2 * t) * back ** 2 * knots[i]![1] +
      t * back ** 2 * w * slopes[i]! +
      t * t * (3 - 2 * t) * knots[i + 1]![1] -
      t * t * back * w * slopes[i + 1]!
    )
  }
}

/** The look's curve on top of a table, whose ends are the darkest and the lightest tone it gives. */
function lay(under: readonly number[], look: PresetLook): number[] {
  if (!hasCurve(look)) return [...under]
  const from = under[0]!
  const to = under.at(-1)!
  const points = look.points.map(([x, y]): Knot => [x / WHITE, y / WHITE])
  const outs = points.map(([, y]) => y)
  // With no level of its own an end stays as it comes, unless a tone beside it goes past it.
  const lightest = look.lightest === null ? 1 : look.lightest / WHITE
  const low = look.darkest === null ? Math.min(from, ...outs, lightest) : look.darkest / WHITE
  const high = look.lightest === null ? Math.max(to, ...outs, low) : lightest
  const curve = through([
    [from, low],
    ...points.filter(([x]) => x > from + EDGE && x < to - EDGE),
    [to, high],
  ])
  return under.map((y) => clip(curve(y)))
}

/** Reads a table of evenly spaced values at a tone from 0 to 1, with straight lines between. */
export function readAt(table: readonly number[], x: number): number {
  const pieces = table.length - 1
  const at = Math.min(pieces - 1, Math.floor(clip(x) * pieces))
  return table[at]! + (table[at + 1]! - table[at]!) * (x * pieces - at)
}

const evenly = (value: (x: number) => number): number[] =>
  Array.from({ length: STEPS + 1 }, (_, at) => value(at / STEPS))

/**
 * What the whole look does: the sliders first and the curve on top, at 257 evenly spaced tones.
 * The sliders' values have four places, so a look without a curve gives the same picture as the
 * table of 65 values that ADR-0039 has.
 */
export function table(look: PresetLook): number[] {
  const slid = tone(look).map((y) => Number(y.toFixed(4)))
  return lay(
    evenly((x) => readAt(slid, x)),
    look,
  )
}

/** The curve alone, as its graph draws it: what it does to a picture with no slider moved. */
export const curveAlone = (look: PresetLook): number[] =>
  lay(
    evenly((x) => x),
    look,
  )

/** The table as the filter takes it. Six places hold a quarter of the sliders' four exactly. */
export const tableOf = (look: PresetLook): string =>
  table(look)
    .map((y) => y.toFixed(6))
    .join(' ')

/**
 * The filter's name has the values in it, so a move changes the picture's own style and never only
 * the inside of a filter it points at. A test can read from the style which look a picture has:
 * `tone-20-35-m25`, and with a curve `tone-20-35-m25-d30-l240-72_74`.
 */
export const filterId = (look: PresetLook): string =>
  [
    'tone',
    ...SLIDER_NAMES.map((name) => String(look[name]).replace('-', 'm')),
    ...(look.darkest === null ? [] : [`d${look.darkest}`]),
    ...(look.lightest === null ? [] : [`l${look.lightest}`]),
    ...look.points.map((point) => point.join('_')),
  ].join('-')

/** The style of a picture with this look. Its page has one ToneFilter with the same values. */
export const toneStyle = (look: PresetLook | null | undefined): { filter: string } | undefined =>
  look == null || isPlain(look) ? undefined : { filter: `url(#${filterId(look)})` }
