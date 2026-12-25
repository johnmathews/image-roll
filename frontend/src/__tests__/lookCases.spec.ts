// The server puts a preset's look on a render with the formula of `lib/tone.ts`, written again in
// Python (`src/image_roll/edit/tones.py`). This spec makes the cases that hold the two together,
// from the TypeScript, and tests/edit/test_tones.py reads the same file (docs/presets.md §7.6).
//
// It fails when `lib/tone.ts` or `lib/pictureTones.ts` gives other values than the file has.
// `npm run look-cases` writes the file again after a wanted change of both formulas.
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

import { expect, it } from 'vitest'

import type { PresetLook } from '@/api/types'
import { read } from '@/lib/pictureTones'
import { type Ends, NO_LOOK, WHITE, photoTable, readAt } from '@/lib/tone'

const FILE = join(
  dirname(fileURLToPath(import.meta.url)),
  '../../../tests/fixtures/look-cases.json',
)

const FOG: Ends = { dark: 87, light: 200 }
const CLEAR: Ends = { dark: 3, light: 251 }
const FULL: Ends = { dark: 0, light: WHITE }
const CARD: Ends = { dark: 118, light: 118 }

const SLID: Partial<PresetLook> = { shadows: 20, midtone_contrast: 35, highlights: -25 }
const CURVED: Partial<PresetLook> = {
  darkest: 10,
  lightest: 240,
  points: [
    [72, 74],
    [180, 190],
  ],
}
const POINTED: Partial<PresetLook> = { black_point: 40, white_point: 15 }
const FURTHEST: Partial<PresetLook> = {
  shadows: 100,
  midtone_contrast: 100,
  highlights: 100,
  darkest: 0,
  lightest: WHITE,
  points: [
    [2, 0],
    [60, 0],
    [61, 128],
    [200, 128],
    [253, 255],
  ],
  black_point: 100,
  white_point: 100,
}

const LOOKS: [name: string, look: Partial<PresetLook>, ends: Ends | null][] = [
  ['none', {}, null],
  ['none, with ends', {}, FOG],
  ['shadows', { shadows: 60 }, null],
  ['midtone contrast', { midtone_contrast: -70 }, null],
  ['highlights', { highlights: 45 }, null],
  ['the three sliders', SLID, null],
  ['the sliders up', { shadows: 100, midtone_contrast: 100, highlights: 100 }, null],
  ['the sliders down', { shadows: -100, midtone_contrast: -100, highlights: -100 }, null],
  ['the darkest tone', { darkest: 30 }, null],
  ['the lightest tone', { lightest: 225 }, null],
  ['one point', { points: [[96, 140]] }, null],
  ['the curve', CURVED, null],
  ['a curve of one tone', { darkest: 90, lightest: 90 }, null],
  ['the sliders and the curve', { ...SLID, ...CURVED }, null],
  // A point has no room within 0.004 of what the sliders leave. These lie 0.00396 and 0.00406
  // from the dark end, and 0.00399 and 0.00409 from the light one.
  ['a point just too near the dark end', { shadows: 64, points: [[3, 40]] }, null],
  ['a point just clear of the dark end', { shadows: 63, points: [[3, 40]] }, null],
  ['a point just too near the light end', { highlights: -70, points: [[251, 200]] }, null],
  ['a point just clear of the light end', { highlights: -69, points: [[251, 200]] }, null],
  ['a point between the light end and white', { highlights: -100, points: [[250, 200]] }, null],
  // It has no room, and its tone out still moves the end.
  ['a point with no room, out at black', { shadows: 100, points: [[3, 0]] }, null],
  ['a point with no room, out at white', { highlights: -100, points: [[253, 255]] }, null],
  ['the lightest tone under the dark end', { shadows: 100, lightest: 0 }, null],
  ['the darkest tone over the light end', { highlights: -100, darkest: WHITE }, null],
  ['a point out under what the sliders leave', { shadows: 100, points: [[60, 0]] }, null],
  ['a point out over what the sliders leave', { highlights: -100, points: [[200, 255]] }, null],
  ['the black point', { black_point: 40 }, FOG],
  ['the white point', { white_point: 70 }, FOG],
  ['both points, fog', { black_point: 100, white_point: 100 }, FOG],
  ['both points, a photo from black to white', { black_point: 100, white_point: 100 }, FULL],
  ['both points, no ends', { ...SLID, black_point: 100, white_point: 100 }, null],
  ['both points, a grey card', { black_point: 100, white_point: 100 }, CARD],
  ['nearly both points, a grey card', { black_point: 100, white_point: 99 }, CARD],
  ['a faded black', { darkest: 30, black_point: 100 }, FOG],
  ['all together, fog', { ...SLID, ...CURVED, ...POINTED }, FOG],
  ['all together, a clear photo', { ...SLID, ...CURVED, ...POINTED }, CLEAR],
  ['all together, no ends', { ...SLID, ...CURVED, ...POINTED }, null],
  ['the furthest of everything', FURTHEST, FOG],
]

/** Every eighth tone, and those near the two ends, where the points and the edges act. */
const TONES = [
  ...new Set([0, 1, 2, 3, 4, ...Array.from({ length: 31 }, (_, i) => 8 * (i + 1)), 251, 253, 254]),
  WHITE,
].sort((a, b) => a - b)

type Run = [times: number, red: number, green: number, blue: number]
const PICTURES: [name: string, runs: Run[]][] = [
  ['one pixel', [[1, 10, 200, 90]]],
  ['a grey card', [[1000, 118, 118, 118]]],
  [
    'one pixel alone at each end, of two that count',
    [
      [1, 3, 3, 3],
      [1, 20, 20, 20],
      [1996, 100, 100, 100],
      [1, 230, 230, 230],
      [1, 250, 250, 250],
    ],
  ],
  // 9 of 10,000 are too few, and 10 are enough.
  [
    'one pixel more makes 0.1%',
    [
      [9, 3, 3, 3],
      [1, 20, 20, 20],
      [9980, 100, 100, 100],
      [1, 230, 230, 230],
      [9, 250, 250, 250],
    ],
  ],
  // Brightness 16.504 goes up to 17, and 25.495 down to 25.
  ['a brightness just over a half', [[1, 0, 15, 80]]],
  ['a brightness just under a half', [[1, 0, 20, 155]]],
  [
    'exactly 0.1% at each end',
    [
      [2, 3, 3, 3],
      [1996, 100, 100, 100],
      [2, 250, 250, 250],
    ],
  ],
  [
    'the three colours',
    [
      [1, 255, 0, 0],
      [1, 0, 255, 0],
      [1, 0, 0, 255],
    ],
  ],
]

const list = (lines: unknown[]): string =>
  `[\n${lines.map((line) => `    ${JSON.stringify(line)}`).join(',\n')}\n  ]`

function written(): string {
  const looks = LOOKS.map(([name, more, ends]) => {
    const look: PresetLook = { ...NO_LOOK, ...more }
    const values = photoTable(look, ends)
    // As many places as the filter's table has.
    const out = TONES.map((tone) => Number(readAt(values, tone / WHITE).toFixed(6)))
    return { name, look, ends, out }
  })
  const pictures = PICTURES.map(([name, runs]) => {
    const pixels = runs.flatMap(([times, ...colour]) =>
      Array.from({ length: times }, () => [...colour, 255]).flat(),
    )
    return { name, runs, ends: read(Uint8ClampedArray.from(pixels), pixels.length / 4).ends }
  })
  return `{
  "made_by": "npm run look-cases, in frontend/ (docs/presets.md, section 7.6)",
  "tones": ${JSON.stringify(TONES)},
  "looks": ${list(looks)},
  "pictures": ${list(pictures)}
}
`
}

it('gives the values that the server is held to', async () => {
  await expect(written()).toMatchFileSnapshot(FILE)
})
