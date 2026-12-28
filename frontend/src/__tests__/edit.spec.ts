// What the Edit view reads from one photo's edit (docs/frontend.md §18): the count of what is not
// saved, the file that shows it, where that file lies in the frame, and the words for a crop.
import { describe, expect, it } from 'vitest'

import type { EditDocument, ShotEdit, ShotFile } from '@/api/types'
import {
  NO_EDIT,
  changesBetween,
  editFiles,
  fullSize,
  hasTones,
  isEdited,
  lying,
  ratioWord,
  savedShapeWords,
  shapeOf,
  shapeWords,
  sourceOf,
  stops,
  degrees,
  tidy,
} from '@/lib/edit'
import { WHOLE, cut, frameOf, turned } from '@/lib/shape'

const edit = (some: Partial<EditDocument>): EditDocument => ({ ...NO_EDIT, ...some })
const file = (kind: ShotFile['kind'], format: string, width = 6000, height = 4000): ShotFile => ({
  id: 1,
  path: `a.${format}`,
  name: `a.${format}`,
  kind,
  format,
  size: 1,
  stage: 'inbox',
  sha256: '',
  metadata: {
    capture_time: null,
    utc_offset_minutes: null,
    make: null,
    model: null,
    width,
    height,
    duration_seconds: null,
    codec: null,
    content_identifier: null,
    extra: {},
  },
})
const RAW = file('raw', 'raf')
const JPG = file('rendered', 'jpg')
const PAIR = editFiles([JPG, RAW])
const saved = (document: EditDocument, frame: ShotEdit['frame']): ShotEdit => ({
  version: 'a',
  document,
  reads: 1,
  presets: [],
  presets_off: null,
  preset_missing: false,
  ...(frame === undefined ? {} : { frame }),
})
const CROP = { left: 0.25, top: 0.25, width: 0.5, height: 0.5 }

describe('what is not saved', () => {
  it.each<[string, Partial<EditDocument>, number]>([
    ['nothing', {}, 0],
    ['a preset', { preset: 'Warm evening' }, 1],
    ['three sliders', { exposure: 7, contrast: 1, shadows: -3 }, 3],
    ['both points', { black_point: 0, white_point: 4 }, 2],
    ['the curve, with a point and an end', { points: [[80, 90]], darkest: 10 }, 1],
    ['the crop with its sliders', { crop: CROP, straighten: 5, vertical: 4, horizontal: 1 }, 1],
    ['a ratio alone', { ratio: '4:3' }, 1],
    ['"Free" with no crop, which shows nothing', { ratio: 'free' }, 0],
  ])('counts %s', (_, some, count) => {
    expect(changesBetween(edit(some), NO_EDIT)).toBe(count)
    expect(isEdited(edit(some))).toBe(count > 0)
  })

  it('takes a crop that lies elsewhere, or a point that moved, for a change', () => {
    const one = edit({ crop: CROP, points: [[80, 90]] })
    expect(changesBetween(one, edit({ crop: { ...CROP }, points: [[80, 90]] }))).toBe(0)
    expect(changesBetween(one, edit({ crop: { ...CROP, top: 0.2 }, points: [[80, 91]] }))).toBe(2)
  })

  it('saves no trace of a shape that does nothing', () => {
    expect(tidy(edit({ ratio: 'free', exposure: 2 }))).toEqual(edit({ exposure: 2 }))
    expect(tidy(edit({ ratio: 'free', straighten: 2 })).ratio).toBe('free')
  })

  it('takes a turn for a change, of the shape alone', () => {
    const quarter = edit({ turn: 1 })
    expect(changesBetween(quarter, NO_EDIT)).toBe(1)
    expect(changesBetween(quarter, edit({ turn: 3 }))).toBe(1)
    expect(isEdited(quarter)).toBe(true)
    expect(tidy(edit({ turn: 1, ratio: 'free' }))).toEqual(quarter)
    // A crop that turned with its photo is no second change. One that moved besides is.
    const cropped = edit({ crop: { ...CROP, left: 0.1 }, vertical: 7 })
    const after = { ...cropped, ...turned(shapeOf(cropped)) }
    expect(changesBetween(cropped, after)).toBe(1)
    expect(changesBetween(after, cropped)).toBe(1)
    expect(changesBetween(after, NO_EDIT)).toBe(2)
    expect(changesBetween(cropped, { ...after, straighten: 1 })).toBe(2)
    expect(sourceOf(quarter, PAIR)).toBe('camera')
  })

  it('takes a crop of the whole photo for none on a shot with one file, and only there', () => {
    const whole = edit({ crop: { left: 0, top: 0, width: 1, height: 1 }, ratio: 'free' })
    expect(tidy(whole, true)).toEqual(NO_EDIT)
    expect(tidy(whole)).toEqual(whole)
    const turned = { ...whole, straighten: 2 }
    expect(tidy(turned, true)).toEqual({ ...turned, crop: null })
  })
})

describe('the file that shows an edit (ADR-0043)', () => {
  it('is the JPG for a crop alone, and the RAW for a preset or any tone', () => {
    expect(sourceOf(edit({ crop: CROP, straighten: 4 }), PAIR)).toBe('camera')
    for (const some of [
      { preset: 'Warm evening' },
      { exposure: 1 },
      { black_point: 0 },
      { points: [[80, 90]] },
    ] satisfies Partial<EditDocument>[])
      expect(sourceOf(edit(some), PAIR)).toBe('raw')
    expect(hasTones(edit({ preset: 'Warm evening', crop: CROP }))).toBe(false)
  })

  it('is the only file, whatever is set', () => {
    expect(sourceOf(edit({ exposure: 1 }), editFiles([JPG]))).toBe('camera')
    expect(sourceOf(NO_EDIT, editFiles([RAW]))).toBe('raw')
  })
})

describe('where a file lies in the frame', () => {
  const raw = { width: 6000, height: 4000 }
  const wide = { width: 6000, height: 3375 }

  it('keeps a crop on the same part of the scene when the RAW comes for a JPG cut to 16:9', () => {
    const shape = shapeOf(edit({ crop: { left: 0.2, top: 0.3, width: 0.3, height: 0.3 } }))
    const jpg = lying('camera', raw, wide, null)!
    const later = lying('raw', raw, wide, WHOLE)!
    const [on] = cut(shape, wide, jpg.frame, jpg.place).corners
    const [then] = cut(shape, raw, later.frame, later.place).corners
    // The JPG starts 312.5 pixels down the RAW.
    expect(on[0]).toBeCloseTo(then[0], 0)
    expect(Math.abs(on[1] + 312.5 - then[1])).toBeLessThanOrEqual(1)
    // With the JPG as its own frame it would be elsewhere: that is what a missing size does.
    const alone = lying('camera', null, wide, null)!
    expect(cut(shape, wide, alone.frame, alone.place).corners[0][1]).not.toBeCloseTo(on[1], 0)
  })

  it('takes the picture on show for the frame while nobody knows the RAW’s size', () => {
    expect(lying('camera', null, wide, null)).toEqual({ frame: frameOf(wide), place: WHOLE })
    expect(lying('raw', null, wide, null)).toBeNull()
  })

  it('takes the whole RAW for the frame when the two could not be lined up (call 146)', () => {
    expect(lying('raw', raw, wide, null)).toEqual({ frame: frameOf(raw), place: WHOLE })
  })

  it('turns the sides that exiftool gives as they are stored', () => {
    expect(fullSize(JPG, { width: 400, height: 600 })).toEqual({ width: 4000, height: 6000 })
    expect(fullSize(JPG, null)).toEqual({ width: 6000, height: 4000 })
    expect(fullSize(null, null)).toBeNull()
  })
})

describe('in words', () => {
  it('writes a unit with a sign and one place', () => {
    expect([7, -13, 0, 50].map(stops)).toEqual(['+0.7 EV', '−1.3 EV', '0.0 EV', '+5.0 EV'])
    expect(degrees(26)).toBe('+2.6°')
  })

  it('names a ratio as it lies on the photo', () => {
    expect(ratioWord('4:3', false, false)).toBe('4:3')
    expect(ratioWord('4:3', true, false)).toBe('3:4')
    expect(ratioWord('4:3', false, true)).toBe('3:4')
    expect(ratioWord('4:3', true, true)).toBe('4:3')
    expect(ratioWord('free', true, true)).toBe('Free')
  })

  it('says the ratio, the size and what else was set', () => {
    const size = { width: 6000, height: 4000 }
    const lies = lying('camera', null, size, null)
    expect(shapeWords(shapeOf(NO_EDIT), lies, size)).toEqual([])
    expect(shapeWords(shapeOf(edit({ ratio: '4:3' })), lies, size)).toEqual(['4:3', '5332 × 3999'])
    expect(
      shapeWords(shapeOf(edit({ straighten: 26, vertical: 46, horizontal: -2 })), null, null),
    ).toEqual(['Original', '+2.6°', 'vertical +46', 'horizontal −2'])
    expect(shapeWords(shapeOf(edit({ ratio: '4:3', straighten: -5 })), lies, size)).toEqual([
      '4:3',
      '5272 × 3954',
      '−0.5°',
    ])
    // The size and the ratio are those of the photo as it is seen after the turn.
    expect(shapeWords(shapeOf(edit({ turn: 1 })), lies, size)).toEqual([])
    expect(
      shapeWords(shapeOf(edit({ turn: 3, ratio: '4:3', straighten: -5 })), lies, size),
    ).toEqual(['3:4', '3954 × 5272', '−0.5°'])
  })

  it('knows the size of a saved crop from the shot alone', () => {
    const wide = editFiles([file('rendered', 'jpg', 6000, 3375), RAW])
    const seen = { width: 6000, height: 4000 }
    const crop = edit({ ratio: '1:1' })
    expect(savedShapeWords(saved(crop, seen), wide)).toEqual(['1:1', '3374 × 3374'])
    expect(savedShapeWords(saved(crop, undefined), wide)).toEqual(['1:1', '3374 × 3374'])
    expect(savedShapeWords(saved({ ...crop, exposure: 3 }, seen), wide)).toEqual([
      '1:1',
      '3374 × 3374',
    ])
    expect(savedShapeWords(saved({ ...crop, exposure: 3 }, null), editFiles([RAW]))).toEqual([
      '1:1',
      '4000 × 4000',
    ])
  })

  it('has the size of the file, not of the reduced picture that the frame is once it is there', () => {
    const reduced = { width: 2048, height: 1365 }
    const crop = edit({ ratio: '1:1', exposure: 3 })
    expect(savedShapeWords(saved(crop, reduced), PAIR)).toEqual(['1:1', '4000 × 4000'])
    // Nobody knows the size of a RAW that exiftool could not read, so none is named.
    const unread = file('raw', 'dng')
    unread.metadata.width = unread.metadata.height = null
    expect(savedShapeWords(saved(crop, reduced), editFiles([JPG, unread]))).toEqual(['1:1'])
  })
})
