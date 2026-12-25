// The control for a preset's curve (components/ToneCurve/README.md, mockup 261225-tone-curve, B):
// where points stand, how far they go, and the same by a pointer, a finger, the keyboard and the
// number fields. The histogram's counts are here too.
import { mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { h, nextTick, reactive } from 'vue'

import type { CurvePoint, PresetLook } from '@/api/types'
import ToneCurve from '@/components/ToneCurve.vue'
import { MOST_POINTS, added, moved } from '@/lib/curve'
import { BINS, count, outline, topOf } from '@/lib/histogram'
import { type PictureTones, read } from '@/lib/pictureTones'
import { NO_LOOK } from '@/lib/tone'

const look = (points: CurvePoint[], more: Partial<PresetLook> = {}): PresetLook => ({
  ...NO_LOOK,
  points,
  ...more,
})
const TWO = look([
  [72, 74],
  [180, 190],
])

describe('a move', () => {
  it('stops at the neighbours: 10 tones beside them, and level with them', () => {
    expect(moved(TWO, 1, 300, 300).points[0]).toEqual([170, 190])
    expect(moved(TWO, 1, -50, -50).points[0]).toEqual([10, 0])
    expect(moved(TWO, 2, 0, 0).points[1]).toEqual([82, 74])
    expect(moved(TWO, 2, 300, 300).points[1]).toEqual([245, 255])
    expect(moved(look([[128, 128]], { darkest: 30, lightest: 200 }), 1, 128, 0).points).toEqual([
      [128, 30],
    ])
    expect(moved(look([[128, 128]], { darkest: 30, lightest: 200 }), 1, 128, 255).points).toEqual([
      [128, 200],
    ])
  })

  it('takes an end up and down only, and back at its own tone it has no level', () => {
    expect(moved(TWO, 0, 90, 30)).toEqual({ ...TWO, darkest: 30 })
    expect(moved(TWO, 0, 0, 200)).toEqual({ ...TWO, darkest: 74 })
    expect(moved({ ...TWO, darkest: 30 }, 0, 0, -3)).toEqual(TWO)
    expect(moved(TWO, 3, 90, 240)).toEqual({ ...TWO, lightest: 240 })
    expect(moved(TWO, 3, 0, 0)).toEqual({ ...TWO, lightest: 190 })
    expect(moved({ ...TWO, lightest: 240 }, 3, 0, 255)).toEqual(TWO)
  })

  it('never takes a point past one that was saved closer than 10 tones', () => {
    const close = look([
      [100, 100],
      [104, 104],
      [107, 107],
    ])
    for (const x of [0, 102, 255]) expect(moved(close, 2, x, 104).points[1]).toEqual([104, 104])
  })
})

describe('a new point', () => {
  it('lies on the curve, in the widest gap or at the tone asked for', () => {
    expect(added(NO_LOOK)).toEqual({ look: look([[128, 128]]), at: 1 })
    const made = added(TWO)!
    expect(made.at).toBe(2)
    expect(made.look.points).toEqual([
      [72, 74],
      [126, 133],
      [180, 190],
    ])
    expect(added(TWO, 220)).toMatchObject({ at: 3 })
  })

  it('has no place within 10 tones of another, nor after the fifth', () => {
    expect(added(TWO, 81)).toBeNull()
    expect(added(TWO, 82)).not.toBeNull()
    expect(added(NO_LOOK, 9)).toBeNull()
    let full: PresetLook = NO_LOOK
    for (let n = 0; n < MOST_POINTS; n += 1) full = added(full)!.look
    expect(full.points).toHaveLength(5)
    expect(added(full)).toBeNull()
  })
})

// ---- The control ----------------------------------------------------------------------------
/** The graph is 255px wide and 255px tall at 0, 0: a px is a tone, and up is less. */
const BOX = { left: 0, top: 0, width: 255, height: 255, right: 255, bottom: 255, x: 0, y: 0 }

let app: ReturnType<typeof mount> | null = null
let state: { look: PresetLook; phone: boolean }
let kinds: string[]
let texts: string[]

function draw(start: PresetLook, phone = false): void {
  state = reactive({ look: start, phone })
  kinds = []
  texts = []
  app = mount(
    () =>
      h(ToneCurve, {
        look: state.look,
        phone: state.phone,
        before: null,
        after: null,
        of: 'all 15 photos',
        leavesOut: '',
        wide: false,
        onChange: (next: PresetLook, kind: string) => {
          state.look = next
          kinds.push(kind)
        },
        onTake: (next: PresetLook, text: string) => {
          state.look = next
          texts.push(text)
        },
        onRest: () => void kinds.push('rest'),
      }),
    { attachTo: document.body },
  )
}
const part = (name: string): HTMLElement =>
  document.querySelector<HTMLElement>(`[data-part="${name}"]`)!
const points = (): HTMLElement[] => [
  ...document.querySelectorAll<HTMLElement>('[data-part="curve-point"]'),
]
const heard = (): string[] =>
  points().map(
    (each) => `${each.getAttribute('aria-label')}: ${each.getAttribute('aria-valuetext')}`,
  )
const pointer = async (
  type: 'down' | 'move' | 'up' | 'cancel',
  x: number,
  y: number,
  more: PointerEventInit = {},
): Promise<PointerEvent> => {
  const event = new PointerEvent(`pointer${type}`, {
    clientX: x,
    clientY: 255 - y,
    button: 0,
    pointerId: 1,
    pointerType: 'mouse',
    bubbles: true,
    cancelable: true,
    ...more,
  })
  part('curve-graph').dispatchEvent(event)
  await nextTick()
  await nextTick()
  return event
}
const press = async (key: string, more: KeyboardEventInit = {}): Promise<KeyboardEvent> => {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...more })
  document.activeElement!.dispatchEvent(event)
  await nextTick()
  await nextTick()
  return event
}
const button = (label: string): HTMLButtonElement =>
  [...document.querySelectorAll('button')].find((each) => each.textContent?.trim() === label)!
const fields = (): HTMLInputElement[] => [
  ...document.querySelectorAll<HTMLInputElement>('input[type="number"]'),
]
const type = async (field: HTMLInputElement, value: string): Promise<void> => {
  field.value = value
  field.dispatchEvent(new Event('input', { bubbles: true }))
  await nextTick()
}

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(BOX as DOMRect)
})
afterEach(() => {
  app?.unmount()
  app = null
  vi.restoreAllMocks()
})

describe('by ear', () => {
  it('each point is a slider with a name and a value', () => {
    draw({ ...TWO, darkest: 10 })
    expect(points().map((each) => each.getAttribute('role'))).toEqual(Array(4).fill('slider'))
    expect(points().map((each) => each.tabIndex)).toEqual([0, 0, 0, 0])
    expect(heard()).toEqual([
      'Darkest tone: 10',
      'Point 1 of 2: in 72, out 74',
      'Point 2 of 2: in 180, out 190',
      'Lightest tone: 255',
    ])
    expect(points().map((each) => each.getAttribute('aria-valuenow'))).toEqual([
      '10',
      '74',
      '190',
      '255',
    ])
    expect(fields().map((each) => each.getAttribute('aria-label'))).toEqual([
      'Point 1 of 2, in',
      'Point 1 of 2, out',
    ])
  })
})

describe('with a pointer', () => {
  it('adds a point on the curve where it presses, and the same press drags it', async () => {
    draw(NO_LOOK)
    const down = await pointer('down', 100, 60)
    // Else the browser would choose text and take the focus.
    expect(down.defaultPrevented).toBe(true)
    expect(state.look.points).toEqual([[100, 100]])
    expect(document.activeElement).toBe(points()[1])
    await pointer('move', 110, 80)
    await pointer('move', 105, 90)
    expect(state.look.points).toEqual([[105, 130]])
    await pointer('up', 105, 90)
    await pointer('move', 200, 200)
    expect(state.look.points).toEqual([[105, 130]])
    // One step back for all of it.
    expect(kinds).toEqual(['rest', 'drag', 'drag', 'drag', 'rest'])
  })

  it.each([
    ['a pointer', 'mouse', false, 14],
    ['a finger', 'touch', false, 22],
    ['a phone', 'mouse', true, 22],
  ])('takes the nearest point within the reach of %s', async (_, pointerType, phone, reach) => {
    draw(look([[128, 128]]), phone)
    await pointer('down', 128 + reach, 128, { pointerType })
    await pointer('move', 128 + reach + 5, 128, { pointerType })
    await pointer('up', 0, 0)
    expect(state.look.points).toEqual([[133, 128]])
    await pointer('down', 133 + reach + 1, 128, { pointerType })
    expect(state.look.points).toHaveLength(2)
  })

  it('takes the nearest of two that lie close, and an end by its own place', async () => {
    draw(
      look([
        [100, 100],
        [112, 112],
      ]),
    )
    await pointer('down', 108, 108)
    await pointer('move', 108, 118)
    await pointer('up', 108, 118)
    expect(state.look.points).toEqual([
      [100, 100],
      [112, 122],
    ])
    await pointer('down', 4, 3)
    await pointer('move', 40, 33)
    expect(state.look.darkest).toBe(30)
  })

  it('takes the nearest point from anywhere once there are five', async () => {
    const full = look([40, 80, 120, 160, 200].map((tone): CurvePoint => [tone, tone]))
    draw(full)
    await pointer('down', 120, 180)
    expect(state.look).toEqual(full)
    await pointer('move', 120, 190)
    expect(state.look.points[3]).toEqual([160, 170])
  })

  it('leaves another button and a second finger alone', async () => {
    draw(look([[128, 128]]))
    await pointer('down', 60, 60, { button: 2 })
    expect(kinds).toEqual([])
    await pointer('down', 128, 128)
    await pointer('down', 60, 60, { pointerId: 2 })
    await pointer('move', 60, 200, { pointerId: 2 })
    expect(state.look.points).toEqual([[128, 128]])
    await pointer('cancel', 0, 0)
    await pointer('move', 128, 200)
    expect(state.look.points).toEqual([[128, 128]])
  })
})

describe('a finger on the graph', () => {
  it('is ours alone: the browser makes no fling of it, which would take the next tap', () => {
    draw(look([[128, 128]]))
    const touch = new Event('touchstart', { bubbles: true, cancelable: true })
    points()[1]!.dispatchEvent(touch)
    expect(touch.defaultPrevented).toBe(true)
  })
})

describe('a curve that changes under a drag', () => {
  const NONE = look([])
  it.each([
    ['Z takes the new point away', NONE, NONE, 100],
    ['Z does so beside another point', look([[179, 179]]), look([[179, 179]]), 100],
    ['Z goes back to where the point was', look([[128, 128]]), look([[128, 100]]), 128],
    ['the curve is reset', TWO, NONE, 72],
  ])('ends the drag: %s', async (_, start, then, x) => {
    draw(start)
    await pointer('down', x, 60)
    await pointer('move', x + 5, 65)
    state.look = then
    await nextTick()
    kinds = []
    await pointer('move', 150, 102)
    await pointer('move', 250, 20)
    expect(state.look).toEqual(then)
    expect(kinds).toEqual([])
    // The next press is a drag of its own.
    await pointer('up', 250, 20)
    await pointer('down', 0, 0)
    await pointer('move', 0, 30)
    expect(state.look.darkest).toBe(30)
  })

  it('goes on when a slider changes, for the points are the same', async () => {
    draw(look([[128, 128]]))
    await pointer('down', 128, 128)
    await pointer('move', 128, 140)
    state.look = { ...state.look, shadows: 20 }
    await nextTick()
    await pointer('move', 128, 150)
    expect(state.look).toEqual(look([[128, 150]], { shadows: 20 }))
  })
})

describe('with the keyboard', () => {
  it('moves the point that has the focus by 1, and by 10 with ⇧', async () => {
    draw(TWO)
    points()[1]!.focus()
    for (const [key, shiftKey, at] of [
      ['ArrowRight', false, [73, 74]],
      ['ArrowUp', false, [73, 75]],
      ['ArrowLeft', true, [63, 75]],
      ['ArrowDown', true, [63, 65]],
    ] as const) {
      expect((await press(key, { shiftKey })).defaultPrevented).toBe(true)
      expect(state.look.points[0]).toEqual(at)
    }
    expect(new Set(kinds)).toEqual(new Set(['key-1']))
    // An end goes up and down, and a sideways arrow does nothing, on the page neither.
    points()[0]!.focus()
    await press('ArrowUp')
    expect(state.look.darkest).toBe(1)
    expect((await press('ArrowRight')).defaultPrevented).toBe(true)
    expect(state.look).toMatchObject({
      darkest: 1,
      points: [
        [63, 65],
        [180, 190],
      ],
    })
    // The browser's own keys and the screen's stay theirs.
    expect((await press('ArrowRight', { metaKey: true })).defaultPrevented).toBe(false)
    expect((await press('l')).defaultPrevented).toBe(false)
  })

  it('removes a point with Delete and ⌫, and never an end', async () => {
    draw(TWO)
    points()[2]!.focus()
    await press('Backspace')
    expect(state.look.points).toEqual([[72, 74]])
    expect(texts).toEqual(['Removed point 2 of 2.'])
    expect(document.activeElement).toBe(points()[1])
    points()[0]!.focus()
    await press('Delete')
    expect(state.look.points).toEqual([[72, 74]])
    expect(button('Remove point').disabled).toBe(true)
  })
})

describe('with the buttons and the numbers', () => {
  it('adds up to five points in the widest gap, removes the chosen one, and resets', async () => {
    draw(NO_LOOK)
    expect(button('Reset curve').disabled).toBe(true)
    for (let n = 1; n <= 5; n += 1) {
      expect(button('Add point').disabled).toBe(false)
      button('Add point').click()
      await nextTick()
      await nextTick()
      expect(state.look.points).toHaveLength(n)
    }
    expect(button('Add point').disabled).toBe(true)
    expect(part('curve-name').textContent).toBe('Point 3 of 5')
    button('Remove point').click()
    await nextTick()
    expect(texts).toEqual(['Removed point 3 of 5.'])
    expect(state.look.points).toHaveLength(4)
    button('Reset curve').click()
    await nextTick()
    await nextTick()
    expect(state.look).toEqual(NO_LOOK)
    expect(texts.at(-1)).toBe('Reset the curve.')
    expect(document.activeElement).toBe(points()[0])
  })

  it('takes a typed number at once, and shows the one that was taken when typing ends', async () => {
    draw(TWO)
    points()[1]!.focus()
    await nextTick()
    const [toneIn, toneOut] = fields() as [HTMLInputElement, HTMLInputElement]
    await type(toneIn, '90')
    expect(state.look.points[0]).toEqual([90, 74])
    // Past its neighbour: the field keeps what is typed until the reader is done.
    await type(toneIn, '250')
    expect(state.look.points[0]).toEqual([170, 74])
    expect(toneIn.value).toBe('250')
    toneIn.dispatchEvent(new Event('change', { bubbles: true }))
    await nextTick()
    expect(toneIn.value).toBe('170')
    await type(toneOut, '')
    expect(state.look.points[0]).toEqual([170, 74])
    await type(toneOut, '999')
    expect(state.look.points[0]).toEqual([170, 190])
    // An end has no tone in to choose.
    points()[0]!.focus()
    await nextTick()
    expect(fields().map((each) => each.disabled)).toEqual([true, false])
  })
})

describe('a number that changes while its field has the focus', () => {
  it('shows the new one, and what is typed only until then', async () => {
    draw(look([[128, 128]]))
    const [, toneOut] = fields() as [HTMLInputElement, HTMLInputElement]
    await type(toneOut, '150')
    expect(toneOut.value).toBe('150')
    // Z, from the field.
    state.look = look([[128, 128]])
    await nextTick()
    expect(toneOut.value).toBe('128')
    // Another part of the look says nothing about this field.
    await type(toneOut, '')
    state.look = { ...state.look, shadows: 20 }
    await nextTick()
    expect(toneOut.value).toBe('')
    // Past the end: the field keeps it, though another number was taken.
    await type(toneOut, '2')
    await type(toneOut, '29')
    await type(toneOut, '299')
    expect(toneOut.value).toBe('299')
    expect(state.look.points).toEqual([[128, 255]])
  })
})

describe('the line about what is clipped', () => {
  const said = async (after: ReturnType<typeof count> | null): Promise<string> => {
    app = mount(ToneCurve, {
      props: {
        look: NO_LOOK,
        phone: false,
        before: after,
        after,
        of: '0 of 15 photos',
        leavesOut: '',
        wide: false,
      },
      attachTo: document.body,
    })
    await nextTick()
    return part('clipped').textContent!.trim().replace(/\s+/g, ' ')
  }
  it('says nothing while no picture is read', async () => {
    expect(await said(null)).toBe('')
  })
  it('says the shares of the pictures that are', async () => {
    const found = count([read(Uint8ClampedArray.from([0, 0, 0, 255, 9, 9, 9, 255]), 2)])
    expect(await said(found)).toBe('Clipped 50% to black, 0% to white')
  })
})

describe('the histogram', () => {
  const pixels = (...tones: number[]): PictureTones =>
    read(Uint8ClampedArray.from(tones.flatMap((tone) => [tone, tone, tone, 255])), tones.length)

  it('counts the tones of all pictures, and what is pure black and pure white', () => {
    const found = count([pixels(0, 0, 100), pixels(255, 3)])
    expect(found.bins).toHaveLength(BINS)
    expect([found.bins[0], found.bins[25], found.bins[63]]).toEqual([3, 1, 1])
    expect(found).toMatchObject({ all: 5, black: 2, white: 1 })
    // One colour at its limit has no detail left, so the pixel counts as clipped to white.
    expect(count([read(Uint8ClampedArray.from([255, 0, 0, 255]), 1)])).toMatchObject({
      black: 0,
      white: 1,
    })
  })

  it('has the look on it when it is asked for, sliders and curve', () => {
    const grey = [pixels(0, 128, 255)]
    const lifted = count(grey, { ...NO_LOOK, darkest: 30, lightest: 240 })
    // They were clipped before the look, and no tone tells them apart now either.
    expect(lifted).toMatchObject({ all: 3, black: 1, white: 1 })
    expect([lifted.bins[7], lifted.bins[60]]).toEqual([1, 1])
    expect(count(grey, NO_LOOK)).toEqual(count(grey))
    expect(count(grey, { ...NO_LOOK, shadows: 100 })).not.toEqual(count(grey))
  })

  it('is drawn from edge to edge, and one flat wall does not press the rest flat', () => {
    const wall = Array<PictureTones>(1000).fill(pixels(0))
    const found = count([...wall, pixels(50, 50, 50, 50, 100, 200)])
    expect(topOf(found)).toBe(1)
    expect(outline(found, topOf(found), true)).toMatch(/^M0 256L0.0 20.0L.*L256.0 256.0L256 256Z$/)
    expect(outline(found, topOf(found), false)).toMatch(/^M0.0 20.0L/)
  })
})
