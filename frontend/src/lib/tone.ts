/**
 * What a preset's look does to the tones of a picture: its black and white points (ADR-0042),
 * then its three sliders (ADR-0039), then its curve (ADR-0041). The three records hold the
 * formula. It works on the finished picture's values as the file holds them, each colour by
 * itself, so one table serves all three. The black and white points start from the photo's own
 * darkest and lightest tones, so with them each photo has a table of its own. The browser draws
 * it as an SVG filter (`ToneFilter.vue`): nothing renders a picture again while a slider or a
 * point moves. The server has the same formula (`src/image_roll/edit/tones.py`), and one file of
 * cases holds the two together (`__tests__/lookCases.spec.ts`).
 */
import type { PresetEndPoints, PresetLook, PresetSliders } from '@/api/types'

export type SliderName = keyof PresetSliders
export type EndPointName = keyof PresetEndPoints

export const SLIDER_NAMES: readonly SliderName[] = ['shadows', 'midtone_contrast', 'highlights']

/** Each slider goes this far to either side of 0. The server refuses more. */
export const SLIDER_RANGE = { min: -100, max: 100, step: 1 } as const

export const END_POINTS: readonly EndPointName[] = ['black_point', 'white_point']

/** A black or white point goes from 0, where it is off, to all of the way. */
export const END_POINT_RANGE = { min: 0, max: 100, step: 1 } as const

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
  black_point: 0,
  white_point: 0,
})

/** The part of a look, or of an edit, that is its curve. */
export type Curve = Pick<PresetLook, 'darkest' | 'lightest' | 'points'>

export const hasCurve = ({ darkest, lightest, points }: Curve): boolean =>
  darkest !== null || lightest !== null || points.length > 0

export const hasEndPoints = ({ black_point, white_point }: PresetLook): boolean =>
  black_point > 0 || white_point > 0

/** Whether two looks have the same points and levels, whatever their sliders. */
export const sameCurve = (one: PresetLook, other: PresetLook): boolean =>
  one.darkest === other.darkest &&
  one.lightest === other.lightest &&
  one.points.length === other.points.length &&
  one.points.every(([x, y], at) => x === other.points[at]![0] && y === other.points[at]![1])

export const sameLook = (one: PresetLook, other: PresetLook): boolean =>
  SLIDER_NAMES.every((name) => one[name] === other[name]) &&
  END_POINTS.every((name) => one[name] === other[name]) &&
  sameCurve(one, other)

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

/** A curve on top of a table, whose ends are the darkest and the lightest tone it gives. */
export function lay(under: readonly number[], look: Curve): number[] {
  if (!hasCurve(look)) return [...under]
  const from = under[0]!
  const to = under.at(-1)!
  const points = look.points.map(([x, y]): Knot => [x / WHITE, y / WHITE])
  const outs = points.map(([, y]) => y)
  // With no level of its own an end stays as it comes, unless a tone beside it goes past it.
  const lightest = look.lightest === null ? 1 : look.lightest / WHITE
  const low = look.darkest === null ? Math.min(from, ...outs, lightest) : look.darkest / WHITE
  const high = look.lightest === null ? Math.max(to, ...outs, low) : lightest
  // One single tone, as from a preset whose two levels are alike. It is the first knot.
  if (from === to) return under.map(() => clip(low))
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
 * What the sliders and the curve on top of them do, at 257 evenly spaced tones.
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

/** Where a photo's own tones end: the levels of its darkest and its lightest 0.1%, 0 to 255. */
export interface Ends {
  dark: number
  light: number
}

/** What the black and white points do to a photo with these ends. */
export function stretch(look: PresetEndPoints, { dark, light }: Ends): (x: number) => number {
  // In whole numbers, hundredths of a tone, so that "nothing between them" is exact.
  const from = dark * look.black_point
  const to = WHITE * 100 - (WHITE - light) * look.white_point
  // A photo of one single tone, with both points at 100, has nothing to spread.
  return to > from ? (x) => clip((x * WHITE * 100 - from) / (to - from)) : (x) => x
}

/**
 * The whole look on one photo. Without a black or a white point it is `table`, the same for every
 * photo. With one it has a value for each of the 256 tones a picture can hold: the points bend
 * the line anywhere, and 257 even steps would cut that corner. `ends` is null for a photo whose
 * picture is not read: it gets no point.
 */
export function photoTable(look: PresetLook, ends: Ends | null): number[] {
  const under = table(look)
  if (ends === null || !hasEndPoints(look)) return under
  const first = stretch(look, ends)
  return Array.from({ length: WHITE + 1 }, (_, tone) => readAt(under, first(tone / WHITE)))
}

/** What each of the 256 tones becomes, in whole tones. */
export function painted(look: PresetLook, ends: Ends | null): number[] {
  const values = photoTable(look, ends)
  return Array.from({ length: WHITE + 1 }, (_, tone) =>
    Math.round(readAt(values, tone / WHITE) * WHITE),
  )
}

/**
 * The table as the filter takes it. Six places hold a quarter of the sliders' four exactly.
 *
 * A browser cuts a painted tone down to a whole one: 30 of 255 is 0.117647 here, and 29 on
 * screen. A photo's own table has a value for each tone, so it says whole tones, a hair over, and
 * the picture has the tones that are counted. The shared table stays as it was before the points.
 */
export function tableOf(look: PresetLook, ends: Ends | null = null): string {
  const own = ends !== null && hasEndPoints(look)
  const values = own
    ? painted(look, ends).map((tone) => Math.min(1, tone / WHITE + 1e-6))
    : table(look)
  return values.map((y) => y.toFixed(6)).join(' ')
}

/**
 * The filter's name has the values in it, so a move changes the picture's own style and never only
 * the inside of a filter it points at. A test can read from the style which look a picture has:
 * `tone-20-35-m25`, and with a curve `tone-20-35-m25-d30-l240-72_74`. With a black or a white
 * point it has them and the photo's own ends too: `tone-0-0-0-b40-w5-e87_240`. Photos with the
 * same ends share a filter.
 */
export const filterId = (look: PresetLook, ends: Ends | null = null): string =>
  [
    'tone',
    ...SLIDER_NAMES.map((name) => String(look[name]).replace('-', 'm')),
    ...(look.darkest === null ? [] : [`d${look.darkest}`]),
    ...(look.lightest === null ? [] : [`l${look.lightest}`]),
    ...look.points.map((point) => point.join('_')),
    ...(ends === null || !hasEndPoints(look)
      ? []
      : [`b${look.black_point}`, `w${look.white_point}`, `e${ends.dark}_${ends.light}`]),
  ].join('-')

/** Whether the look changes a photo with these ends. */
export const changes = (look: PresetLook, ends: Ends | null): boolean =>
  !isPlain(ends === null ? { ...look, black_point: 0, white_point: 0 } : look)

/** The filter that shows a photo's clipped tones in its place (`lib/clipping.ts`). */
export const clippingId = (look: PresetLook, ends: Ends | null = null): string =>
  `clipping-${filterId(look, ends)}`

/**
 * The style of a picture with this look, of a photo with these ends. Its page has a ToneFilter
 * with the same values. `clipping` shows the clipped tones in place of the photo.
 */
export function toneStyle(
  look: PresetLook | null | undefined,
  ends: Ends | null = null,
  clipping = false,
): { filter: string } | undefined {
  if (look == null) return undefined
  if (clipping) return { filter: `url(#${clippingId(look, ends)})` }
  return changes(look, ends) ? { filter: `url(#${filterId(look, ends)})` } : undefined
}
