// The black and white points of a preset (ADR-0042): where a photo's tones end, what the points do
// to them, and which tones count as clipped, for the line under the curve and for the grey picture.
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import type { PresetLook } from '@/api/types'
import ToneFilter from '@/components/ToneFilter.vue'
import { GREYS, clippedTones } from '@/lib/clipping'
import { count } from '@/lib/histogram'
import { type PictureTones, read } from '@/lib/pictureTones'
import {
  type Ends,
  NO_LOOK,
  filterId,
  hasEndPoints,
  isPlain,
  painted,
  photoTable,
  sameLook,
  stretch,
  table,
  tableOf,
  toneStyle,
} from '@/lib/tone'

const look = (more: Partial<PresetLook>): PresetLook => ({ ...NO_LOOK, ...more })
const FOG: Ends = { dark: 87, light: 200 }
type Colour = [red: number, green: number, blue: number]
const picture = (pixels: Colour[], width = pixels.length): PictureTones =>
  read(Uint8ClampedArray.from(pixels.flatMap((pixel) => [...pixel, 255])), width)
const greys = (...runs: [times: number, tone: number][]): Colour[] =>
  runs.flatMap(([times, tone]) => Array<Colour>(times).fill([tone, tone, tone]))

describe('where the tones of a photo end', () => {
  it('is the tone that 0.1% of the pixels do not go past', () => {
    // Of 2,000 pixels 0.1% are two: one alone at the edge does not count.
    const of = (...runs: [number, number][]): Ends => picture(greys(...runs)).ends
    expect(of([1, 3], [1, 20], [1996, 100], [1, 230], [1, 250])).toEqual({ dark: 20, light: 230 })
    expect(of([2, 3], [1996, 100], [2, 250])).toEqual({ dark: 3, light: 250 })
    // Part of a pixel is a whole one.
    expect(of([1, 3], [1, 20], [998, 100], [1, 250])).toEqual({ dark: 20, light: 100 })
    expect(of([4, 60])).toEqual({ dark: 60, light: 60 })
  })

  it('goes by brightness, in which green weighs the most', () => {
    const { ends } = picture([
      [255, 0, 0],
      [0, 255, 0],
      [0, 0, 255],
    ])
    expect(ends).toEqual({ dark: 18, light: 182 })
  })
})

describe('a black and a white point', () => {
  const tones = (more: Partial<PresetLook>, ends: Ends, at: number[]): string[] =>
    at.map((tone) => (stretch(look(more), ends)(tone / 255) * 255).toFixed(3))

  it('move the photo’s own ends that part of the way', () => {
    // By hand: 40% of 87 is 34.8, and a point of 10% takes white to 249.5.
    expect(tones({ black_point: 40 }, FOG, [0, 34, 87, 200, 255])).toEqual(
      '0.000 0.000 60.450 191.308 255.000'.split(' '),
    )
    expect(tones({ white_point: 10 }, FOG, [0, 87, 200, 249, 250])).toEqual(
      '0.000 88.918 204.409 254.489 255.000'.split(' '),
    )
    expect(tones({ black_point: 100, white_point: 100 }, FOG, [87, 143.5, 200])).toEqual(
      '0.000 127.500 255.000'.split(' '),
    )
  })

  it('leave a photo of one single tone as it is where they would have nothing to spread', () => {
    const flat = { dark: 90, light: 90 }
    const both = { black_point: 100, white_point: 100 }
    expect(tones(both, flat, [0, 90, 255])).toEqual(['0.000', '90.000', '255.000'])
    expect(tones(both, { dark: 255, light: 255 }, [255])).toEqual(['255.000'])
    expect(tones(both, { dark: 0, light: 0 }, [0])).toEqual(['0.000'])
  })

  it('come before the sliders and the curve, so the darkest tone is where they land', () => {
    // A faded black: 100% of the way, and the curve holds the darkest tone at 30.
    const faded = painted(look({ black_point: 100, darkest: 30 }), FOG)
    expect(faded.slice(0, 88)).toEqual(Array(88).fill(30))
    expect(faded[89]).toBeGreaterThan(30)
    expect(faded[255]).toBe(255)
    // The sliders read the tones that the points have moved.
    const both = look({ black_point: 40, shadows: 50, points: [[72, 90]] })
    const under = table({ ...both, black_point: 0 })
    const first = stretch(both, FOG)(120 / 255) * 256
    const at = Math.floor(first)
    const wants = under[at]! + (under[at + 1]! - under[at]!) * (first - at)
    expect(photoTable(both, FOG)[120]).toBeCloseTo(wants, 9)
  })

  it('change nothing at 0, and nothing on a photo that is not read', () => {
    const plain = look({ shadows: 20, midtone_contrast: 35, highlights: -25, darkest: 10 })
    expect(tableOf(plain, FOG)).toBe(tableOf(plain))
    expect(filterId(plain, FOG)).toBe(filterId(plain))
    const pointed = { ...plain, black_point: 40 }
    expect(tableOf(pointed, null)).toBe(tableOf(plain))
    expect(filterId(pointed, null)).toBe(filterId(plain))
    expect(toneStyle(look({ black_point: 40 }), null)).toBeUndefined()
  })

  it('never make a lighter tone darker than a dark one, whatever the photo', () => {
    // A fixed series, so a failure comes back.
    let seed = 11
    const upTo = (most: number): number => {
      seed = (seed * 16807) % 2147483647
      return seed % (most + 1)
    }
    for (let round = 0; round < 400; round += 1) {
      const dark = upTo(255)
      const ends = { dark, light: dark + upTo(255 - dark) }
      const each = look({
        black_point: upTo(100),
        white_point: upTo(100),
        shadows: upTo(200) - 100,
        highlights: upTo(200) - 100,
        points: [[2 + upTo(251), upTo(255)]],
      })
      let top = 0
      for (const y of photoTable(each, ends)) {
        expect(y, JSON.stringify([each, ends])).toBeGreaterThanOrEqual(top - 1e-9)
        expect(y).toBeLessThanOrEqual(1)
        top = y
      }
    }
  })

  it('are a change of the look, each by itself', () => {
    for (const name of ['black_point', 'white_point'] as const) {
      const one = look({ [name]: 1 })
      expect(isPlain(one)).toBe(false)
      expect(hasEndPoints(one)).toBe(true)
      expect(sameLook(one, NO_LOOK)).toBe(false)
    }
    expect(hasEndPoints(look({ shadows: 1 }))).toBe(false)
  })
})

describe('the filters of a page', () => {
  const POINTED = look({ black_point: 40, white_point: 5 })
  const CLEAR = { dark: 3, light: 250 }
  const ids = (element: Element): string[] =>
    [...element.querySelectorAll('filter')].map((each) => each.id)

  it('are one for each photo, and one for two photos whose tones end alike', () => {
    const { element } = mount(ToneFilter, { props: { look: POINTED, ends: [FOG, CLEAR, FOG] } })
    expect(ids(element)).toEqual(['tone-0-0-0-b40-w5-e87_200', 'tone-0-0-0-b40-w5-e3_250'])
    expect(toneStyle(POINTED, FOG)).toEqual({ filter: 'url(#tone-0-0-0-b40-w5-e87_200)' })
    const values = element.querySelector('feFuncG')!.getAttribute('tableValues')!
    expect(values).toBe(tableOf(POINTED, FOG))
    // A value for each tone, so the corner of a point is not cut, and a browser that cuts a tone
    // down to a whole one paints the tone that is counted.
    expect(values.split(' ').map((y: string) => Math.floor(Number(y) * 255))).toEqual(
      painted(POINTED, FOG),
    )
  })

  it('are one for all photos without a point, and none for a photo that is not read', () => {
    const sliders = look({ shadows: 20 })
    const some = mount(ToneFilter, { props: { look: sliders, ends: [FOG, CLEAR, null] } })
    expect(ids(some.element)).toEqual(['tone-20-0-0'])
    const none = mount(ToneFilter, { props: { look: POINTED, ends: [null] } })
    expect(ids(none.element)).toEqual([])
  })

  it('show what is clipped for a look that changes nothing too', () => {
    const { element } = mount(ToneFilter, {
      props: { look: NO_LOOK, ends: [FOG, null], clipping: true },
    })
    expect(ids(element)).toEqual(['clipping-tone-0-0-0'])
    expect(toneStyle(NO_LOOK, FOG, true)).toEqual({ filter: 'url(#clipping-tone-0-0-0)' })
  })
})

/** The filter of the grey picture, worked out by the rules of SVG, on one pixel. */
function greyOf(element: Element, pixel: Colour): number[] {
  const at = (from: Element, tone: number): number =>
    Number(from.getAttribute('tableValues')!.split(' ')[tone]!)
  const unit = (value: number): number => Math.min(1, Math.max(0, value))
  const results = new Map<string, number[]>()
  let last: number[] = []
  for (const each of element.querySelectorAll('filter > *')) {
    const from = (name: string): number[] => results.get(each.getAttribute(name) ?? '') ?? last
    if (each.tagName === 'feComponentTransfer') {
      last = [...each.children].map((colour, i) => {
        const steps = colour.getAttribute('tableValues')!.split(' ').length
        // The finer table of a look without a point is read between two of its values.
        if (steps === 256) return at(colour, pixel[i]!)
        const place = (pixel[i]! / 255) * (steps - 1)
        const low = Math.min(steps - 2, Math.floor(place))
        return at(colour, low) + (at(colour, low + 1) - at(colour, low)) * (place - low)
      })
    } else if (each.tagName === 'feColorMatrix') {
      const row = each.getAttribute('values')!.split(' ').map(Number)
      const source = from('in')
      last = [0, 5, 10].map((start) =>
        unit(source.reduce((sum, value, i) => sum + value * row[start + i]!, row[start + 4]!)),
      )
    } else {
      const [one, two] = [from('in'), from('in2')]
      const k = [1, 2, 3].map((n) => Number(each.getAttribute(`k${n}`) ?? 0))
      last = one.map((a, i) => unit(k[0]! * a * two[i]! + k[1]! * a + k[2]! * two[i]!))
    }
    results.set(each.getAttribute('result') ?? '', last)
  }
  return last.map((value) => Math.round(value * 255))
}

describe('what is clipped', () => {
  const ALL = look({ black_point: 100, white_point: 100 })
  const grey = (of: PresetLook, ends: Ends, pixel: Colour): number[] =>
    greyOf(mount(ToneFilter, { props: { look: of, ends: [ends], clipping: true } }).element, pixel)

  it('is a tone at the lowest or the highest the look can give, by the look or before it', () => {
    const { black, white } = clippedTones(ALL, FOG)
    expect([black.lastIndexOf(true), white.indexOf(true)]).toEqual([87, 200])
    const plain = clippedTones(NO_LOOK, FOG)
    expect([plain.black.lastIndexOf(true), plain.white.indexOf(true)]).toEqual([0, 255])
  })

  it('counts the same where the curve lifts black: those tones are one all the same', () => {
    const { black } = clippedTones({ ...ALL, darkest: 30 }, FOG)
    expect(black.lastIndexOf(true)).toBe(87)
  })

  it('is told by the line from every pixel of the picture, and each photo by its own ends', () => {
    const fog = picture(greys([10, 87], [980, 120], [10, 200]))
    const clear = picture([...greys([5, 3], [990, 120], [4, 250]), [3, 3, 90]])
    expect(count([fog])).toMatchObject({ all: 1000, black: 0, white: 0 })
    expect(count([fog], ALL)).toMatchObject({ black: 10, white: 10 })
    // One colour at the top is enough for white: that colour has no detail left. One at the foot
    // is not black: a red jacket has no blue, and its red still shows it.
    const jacket = picture([
      ...greys([990, 120], [2, 0], [2, 250]),
      ...Array<Colour>(6).fill([255, 40, 0]),
    ])
    expect(count([jacket])).toMatchObject({ all: 1000, black: 2, white: 6 })
    // The pixel with blue left in it is not black.
    expect(count([clear], ALL)).toMatchObject({ all: 1000, black: 5, white: 4 })
    expect(count([fog, clear], ALL)).toMatchObject({ all: 2000, black: 15, white: 14 })
  })

  it('is pure black and pure white in the grey picture, and nothing else is', () => {
    expect(grey(ALL, FOG, [87, 60, 0])).toEqual([0, 0, 0])
    for (const pixel of [
      [200, 230, 255],
      [0, 0, 200],
      [120, 255, 130],
      [255, 40, 0],
    ] as Colour[]) {
      expect(grey(ALL, FOG, pixel), String(pixel)).toEqual([255, 255, 255])
    }
    for (const pixel of [
      [88, 60, 0],
      [0, 0, 199],
      [199, 0, 0],
      [120, 130, 140],
    ] as Colour[]) {
      const [tone, ...others] = grey(ALL, FOG, pixel)
      expect(others).toEqual([tone, tone])
      expect(tone).toBeGreaterThanOrEqual(GREYS.dark)
      expect(tone).toBeLessThanOrEqual(GREYS.light)
    }
    // A lighter tone is a lighter grey, so the photo can still be read.
    expect(grey(ALL, FOG, [100, 100, 100])[0]).toBeLessThan(grey(ALL, FOG, [180, 180, 180])[0]!)
  })

  it('shows what the finished picture had clipped already, with no change at all', () => {
    expect(grey(NO_LOOK, FOG, [0, 0, 0])).toEqual([0, 0, 0])
    expect(grey(NO_LOOK, FOG, [255, 255, 255])).toEqual([255, 255, 255])
    expect(grey(NO_LOOK, FOG, [255, 40, 0])).toEqual([255, 255, 255])
    expect(grey(NO_LOOK, FOG, [1, 0, 0])[0]).toBe(GREYS.dark)
  })

  it('is the same pixels in the grey picture and in the line', () => {
    // A fixed series, so a failure comes back.
    let seed = 7
    const tone = (): number => {
      seed = (seed * 16807) % 2147483647
      return [0, 60, 87, 88, 140, 199, 200, 255][seed % 8]!
    }
    const pixels = Array.from({ length: 300 }, (): Colour => [tone(), tone(), tone()])
    const ends = picture(pixels).ends
    const drawn = pixels.map((pixel) => grey(ALL, ends, pixel)[0]!)
    const { black, white } = count([picture(pixels)], ALL)
    expect(white).toBeGreaterThan(0)
    expect(black).toBe(drawn.filter((each) => each === 0).length)
    expect(white).toBe(drawn.filter((each) => each === 255).length)
  })

  it('is all black where a look makes one tone of every tone', () => {
    const one = look({ darkest: 90, lightest: 90 })
    expect(clippedTones(one, FOG).white).not.toContain(true)
    expect(grey(one, FOG, [10, 200, 90])).toEqual([0, 0, 0])
  })
})
