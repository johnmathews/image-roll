// The curve of one photo on top of its preset's (components/ToneCurve/README.md, "One photo's
// curve"): what is stored is the tone after the preset's curve, and what is shown the one before.
import { describe, expect, it } from 'vitest'

import type { PresetLook } from '@/api/types'
import {
  bothCurves,
  givesTone,
  photoAdded,
  photoMoved,
  photoSpots,
  presetTones,
  shownAt,
  storedAt,
} from '@/lib/photoCurve'
import { type Curve, NO_LOOK, WHITE } from '@/lib/tone'

const WARM: PresetLook = { ...NO_LOOK, points: [[72, 89]] }
const FLAT: PresetLook = { ...NO_LOOK, darkest: 100, lightest: 100 }
const NONE: Curve = { darkest: null, lightest: null, points: [] }
const NOBODY = new Map<number, number>()

describe('a point’s two tones', () => {
  it('stores the tone that the preset’s curve gives, and shows the one before it', () => {
    expect(storedAt(WARM, 72)).toBe(89)
    expect(shownAt(WARM, 89)).toBe(72)
    expect(photoSpots(WARM, { ...NONE, points: [[89, 74]] }, NOBODY)[1]).toEqual([72, 74])
  })

  it('has the two alike with no preset', () => {
    for (const tone of [2, 80, 200, 253]) {
      expect(storedAt(NO_LOOK, tone)).toBe(tone)
      expect(shownAt(NO_LOOK, tone)).toBe(tone)
    }
  })

  it('takes the middle where the curve is flat, the lower of two', () => {
    expect(shownAt(FLAT, 100)).toBe(127)
    const low: PresetLook = {
      ...NO_LOOK,
      points: [
        [60, 100],
        [101, 100],
      ],
    }
    const tones = presetTones(low)
    const same = tones.flatMap((tone, at) => (Math.abs(tone - 100) < 1e-9 ? [at] : []))
    expect(shownAt(low, 100)).toBe(same[Math.floor((same.length - 1) / 2)])
  })

  it('keeps the number that a hand typed while another one means the same', () => {
    expect(photoSpots(FLAT, { ...NONE, points: [[100, 74]] }, new Map([[100, 30]]))[1]![0]).toBe(30)
    // With another preset the same number means something else, so it is worked out anew.
    expect(photoSpots(WARM, { ...NONE, points: [[100, 74]] }, new Map([[100, 30]]))[1]![0]).toBe(
      shownAt(WARM, 100),
    )
  })

  it('knows a tone that the preset never gives', () => {
    expect(givesTone({ ...NO_LOOK, darkest: 30 }, 20)).toBe(false)
    expect(givesTone({ ...NO_LOOK, darkest: 30 }, 30)).toBe(true)
    expect(shownAt({ ...NO_LOOK, darkest: 30 }, 20)).toBe(0)
  })
})

describe('the ends', () => {
  it('are the preset’s until a hand moves them, and again when it puts them back', () => {
    const lifted: PresetLook = { ...NO_LOOK, darkest: 30 }
    expect(photoSpots(lifted, NONE, NOBODY)[0]).toEqual([0, 30])
    const up = photoMoved(lifted, NONE, NOBODY, 0, 0, 50).curve
    expect(up.darkest).toBe(50)
    expect(photoMoved(lifted, up, NOBODY, 0, 0, 30).curve.darkest).toBeNull()
    expect(photoMoved(lifted, up, NOBODY, 0, 0, 0).curve.darkest).toBe(0)
  })
})

describe('a hand', () => {
  it('adds a point on the line, which stays as it is there', () => {
    const made = photoAdded(WARM, NONE, NOBODY, 72)!
    expect(made).toMatchObject({ at: 1, typed: [89, 72] })
    expect(made.curve.points).toEqual([[89, 89]])
    expect(bothCurves(WARM, made.curve)[72]! * WHITE).toBeCloseTo(
      bothCurves(WARM, NONE)[72]! * WHITE,
      0,
    )
  })

  it('stops a point 10 from its neighbours in the graph', () => {
    const own: Curve = {
      ...NONE,
      points: [
        [60, 60],
        [120, 120],
      ],
    }
    const { curve } = photoMoved(NO_LOOK, own, NOBODY, 1, 200, 60)
    expect(curve.points[0]).toEqual([110, 60])
    expect(photoMoved(NO_LOOK, own, NOBODY, 2, 0, 0).curve.points[1]).toEqual([70, 60])
  })

  it('keeps stored tones in rise where the preset’s curve is flat', () => {
    const flat: PresetLook = {
      ...NO_LOOK,
      points: [
        [60, 100],
        [160, 100],
      ],
    }
    const own: Curve = {
      ...NONE,
      points: [
        [100, 90],
        [180, 180],
      ],
    }
    const { curve } = photoMoved(flat, own, NOBODY, 2, 70, 180)
    expect(curve.points[1]![0]).toBeGreaterThan(100)
    // A second point on the flat part has no tone of its own, so there is no room for one.
    expect(photoAdded(flat, { ...NONE, points: [[100, 90]] }, NOBODY, 80)).toBeNull()
  })

  it('leaves a point alone that only goes up and down', () => {
    const own: Curve = { ...NONE, points: [[89, 74]] }
    expect(photoMoved(WARM, own, NOBODY, 1, 72, 80).curve.points).toEqual([[89, 80]])
  })

  it('has no room for a sixth point or one beside another', () => {
    const five: Curve = {
      ...NONE,
      points: [
        [40, 40],
        [80, 80],
        [120, 120],
        [160, 160],
        [200, 200],
      ],
    }
    expect(photoAdded(NO_LOOK, five, NOBODY)).toBeNull()
    expect(photoAdded(NO_LOOK, { ...NONE, points: [[80, 80]] }, NOBODY, 85)).toBeNull()
  })
})
