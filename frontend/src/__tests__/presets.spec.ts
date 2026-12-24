// The Presets page (mockup 261223-preset-comparison, option C): the store and its questions to
// the server, the words of every state, the switch, the split, the map and the zoom, by key and
// by press. These tests mount the real components.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import type { Preset, PresetCheck, PresetPhoto, PresetResult, PresetState } from '@/api/types'
import {
  firstPlace,
  photoIn,
  pictureUrl,
  presetCounts,
  proportions,
  samePlace,
  stepOf,
  wholeShares,
} from '@/lib/presets'
import { CHECK_POLL_MS, usePresetsStore } from '@/stores/presets'
import PresetsView from '@/views/PresetsView.vue'

const fake = vi.hoisted(() => ({ getPresets: vi.fn() }))

vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const key = (letter: string): string => letter.repeat(64)

const result = (letter: string, overrides: Partial<PresetResult> = {}): PresetResult => ({
  key: key(letter),
  width: 1200,
  height: 800,
  typical: 0.8,
  worst: 1.2,
  judged: 0.96,
  within: 1,
  seen: 0,
  over: 0,
  kinds: [{ name: 'blues', typical: 0.6, direction: null }],
  spot: { across: 0.3, down: 0.6, side: 0.06, mean: 1.5 },
  ...overrides,
})

const photo = (
  name: string,
  state: PresetState,
  found: PresetResult | null = null,
  why: Partial<PresetPhoto> = {},
): PresetPhoto => ({ name, state, reason: null, hint: null, result: found, ...why })

const preset = (
  name: string | null,
  state: PresetState,
  photos: PresetPhoto[],
  why: Partial<Preset> = {},
): Preset => ({
  id: name === null ? 'none' : `id-${name}`,
  name,
  state,
  unjudged: photos.filter((each) => each.result === null).length,
  reason: null,
  hint: null,
  photos,
  ...why,
})

const FAILING = result('b', {
  typical: 4.6,
  worst: 6,
  within: 0.1,
  seen: 0.64,
  over: 0.26,
  kinds: [
    { name: 'yellows', typical: 5, direction: 'redder and paler' },
    { name: 'greys', typical: 4.5, direction: null },
    { name: 'blues', typical: 0.9, direction: 'redder' },
    { name: 'reds', typical: 0.5, direction: null },
    { name: 'teals', typical: 0.1, direction: null },
  ],
})

const check = (overrides: Partial<PresetCheck> = {}): PresetCheck => ({
  folder: 'lightroom-exports',
  running: null,
  finished_at: '2026-12-23T13:00:00+00:00',
  stopped: null,
  limits: { typical: 2, worst: 5 },
  presets: [
    preset(null, 'passes', [
      photo('DSCF4103', 'passes', result('0', { typical: 0.1, worst: 0.6 })),
      photo('DSCF4112', 'passes', result('1')),
    ]),
    preset('Clean sky', 'photo_missing', [
      photo('DSCF4103', 'passes', result('2')),
      photo('DSCF4112', 'photo_missing'),
    ]),
    preset('Faded green', 'fails', [
      photo('DSCF4103', 'fails', FAILING),
      photo('DSCF4112', 'passes', result('c')),
    ]),
    preset('Soft mono', 'not_judged', [
      photo('DSCF4103', 'passes', result('4')),
      photo('DSCF4112', 'not_judged', null, {
        reason: 'DSCF4112: the two pictures do not show the same photo.',
        hint: 'Export it again.',
      }),
    ]),
  ],
  ...overrides,
})

const mounted: { unmount: () => void }[] = []

async function open(answer: PresetCheck | ApiError = check()) {
  if (answer instanceof ApiError) fake.getPresets.mockRejectedValue(answer)
  else fake.getPresets.mockResolvedValue(answer)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'home', component: { template: '<p />' } },
      { path: '/presets', name: 'presets', component: { template: '<p />' } },
    ],
  })
  await router.push('/presets')
  const wrapper = mount(PresetsView, { attachTo: document.body, global: { plugins: [router] } })
  mounted.push(wrapper)
  await flushPromises()
  return wrapper
}

const press = async (name: string, more: KeyboardEventInit = {}): Promise<void> => {
  const target = document.activeElement ?? document.body
  target.dispatchEvent(
    new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true, ...more }),
  )
  await flushPromises()
}
const release = async (name: string): Promise<void> => {
  window.dispatchEvent(new KeyboardEvent('keyup', { key: name }))
  await flushPromises()
}

const part = (name: string): HTMLElement => {
  const found = document.querySelector<HTMLElement>(`[data-part="${name}"]`)
  if (!found) throw new Error(`No ${name} on the page.`)
  return found
}
const has = (name: string): boolean => document.querySelector(`[data-part="${name}"]`) !== null
const said = (element: Element): string => (element.textContent ?? '').replace(/\s+/g, ' ').trim()
const act = (name: string): HTMLButtonElement =>
  document.querySelector<HTMLButtonElement>(`[data-act="${name}"]`)!
const shows = (): string | undefined => part('photo-box').dataset.shows
const title = (): string => said(part('photo-title'))

beforeEach(() => {
  setActivePinia(createPinia())
  fake.getPresets.mockReset()
})
afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.useRealTimers()
})

describe('what the page works out', () => {
  it('names the step a score is on by its one decimal', () => {
    expect([0.9, 1, 2, 2.1, 5, 5.1].map(stepOf)).toEqual([
      'none',
      'just',
      'just',
      'glance',
      'glance',
      'another',
    ])
  })

  it('counts no verdict as not finished, and No preset as no preset', () => {
    expect(presetCounts(check())).toEqual({ presets: 3, pass: 0, fail: 1, unfinished: 2 })
  })

  it('opens at the first failure, else at the first preset', () => {
    expect(firstPlace(check())).toEqual({ preset: 2, photo: 0 })
    expect(firstPlace(check({ presets: check().presets.slice(0, 2) }))).toEqual({
      preset: 1,
      photo: 0,
    })
    expect(firstPlace(check({ presets: [] }))).toEqual({ preset: 0, photo: 0 })
  })

  it('keeps the place in a newer check, by what it is and not by where it was', () => {
    const now = check({ presets: [preset('New', 'waiting', []), ...check().presets] })
    expect(samePlace(check(), { preset: 2, photo: 1 }, now)).toEqual({ preset: 3, photo: 1 })
    const fewer = check({ presets: check().presets.slice(0, 2) })
    expect(samePlace(check(), { preset: 2, photo: 1 }, fewer)).toEqual({ preset: 1, photo: 0 })
  })

  it('tells two photos of one name apart by their place', () => {
    const twins = check({
      presets: [preset('A', 'fails', [photo('a', 'fails'), photo('a', 'passes')])],
    })
    expect(samePlace(twins, { preset: 0, photo: 1 }, twins)).toEqual({ preset: 0, photo: 1 })
    expect(photoIn(twins.presets[0], 'missing')).toBe(0)
  })

  it('never says 0% of a step the map draws', () => {
    expect(wholeShares(result('a', { within: 0.998, seen: 0.002, over: 0 }))).toEqual({
      within: 100,
      seen: 'less',
      over: 0,
    })
    expect(wholeShares(FAILING)).toEqual({ within: 10, seen: 64, over: 26 })
    expect(wholeShares(result('a', { within: 0.001, seen: 0.5, over: 0.499 }))).toEqual({
      within: 'less',
      seen: 50,
      over: 50,
    })
  })

  it('knows a photo’s proportions from any preset that has a picture of it', () => {
    const upright = check({
      presets: [
        preset(null, 'waiting', []),
        preset('Soft mono', 'not_judged', [photo('DSCF4112', 'not_judged')]),
        preset('Warm', 'passes', [
          photo('DSCF4112', 'passes', result('c', { width: 800, height: 1200 })),
        ]),
      ],
    })
    expect(proportions(upright, 'DSCF4112')).toBeCloseTo(2 / 3)
    expect(proportions(upright, 'DSCF4103')).toBeNull()
    expect(proportions(upright, undefined)).toBeNull()
  })

  it('asks for a picture by its key alone', () => {
    expect(pictureUrl('../x', 'ours')).toBe('/api/presets/pictures/..%2Fx/ours')
  })
})

describe('the page', () => {
  it('opens on the preset that fails, with its verdict, its scores and their meaning', async () => {
    await open()
    expect(document.activeElement).toBe(document.getElementById('presets-title'))
    expect(said(document.getElementById('presets-title')!)).toBe('lightroom-exports')
    expect(said(part('counts'))).toBe('3presets0pass1fails2not finished')
    expect(title()).toBe('Faded green DSCF4103')
    expect(said(part('verdict'))).toBe('Fails')
    expect(said(part('scores'))).toContain(
      'Typical4.6Visible at a glance · over the limit of 2. Half of the photo differs by no more than this.',
    )
    expect(said(part('plain'))).toBe(
      'With no preset this photo has 0.1 and 0.6: it passes. The preset is the cause.',
    )
  })

  it('names four kinds of colour at most, and a way only from a score of 1', async () => {
    await open()
    const rows = [...part('where').querySelectorAll('dl > div')].map(said)
    expect(rows).toEqual([
      'Yellowsimage-roll is redder and paler5.0',
      'Greys4.5',
      'Blues0.9',
      'Reds0.5',
    ])
  })

  it('shows each preset with its word, and No preset with a count', async () => {
    await open()
    const words = [...document.querySelectorAll('[data-part="preset"]')].map(said)
    expect(words).toEqual([
      'No preset2 of 2',
      'Clean skyExport missing',
      'Faded greenFails',
      'Soft monoNot judged',
    ])
    expect(document.querySelectorAll('[data-part="preset"][aria-pressed="true"]')).toHaveLength(1)
  })

  it('draws a name as text, whatever it holds', async () => {
    const name = '<img src=x onerror=alert(1)>'
    await open(check({ presets: [preset(name, 'fails', [photo(name, 'fails', FAILING)])] }))
    expect(title()).toBe(`${name} ${name}`)
    expect(document.querySelector('img[src="x"]')).toBeNull()
  })

  it.each([
    ['Clean sky', 'Export missing', 'No export', 'DSCF4112 has no export with Clean sky'],
    ['Soft mono', 'Not judged', 'Not judged', 'the two pictures do not show the same photo'],
  ])(
    'says why a photo of %s has no verdict, and shows no picture',
    async (name, word, box, why) => {
      const wrapper = await open()
      const buttons = wrapper.findAll('[data-part="preset"]')
      await buttons.find((each) => each.text().startsWith(name))!.trigger('click')
      await wrapper.findAll('[data-part="photo"]')[1]!.trigger('click')
      expect(said(part('verdict'))).toBe(word)
      expect(part('verdict').className).not.toContain('bg-ink')
      expect(said(part('no-photo'))).toBe(box)
      expect(said(part('why'))).toContain(why)
      expect(has('photo-box')).toBe(false)
      expect(has('scores')).toBe(false)
      expect(
        [...part('view-tools').querySelectorAll('button')].every((each) => each.disabled),
      ).toBe(true)
    },
  )

  it('says Rendering only while a check runs, and Not finished when it stopped', async () => {
    const waiting = [preset('Low lamp', 'waiting', [photo('DSCF4121', 'waiting')])]
    await open(check({ presets: waiting, running: 'fitting', finished_at: null }))
    expect(said(part('verdict'))).toBe('Rendering')
    expect(said(part('said'))).toBe('A preset check is running. This page updates by itself.')
    expect(said(part('why'))).toContain('image-roll is matching its colours to Lightroom’s.')

    fake.getPresets.mockResolvedValue(
      check({
        presets: waiting,
        finished_at: null,
        stopped: { message: 'The disk is full.', hint: 'Make room.' },
      }),
    )
    document.getElementById('presets-look')!.click()
    await flushPromises()
    expect(said(part('verdict'))).toBe('Not finished')
    const alert = document.querySelector('#presets-stopped, [role="alert"]')!
    expect(said(alert)).toContain('The disk is full. Make room.')
  })

  it('says how to get the first results, with no picture and no picker', async () => {
    await open(check({ presets: [], finished_at: null }))
    expect(said(part('no-results'))).toContain('No results yet')
    expect(said(part('no-results'))).toContain('lightroom-exports')
    expect(has('scores-means')).toBe(true)
    expect(has('scores-left-out')).toBe(true)
    expect(has('picker')).toBe(false)
    // The keys have nothing to do.
    await press('j')
    await press('f')
    expect(has('no-results')).toBe(true)
  })

  it('keeps the results when the server stops answering, and says they are from before', async () => {
    await open()
    fake.getPresets.mockRejectedValue(new ApiError(0, 'unreachable', 'no'))
    document.getElementById('presets-look')!.click()
    await flushPromises()
    expect(said(document.querySelector('[role="alert"]')!)).toContain('from before')
    expect(title()).toBe('Faded green DSCF4103')
  })

  it('shows the server’s reason when the first question fails, and asks again', async () => {
    const wrapper = await open(
      new ApiError(503, 'preset_check_unreadable', 'It is damaged.', 'Run it again.'),
    )
    expect(said(document.querySelector('[role="alert"]')!)).toContain(
      'It is damaged. Run it again.',
    )
    fake.getPresets.mockResolvedValue(check())
    await wrapper.find('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(title()).toBe('Faded green DSCF4103')
  })
})

describe('the questions to the server', () => {
  it('asks every 5 seconds while a check runs, and not at all when none does', async () => {
    vi.useFakeTimers()
    fake.getPresets.mockResolvedValue(check({ running: 'judging' }))
    const store = usePresetsStore()
    store.start()
    await vi.advanceTimersByTimeAsync(CHECK_POLL_MS * 2 + 10)
    expect(fake.getPresets).toHaveBeenCalledTimes(3)

    fake.getPresets.mockResolvedValue(check())
    await vi.advanceTimersByTimeAsync(CHECK_POLL_MS)
    expect(fake.getPresets).toHaveBeenCalledTimes(4)
    await vi.advanceTimersByTimeAsync(CHECK_POLL_MS * 100)
    expect(fake.getPresets).toHaveBeenCalledTimes(4)
  })

  it('stops asking when the page is left', async () => {
    vi.useFakeTimers()
    fake.getPresets.mockResolvedValue(check({ running: 'judging' }))
    const store = usePresetsStore()
    store.start()
    await vi.advanceTimersByTimeAsync(10)
    store.stop()
    await vi.advanceTimersByTimeAsync(CHECK_POLL_MS * 10)
    expect(fake.getPresets).toHaveBeenCalledTimes(1)
  })

  it('says when the check was done, in the reader’s time, and nothing for one that is not', async () => {
    const wrapper = await open()
    const at = new Date('2026-12-23T13:00:00+00:00')
    const clock = `${String(at.getHours()).padStart(2, '0')}:00`
    expect(said(part('checked'))).toBe(`Checked on 2026-12-23 at ${clock}`)
    wrapper.unmount()
    mounted.pop()
    setActivePinia(createPinia())
    await open(check({ finished_at: null, running: 'judging' }))
    expect(has('checked')).toBe(false)
  })

  it('keeps the picker and gives the reason when a preset has no photos', async () => {
    const why = { reason: 'The preset’s folder holds no export of a photo.', hint: 'Export 2.' }
    await open(
      check({
        presets: [
          preset(null, 'passes', [photo('DSCF4103', 'passes', result('0'))]),
          preset('Warm', 'photo_missing', [], why),
        ],
      }),
    )
    expect(title()).toBe('Warm')
    expect(said(part('verdict'))).toBe('Export missing')
    expect(document.querySelectorAll('[data-part="preset"]')).toHaveLength(2)
    expect(said(part('no-photo'))).toBe('No export')
    expect(said(part('why'))).toBe(`Warm has no photos${why.reason}${why.hint}`)
    expect(document.querySelectorAll('[data-part="view-tools"] button:enabled')).toHaveLength(0)
    await press('l')
    expect(title()).toBe('Warm')
    await press('k')
    expect(title()).toBe('No preset DSCF4103')
    expect(shows()).toBe('ours')
  })

  it('keeps the box of an upright photo where it was not judged', async () => {
    const upright = result('b', { width: 800, height: 1200, typical: 3 })
    await open(
      check({
        presets: [
          preset('Faded green', 'fails', [photo('DSCF4103', 'fails', upright)]),
          preset('Soft mono', 'not_judged', [photo('DSCF4103', 'not_judged')]),
        ],
      }),
    )
    const before = part('photo-box').style.aspectRatio
    await press('j')
    expect(title()).toBe('Soft mono DSCF4103')
    expect(before).not.toBe('')
    expect(part('no-photo').style.aspectRatio).toBe(before)
  })

  it('says what goes on when the only preset has no photos yet', async () => {
    const first = [preset(null, 'waiting', [])]
    await open(check({ presets: first, finished_at: null, running: 'fitting' }))
    expect(title()).toBe('No preset')
    expect(said(part('preset'))).toBe('No presetRendering')
    expect(said(part('why'))).toContain('No photo is judged yet')
    expect(said(part('why'))).toContain('matching its colours')
    fake.getPresets.mockResolvedValue(
      check({ presets: first, finished_at: null, stopped: { message: 'Stopped.', hint: null } }),
    )
    document.getElementById('presets-look')!.click()
    await flushPromises()
    expect(said(part('why'))).toBe(
      'No photo is judged yetRun the preset check again on the server.',
    )
    expect(said(part('preset'))).toBe('No presetNot finished')
  })

  it('says whether the button found anything new', async () => {
    await open()
    const look = document.getElementById('presets-look')!
    look.click()
    await flushPromises()
    expect(said(part('said'))).toBe('No new results.')
    fake.getPresets.mockResolvedValue(check({ finished_at: '2026-12-23T14:00:00+00:00' }))
    look.click()
    await flushPromises()
    expect(said(part('said'))).toBe('New results.')
    // The line stands above the photo: without it "Next photo" would move from under a thumb.
    await press('l')
    expect(title()).toBe('Faded green DSCF4112')
    expect(said(part('said'))).toBe('New results.')
  })
})

describe('the keys', () => {
  it('moves by photo with L and H and by preset with J and K, and focuses the title', async () => {
    await open()
    await press('l')
    expect(title()).toBe('Faded green DSCF4112')
    expect(document.activeElement).toBe(part('photo-title'))
    await press('ArrowRight')
    expect(title()).toBe('Faded green DSCF4112')
    await press('j')
    expect(title()).toBe('Soft mono DSCF4112')
    await press('ArrowUp')
    await press('k')
    expect(title()).toBe('Clean sky DSCF4112')
    await press('h')
    expect(title()).toBe('Clean sky DSCF4103')
  })

  it('switches with a short press of F, and looks and lets go with a long one', async () => {
    await open()
    const now = vi.spyOn(performance, 'now')
    now.mockReturnValue(1000)
    expect(shows()).toBe('ours')
    await press('f')
    expect(shows()).toBe('lightroom')
    now.mockReturnValue(1200)
    await release('f')
    expect(shows()).toBe('lightroom')
    expect(act('flip').getAttribute('aria-pressed')).toBe('true')

    now.mockReturnValue(2000)
    await press('f')
    expect(shows()).toBe('ours')
    // The browser repeats a held key.
    await press('f', { repeat: true })
    now.mockReturnValue(2400)
    await release('f')
    expect(shows()).toBe('lightroom')
    now.mockRestore()
  })

  it('lets go when the window loses the keyboard', async () => {
    await open()
    await press('f')
    window.dispatchEvent(new Event('blur'))
    await flushPromises()
    expect(shows()).toBe('ours')
  })

  it('splits with S, moves the line by its slider, and puts it away from the slider', async () => {
    await open()
    await press('s')
    expect(shows()).toBe('split')
    expect(act('flip').disabled).toBe(true)
    const slider = part('split-at') as HTMLInputElement
    slider.value = '30'
    slider.dispatchEvent(new Event('input', { bubbles: true }))
    await flushPromises()
    expect(part('lightroom').style.clipPath).toContain('70%')
    expect(part('divider').style.left).toContain('30%')

    slider.focus()
    await press('ArrowRight')
    expect(title()).toBe('Faded green DSCF4103')
    await press('s')
    expect(shows()).toBe('ours')
    expect(has('split-at')).toBe(false)
    expect(document.activeElement).toBe(act('split'))

    await press('s')
    part('split-at').focus()
    await press('d')
    expect(shows()).toBe('map')
    expect(document.activeElement).toBe(act('map'))
  })

  it('leaves the focus with the photo’s title when a key goes on from the slider', async () => {
    await open()
    await press('l')
    await press('s')
    part('split-at').focus()
    // To a photo with nothing to split.
    await press('j')
    expect(title()).toBe('Soft mono DSCF4112')
    expect(document.activeElement).toBe(part('photo-title'))
  })

  it('shows the map with D in place of the split, with the shares of its three steps', async () => {
    await open()
    await press('s')
    await press('d')
    expect(shows()).toBe('map')
    expect(has('split-at')).toBe(false)
    expect([...part('map-legend').querySelectorAll('li')].map(said)).toEqual([
      '2 or less, 10% of the photo',
      '2 to 5, 64%',
      'Over 5, 26%',
    ])
    expect(document.querySelectorAll('.preset-mask')).toHaveLength(2)
    await press('l')
    expect(shows()).toBe('map')
  })

  it('zooms to the worst spot, in, out and back, and moves only when zoomed', async () => {
    await open()
    const at = (): string =>
      document.querySelector<HTMLElement>('[data-version="lightroom"]')!.style.transform
    const whole = at()
    await press('ArrowRight', { shiftKey: true })
    expect(at()).toBe(whole)
    expect(title()).toBe('Faded green DSCF4103')
    await press('w')
    expect(said(part('zoom'))).toBe('4×')
    expect(at()).toBe('scale(4) translate(20%, -10%)')
    await press('ArrowLeft', { shiftKey: true })
    expect(at()).toBe('scale(4) translate(23.75%, -10%)')
    // The photo always fills the box.
    for (let times = 0; times < 20; times += 1) await press('ArrowLeft', { shiftKey: true })
    expect(at()).toBe('scale(4) translate(37.5%, -10%)')
    await press('+')
    await press('+')
    expect(said(part('zoom'))).toBe('8×')
    await press('-')
    expect(said(part('zoom'))).toBe('4×')
    await press('0')
    expect(at()).toBe(whole)
  })

  it('starts another photo whole and with image-roll’s version', async () => {
    await open()
    await press('w')
    await press('f')
    await press('l')
    expect(shows()).toBe('ours')
    expect(said(part('zoom'))).toBe('1×')
    expect(
      document.querySelector<HTMLElement>('[data-version="ours"]')!.parentElement!.style.transform,
    ).toBe('scale(1) translate(0%, 0%)')
  })

  it('takes F and a held button for one press', async () => {
    await open()
    act('flip').dispatchEvent(new MouseEvent('pointerdown', { bubbles: true, button: 0 }))
    await press('f')
    expect(shows()).toBe('lightroom')
  })

  it('keeps the map through the photos, until one has nothing to draw', async () => {
    await open()
    await press('d')
    await press('l')
    expect(shows()).toBe('map')
    await press('j')
    expect(has('photo-box')).toBe(false)
    await press('k')
    expect(shows()).toBe('ours')
  })

  it('hands focus on when a button turns itself off', async () => {
    await open()
    act('in').focus()
    for (let times = 0; times < 3; times += 1) {
      act('in').click()
      await flushPromises()
    }
    expect(act('in').disabled).toBe(true)
    expect(document.activeElement).toBe(act('out'))
    act('fit').focus()
    act('fit').click()
    await flushPromises()
    expect(document.activeElement).toBe(act('in'))
  })
})

describe('the pictures', () => {
  it('reads only the version on screen to a screen reader', async () => {
    await open()
    const lightroom = part('lightroom')
    expect(lightroom.getAttribute('aria-hidden')).toBe('true')
    act('flip').click()
    await flushPromises()
    expect(lightroom.getAttribute('aria-hidden')).toBeNull()
    expect(
      document.querySelector('[data-version="ours"]')!.closest('[aria-hidden="true"]'),
    ).not.toBeNull()
    expect(lightroom.querySelector('img')!.alt).toBe(
      'DSCF4103, Faded green, exported from Lightroom',
    )
  })

  it.each(['ours', 'lightroom'])('says so when the %s picture did not arrive', async (version) => {
    await open()
    document.querySelector(`[data-version="${version}"]`)!.dispatchEvent(new Event('error'))
    await flushPromises()
    expect(said(part('no-photo'))).toBe('The pictures didn’t load.')
    expect(act('map').disabled).toBe(true)
    const retry = [...document.querySelectorAll('button')].find((each) =>
      said(each).startsWith('Load the pictures again'),
    )!
    retry.click()
    await flushPromises()
    expect(has('photo-box')).toBe(true)
    // The check is read again too: a newer one may have replaced the pictures.
    expect(fake.getPresets).toHaveBeenCalledTimes(2)
  })

  it('never draws a map whose mask did not arrive: it would look like no difference', async () => {
    await open()
    await press('d')
    document.querySelector('img[src$="/over"]')!.dispatchEvent(new Event('error'))
    await flushPromises()
    expect(said(part('no-photo'))).toBe('The pictures didn’t load.')
  })
})
