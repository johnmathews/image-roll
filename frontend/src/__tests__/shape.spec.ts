// The maths of a crop, a turn and a perspective, and what a hand does to a crop. That the server
// has the same maths is for shapeCases.spec.ts.
import { describe, expect, it } from 'vitest'

import { HANDLES, dragged, moved, swapped, withRatio } from '@/lib/crop'
import {
  type Frame,
  type Matrix,
  NO_SHAPE,
  type Point,
  type Rect,
  type Shape,
  WHOLE,
  cssMatrix,
  cut,
  frameOf,
  halfOf,
  isUpright,
  put,
  proportion,
  room,
  shown,
  turned,
  turnedFrame,
  turnedRect,
  wanted,
} from '@/lib/shape'

const LYING = frameOf({ width: 7728, height: 5152 })
const UPRIGHT = frameOf({ width: 5152, height: 7728 })
/** A RAW with the 16:9 picture that the camera cut from it. */
const CUT = frameOf({ width: 7728, height: 5152 }, { width: 7728, height: 4344 })

const shape = (more: Partial<Shape>): Shape => ({ ...NO_SHAPE, ...more })
const rect = (left: number, top: number, width: number, height: number): Rect => ({
  left,
  top,
  width,
  height,
})

/** How far the crop reaches past the photo or the frame, in pixels of the frame. */
function past(crop: Rect, of: Shape, frame: Frame, place = WHOLE): number {
  const [halfX, halfY] = halfOf(frame)
  const half = Math.sqrt(frame.width ** 2 + frame.height ** 2) / 2
  let most = -Infinity
  for (const [a, b, c] of room(of, frame, place))
    for (const x of [crop.left, crop.left + crop.width])
      for (const y of [crop.top, crop.top + crop.height])
        most = Math.max(most, a * (2 * x - 1) * halfX + b * (2 * y - 1) * halfY - c)
  return most * half
}

const near = (one: Rect, other: Rect, digits = 5): void => {
  for (const key of ['left', 'top', 'width', 'height'] as const)
    expect(one[key], key).toBeCloseTo(other[key], digits)
}

/** Numbers that look random and are the same on each run. */
function numbers(seed: number): () => number {
  let state = seed
  return () => {
    state = (state * 48271) % 2147483647
    return state / 2147483647
  }
}

describe('a crop with no empty corner', () => {
  it('is the asked one where that has none', () => {
    const crop = rect(0.3, 0.3, 0.4, 0.4)
    expect(shown(shape({ crop, straighten: 25 }), LYING, WHOLE)).toBe(crop)
  })

  it('costs 5% of a 3:2 photo at 1° and 14% at 3°', () => {
    for (const [straighten, left] of [
      [10, 0.95],
      [30, 0.86],
    ] as const) {
      const { width, height } = cut(shape({ straighten }), LYING)
      expect((width * height) / (7728 * 5152)).toBeCloseTo(left, 2)
    }
  })

  it('comes back at its old size when the photo is turned back', () => {
    const crop = rect(0, 0, 0.5, 0.5)
    const turned = shown(shape({ crop, straighten: 80 }), LYING, WHOLE)
    expect(turned.width).toBeLessThan(0.5)
    expect(turned.width / turned.height).toBeCloseTo(1, 9)
    expect(shown(shape({ crop }), LYING, WHOLE)).toEqual(crop)
  })

  it('never jumps: one step of a slider moves an edge by 3% of the frame at most', () => {
    const next = numbers(7)
    const whole = (most: number): number => Math.round((2 * next() - 1) * most)
    for (let round = 0; round < 300; round++) {
      const [width, height] = [0.1 + 0.9 * next(), 0.1 + 0.9 * next()]
      const crop = rect(next() * (1 - width), next() * (1 - height), width, height)
      const from = shape({
        crop: next() < 0.3 ? null : crop,
        ratio: next() < 0.5 ? '1:1' : 'original',
        straighten: whole(149),
        vertical: whole(99),
        horizontal: whole(99),
      })
      for (const name of ['straighten', 'vertical', 'horizontal'] as const) {
        const [one, other] = [
          shown(from, LYING, WHOLE),
          shown({ ...from, [name]: from[name] + 1 }, LYING, WHOLE),
        ]
        expect(Math.abs(one.left - other.left)).toBeLessThan(0.03)
        expect(Math.abs(one.top - other.top)).toBeLessThan(0.03)
        expect(Math.abs(one.width - other.width)).toBeLessThan(0.03)
      }
    }
  })
})

describe('a quarter turn', () => {
  const next = numbers(29)
  const whole = (most: number): number => Math.round((2 * next() - 1) * most) + 0
  const share = (most: number): number => Math.floor(next() * most * 1e6)
  /** A shape as the server keeps it: a crop has 6 decimals. */
  const any = (): Shape => {
    const [left, top, right, bottom] = [share(0.45), share(0.45), share(0.45), share(0.45)]
    const [width, height] = [1e6 - left - right, 1e6 - top - bottom]
    return shape({
      turn: Math.floor(next() * 4),
      straighten: whole(150),
      vertical: whole(100),
      horizontal: whole(100),
      crop: next() < 0.2 ? null : rect(left / 1e6, top / 1e6, width / 1e6, height / 1e6),
      ratio: (['free', 'original', '3:2', '1:1', '16:9'] as const)[Math.floor(next() * 5)],
      ratio_turned: next() < 0.5,
    })
  }

  it('turns the crop, and makes a lean of one side one of the next', () => {
    const from = shape({ straighten: 12, vertical: 40, horizontal: -30, ratio: '3:2' })
    expect(turned({ ...from, crop: rect(0.1, 0.2, 0.5, 0.3) })).toEqual({
      ...from,
      turn: 1,
      vertical: 30,
      horizontal: 40,
      crop: rect(0.5, 0.1, 0.3, 0.5),
    })
    // `toEqual` tells -0 from 0, and JSON doesn't.
    expect(turned(NO_SHAPE)).toEqual(shape({ turn: 1 }))
  })

  it('gives the same shape again after four, and goes back', () => {
    for (let round = 0; round < 500; round++) {
      const from = any()
      expect(turned(turned(turned(turned(from))))).toEqual(from)
      expect(turned(from, 3)).toEqual(turned(turned(turned(from))))
      expect(turned(turned(from), -1)).toEqual(from)
    }
  })

  it('gives the same pixels turned, on a RAW and on its JPG', () => {
    const jpg = [{ width: 7728, height: 4344 }, CUT.camera] as const
    for (const [size, place] of [[LYING, WHOLE], jpg] as const) {
      for (let round = 0; round < 100; round++) {
        const from = any()
        const [before, after] = [cut(from, size, CUT, place), cut(turned(from), size, CUT, place)]
        expect([after.width, after.height]).toEqual([before.height, before.width])
        const [topLeft, topRight, bottomRight, bottomLeft] = before.corners
        for (const [i, wants] of [bottomLeft, topLeft, topRight, bottomRight].entries())
          for (const axis of [0, 1] as const)
            expect(after.corners[i]![axis]).toBeCloseTo(wants![axis], 6)
      }
    }
  })

  it('has the crop on screen where the cut is', () => {
    for (let round = 0; round < 100; round++) {
      const from = any()
      const seen = shown(from, turnedFrame(CUT, from.turn), WHOLE)
      near(seen, turnedRect(shown(turned(from, -from.turn), CUT, WHOLE), from.turn), 7)
    }
  })

  it('makes a lying photo an upright one, and a square one too', () => {
    const square = frameOf({ width: 3000, height: 3000 })
    for (const frame of [LYING, square])
      expect([0, 1, 2, 3].map((n) => isUpright(turnedFrame(frame, n), n))).toEqual([
        false,
        true,
        false,
        true,
      ])
    expect(isUpright(turnedFrame(UPRIGHT, 1), 1)).toBe(false)
  })
})

describe('a ratio', () => {
  it('lies as the photo does, and the other way when turned', () => {
    expect(proportion(shape({ ratio: '16:9' }), LYING)).toBeCloseTo(16 / 9)
    expect(proportion(shape({ ratio: '16:9' }), UPRIGHT)).toBeCloseTo(9 / 16)
    expect(proportion(shape({ ratio: '3:2', ratio_turned: true }), UPRIGHT)).toBeCloseTo(3 / 2)
    expect(proportion(shape({ ratio_turned: true }), LYING)).toBeCloseTo(2 / 3)
    expect(proportion(shape({ ratio: 'free', crop: rect(0, 0, 1, 1) }), LYING)).toBeNull()
  })

  it('means the camera’s own picture with “Original”', () => {
    expect(proportion(NO_SHAPE, CUT)).toBeCloseTo(7728 / 4344)
    expect(wanted(NO_SHAPE, CUT)).toEqual(CUT.camera)
  })

  it('keeps an undrawn crop the largest through all of them', () => {
    let now = NO_SHAPE
    for (const ratio of ['1:1', '16:9', '4:3', 'original'] as const)
      now = withRatio(now, LYING, ratio)
    expect(now).toEqual(NO_SHAPE)
    expect(withRatio(NO_SHAPE, LYING, 'free')).toEqual(shape({ ratio: 'free' }))
  })

  it('keeps a drawn crop about as large, and centred where it was', () => {
    const from = shape({ crop: rect(0.3, 0.4, 0.3, 0.3) })
    const crop = wanted(withRatio(from, LYING, '1:1'), LYING)
    expect(crop.width * 7728).toBeCloseTo(crop.height * 5152, 6)
    expect(crop.width * crop.height).toBeCloseTo(0.09, 9)
    expect(crop.left + crop.width / 2).toBeCloseTo(0.45, 9)
    expect(crop.top + crop.height / 2).toBeCloseTo(0.55, 9)
  })

  it('moves a crop at the edge inward where the new one has no room', () => {
    const crop = wanted(shape({ crop: rect(0, 0, 0.2, 0.9), ratio: '16:9' }), LYING)
    expect(crop.left).toBe(0)
    expect(past(crop, NO_SHAPE, LYING)).toBeLessThan(0.01)
  })

  it('makes a crop smaller where its area has no room in the new ratio', () => {
    near(wanted(shape({ crop: rect(0, 0, 1, 1), ratio: '1:1' }), LYING), rect(1 / 6, 0, 2 / 3, 1))
  })

  it('stays inside the camera’s edge, unless the crop was drawn past it', () => {
    const inside = wanted(shape({ crop: CUT.camera, ratio: '4:3' }), CUT)
    expect(inside.height).toBeCloseTo(CUT.camera.height, 9)
    const drawn = { crop: rect(0.05, 0, 0.9, 1), beyond_camera: true }
    const outside = wanted(shape({ ...drawn, ratio: '4:3' }), CUT)
    expect(outside.height).toBe(1)
  })

  it('stays as it is on screen when it becomes free', () => {
    const square = shape({ ratio: '1:1' })
    const free = withRatio(square, LYING, 'free')
    expect(free.ratio).toBe('free')
    expect(withRatio(free, LYING, 'free')).toEqual(free)
    near(free.crop!, wanted(square, LYING))
  })

  it('swaps its sides', () => {
    const from = shape({ ratio: '3:2', crop: rect(0.2, 0.2, 0.4, 0.4) })
    const turned = wanted(swapped(from), LYING)
    expect((turned.width * 7728) / (turned.height * 5152)).toBeCloseTo(2 / 3, 9)
    expect(turned.width * turned.height).toBeCloseTo(0.16, 9)
    near(wanted(swapped({ ...from, ratio: 'free' }), LYING), turned)
    expect(wanted(swapped(shape({ ratio: 'free' })), LYING).height).toBe(1)
    const square = shape({ ratio: '1:1' })
    expect(swapped(square)).toBe(square)
  })

  it('gives back what was there when its sides are swapped twice', () => {
    for (const ratio of ['free', 'original', '3:2', '4:3', '16:9'] as const)
      for (const crop of [null, rect(0, 0, 1, 1), rect(0, 0, 1, 0.84375), rect(0.7, 0, 0.3, 1)]) {
        const from = withRatio(shape({ crop }), LYING, ratio)
        const back = swapped(swapped(from))
        expect(back).toEqual(from)
        expect(shown(back, LYING, WHOLE)).toEqual(shown(from, LYING, WHOLE))
      }
  })

  it('gives back what was there after a walk through the others', () => {
    for (const crop of [rect(0, 0, 1, 1), rect(0.1, 0.7, 0.9, 0.3), rect(0.7, 0, 0.3, 0.3)])
      for (const ratio_turned of [false, true]) {
        const from = shape({ crop, ratio: '3:2', ratio_turned })
        let now = from
        for (const ratio of ['1:1', '16:9', 'original', '4:3', '3:2'] as const)
          now = withRatio(now, LYING, ratio)
        expect(now).toEqual(from)
      }
  })

  it('takes the crop on screen as the drawn one when a hand moves it', () => {
    for (const ratio of ['free', '3:2'] as const) {
      const turned = swapped(shape({ ratio, crop: rect(0, 0, 1, 1) }))
      const from = shown(turned, LYING, WHOLE)
      const next = moved(turned, LYING, [0.1, 0], WHOLE)
      near(shown(next, LYING, WHOLE), rect(from.left + 0.1, 0, from.width, 1))
      const smaller = dragged(turned, LYING, 's', [0, -0.5], WHOLE)
      expect(shown(smaller, LYING, WHOLE).height).toBeCloseTo(0.5, 5)
    }
  })
})

describe('the whole pixels of a crop', () => {
  it('have equal sides in 1:1, and the nearest size of the other ratios', () => {
    const next = numbers(11)
    for (let round = 0; round < 2000; round++) {
      const file = {
        width: 200 + Math.floor(next() * 4000),
        height: 200 + Math.floor(next() * 3000),
      }
      const [width, height] = [0.1 + 0.9 * next(), 0.1 + 0.9 * next()]
      const now = shape({
        straighten: round % 2 === 0 ? 0 : Math.round(300 * next() - 150),
        ratio: (['1:1', '3:2', '4:3', '16:9'] as const)[round % 4]!,
        ratio_turned: next() < 0.5,
        crop:
          next() < 0.2 ? null : rect(next() * (1 - width), next() * (1 - height), width, height),
      })
      const result = cut(now, file)
      const asked = proportion(now, frameOf(file))!
      if (now.ratio === '1:1') expect(result.width).toBe(result.height)
      // One side is the other times the ratio, to the nearest whole pixel.
      const [long, short] =
        asked >= 1 ? [result.width, result.height] : [result.height, result.width]
      const longer = Math.max(asked, 1 / asked)
      expect(
        Math.min(Math.abs(long - short * longer), Math.abs(short - long / longer)),
      ).toBeLessThanOrEqual(0.5 + 1e-9)
      // No larger than the crop, and less than two pixels of its short side smaller.
      const crop = shown(now, frameOf(file), WHOLE)
      const room = asked >= 1 ? crop.height * file.height : crop.width * file.width
      expect(short).toBeLessThanOrEqual(room + 0.01)
      expect(short).toBeGreaterThan(room - 3)
    }
  })

  it('are one at least, inside the photo', () => {
    const file = { width: 200, height: 113 }
    for (const crop of [rect(0.999, 0.999, 0.001, 0.001), rect(0, 0, 1e-6, 1e-6)])
      for (const ratio of ['free', '1:1'] as const) {
        const result = cut(shape({ crop, ratio }), file)
        expect([result.width, result.height]).toEqual([1, 1])
        const [x, y] = result.corners[2]
        expect(x).toBeLessThanOrEqual(file.width)
        expect(y).toBeLessThanOrEqual(file.height)
      }
  })
})

describe('a RAW that holds more than its JPG', () => {
  const both = (now: Shape): [Rect, Rect] => [shown(now, CUT, CUT.camera), shown(now, CUT, WHOLE)]

  it('shows what the JPG shows, for each crop inside the JPG’s edge', () => {
    const next = numbers(5)
    const { left, top, width, height } = CUT.camera
    for (let round = 0; round < 300; round++) {
      const [across, down] = round === 0 ? [1, 1] : [0.1 + 0.9 * next(), 0.1 + 0.9 * next()]
      const crop = rect(
        left + next() * (1 - across) * width,
        top + next() * (1 - down) * height,
        across * width,
        down * height,
      )
      const [jpg, raw] = both(
        shape({
          crop,
          straighten: round === 0 ? 30 : Math.round(300 * next() - 150),
          vertical: Math.round(200 * next() - 100),
          ratio: (['free', 'original', '1:1'] as const)[round % 3]!,
        }),
      )
      near(raw, jpg, 9)
    }
  })

  it('has its own room for a crop drawn beyond the JPG, which cuts it', () => {
    const beyond_camera = true
    const [jpg, raw] = both(shape({ crop: rect(0.1, 0, 0.8, 1), ratio: 'free', beyond_camera }))
    near(raw, rect(0.1, 0, 0.8, 1))
    near(jpg, rect(0.1, CUT.camera.top, 0.8, CUT.camera.height))
    // A ratio is kept, so there the crop gets smaller.
    const [square] = both(shape({ crop: rect(0.2, 0, 2 / 3, 1), ratio: '1:1', beyond_camera }))
    expect(square.width / square.height).toBeCloseTo(2 / 3, 9)
    expect(square.height).toBeCloseTo(CUT.camera.height, 5)
  })

  it('stays in the frame where the RAW reaches past it', () => {
    const raw = rect(-0.05, -0.05, 1.1, 1.1)
    const crop = rect(0.04, 0, 0.96, 0.1)
    const now = shape({
      straighten: -83,
      vertical: 74,
      horizontal: 92,
      ratio: 'free',
      crop,
      beyond_camera: true,
    })
    const { left, width } = shown(now, CUT, raw)
    expect(left + width).toBeLessThan(1 + 1e-9)
  })

  /** A crop anywhere in the frame, turned by up to 15°, as a hand on the RAW leaves it. */
  function drawnOnRaw(next: () => number, more: Partial<Shape> = {}): Shape {
    const [width, height] = [0.15 + 0.6 * next(), 0.15 + 0.6 * next()]
    return shape({
      straighten: Math.round(300 * next() - 150),
      ratio: 'free',
      crop: rect(next() * (1 - width), next() * (1 - height), width, height),
      beyond_camera: next() < 0.5,
      ...more,
    })
  }

  it('has each dragged edge where the hand is, outwards and inwards', () => {
    const next = numbers(21)
    let [followed, beyond] = [0, 0]
    for (let round = 0; round < 3000; round++) {
      const now = drawnOnRaw(next)
      const from = shown(now, CUT, WHOLE)
      const handle = HANDLES[round % 8]!
      const [dx, dy] = [0.3 * next() - 0.15, 0.3 * next() - 0.15]
      const [west, north] = [handle.includes('w') ? dx : 0, handle.includes('n') ? dy : 0]
      const target = rect(
        from.left + west,
        from.top + north,
        from.width - west + (handle.includes('e') ? dx : 0),
        from.height - north + (handle.includes('s') ? dy : 0),
      )
      // Only the edge of the RAW and the shortest side stop a hand.
      if (Math.min(target.width, target.height) < 0.08 || past(target, now, CUT) > 0) continue
      const after = dragged(now, CUT, handle, [dx, dy], WHOLE)
      near(shown(after, CUT, WHOLE), target)
      followed += 1
      beyond += Number(after.beyond_camera)
    }
    expect(followed).toBeGreaterThan(1000)
    expect(beyond).toBeGreaterThan(300)
    expect(followed - beyond).toBeGreaterThan(300)
  })

  it('follows a hand in a ratio at a steady speed, from a crop that touches the edge', () => {
    const next = numbers(25)
    const step = 0.002
    for (let round = 0; round < 60; round++) {
      const now = drawnOnRaw(next, { ratio: (['1:1', 'original'] as const)[round % 2]! })
      const handle = (['nw', 'ne', 'se', 'sw'] as const)[round % 4]!
      const [x, y] = [handle.includes('w') ? -step : step, handle.includes('n') ? -step : step]
      let before = shown(now, CUT, WHOLE)
      for (let count = 0; count < 100; count++) {
        const by: Point = [count * x, count * y]
        const after = shown(dragged(now, CUT, handle, by, WHOLE), CUT, WHOLE)
        expect(Math.abs(after.width - before.width)).toBeLessThan(6 * step)
        expect(Math.abs(after.height - before.height)).toBeLessThan(6 * step)
        before = after
      }
    }
  })

  it('has a moved crop where the hand is', () => {
    const next = numbers(22)
    for (let round = 0; round < 1000; round++) {
      const now = drawnOnRaw(next)
      const from = shown(now, CUT, WHOLE)
      const by: Point = [0.3 * next() - 0.15, 0.3 * next() - 0.15]
      const target = { ...from, left: from.left + by[0], top: from.top + by[1] }
      if (past(target, now, CUT) > 0) continue
      near(shown(moved(now, CUT, by, WHOLE), CUT, WHOLE), target)
    }
  })

  it('knows a crop as beyond the JPG’s picture only while it is', () => {
    const next = numbers(23)
    for (let round = 0; round < 1000; round++) {
      const now = drawnOnRaw(next, { vertical: Math.round(100 * next() - 50) })
      const by: Point = [0.4 * next() - 0.2, 0.4 * next() - 0.2]
      const handle = HANDLES[round % 8]!
      for (const after of [moved(now, CUT, by, WHOLE), dragged(now, CUT, handle, by, WHOLE)]) {
        const over = past(after.crop!, after, CUT, CUT.camera)
        if (Math.abs(over) > 0.05) expect(after.beyond_camera).toBe(over > 0)
      }
      // The JPG has nothing beyond itself, and what a hand sees there is what it draws.
      const seen = shown(now, CUT, CUT.camera)
      for (const after of [
        moved(now, CUT, by, CUT.camera),
        dragged(now, CUT, handle, by, CUT.camera),
      ]) {
        expect(after.beyond_camera).toBe(false)
        const [jpg, raw] = both(after)
        near(jpg, after.crop!)
        near(raw, jpg)
      }
      near(moved(now, CUT, [0, 0], CUT.camera).crop!, seen)
    }
  })

  it('is never beyond the picture of a shot with one file', () => {
    const next = numbers(24)
    for (let round = 0; round < 500; round++) {
      const now = drawnOnRaw(next, { beyond_camera: false })
      const by: Point = [2 * next() - 1, 2 * next() - 1]
      expect(moved(now, LYING, by, WHOLE).beyond_camera).toBe(false)
      expect(dragged(now, LYING, HANDLES[round % 8]!, by, WHOLE).beyond_camera).toBe(false)
    }
  })

  it('keeps a crop beyond the JPG so through ratios and swaps', () => {
    const now = shape({ crop: rect(0.1, 0, 0.8, 1), ratio: '3:2', beyond_camera: true })
    expect(withRatio(now, CUT, '1:1').beyond_camera).toBe(true)
    expect(withRatio(now, CUT, 'free').beyond_camera).toBe(true)
    expect(swapped(now).beyond_camera).toBe(true)
    // Nobody has drawn one here, so there is none beyond.
    expect(withRatio(shape({ ratio: '1:1' }), CUT, 'free').beyond_camera).toBe(false)
  })

  it('reaches the RAW’s own edge', () => {
    const now = shape({ ratio: 'free', crop: rect(0.3, 0.3, 0.4, 0.4) })
    near(dragged(now, CUT, 'n', [0, -0.9], WHOLE).crop!, rect(0.3, 0, 0.4, 0.7))
    near(dragged(now, CUT, 'n', [0, -0.9], CUT.camera).crop!, {
      ...rect(0.3, CUT.camera.top, 0.4, 0.7 - CUT.camera.top),
    })
    near(moved(now, CUT, [0, -0.9], WHOLE).crop!, rect(0.3, 0, 0.4, 0.4))
  })
})

describe('moving a crop', () => {
  it('keeps its size, and stops at the edge', () => {
    const from = rect(0.2, 0.2, 0.5, 0.5)
    near(moved(shape({ crop: from }), LYING, [0.1, 0.05], WHOLE).crop!, rect(0.3, 0.25, 0.5, 0.5))
    near(moved(shape({ crop: from }), LYING, [2, 0.05], WHOLE).crop!, rect(0.5, 0.25, 0.5, 0.5))
  })

  it('slides along the edge of a turned photo', () => {
    const turned = shape({ straighten: 100, crop: rect(0.4, 0.4, 0.2, 0.2) })
    const { crop } = moved(turned, LYING, [0, -0.9], WHOLE)
    expect(crop!.top).toBeLessThan(0.1)
    expect(crop!.width).toBeCloseTo(0.2, 5)
    expect(past(crop!, turned, LYING)).toBeLessThan(0.01)
  })
})

describe('dragging a handle', () => {
  const from = rect(0.3, 0.3, 0.4, 0.4)

  it('moves the free sides it names and holds the others', () => {
    const free = shape({ ratio: 'free', crop: from })
    near(dragged(free, LYING, 'w', [-0.1, 0.5], WHOLE).crop!, rect(0.2, 0.3, 0.5, 0.4))
    near(dragged(free, LYING, 'se', [0.1, 0.2], WHOLE).crop!, rect(0.3, 0.3, 0.5, 0.6))
    near(dragged(free, LYING, 'n', [0.5, 0.1], WHOLE).crop!, rect(0.3, 0.4, 0.4, 0.3))
  })

  it('follows the hand on one side when the other has met the edge', () => {
    const free = shape({ ratio: 'free', crop: from })
    near(dragged(free, LYING, 'ne', [0.2, -0.9], WHOLE).crop!, rect(0.3, 0, 0.6, 0.7))
  })

  it('holds the corner across in a ratio, and the middle of the side across', () => {
    near(
      dragged(shape({ crop: from }), LYING, 'nw', [-0.1, -0.1], WHOLE).crop!,
      rect(0.2, 0.2, 0.5, 0.5),
    )
    near(
      dragged(shape({ crop: from }), LYING, 'e', [0.1, 0], WHOLE).crop!,
      rect(0.3, 0.25, 0.5, 0.5),
    )
    near(
      dragged(shape({ crop: from }), LYING, 's', [0, 0.1], WHOLE).crop!,
      rect(0.25, 0.3, 0.5, 0.5),
    )
  })

  it('stops before a side gets too short, and keeps the ratio there', () => {
    for (const ratio of ['free', 'original', '1:1', '16:9'] as const)
      for (const handle of HANDLES) {
        const start = shown(withRatio(shape({ crop: from }), LYING, ratio), LYING, WHOLE)
        const by: Point = [handle.includes('w') ? 5 : -5, handle.includes('n') ? 5 : -5]
        const { crop } = dragged(shape({ ratio, crop: start }), LYING, handle, by, WHOLE)
        const shortest = Math.min(crop!.width, crop!.height)
        expect(shortest).toBeGreaterThan(0.08 - 1e-5)
        expect(shortest).toBeLessThan(0.08 + 1e-5)
        if (ratio !== 'free')
          expect(crop!.width / crop!.height).toBeCloseTo(start.width / start.height, 3)
      }
  })

  it('leaves no empty corner, whatever is dragged where', () => {
    const next = numbers(3)
    const within = (most: number): number => Math.round((2 * next() - 1) * most)
    for (let round = 0; round < 400; round++) {
      const jpg = next() < 0.3
      const [frame, place] = jpg ? [CUT, CUT.camera] : [next() < 0.5 ? LYING : UPRIGHT, WHOLE]
      const now = shape({
        straighten: within(150),
        vertical: within(100),
        horizontal: within(100),
        ratio: (['free', 'original', '1:1', '16:9'] as const)[Math.floor(next() * 4)]!,
      })
      const by: Point = [2 * next() - 1, 2 * next() - 1]
      const handle = HANDLES[Math.floor(next() * 8)]!
      const after = [dragged(now, frame, handle, by, place), moved(now, frame, by, place)]
      for (const { crop } of after) {
        expect(past(crop!, now, frame, place)).toBeLessThan(0.02)
        expect(crop!.left + crop!.width).toBeLessThanOrEqual(1 + 1e-9)
        expect(crop!.top + crop!.height).toBeLessThanOrEqual(1 + 1e-9)
      }
    }
  })
})

describe('the CSS transform', () => {
  const read = (css: string): Matrix => {
    const m = css
      .slice('matrix3d('.length, -1)
      .split(',')
      .map((value) => Number(value))
    return [m[0]!, m[4]!, m[12]!, m[1]!, m[5]!, m[13]!, m[3]!, m[7]!, m[15]!]
  }

  it('changes nothing without a shape', () => {
    const css = cssMatrix(NO_SHAPE, LYING, WHOLE, { width: 900, height: 600 })
    read(css).forEach((value, at) => expect(value).toBeCloseTo(at % 4 === 0 ? 1 : 0, 9))
  })

  it('lays the file after its quarter turns, and so has the same crop at the same place', () => {
    // The canvas has the turned file, and CSS does the rest.
    const from = shape({ straighten: 26, vertical: 46, horizontal: -12 })
    for (const turn of [1, 2, 3]) {
      const [frame, place] = [turnedFrame(CUT, turn), turnedRect(CUT.camera, turn)]
      const on = { width: frame.width / 10, height: frame.height / 10 }
      const here = cssMatrix({ ...from, turn }, frame, place, on)
      expect(here).toBe(cssMatrix(from, frame, place, on))
    }
  })

  it('puts the part of the photo that the server cuts under the crop', () => {
    const now = shape({ straighten: 26, vertical: 46, horizontal: -12, crop: rect(0, 0, 0.7, 0.7) })
    const on = { width: 900, height: 600 }
    for (const [file, place] of [
      [{ width: 7728, height: 5152 }, WHOLE],
      [{ width: 7728, height: 4344 }, CUT.camera],
    ] as const) {
      const matrix = read(cssMatrix(now, CUT, place, on))
      const crop = shown(now, CUT, place)
      const [x, y] = cut(now, file, CUT, place).corners[0]
      const [left, top] = put(matrix, [
        (x / file.width) * place.width * on.width,
        (y / file.height) * place.height * on.height,
      ])
      // The cut is rounded inwards by less than a pixel of the file.
      expect(left - crop.left * on.width).toBeGreaterThan(-0.01)
      expect(left - crop.left * on.width).toBeLessThan(0.13)
      expect(top - crop.top * on.height).toBeGreaterThan(-0.01)
      expect(top - crop.top * on.height).toBeLessThan(0.13)
    }
  })
})
