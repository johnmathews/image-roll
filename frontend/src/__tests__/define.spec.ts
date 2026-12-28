// The view that defines a preset (mockups 261225-preset-sliders, B, and 261225-tone-curve, 1B;
// ADR-0039, ADR-0041, ADR-0042): the pairs, one photo open, the panel with its tabs, leaving, and
// what an adjusted preset looks like on the Presets page.
// These tests mount the real views on the app's own routes.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { type Router, RouterView, createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'

import { ApiError } from '@/api/client'
import type {
  Preset,
  PresetCheck,
  PresetLook,
  PresetPhoto,
  PresetResult,
  PresetState,
} from '@/api/types'
import SlidersToast from '@/components/SlidersToast.vue'
import { type PictureTones, read } from '@/lib/pictureTones'
import { NO_LOOK } from '@/lib/tone'
import { usePictureTonesStore } from '@/stores/pictureTones'
import { usePresetsStore } from '@/stores/presets'
import { useSheetStore } from '@/stores/sheet'
import { useSlidersStore } from '@/stores/sliders'
import DefineView from '@/views/DefineView.vue'
import PresetsView from '@/views/PresetsView.vue'

const fake = vi.hoisted(() => ({ getPresets: vi.fn(), savePresetLook: vi.fn() }))
vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const SLIDERS = { shadows: 20, midtone_contrast: 35, highlights: -25 }
const LOOK: PresetLook = { ...NO_LOOK, ...SLIDERS }
const CURVED: PresetLook = {
  ...NO_LOOK,
  darkest: 10,
  points: [
    [72, 74],
    [180, 190],
  ],
}
const FILTER = 'url("#tone-20-35-m25")'

const key = (letter: string): string => letter.repeat(64)
const result = (letter: string): PresetResult => ({
  key: key(letter),
  width: 1200,
  height: 800,
  typical: 0.8,
  worst: 1.2,
  judged: 0.96,
  within: 1,
  seen: 0,
  over: 0,
  kinds: [],
  spot: { across: 0.3, down: 0.6, side: 0.06, mean: 1.5 },
  change: { stops: 0.1, contrast: 0.95 },
})
const photo = (name: string, state: PresetState, letter?: string): PresetPhoto => ({
  name,
  state,
  badly: false,
  reason: state === 'not_judged' ? 'The two pictures do not show the same photo.' : null,
  hint: null,
  result: letter === undefined ? null : result(letter),
})
const preset = (
  id: string,
  name: string | null,
  look: PresetLook | null,
  letters: string,
): Preset => ({
  id,
  name,
  state: 'passes',
  verdict: 'passes',
  count: 3,
  not_passing: 1,
  may_fail: 1,
  unjudged: 1,
  remarks: [],
  reason: null,
  hint: null,
  look,
  photos: [
    photo('DSCF4103', 'passes', letters[0]),
    photo('DSCF4108', 'passes', letters[1]),
    photo('DSCF4112', 'not_judged'),
  ],
})
const check = (warm: PresetLook = NO_LOOK, more: Partial<PresetCheck> = {}): PresetCheck => ({
  folder: 'lightroom-exports',
  running: null,
  finished_at: '2026-12-25T10:00:00+00:00',
  stopped: null,
  limits: { typical: 3, worst: 8, badly: { typical: 6, worst: 16 }, one_in: 5 },
  presets: [
    preset('none', null, null, '01'),
    preset('warm', 'Warm evening', warm, 'ab'),
    preset('mono', 'Soft mono', NO_LOOK, 'cd'),
  ],
  ...more,
})

let router: Router
let app: ReturnType<typeof mount> | null = null

/** Any other screen of the app, with the toast as each has it. */
const Elsewhere = defineComponent({
  render: () => h('div', [h('p', 'Elsewhere'), h(SlidersToast)]),
})

async function open(at: string, answer: PresetCheck | ApiError = check()) {
  if (answer instanceof ApiError) fake.getPresets.mockRejectedValue(answer)
  else fake.getPresets.mockResolvedValue(answer)
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'home', component: Elsewhere },
      { path: '/login', name: 'login', component: Elsewhere },
      { path: '/presets', name: 'presets', component: PresetsView },
      { path: '/presets/:id/define', name: 'define', component: DefineView, props: true },
    ],
  })
  await router.push(at)
  app = mount(RouterView, { attachTo: document.body, global: { plugins: [router] } })
  await flushPromises()
}
const go = async (to: Parameters<Router['push']>[0]): Promise<void> => {
  await router.push(to)
  await flushPromises()
}

const all = (part: string): HTMLElement[] => [
  ...document.querySelectorAll<HTMLElement>(`[data-part="${part}"]`),
]
const one = (part: string): HTMLElement => {
  const [found] = all(part)
  if (!found) throw new Error(`No ${part} on the page.`)
  return found
}
const said = (element: Element | undefined): string =>
  (element?.textContent ?? '').replace(/\s+/g, ' ').trim()
const button = (label: string): HTMLButtonElement => {
  const found = [...document.querySelectorAll<HTMLButtonElement>('button, a')].find((each) =>
    said(each).startsWith(label),
  )
  if (!found) throw new Error(`No button ${label}.`)
  return found
}
const click = async (element: HTMLElement): Promise<void> => {
  element.click()
  await flushPromises()
}
const press = async (name: string, more: KeyboardEventInit = {}): Promise<void> => {
  const target = document.activeElement ?? document.body
  target.dispatchEvent(
    new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true, ...more }),
  )
  await flushPromises()
}
const tab = (label: string): HTMLElement =>
  [...document.querySelectorAll<HTMLElement>('[role="tab"]')].find((each) => said(each) === label)!
/** Reka UI takes the press as it goes down. */
const toTab = async (label: string): Promise<void> => {
  tab(label).dispatchEvent(new MouseEvent('mousedown', { button: 0, bubbles: true }))
  await flushPromises()
}
const heardPoint = (at: number): string => point(at).getAttribute('aria-valuetext') ?? ''
const point = (at: number): HTMLElement =>
  document.querySelector<HTMLElement>(`[data-point="${at}"]`)!
const slider = (name: string): HTMLInputElement =>
  document.querySelector<HTMLInputElement>(`input[type="range"][id="slider-${name}"]`)!
const move = async (name: string, to: number): Promise<void> => {
  const input = slider(name)
  input.value = String(to)
  input.dispatchEvent(new Event('input', { bubbles: true }))
  await flushPromises()
}
const moveAll = async (to = SLIDERS): Promise<void> => {
  for (const [name, value] of Object.entries(to)) await move(name, value)
}
const pictures = (kind: string): HTMLImageElement[] => [
  ...document.querySelectorAll<HTMLImageElement>(`img[src$="/${kind}"]`),
]
const filters = (kind: string): string[] => pictures(kind).map((each) => each.style.filter)

beforeEach(() => {
  sessionStorage.clear()
  setActivePinia(createPinia())
  fake.getPresets.mockReset()
  fake.savePresetLook.mockReset()
  fake.savePresetLook.mockImplementation(async (_id: string, sent: PresetLook) => sent)
})
afterEach(() => {
  app?.unmount()
  app = null
  vi.useRealTimers()
})

describe('all photos', () => {
  it('stand as pairs, Lightroom’s above and image-roll’s below, from reduced pictures', async () => {
    await open('/presets/warm/define')
    expect(said(one('define-title'))).toBe('Define Warm evening Passes 2 of 3')
    const pairs = all('pair')
    expect(pairs.map((each) => each.getAttribute('aria-label'))).toEqual([
      'Open DSCF4103, Passes',
      'Open DSCF4108, Passes',
      'Open DSCF4112, Not compared',
    ])
    expect([...pairs[0]!.querySelectorAll('img')].map((each) => each.getAttribute('src'))).toEqual([
      `/api/presets/pictures/${key('a')}/lightroom-reduced`,
      `/api/presets/pictures/${key('a')}/ours-reduced`,
    ])
    // Two empty places, so the pair keeps its shape.
    expect(pairs[2]!.querySelectorAll('img')).toHaveLength(0)
    expect(pairs[2]!.querySelectorAll('[data-part="pair-picture"]')).toHaveLength(2)
  })

  it('follow the sliders on image-roll’s pictures alone', async () => {
    await open('/presets/warm/define')
    expect(filters('ours-reduced')).toEqual(['', ''])
    expect(document.querySelector('filter')).toBeNull()
    await moveAll()
    expect(filters('ours-reduced')).toEqual([FILTER, FILTER])
    expect(filters('lightroom-reduced')).toEqual(['', ''])
    expect(document.querySelectorAll('filter#tone-20-35-m25')).toHaveLength(1)
  })

  it('show the preset without the sliders while the button is held', async () => {
    await open('/presets/warm/define', check(LOOK))
    const hold = button('Hold to see without')
    hold.dispatchEvent(new MouseEvent('pointerdown', { button: 0, bubbles: true }))
    await flushPromises()
    expect(filters('ours-reduced')).toEqual(['', ''])
    expect(slider('shadows').value).toBe('20')
    window.dispatchEvent(new Event('pointerup'))
    await flushPromises()
    expect(filters('ours-reduced')).toEqual([FILTER, FILTER])
  })

  it('leave a pair empty when a picture of it does not load', async () => {
    await open('/presets/warm/define')
    all('pair')[0]!.querySelector('img')!.dispatchEvent(new Event('error'))
    await flushPromises()
    expect(all('pair')[0]!.querySelectorAll('img')).toHaveLength(0)
    expect(all('pair')[1]!.querySelectorAll('img')).toHaveLength(2)
  })
})

describe('the panel', () => {
  it('starts with nothing to do, and says so', async () => {
    await open('/presets/warm/define')
    expect(said(one('sliders-said'))).toBe('No change yet.')
    for (const label of ['Hold to see without', 'Reset all', 'Save changes']) {
      expect(button(label).disabled).toBe(true)
    }
    const panel = said(one('sliders'))
    expect(panel).toContain(
      'For every photo with Warm evening. Its scores, Passes and Fails stay as they are.',
    )
  })

  it('writes a value with its sign and what it was, on the screen and by ear', async () => {
    await open('/presets/warm/define', check(LOOK))
    expect(said(one('sliders-said'))).toBe('Saved.')
    expect(slider('highlights').getAttribute('aria-valuetext')).toBe('−25')
    await move('highlights', -40)
    const row = slider('highlights').closest('.wslider')!
    expect(said(row.querySelector('[data-part="weight-value"]')!)).toBe('−40· was −25')
    expect(slider('highlights').getAttribute('aria-valuetext')).toBe('−40, was −25')
    // The fill runs from the middle to the thumb.
    expect(slider('highlights').style.getPropertyValue('--lo')).toBe('0.3')
    expect(slider('highlights').style.getPropertyValue('--hi')).toBe('0.5')
    expect(said(one('sliders-said'))).toBe('Not saved yet.')
  })

  it('saves them for the preset, says so, and hands the focus to the title', async () => {
    await open('/presets/warm/define')
    await moveAll()
    const save = button('Save changes')
    save.focus()
    await click(save)
    expect(fake.savePresetLook.mock.calls).toEqual([['warm', LOOK]])
    expect(said(one('sliders-said'))).toBe('Saved for every photo with Warm evening.')
    expect(said(one('define-title'))).toBe('Define Warm evening Passes 2 of 3 · adjusted')
    expect(document.activeElement).toBe(one('define-title'))
    expect(button('Save changes').disabled).toBe(true)
  })

  it('leaves the focus on a slider when a slow save ends', async () => {
    let answer!: (saved: PresetLook) => void
    fake.savePresetLook.mockReturnValueOnce(new Promise((done) => (answer = done)))
    await open('/presets/warm/define')
    await moveAll()
    const save = button('Save changes')
    save.focus()
    await click(save)
    slider('highlights').focus()
    answer(LOOK)
    await flushPromises()
    expect(said(one('sliders-said'))).toBe('Saved for every photo with Warm evening.')
    expect(document.activeElement).toBe(slider('highlights'))
  })

  it('sets it all back and saves nothing, with a toast, and the focus goes to the tab', async () => {
    await open('/presets/warm/define', check(LOOK))
    const zero = button('Reset all')
    zero.focus()
    await click(zero)
    expect(['shadows', 'midtone_contrast', 'highlights'].map((name) => slider(name).value)).toEqual(
      ['0', '0', '0'],
    )
    expect(document.activeElement).toBe(tab('Sliders'))
    expect(said(one('toast'))).toContain('Reset Warm evening.')
    expect(fake.savePresetLook).not.toHaveBeenCalled()
    expect(said(one('sliders-said'))).toBe('Not saved yet.')
    // What is saved still marks the preset.
    expect(said(one('define-title'))).toContain('adjusted')
    await click(button('Undo'))
    expect(slider('shadows').value).toBe('20')
    expect(said(one('sliders-said'))).toBe('Saved.')
  })

  it('keeps the sliders and Save when saving fails, with the server’s reason', async () => {
    fake.savePresetLook.mockRejectedValue(
      new ApiError(503, 'catalogue_busy', 'The catalogue is busy.', 'Try again.'),
    )
    await open('/presets/warm/define')
    await moveAll()
    await click(button('Save changes'))
    const error = said(one('sliders').querySelector('[data-part="error"]')!)
    expect(error).toContain('The changes weren’t saved.')
    expect(error).toContain('They are still here, as you set them.')
    expect(error).toContain('The catalogue is busy. Try again.')
    expect(slider('shadows').value).toBe('20')
    expect(button('Save changes').disabled).toBe(false)
  })
})

describe('the Curve tab', () => {
  it('is the second of two, and the arrows go between them', async () => {
    await open('/presets/warm/define')
    expect([...document.querySelectorAll('[role="tab"]')].map(said)).toEqual(['Sliders', 'Curve'])
    expect(document.querySelector('[role="tablist"]')!.getAttribute('aria-label')).toBe('Look')
    expect(tab('Sliders').getAttribute('aria-selected')).toBe('true')
    expect(all('curve')).toHaveLength(0)
    tab('Sliders').focus()
    await press('ArrowRight')
    expect(document.activeElement).toBe(tab('Curve'))
    expect(tab('Curve').getAttribute('aria-selected')).toBe('true')
    expect(all('curve')).toHaveLength(1)
    expect(slider('shadows')).toBeNull()
  })

  it('moves image-roll’s pictures, and one save keeps the sliders and the curve', async () => {
    await open('/presets/warm/define')
    await move('shadows', 20)
    await toTab('Curve')
    await click(button('Add point'))
    await press('ArrowUp', { shiftKey: true })
    expect(filters('ours-reduced')).toEqual(Array(2).fill('url("#tone-20-0-0-128_138")'))
    expect(filters('lightroom-reduced')).toEqual(['', ''])
    await click(button('Save changes'))
    const saved = { ...NO_LOOK, shadows: 20, points: [[128, 138]] }
    expect(fake.savePresetLook.mock.calls).toEqual([['warm', saved]])
    expect(said(one('define-title'))).toContain('adjusted')
  })

  it('says which sliders are moved, for its line leaves them out', async () => {
    await open('/presets/warm/define')
    await toTab('Curve')
    expect(all('leaves-out')).toHaveLength(0)
    await toTab('Sliders')
    await move('shadows', 20)
    await move('highlights', -15)
    await toTab('Curve')
    expect(said(one('leaves-out'))).toBe(
      'The line leaves out the sliders: Shadows +20, Highlights −15.',
    )
    expect(one('curve-graph').getAttribute('aria-describedby')).toBe(one('leaves-out').id)
    expect(one('curve-line').getAttribute('d')).toMatch(/^M0 256.0L2 254.0L.*L256 0.0$/)
  })

  it('undoes one move after the other with Z, also from a number field', async () => {
    await open('/presets/warm/define', check(CURVED))
    await toTab('Curve')
    point(1).focus()
    await press('Delete')
    expect(said(one('toast'))).toContain('Removed point 1 of 2.')
    expect(document.activeElement).toBe(point(1))
    await press('Delete')
    // No point is left: the focus goes to the darkest tone.
    expect(document.activeElement).toBe(point(0))
    await press('z')
    expect(useSlidersStore().values.points).toEqual([[180, 190]])
    // The point that came back is the chosen one again.
    expect(document.activeElement).toBe(point(1))
    expect(said(one('curve-name'))).toBe('Point 1 of 1')
    expect(all('toast')).toHaveLength(0)
    document.querySelector<HTMLInputElement>('input[type="number"]:not(:disabled)')!.focus()
    await press('z')
    expect(useSlidersStore().values).toEqual(CURVED)
    await press('z')
    expect(useSlidersStore().values).toEqual(CURVED)
    expect(said(one('toast'))).toContain('Nothing to undo.')
    expect(() => button('Undo')).toThrow()
  })

  it('brings each move back with ⇧Z, until a new one is made', async () => {
    await open('/presets/warm/define', check(CURVED))
    await toTab('Curve')
    point(1).focus()
    await press('Delete')
    const removed = useSlidersStore().values
    await press('z')
    await press('Z', { shiftKey: true })
    expect(useSlidersStore().values).toEqual(removed)
    expect(all('toast')).toHaveLength(0)
    await press('Z', { shiftKey: true })
    expect(useSlidersStore().values).toEqual(removed)
    expect(said(one('toast'))).toContain('Nothing to redo.')
    await press('z')
    await toTab('Sliders')
    await move('highlights', -15)
    expect(useSlidersStore().canStepForward).toBe(false)
  })

  it('keeps the focus on a point when Undo takes away the one that had it', async () => {
    await open('/presets/warm/define', check(CURVED))
    await toTab('Curve')
    await click(button('Add point'))
    expect(heardPoint(2)).toMatch(/^in 126/)
    point(4).focus()
    await press('z')
    expect(document.activeElement).toBe(point(3))
  })

  it('puts the focus on the point that Undo in the toast brings back', async () => {
    await open('/presets/warm/define', check(CURVED))
    await toTab('Curve')
    point(2).focus()
    await press('Delete')
    button('Undo').focus()
    await click(button('Undo'))
    expect(document.activeElement).toBe(point(2))
    // By Z too, when the focus is on the toast that goes.
    await press('Delete')
    button('Undo').focus()
    await press('z')
    expect(document.activeElement).toBe(point(2))
    // On the Sliders tab there is no point: the first slider has it.
    await toTab('Sliders')
    await click(button('Reset all'))
    await click(button('Undo'))
    expect(document.activeElement).toBe(slider('shadows'))
  })

  it('takes the curve away with Reset curve and leaves the sliders', async () => {
    await open('/presets/warm/define', check({ ...CURVED, ...SLIDERS }))
    await toTab('Curve')
    await click(button('Reset curve'))
    expect(useSlidersStore().values).toEqual(LOOK)
    expect(said(one('toast'))).toContain('Reset the curve.')
    expect(button('Reset curve').disabled).toBe(true)
    await click(button('Undo'))
    expect(useSlidersStore().values).toEqual({ ...CURVED, ...SLIDERS })
  })

  it('leaves the arrows to a point, and says which photo L brought', async () => {
    await open('/presets/warm/define?photo=1', check(CURVED))
    await toTab('Curve')
    point(1).focus()
    await press('ArrowRight')
    expect(said(one('open-title'))).toBe('DSCF4103 Passes')
    expect(heardPoint(1)).toBe('in 73, out 74')
    await press('l')
    expect(said(one('open-title'))).toBe('DSCF4108 Passes')
    expect(document.activeElement).toBe(point(1))
  })

  it('comes back after an Undo in the toast, with the focus on the curve', async () => {
    await open('/presets/warm/define')
    await toTab('Curve')
    await click(button('Add point'))
    await press('Escape')
    expect(said(one('toast'))).toContain('Left Warm evening’s changes unsaved.')
    await click(button('Undo'))
    expect(tab('Curve').getAttribute('aria-selected')).toBe('true')
    expect(useSlidersStore().values.points).toEqual([[128, 128]])
    expect(document.activeElement).toBe(point(1))
  })
})

describe('the black and the white point', () => {
  /** A photo with these ends. jsdom draws no picture, so what is read of one is given here. */
  const tones = (dark: number, light: number): PictureTones =>
    read(Uint8ClampedArray.from([dark, 120, light].flatMap((tone) => [tone, tone, tone, 255])), 3)
  const reads = (letter: string, found: PictureTones | null): void => {
    const store = usePictureTonesStore()
    vi.spyOn(store, 'of').mockImplementation((asked) => known.get(asked))
    vi.spyOn(store, 'endsOf').mockImplementation((asked) => known.get(asked ?? '')?.ends ?? null)
    known.set(key(letter), found)
  }
  const known = new Map<string, PictureTones | null>()
  beforeEach(() => {
    known.clear()
    reads('a', tones(87, 200))
    reads('b', tones(3, 250))
  })
  const hint = (name: string): string =>
    said(document.getElementById(slider(name).getAttribute('aria-describedby')!)!)

  it('moves each photo from its own darkest tones, and one save keeps it with the rest', async () => {
    await open('/presets/warm/define')
    await move('shadows', 20)
    await toTab('Curve')
    await move('black_point', 40)
    expect(filters('ours-reduced')).toEqual([
      'url("#tone-20-0-0-b40-w0-e87_200")',
      'url("#tone-20-0-0-b40-w0-e3_250")',
    ])
    expect(filters('lightroom-reduced')).toEqual(['', ''])
    expect(document.querySelectorAll('filter')).toHaveLength(3)
    await click(button('Save changes'))
    const saved = { ...NO_LOOK, shadows: 20, black_point: 40 }
    expect(fake.savePresetLook.mock.calls).toEqual([['warm', saved]])
    expect(said(one('define-title'))).toContain('adjusted')
  })

  it('says in words what each does now, and that the line leaves it out', async () => {
    await open('/presets/warm/define')
    await toTab('Curve')
    expect(slider('black_point').getAttribute('aria-valuetext')).toBe('Off')
    expect(hint('black_point')).toBe('Off. Each photo keeps its own darkest tones.')
    await move('black_point', 40)
    await move('white_point', 100)
    expect(slider('black_point').getAttribute('aria-valuetext')).toBe('40, was off')
    expect(hint('black_point')).toBe(
      'Each photo’s darkest tones move towards black, and reach it at 100.',
    )
    expect(hint('white_point')).toBe('Each photo’s lightest tones become white.')
    expect(said(one('leaves-out'))).toBe(
      'The line leaves out the sliders: Black point 40, White point 100.',
    )
    useSlidersStore().change({ ...useSlidersStore().values, darkest: 30, lightest: 240 }, 'press')
    await flushPromises()
    expect(hint('black_point')).toBe(
      'Each photo’s darkest tones move towards tone 30, and reach it at 100.',
    )
    expect(hint('white_point')).toBe('Each photo’s lightest tones become tone 240.')
  })

  it('goes back with Z, a run of one slider at a time, and with Reset all', async () => {
    await open('/presets/warm/define')
    await toTab('Curve')
    for (const to of [10, 20, 30]) await move('black_point', to)
    slider('black_point').dispatchEvent(new Event('change', { bubbles: true }))
    await move('white_point', 5)
    await press('z')
    expect(useSlidersStore().values).toEqual({ ...NO_LOOK, black_point: 30 })
    slider('black_point').focus()
    await press('z')
    expect(useSlidersStore().values).toEqual(NO_LOOK)
    await move('black_point', 60)
    await click(button('Reset all'))
    expect(slider('black_point').value).toBe('0')
    await click(button('Undo'))
    expect(slider('black_point').value).toBe('60')
  })

  it('leaves a photo that can’t be read alone, and says so', async () => {
    known.set(key('b'), null)
    await open('/presets/warm/define')
    await toTab('Curve')
    await move('black_point', 40)
    expect(filters('ours-reduced')).toEqual(['url("#tone-0-0-0-b40-w0-e87_200")', ''])
    expect(said(one('unread'))).toBe('1 photo can’t be read, and gets no black or white point.')
  })

  it('has every picture read when a saved look has a point, and none without', async () => {
    const ask = vi.spyOn(usePictureTonesStore(), 'ask')
    const asked = (): string[] => ask.mock.calls.flatMap(([keys]) => [...keys])
    await open('/presets/warm/define')
    expect(asked()).toEqual([])
    app!.unmount()
    await open('/presets/warm/define', check({ ...NO_LOOK, white_point: 5 }))
    expect(asked()).toEqual([key('a'), key('b')])
  })

  it('shows the clipped tones in the photo’s place, with C and with its button', async () => {
    await open('/presets/warm/define')
    await press('c')
    expect(filters('ours-reduced')).toEqual(Array(2).fill('url("#clipping-tone-0-0-0")'))
    expect(filters('lightroom-reduced')).toEqual(['', ''])
    expect(said(one('define-view'))).toContain('Lightroom above, what image-roll clips below')
    await toTab('Curve')
    expect(button('Show clipping').getAttribute('aria-pressed')).toBe('true')
    await move('black_point', 40)
    expect(filters('ours-reduced')[0]).toBe('url("#clipping-tone-0-0-0-b40-w0-e87_200")')
    await click(all('pair')[0]!)
    expect(all('pane').map(said)).toEqual(['Lightroom', 'Clipping'])
    expect(pictures('ours')[0]!.alt).toBe('The clipped tones of DSCF4103, Warm evening')
    // Held, it shows what was clipped before the changes.
    const hold = button('Hold to see without')
    hold.dispatchEvent(new MouseEvent('pointerdown', { button: 0, bubbles: true }))
    await flushPromises()
    expect(filters('ours')).toEqual(['url("#clipping-tone-0-0-0")'])
    window.dispatchEvent(new Event('pointerup'))
    await click(button('Show clipping'))
    expect(all('pane').map(said)).toEqual(['Lightroom', 'image-roll, adjusted'])
    // Another preset starts with the photos.
    await press('c')
    await go('/presets/mono/define')
    expect(filters('ours-reduced')).toEqual(['', ''])
  })

  it('shows image-roll’s version when C is pressed while Lightroom’s is up', async () => {
    await open('/presets/warm/define?photo=1')
    await press('s')
    await press('f')
    window.dispatchEvent(new KeyboardEvent('keyup', { key: 'f' }))
    await flushPromises()
    expect(all('pane')[0]!.style.visibility).not.toBe('hidden')
    await press('c')
    expect(all('pane')[0]!.style.visibility).toBe('hidden')
  })

  it('says on the Presets page when a photo can’t be read, and never calls it adjusted', async () => {
    known.set(key('a'), null)
    await open('/presets', check({ ...NO_LOOK, black_point: 100 }))
    usePresetsStore().toPreset(1)
    usePresetsStore().toPhoto(0)
    await flushPromises()
    const tag = (): string => said(one('photo-box').querySelector('[data-part="tag"]')!)
    expect(filters('ours')).toEqual([''])
    expect(tag()).toBe('image-roll')
    expect(said(one('adjusted'))).toContain('Black point 100')
    expect(said(one('unread'))).toBe('1 photo can’t be read, and gets no black or white point.')
    await press('l')
    expect(filters('ours')).toEqual(['url("#tone-0-0-0-b100-w0-e3_250")'])
    expect(tag()).toBe('image-roll, adjusted')
    // A slider needs nothing of the photo, so it is on that picture all the same.
    app!.unmount()
    await open('/presets', check({ ...LOOK, black_point: 100 }))
    usePresetsStore().toPreset(1)
    usePresetsStore().toPhoto(0)
    await flushPromises()
    expect(filters('ours')).toEqual([FILTER])
    expect(tag()).toBe('image-roll, adjusted')
  })

  it('does not call an open photo adjusted in the define view either', async () => {
    known.set(key('a'), null)
    await open('/presets/warm/define?photo=1', check({ ...NO_LOOK, black_point: 100 }))
    expect(all('pane').map(said)).toEqual(['Lightroom', 'image-roll'])
    await press('l')
    expect(all('pane').map(said)).toEqual(['Lightroom', 'image-roll, adjusted'])
  })

  it('is heard when C shows and hides the clipped tones, on either tab', async () => {
    await open('/presets/warm/define')
    expect(said(one('open-said'))).toBe('')
    slider('shadows').focus()
    await press('c')
    expect(one('open-said').getAttribute('role')).toBe('status')
    expect(said(one('open-said'))).toBe('Clipping shown')
    await press('c')
    expect(said(one('open-said'))).toBe('Clipping hidden')
    await toTab('Curve')
    await press('c')
    expect(said(one('open-said'))).toBe('Clipping shown')
    await go('/presets/mono/define')
    expect(said(one('open-said'))).toBe('')
  })

  it('is heard at each press of C, also when the button was pressed in between', async () => {
    await open('/presets/warm/define')
    await toTab('Curve')
    for (const [by, words] of [
      ['C', 'Clipping shown'],
      // The button says its own state, and the next C has to be a change of the text.
      ['the button', ''],
      ['C', 'Clipping shown'],
      ['C', 'Clipping hidden'],
      ['the button', ''],
      ['C', 'Clipping hidden'],
    ]) {
      await (by === 'C' ? press('c') : click(button('Show clipping')))
      expect(said(one('open-said'))).toBe(words)
    }
  })

  it('marks the preset adjusted on the Presets page, on every picture and in the facts', async () => {
    await open('/presets', check({ ...NO_LOOK, black_point: 40 }))
    usePresetsStore().toPreset(1)
    usePresetsStore().toPhoto(0)
    await flushPromises()
    expect(said(one('of-preset'))).toBe('Warm evening Passes 2 of 3 · adjusted')
    const FOGGY = 'url("#tone-0-0-0-b40-w0-e87_200")'
    expect(filters('ours')).toEqual([FOGGY])
    expect(filters('small')).toEqual([FOGGY, 'url("#tone-0-0-0-b40-w0-e3_250")'])
    expect(document.querySelectorAll('filter')).toHaveLength(2)
    expect([...one('adjusted').querySelectorAll('li')].map(said).slice(3)).toEqual([
      'Black point 40',
    ])
    await press('d')
    expect(filters('ours')).toEqual([''])
  })
})

describe('a finger on an open photo', () => {
  /** True when the page kept the touch from the browser, which makes no fling of it then. */
  const kept = (): boolean => {
    const touch = new Event('touchstart', { bubbles: true, cancelable: true })
    pictures('ours')[0]!.dispatchEvent(touch)
    return touch.defaultPrevented
  }

  it('is ours alone while the photo is zoomed, and scrolls the page when it is not', async () => {
    await open('/presets/warm/define?photo=1')
    expect(kept()).toBe(false)
    await press('+')
    expect(kept()).toBe(true)
    await press('0')
    expect(kept()).toBe(false)
  })

  it('does the same on the Presets page', async () => {
    await open('/presets')
    usePresetsStore().toPreset(1)
    usePresetsStore().toPhoto(0)
    await flushPromises()
    expect(kept()).toBe(false)
    await press('+')
    expect(kept()).toBe(true)
  })
})

describe('one photo open', () => {
  const panes = (): string[] => all('pane').map((each) => said(each))
  const hidden = (): boolean => all('pane')[0]!.style.visibility === 'hidden'

  it('opens from its pair with both versions, and goes back to that pair', async () => {
    await open('/presets/warm/define')
    await moveAll()
    await click(all('pair')[1]!)
    expect(router.currentRoute.value.fullPath).toBe('/presets/warm/define?photo=2')
    expect(all('pair')).toHaveLength(0)
    expect(panes()).toEqual(['Lightroom', 'image-roll, adjusted'])
    expect(hidden()).toBe(false)
    expect(pictures('ours').map((each) => each.getAttribute('src'))).toEqual([
      `/api/presets/pictures/${key('b')}/ours`,
    ])
    expect(filters('ours')).toEqual([FILTER])
    expect(filters('lightroom')).toEqual([''])
    expect(document.activeElement).toBe(one('open-title'))
    expect(said(one('open-title'))).toBe('DSCF4108 Passes')

    await click(button('Show all photos'))
    expect(document.activeElement).toBe(all('pair')[1])
    expect(slider('shadows').value).toBe('20')
  })

  it('names image-roll’s version without the word when nothing is adjusted', async () => {
    await open('/presets/warm/define?photo=1')
    expect(panes()).toEqual(['Lightroom', 'image-roll'])
  })

  it('goes through the photos by key and by button, with the sliders as they stand', async () => {
    await open('/presets/warm/define?photo=1')
    await moveAll()
    ;(document.activeElement as HTMLElement).blur()
    await press('l')
    expect(said(one('open-title'))).toBe('DSCF4108 Passes')
    expect(document.activeElement).toBe(one('open-title'))
    await press('ArrowLeft')
    expect(said(one('open-title'))).toBe('DSCF4103 Passes')
    expect(button('Previous photo').disabled).toBe(true)
    await click(button('Next photo'))
    const next = button('Next photo')
    next.focus()
    await click(next)
    // The last photo: the button that turned off hands the focus to the other one.
    expect(button('Next photo').disabled).toBe(true)
    expect(document.activeElement).toBe(button('Previous photo'))
    expect(slider('shadows').value).toBe('20')
  })

  it('leaves the arrows and the focus to a slider, and says which photo L brought', async () => {
    await open('/presets/warm/define?photo=1')
    slider('shadows').focus()
    await press('ArrowRight')
    expect(said(one('open-title'))).toBe('DSCF4103 Passes')
    await press('l')
    expect(said(one('open-title'))).toBe('DSCF4108 Passes')
    expect(document.activeElement).toBe(slider('shadows'))
    expect(said(one('open-said'))).toBe('DSCF4108, Passes, 2 of 3')
  })

  it('shows one large picture with S, which F and a press switch', async () => {
    await open('/presets/warm/define?photo=1')
    expect(button('Side by side').getAttribute('aria-pressed')).toBe('true')
    expect(button('Show Lightroom').disabled).toBe(true)
    await press('f')
    expect(hidden()).toBe(false)
    await press('s')
    expect(button('Side by side').getAttribute('aria-pressed')).toBe('false')
    expect(hidden()).toBe(true)
    await press('f')
    window.dispatchEvent(new KeyboardEvent('keyup', { key: 'f' }))
    await flushPromises()
    expect(hidden()).toBe(false)
    expect(button('Show Lightroom').getAttribute('aria-pressed')).toBe('true')
    // The next photo starts with image-roll's version, and stays one picture.
    await press('l')
    expect(hidden()).toBe(true)
  })

  it('zooms both pictures at the same place', async () => {
    await open('/presets/warm/define?photo=1')
    const moved = (): string[] =>
      [...document.querySelectorAll<HTMLElement>('[data-version]')].map((each) => {
        const holder = each.closest<HTMLElement>('[style*="transform"]')
        return holder?.style.transform ?? ''
      })
    await press('+')
    await press('ArrowRight', { shiftKey: true })
    const [lightroom, ours] = moved()
    expect(lightroom).toContain('scale(2)')
    expect(lightroom).not.toContain('translate(0%, 0%)')
    expect(ours).toBe(lightroom)
    expect(said(one('zoom'))).toBe('2×')
    await press('0')
    expect(said(one('zoom'))).toBe('1×')
  })

  it('says why there is no picture, and turns the buttons off', async () => {
    await open('/presets/warm/define?photo=3')
    const place = said(one('no-photo'))
    expect(place).toContain('Not compared')
    expect(place).toContain('The two pictures do not show the same photo.')
    for (const label of ['Side by side', 'Show Lightroom', 'Zoom in']) {
      expect(button(label).disabled).toBe(true)
    }
  })

  it('says so when a picture does not load, and asks again', async () => {
    await open('/presets/warm/define?photo=1')
    pictures('ours')[0]!.dispatchEvent(new Event('error'))
    await flushPromises()
    expect(said(one('no-photo'))).toBe('The pictures didn’t load.')
    const asked = fake.getPresets.mock.calls.length
    await click(button('Load the pictures again'))
    expect(fake.getPresets.mock.calls.length).toBe(asked + 1)
    expect(pictures('ours')).toHaveLength(1)
  })

  describe('when a newer check comes', () => {
    /** The photos of Warm evening in the newer check. */
    const comes = async (change: (photos: PresetPhoto[]) => PresetPhoto[]): Promise<void> => {
      const now = check()
      now.presets[1]!.photos = change(now.presets[1]!.photos)
      fake.getPresets.mockResolvedValue(now)
      await usePresetsStore().load()
      await flushPromises()
    }

    it('stays open by its name, and the address follows', async () => {
      await open('/presets/warm/define?photo=2')
      await press('+')
      await comes((photos) => [photo('DSCF4099', 'passes', 'e'), ...photos])
      expect(said(one('open-title'))).toBe('DSCF4108 Passes')
      expect(router.currentRoute.value.fullPath).toBe('/presets/warm/define?photo=3')
      expect(said(one('zoom'))).toBe('2×')
      ;(document.activeElement as HTMLElement).blur()
      await press('h')
      expect(said(one('open-title'))).toBe('DSCF4103 Passes')
    })

    it('gives way to the pairs when it is gone', async () => {
      await open('/presets/warm/define?photo=2')
      await comes((photos) => [photos[0]!, photos[2]!])
      expect(all('pair')).toHaveLength(2)
      expect(router.currentRoute.value.fullPath).toBe('/presets/warm/define')
      expect(document.activeElement).toBe(one('define-title'))
    })
  })

  it.each(['0', '4', '1.5', 'x', ''])('shows all photos for the photo %s', async (odd) => {
    await open(`/presets/warm/define?photo=${odd}`)
    expect(all('pair')).toHaveLength(3)
  })
})

describe('leaving', () => {
  it('puts unsaved sliders back, says so, and Undo goes back to them and the photo', async () => {
    await open('/presets/warm/define?photo=2')
    await moveAll()
    await press('Escape')
    expect(router.currentRoute.value.name).toBe('presets')
    expect(said(one('toast'))).toContain('Left Warm evening’s changes unsaved.')
    expect(filters('ours')).toEqual([''])
    await click(button('Undo'))
    expect(router.currentRoute.value.fullPath).toBe('/presets/warm/define?photo=2')
    expect(slider('shadows').value).toBe('20')
    expect(document.activeElement).toBe(slider('shadows'))
    expect(all('toast')).toHaveLength(0)
  })

  it('returns to the preset it defined, with the focus on its button', async () => {
    await open('/presets/mono/define')
    await click(button('Back to presets'))
    expect(usePresetsStore().preset?.id).toBe('mono')
    expect(document.activeElement).toBe(button('Define preset'))
    expect(all('toast')).toHaveLength(0)
  })

  it('starts at the title again after an Undo inside the view', async () => {
    await open('/presets/warm/define')
    await moveAll()
    await go('/presets/mono/define')
    await click(button('Undo'))
    expect(document.activeElement).toBe(slider('shadows'))
    await go('/')
    await go('/presets/mono/define')
    expect(document.activeElement).toBe(one('define-title'))
  })

  it('steps back in the preset on screen after “Nothing to redo.”, and goes to no other', async () => {
    await open('/presets/warm/define')
    await moveAll()
    await go('/presets/mono/define')
    const store = useSlidersStore()
    store.dismiss(store.toast!.id)
    await flushPromises()
    await move('shadows', 10)
    await press('Z', { shiftKey: true })
    expect(said(one('toast'))).toContain('Nothing to redo.')
    await press('z')
    expect(router.currentRoute.value.path).toBe('/presets/mono/define')
    expect(store.values.shadows).toBe(0)
    await press('z')
    await press('z')
    expect(said(one('toast'))).toContain('Nothing to undo.')
    expect(router.currentRoute.value.path).toBe('/presets/mono/define')
  })

  it('gives way to a press on a roll that only moved on', async () => {
    await open('/presets/warm/define')
    await moveAll()
    await go('/')
    expect(all('toast')).toHaveLength(1)
    useSheetStore().quietPresses += 1
    await flushPromises()
    expect(all('toast')).toHaveLength(0)
    await press('z')
    expect(router.currentRoute.value.name).toBe('home')
  })

  it('undoes with Z on the Presets page, also after the toast has gone', async () => {
    await open('/presets/warm/define')
    await moveAll()
    await press('Escape')
    const store = useSlidersStore()
    store.dismiss(store.toast!.id)
    await flushPromises()
    await press('z')
    expect(router.currentRoute.value.name).toBe('define')
    expect(slider('shadows').value).toBe('20')
  })

  it('says it on another screen too, where Z is the sliders’ only while the toast shows', async () => {
    await open('/presets/warm/define')
    await moveAll()
    await go('/')
    expect(said(one('toast'))).toContain('Left Warm evening’s changes unsaved.')
    const store = useSlidersStore()
    const event = new KeyboardEvent('keydown', { key: 'z', bubbles: true, cancelable: true })
    const toast = store.toast!.id
    store.dismiss(toast)
    await flushPromises()
    document.body.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(false)
    expect(router.currentRoute.value.name).toBe('home')
  })

  it('gives way to a newer toast of the sheet', async () => {
    await open('/presets/warm/define')
    await moveAll()
    await go('/')
    useSheetStore().toast = { id: 1, text: 'Kept DSCF4103.', undo: true }
    await flushPromises()
    expect(all('toast')).toHaveLength(0)
  })

  it('counts another preset’s address as leaving', async () => {
    await open('/presets/warm/define')
    await moveAll()
    await go('/presets/mono/define')
    expect(said(one('define-title'))).toContain('Define Soft mono')
    expect(slider('shadows').value).toBe('0')
    expect(said(one('toast'))).toContain('Left Warm evening’s changes unsaved.')
  })

  it('keeps them for the login that follows a session’s end', async () => {
    await open('/presets/warm/define')
    await moveAll()
    await go({ name: 'login', query: { next: '/presets/warm/define' } })
    expect(all('toast')).toHaveLength(0)
    await go('/presets/warm/define')
    expect(slider('shadows').value).toBe('20')
    expect(said(one('sliders-said'))).toBe('Not saved yet.')
  })

  it('drops them when the reader logs out', async () => {
    await open('/presets/warm/define')
    await moveAll()
    await go('/login')
    await go('/presets/warm/define')
    expect(slider('shadows').value).toBe('0')
  })
})

describe('an address with nothing to define', () => {
  it.each(['gone', 'none'])('says so for %s, with the way back', async (id) => {
    await open(`/presets/${id}/define`)
    expect(said(one('nothing'))).toContain('There is no preset to define here')
    expect(all('sliders')).toHaveLength(0)
    await click(button('Back to presets'))
    expect(router.currentRoute.value.name).toBe('presets')
  })

  it('shows why the presets did not load', async () => {
    await open('/presets/warm/define', new ApiError(0, 'unreachable', 'No answer.'))
    expect(said(one('error'))).toContain('The presets didn’t load.')
    expect(all('nothing')).toHaveLength(0)
    fake.getPresets.mockResolvedValue(check())
    await click(button('Load presets again'))
    expect(all('pair')).toHaveLength(3)
  })
})

describe('an adjusted preset on the Presets page', () => {
  const adjusted = async () => {
    await open('/presets', check(LOOK))
    usePresetsStore().toPreset(1)
    usePresetsStore().toPhoto(0)
    await flushPromises()
  }

  it('has the word after its count, and its values first in the facts', async () => {
    await adjusted()
    expect(said(one('of-preset'))).toBe('Warm evening Passes 2 of 3 · adjusted')
    expect(all('preset').map(said)).toEqual([
      'No preset 2 of 3',
      'Warm evening Passes 2 of 3 · adjusted',
      'Soft mono Passes 2 of 3',
    ])
    const first = one('preset-facts').firstElementChild!
    expect(said(first)).toContain('Warm evening is adjusted')
    expect([...first.querySelectorAll('li')].map(said)).toEqual([
      'Shadows +20',
      'Midtone contrast +35',
      'Highlights −25',
    ])
    expect(said(first)).toContain('The check compared it without the changes.')
  })

  it('has the sliders on image-roll’s pictures and in the split, and not in the map', async () => {
    await adjusted()
    const tags = (): string[] =>
      [...one('photo-box').querySelectorAll('[data-part="tag"]')].map(said)
    expect(filters('small')).toEqual([FILTER, FILTER])
    expect(filters('ours')).toEqual([FILTER])
    expect(filters('lightroom')).toEqual([''])
    expect(tags()).toEqual(['image-roll, adjusted'])
    await press('s')
    expect(tags()).toEqual(['Lightroom', 'image-roll, adjusted'])
    expect(filters('ours')).toEqual([FILTER])
    await press('d')
    expect(tags()).toEqual(['Difference map, without the changes'])
    expect(filters('ours')).toEqual([''])
  })

  it('is adjusted by a curve alone, and the facts have its levels and points', async () => {
    await open('/presets', check({ ...CURVED, lightest: 240 }))
    usePresetsStore().toPreset(1)
    usePresetsStore().toPhoto(0)
    await flushPromises()
    expect(said(one('of-preset'))).toBe('Warm evening Passes 2 of 3 · adjusted')
    expect(filters('ours')).toEqual(['url("#tone-0-0-0-d10-l240-72_74-180_190")'])
    expect([...one('adjusted').querySelectorAll('li')].map(said).slice(3)).toEqual([
      'Darkest tone 10',
      'Point 1 of 2, 72 to 74',
      'Point 2 of 2, 180 to 190',
      'Lightest tone 240',
    ])
  })

  it('leaves a preset with no sliders and "No preset" as they were', async () => {
    await adjusted()
    await press('j')
    expect(filters('ours')).toEqual([''])
    expect(document.querySelector('filter')).toBeNull()
    expect(all('adjusted')).toHaveLength(0)
    expect(said(one('photo-box'))).toBe('image-roll')
  })

  it('opens the view with A or its button, and has neither for "No preset"', async () => {
    await adjusted()
    await press('a')
    expect(router.currentRoute.value.fullPath).toBe('/presets/warm/define')
    await press('Escape')
    await press('k')
    expect(said(one('of-preset'))).toContain('No preset')
    expect(all('define')).toHaveLength(0)
    await press('a')
    expect(router.currentRoute.value.name).toBe('presets')
  })
})
