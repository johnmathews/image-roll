// What a preset's look does to the tones: its sliders (ADR-0039) and its curve (ADR-0041), against
// fixed values, that it never falls, and the filter the browser draws it with. The black and white
// points have clipping.spec.ts.
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import ToneFilter from '@/components/ToneFilter.vue'
import {
  NO_LOOK,
  curveAlone,
  filterId,
  isPlain,
  readAt,
  sameLook,
  signed,
  table,
  tableOf,
  through,
  tone,
  toneStyle,
} from '@/lib/tone'
import type { CurvePoint, PresetLook } from '@/api/types'

const LOOK: PresetLook = { ...NO_LOOK, shadows: 20, midtone_contrast: 35, highlights: -25 }
const CURVED: PresetLook = {
  ...LOOK,
  darkest: 10,
  lightest: 240,
  points: [
    [72, 74],
    [180, 190],
  ],
}
const curve = (points: CurvePoint[], more: Partial<PresetLook> = {}): PresetLook => ({
  ...NO_LOOK,
  points,
  ...more,
})

/** The formula of the ADR, written out again: a slip in one of the two shows. */
function byHand(x: number, s: number, c: number, h: number): number {
  let y = x
  y += 0.09 * (s / 100) * Math.exp(-(((x - 0.24) / 0.12) ** 2) / 2)
  y += 0.09 * (h / 100) * Math.exp(-(((x - 0.78) / 0.12) ** 2) / 2)
  if (x > 0.2 && x < 0.76) y -= 0.035 * (c / 100) * Math.sin((2 * Math.PI * (x - 0.2)) / 0.56)
  return Math.min(1, Math.max(0, y))
}

describe('the sliders’ table', () => {
  it('changes nothing at 0', () => {
    tone(NO_LOOK).forEach((y, at) => expect(y).toBeCloseTo(at / 64, 12))
  })

  it('has the points of the mockup that was picked', () => {
    // Calculated apart from this code, from the ADR's formula.
    const points = tone(LOOK)
    expect(points).toHaveLength(65)
    const said = [0, 8, 16, 24, 32, 40, 48, 56, 64].map((at) => points[at]!.toFixed(4))
    expect(said).toEqual([
      '0.0024',
      '0.1364',
      '0.2614',
      '0.3732',
      '0.5030',
      '0.6276',
      '0.7296',
      '0.8586',
      '0.9958',
    ])
  })

  it.each([
    [100, 0, 0],
    [-100, 0, 0],
    [0, 100, 0],
    [0, -100, 0],
    [0, 0, 100],
    [0, 0, -100],
    [100, 100, 100],
    [-100, -100, -100],
    [100, -100, 100],
    [-100, 100, -100],
  ])('never falls and stays from 0 to 1 at %i, %i, %i', (shadows, midtone_contrast, highlights) => {
    const points = tone({ shadows, midtone_contrast, highlights })
    let top = 0
    points.forEach((y, at) => {
      expect(y).toBeGreaterThanOrEqual(top)
      expect(y).toBeLessThanOrEqual(1)
      const wants = byHand(at / 64, shadows, midtone_contrast, highlights)
      expect(y).toBeCloseTo(Math.max(top, wants), 12)
      top = y
    })
  })

  it('moves each part of the picture the way its slider says', () => {
    const at = (sliders: Partial<PresetLook>, x: number): number =>
      tone({ ...NO_LOOK, ...sliders })[Math.round(x * 64)]! - Math.round(x * 64) / 64
    expect(at({ shadows: 50 }, 0.25)).toBeGreaterThan(0.04)
    expect(at({ highlights: -50 }, 0.78)).toBeLessThan(-0.04)
    // More contrast: the darker middle greys go down and the lighter ones up.
    expect(at({ midtone_contrast: 50 }, 0.34)).toBeLessThan(-0.01)
    expect(at({ midtone_contrast: 50 }, 0.62)).toBeGreaterThan(0.01)
  })
})

describe('a look', () => {
  it('knows none from some, and the same from other ones', () => {
    expect(isPlain(NO_LOOK)).toBe(true)
    expect(isPlain(LOOK)).toBe(false)
    expect(sameLook(LOOK, { ...LOOK })).toBe(true)
    for (const name of ['shadows', 'midtone_contrast', 'highlights'] as const) {
      expect(sameLook(LOOK, { ...LOOK, [name]: 1 })).toBe(false)
    }
    for (const odd of [
      { darkest: null },
      { darkest: 0 },
      { lightest: 255 },
      { points: [] },
      { points: [[72, 74]] as CurvePoint[] },
      { points: CURVED.points.map(([x, y]): CurvePoint => [x + 1, y]) },
      { points: CURVED.points.map(([x, y]): CurvePoint => [x, y + 1]) },
    ]) {
      expect(sameLook(CURVED, { ...CURVED, ...odd })).toBe(false)
      expect(isPlain({ ...NO_LOOK, points: [[128, 128]] })).toBe(false)
    }
  })

  it('writes a value with its sign, and a true minus', () => {
    expect([20, -25, 0].map(signed)).toEqual(['+20', '−25', '0'])
  })
})

describe('the filter', () => {
  it('is named by its values, so a browser draws the picture again when they change', () => {
    expect(filterId(LOOK)).toBe('tone-20-35-m25')
    expect(toneStyle(LOOK)).toEqual({ filter: 'url(#tone-20-35-m25)' })
    expect(filterId(CURVED)).toBe('tone-20-35-m25-d10-l240-72_74-180_190')
    expect(filterId(curve([], { darkest: 0 }))).toBe('tone-0-0-0-d0')
    expect(toneStyle(NO_LOOK)).toBeUndefined()
    expect(toneStyle(null)).toBeUndefined()
  })

  it('works on the values as the picture holds them, each colour by itself', () => {
    const filter = mount(ToneFilter, { props: { look: LOOK } }).element.querySelector('filter')!
    expect(filter.id).toBe('tone-20-35-m25')
    expect(filter.getAttribute('color-interpolation-filters')).toBe('sRGB')
    const parts = [...filter.querySelectorAll('feComponentTransfer > *')]
    expect(parts.map((part) => part.tagName)).toEqual(['feFuncR', 'feFuncG', 'feFuncB'])
    for (const part of parts) {
      expect(part.getAttribute('type')).toBe('table')
      expect(part.getAttribute('tableValues')).toBe(tableOf(LOOK))
    }
    expect(tableOf(LOOK).split(' ')).toHaveLength(257)
  })

  it('is absent when there is nothing to change', () => {
    for (const look of [NO_LOOK, null]) {
      expect(mount(ToneFilter, { props: { look } }).find('filter').exists()).toBe(false)
    }
  })
})

/** What the browser's filter makes of each of the 256 tones, by the rule of an SVG table. */
const painted = (values: readonly number[]): number[] =>
  Array.from({ length: 256 }, (_, at) => {
    const pieces = values.length - 1
    const k = Math.min(pieces - 1, Math.floor((at / 255) * pieces))
    return (values[k]! + (at / 255 - k / pieces) * pieces * (values[k + 1]! - values[k]!)) * 255
  })
const numbers = (said: string): number[] => said.split(' ').map(Number)

describe('a look without a curve', () => {
  it.each([
    [0, 0, 0],
    [20, 35, -25],
    [100, 0, 0],
    [-100, 100, -100],
    [100, -100, 100],
    [7, -3, 61],
  ])('gives each of the 256 tones what it gave before, at %i, %i, %i', (...values) => {
    const [shadows, midtone_contrast, highlights] = values as [number, number, number]
    const look = { ...NO_LOOK, shadows, midtone_contrast, highlights }
    // The table that the filter had before there was a curve: 65 values of four places.
    const before = painted(tone(look).map((y) => Number(y.toFixed(4))))
    const now = painted(numbers(tableOf(look)))
    now.forEach((y, at) => expect(y).toBeCloseTo(before[at]!, 9))
    expect(now.map(Math.round)).toEqual(before.map(Math.round))
  })
})

describe('the curve', () => {
  const tones = (line: (x: number) => number, at: number[]): string[] =>
    at.map((x) => (line(x / 255) * 255).toFixed(3))

  it('goes through its points with no overshoot, as the mockup that was picked draws it', () => {
    // Calculated with the mockup's own tone.js.
    const line = through([
      [0, 0],
      [72 / 255, 74 / 255],
      [180 / 255, 190 / 255],
      [1, 1],
    ])
    expect(tones(line, [0, 16, 32, 72, 100, 128, 180, 220, 255])).toEqual(
      '0.000 16.207 32.539 74.000 104.337 135.511 190.000 226.266 255.000'.split(' '),
    )
    const flat = through([
      [0, 30 / 255],
      [60 / 255, 30 / 255],
      [128 / 255, 160 / 255],
      [200 / 255, 200 / 255],
      [1, 240 / 255],
    ])
    expect(tones(flat, [0, 30, 60, 90, 128, 160, 200, 230, 255])).toEqual(
      '30.000 30.000 30.000 77.181 160.000 180.221 200.000 220.685 240.000'.split(' '),
    )
  })

  it('lies on top of the sliders', () => {
    // Calculated with the mockup's own tone.js.
    const values = table(CURVED)
    expect(values).toHaveLength(257)
    const said = [0, 32, 64, 96, 128, 160, 192, 224, 256].map((at) => values[at]!.toFixed(3))
    expect(said).toEqual('0.039 0.154 0.270 0.386 0.536 0.673 0.764 0.859 0.941'.split(' '))
  })

  it('is drawn alone in its graph, and a point on the line changes nothing', () => {
    curveAlone(LOOK).forEach((y, at) => expect(y).toBeCloseTo(at / 256, 12))
    curveAlone(curve([[128, 128]])).forEach((y, at) => expect(y).toBeCloseTo(at / 256, 12))
    expect(readAt(curveAlone(CURVED), 72 / 255) * 255).toBeCloseTo(74, 1)
  })

  it('never falls and stays from 0 to 1, whatever the look', () => {
    // A fixed series, so a failure comes back.
    let seed = 7
    const upTo = (most: number): number => {
      seed = (seed * 16807) % 2147483647
      return seed % (most + 1)
    }
    const rising = (n: number, least: number, most: number): number[] => {
      const found = new Set<number>()
      while (found.size < n) found.add(least + upTo(most - least))
      return [...found].sort((a, b) => a - b)
    }
    for (let round = 0; round < 400; round += 1) {
      const n = upTo(5)
      const ins = rising(n, 1, 254)
      const outs = rising(n + 2, 0, 255)
      const look: PresetLook = {
        shadows: upTo(200) - 100,
        midtone_contrast: upTo(200) - 100,
        highlights: upTo(200) - 100,
        darkest: upTo(1) ? outs[0]! : null,
        lightest: upTo(1) ? outs[n + 1]! : null,
        points: ins.map((x, at): CurvePoint => [x, outs[at + 1]!]),
        black_point: 0,
        white_point: 0,
      }
      let top = 0
      for (const y of table(look)) {
        expect(y, JSON.stringify(look)).toBeGreaterThanOrEqual(top - 1e-9)
        expect(y).toBeLessThanOrEqual(1)
        top = y
      }
    }
  })

  it('never falls where a slider lifts an end past a point beside it', () => {
    // The sliders alone take black up and white down here, and each point lies beyond that.
    const lifted = tone({ shadows: 100, midtone_contrast: 0, highlights: -100 })
    expect(lifted[0]! * 255).toBeGreaterThan(1)
    expect(lifted[64]! * 255).toBeLessThan(254)
    for (const points of [[[60, 0]], [[200, 255]]] as CurvePoint[][]) {
      const values = table(curve(points, { shadows: 100, highlights: -100 }))
      values.forEach((y, at) => expect(y).toBeGreaterThanOrEqual((values[at - 1] ?? 0) - 1e-9))
    }
  })

  it('puts the darkest and the lightest tone at their levels', () => {
    const values = table(curve([], { darkest: 30, lightest: 240 }))
    expect(values[0]! * 255).toBeCloseTo(30, 9)
    expect(values[256]! * 255).toBeCloseTo(240, 9)
    // With no points between them it is a straight line.
    expect(values[128]! * 255).toBeCloseTo(135, 9)
  })
})
