// The server cuts a photo to its shape with the maths of `lib/shape.ts`, written again in Python
// (`src/image_roll/edit/shape.py`). This spec makes the cases that hold the two together, from the
// TypeScript, and tests/edit/test_shape.py reads the same file (docs/edit.md §1.8).
//
// It fails when `lib/shape.ts` gives other values than the file has. After a wanted change of both,
// `npx vitest run src/__tests__/shapeCases.spec.ts --update` writes the file again.
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

import { expect, it } from 'vitest'

import { NO_SHAPE, type Rect, type Shape, type Size, WHOLE, cut, frameOf } from '@/lib/shape'

const FILE = join(
  dirname(fileURLToPath(import.meta.url)),
  '../../../tests/fixtures/shape-cases.json',
)

const size = (width: number, height: number): Size => ({ width, height })
const LYING = size(7728, 5152)
const UPRIGHT = size(5152, 7728)
const PHONE = size(4032, 3024)
const WIDE = size(12000, 2500)
const ODD = size(1601, 1067)

const rect = (left: number, top: number, width: number, height: number): Rect => ({
  left,
  top,
  width,
  height,
})
const CORNER = rect(0, 0, 0.4, 0.4)
const ASIDE = rect(0.512345, 0.1, 0.456789, 0.654321)
const FREE = { ratio: 'free', beyond_camera: true } as const
const FAR = rect(0.6, 0.55, 0.4, 0.45)

type Case = [name: string, file: Size, shape: Partial<Shape>, camera?: Size, place?: Rect | 'jpg']

const CASES: Case[] = [
  ['nothing changed', LYING, {}],
  ['nothing changed, odd sides', ODD, {}],
  ['a crop alone', LYING, { crop: ASIDE }],
  ['a crop alone, odd sides', ODD, { crop: ASIDE, ratio: 'free' }],
  ['a square', LYING, { ratio: '1:1' }],
  ['16:9 of a lying photo', LYING, { ratio: '16:9' }],
  ['16:9 of an upright photo', UPRIGHT, { ratio: '16:9' }],
  ['4:3, turned', PHONE, { ratio: '4:3', ratio_turned: true }],
  ['the photo’s own, turned', LYING, { ratio_turned: true }],
  ['free and not drawn', LYING, { ratio: 'free', straighten: 20 }],
  ['a tenth of a degree', LYING, { straighten: 1 }],
  ['one degree', LYING, { straighten: 10 }],
  ['three degrees back', LYING, { straighten: -30 }],
  ['the furthest turn', LYING, { straighten: 150 }],
  ['the furthest turn, upright', UPRIGHT, { straighten: -150 }],
  ['the furthest turn, very wide', WIDE, { straighten: 150 }],
  ['a turn and 3:2 of a phone’s photo', PHONE, { straighten: -42, ratio: '3:2' }],
  ['a turn and a crop with room', LYING, { straighten: 25, crop: rect(0.3, 0.3, 0.4, 0.4) }],
  ['a turn and a crop in the corner', LYING, { straighten: 25, crop: CORNER }],
  ['a turn and a crop in the far corner', UPRIGHT, { straighten: -80, crop: FAR }],
  ['one step of vertical', LYING, { vertical: 1 }],
  ['vertical', LYING, { vertical: 46 }],
  ['vertical, upright', UPRIGHT, { vertical: 46 }],
  ['vertical back', LYING, { vertical: -100 }],
  ['the furthest vertical', LYING, { vertical: 100 }],
  ['horizontal', PHONE, { horizontal: 37 }],
  ['the furthest horizontal', LYING, { horizontal: 100 }],
  ['a square with horizontal', LYING, { horizontal: -60, ratio: '1:1' }],
  ['vertical and horizontal', LYING, { vertical: 40, horizontal: -30 }],
  ['the furthest of both', LYING, { vertical: 100, horizontal: 100 }],
  ['all three', LYING, { straighten: 26, vertical: 46, horizontal: -12 }],
  ['all three and a crop', ODD, { straighten: -26, vertical: 46, horizontal: 12, crop: ASIDE }],
  ['the furthest of everything', LYING, { straighten: 150, vertical: 100, horizontal: -100 }],
  [
    'the furthest of everything, upright',
    UPRIGHT,
    { straighten: -150, vertical: -100, horizontal: 100, ratio: '16:9' },
  ],
  [
    'the furthest of everything, a small crop',
    WIDE,
    { straighten: 150, vertical: -100, horizontal: -100, crop: rect(0.92, 0, 0.08, 0.08) },
  ],
  // A shot with a RAW, whose JPG the camera cropped. The third size is the JPG's.
  ['a 16:9 JPG, nothing changed', LYING, {}, size(7728, 4344), 'jpg'],
  ['its RAW, nothing changed', LYING, {}, size(7728, 4344)],
  ['a 16:9 JPG, turned', LYING, { straighten: 17 }, size(7728, 4344), 'jpg'],
  ['its RAW, turned', LYING, { straighten: 17 }, size(7728, 4344)],
  [
    'a crop larger than the JPG',
    LYING,
    { crop: rect(0.1, 0, 0.8, 1), beyond_camera: true },
    size(7728, 4344),
    'jpg',
  ],
  [
    'the same on the RAW',
    LYING,
    { crop: rect(0.1, 0, 0.8, 1), beyond_camera: true },
    size(7728, 4344),
  ],
  ['a square JPG at half size', UPRIGHT, { vertical: 30 }, size(2576, 2576), 'jpg'],
  ['its RAW', UPRIGHT, { vertical: 30 }, size(2576, 2576)],
  [
    'a crop of the whole JPG, turned',
    LYING,
    { straighten: 30, crop: rect(0, 0.078416, 1, 0.843168) },
    size(7728, 4344),
    'jpg',
  ],
  [
    'the same on its RAW',
    LYING,
    { straighten: 30, crop: rect(0, 0.078416, 1, 0.843168) },
    size(7728, 4344),
  ],
  [
    'a free crop past the JPG’s edge',
    LYING,
    { straighten: 12, ...FREE, crop: rect(0.1, 0.05, 0.6, 0.7) },
    size(7728, 4344),
    'jpg',
  ],
  [
    'its RAW, turned with it',
    LYING,
    { straighten: 12, ...FREE, crop: rect(0.1, 0.05, 0.6, 0.7) },
    size(7728, 4344),
  ],
  [
    'the same, not drawn beyond the JPG',
    LYING,
    { straighten: 12, ratio: 'free', crop: rect(0.1, 0.05, 0.6, 0.7) },
    size(7728, 4344),
  ],
  [
    'another ratio of a crop inside the JPG',
    LYING,
    { straighten: 40, crop: rect(0.1, 0.08, 0.5, 0.8), ratio: '3:2', ratio_turned: true },
    size(7728, 4344),
  ],
  [
    'another ratio of a crop beyond the JPG',
    LYING,
    { crop: rect(0.1, 0, 0.6, 1), ratio: '1:1', beyond_camera: true },
    size(7728, 4344),
  ],
  [
    'a crop past the side of a square JPG',
    LYING,
    { straighten: 60, crop: rect(0.6, 0.3, 0.3, 0.2), ratio: 'free' },
    size(5152, 5152),
  ],
  ['a crop beside the JPG', LYING, { ...FREE, crop: rect(0, 0, 1, 0.1) }, size(7728, 4344), 'jpg'],
  ['a drawn crop, upright', LYING, { crop: ASIDE, ratio: '4:3', ratio_turned: true }],
  ['a free crop, swapped', ODD, { crop: ASIDE, ratio: 'free', ratio_turned: true }],
  ['less than a pixel', ODD, { crop: rect(0.9999, 0.9995, 0.0001, 0.0002), ratio: '1:1' }],
  [
    'a RAW that lies a little aside',
    LYING,
    { straighten: -8, crop: ASIDE },
    size(4416, 2944),
    rect(-0.0011, 0.0004, 1.0016, 1.0016),
  ],
  ['the same with a crop alone', LYING, {}, LYING, rect(-0.0011, 0.0004, 1.0016, 1.0016)],
  // Quarter turns (ADR-0053).
  ['a quarter', LYING, { turn: 1 }],
  ['two quarters, odd sides', ODD, { turn: 2 }],
  ['three quarters of an upright photo', UPRIGHT, { turn: 3 }],
  ['a quarter and a crop, odd sides', ODD, { turn: 1, crop: ASIDE, ratio: 'free' }],
  ['a quarter and 16:9', LYING, { turn: 1, ratio: '16:9' }],
  ['three quarters and 4:3, turned', PHONE, { turn: 3, ratio: '4:3', ratio_turned: true }],
  ['a quarter of a square photo in 3:2', size(3000, 3000), { turn: 1, ratio: '3:2' }],
  ['a quarter and a vertical', LYING, { turn: 1, vertical: 46 }],
  [
    'two quarters, all three and a crop',
    ODD,
    { turn: 2, straighten: -26, vertical: 46, horizontal: 12, crop: ASIDE },
  ],
  [
    'three quarters and the furthest of everything',
    UPRIGHT,
    { turn: 3, straighten: -150, vertical: -100, horizontal: 100, ratio: '16:9' },
  ],
  [
    'a 16:9 JPG and a quarter',
    LYING,
    { turn: 1, straighten: 17, vertical: 30, crop: ASIDE, ratio: '4:3' },
    size(7728, 4344),
    'jpg',
  ],
  [
    'its RAW and a quarter',
    LYING,
    { turn: 1, straighten: 17, vertical: 30, crop: ASIDE, ratio: '4:3' },
    size(7728, 4344),
  ],
  [
    'a RAW that lies a little aside, three quarters',
    LYING,
    { turn: 3, straighten: -8, crop: ASIDE },
    size(4416, 2944),
    rect(-0.0011, 0.0004, 1.0016, 1.0016),
  ],
]

const rounded = (value: number): number => Number(value.toFixed(4)) + 0

function written(): string {
  const cases = CASES.map(([name, raw, more, camera = raw, at = WHOLE]) => {
    const frame = frameOf(raw, camera)
    const [file, place] = at === 'jpg' ? [camera, frame.camera] : [raw, at]
    const { width, height, corners } = cut({ ...NO_SHAPE, ...more }, file, frame, place)
    return JSON.stringify({
      name,
      // Without the fields that say nothing.
      shape: more,
      raw: [raw.width, raw.height],
      camera: [camera.width, camera.height],
      file: at === 'jpg' ? 'camera' : 'raw',
      place: at === 'jpg' ? null : place,
      size: [width, height],
      corners: corners.map((corner) => corner.map(rounded)),
    })
  })
  return `{
  "made_by": "npx vitest run src/__tests__/shapeCases.spec.ts --update, in frontend/ (docs/edit.md, section 1.8)",
  "cases": [
    ${cases.join(',\n    ')}
  ]
}
`
}

it('gives the corners that the server is held to', async () => {
  await expect(written()).toMatchFileSnapshot(FILE)
})
