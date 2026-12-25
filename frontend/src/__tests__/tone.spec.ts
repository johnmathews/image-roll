// The curve of a preset's sliders (ADR-0039): its points against fixed values, that it never
// falls, and the filter the browser draws it with.
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import ToneFilter from '@/components/ToneFilter.vue'
import { ZERO, filterId, isZero, sameSliders, signed, tableOf, tone, toneStyle } from '@/lib/tone'

const LOOK = { shadows: 20, midtone_contrast: 35, highlights: -25 }

/** The formula of the ADR, written out again: a slip in one of the two shows. */
function byHand(x: number, s: number, c: number, h: number): number {
  let y = x
  y += 0.09 * (s / 100) * Math.exp(-(((x - 0.24) / 0.12) ** 2) / 2)
  y += 0.09 * (h / 100) * Math.exp(-(((x - 0.78) / 0.12) ** 2) / 2)
  if (x > 0.2 && x < 0.76) y -= 0.035 * (c / 100) * Math.sin((2 * Math.PI * (x - 0.2)) / 0.56)
  return Math.min(1, Math.max(0, y))
}

describe('the curve', () => {
  it('changes nothing at 0', () => {
    tone(ZERO).forEach((y, at) => expect(y).toBeCloseTo(at / 64, 12))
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
    const at = (sliders: Partial<typeof LOOK>, x: number): number =>
      tone({ ...ZERO, ...sliders })[Math.round(x * 64)]! - Math.round(x * 64) / 64
    expect(at({ shadows: 50 }, 0.25)).toBeGreaterThan(0.04)
    expect(at({ highlights: -50 }, 0.78)).toBeLessThan(-0.04)
    // More contrast: the darker middle greys go down and the lighter ones up.
    expect(at({ midtone_contrast: 50 }, 0.34)).toBeLessThan(-0.01)
    expect(at({ midtone_contrast: 50 }, 0.62)).toBeGreaterThan(0.01)
  })
})

describe('the sliders', () => {
  it('knows none from some, and the same from other ones', () => {
    expect(isZero(ZERO)).toBe(true)
    expect(isZero(LOOK)).toBe(false)
    expect(sameSliders(LOOK, { ...LOOK })).toBe(true)
    for (const name of ['shadows', 'midtone_contrast', 'highlights'] as const) {
      expect(sameSliders(LOOK, { ...LOOK, [name]: 1 })).toBe(false)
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
    expect(toneStyle(ZERO)).toBeUndefined()
    expect(toneStyle(null)).toBeUndefined()
  })

  it('works on the values as the picture holds them, each colour by itself', () => {
    const filter = mount(ToneFilter, { props: { sliders: LOOK } }).element.querySelector('filter')!
    expect(filter.id).toBe('tone-20-35-m25')
    expect(filter.getAttribute('color-interpolation-filters')).toBe('sRGB')
    const parts = [...filter.querySelectorAll('feComponentTransfer > *')]
    expect(parts.map((part) => part.tagName)).toEqual(['feFuncR', 'feFuncG', 'feFuncB'])
    for (const part of parts) {
      expect(part.getAttribute('type')).toBe('table')
      expect(part.getAttribute('tableValues')).toBe(tableOf(LOOK))
    }
    expect(tableOf(LOOK).split(' ')).toHaveLength(65)
  })

  it('is absent when there is nothing to change', () => {
    for (const sliders of [ZERO, null]) {
      expect(mount(ToneFilter, { props: { sliders } }).find('filter').exists()).toBe(false)
    }
  })
})
