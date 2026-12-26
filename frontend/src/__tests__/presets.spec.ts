// The Presets page (mockups 261223-preset-comparison, C, and 261225-preset-verdict, B): the store and its questions to
// the server, the words of every state, the switch, the split, the map and the zoom, by key and
// by press. These tests mount the real components.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import type { Preset, PresetCheck, PresetPhoto, PresetResult, PresetState } from '@/api/types'
import { localDay } from '@/lib/format'
import {
  firstPlace,
  countOf,
  photoIn,
  pictureUrl,
  presetCounts,
  proportions,
  samePlace,
  stepOf,
  wholeShares,
} from '@/lib/presets'
import { NO_LOOK } from '@/lib/tone'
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
  change: { stops: 0.1, contrast: 0.95 },
  ...overrides,
})

const photo = (
  name: string,
  state: PresetState,
  found: PresetResult | null = null,
  why: Partial<PresetPhoto> = {},
): PresetPhoto => ({
  name,
  state,
  badly: false,
  reason: null,
  hint: null,
  result: found,
  ...why,
})

const preset = (
  name: string | null,
  state: PresetState,
  photos: PresetPhoto[],
  why: Partial<Preset> = {},
): Preset => ({
  id: name === null ? 'none' : `id-${name}`,
  name,
  state,
  verdict: state === 'passes' || state === 'fails' ? state : null,
  count: photos.length,
  not_passing: photos.filter((each) => !['passes', 'waiting'].includes(each.state)).length,
  // The server's number. The page never works it out.
  may_fail: 1,
  remarks: [],
  unjudged: photos.filter((each) => each.result === null).length,
  reason: null,
  hint: null,
  look: name === null ? null : NO_LOOK,
  photos,
  ...why,
})

const FAILING = result('b', {
  typical: 7,
  worst: 9.4,
  within: 0.1,
  seen: 0.64,
  over: 0.26,
  kinds: [
    { name: 'yellows', typical: 8.2, direction: 'redder and paler' },
    { name: 'greys', typical: 5.5, direction: null },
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
  limits: { typical: 3, worst: 8, badly: { typical: 6, worst: 16 }, one_in: 5 },
  presets: [
    preset(null, 'passes', [
      photo('DSCF4103', 'passes', result('0', { typical: 0.1, worst: 0.6 })),
      photo('DSCF4112', 'passes', result('1')),
    ]),
    preset('Clean sky', 'passes', [
      photo('DSCF4103', 'passes', result('2')),
      photo('DSCF4112', 'photo_missing'),
    ]),
    preset('Faded green', 'fails', [
      photo('DSCF4103', 'fails', FAILING, { badly: true }),
      photo('DSCF4112', 'passes', result('c')),
    ]),
    preset('Soft mono', 'passes', [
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
      { path: '/presets/:id/define', name: 'define', component: { template: '<p />' } },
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
/** The names in the title, without the two verdicts. */
const names = (): string =>
  [...part('photo-title').children].map((line) => said(line.children[0]!)).join(' ')

beforeEach(() => {
  setActivePinia(createPinia())
  fake.getPresets.mockReset()
})
afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.useRealTimers()
  vi.restoreAllMocks()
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
    expect(presetCounts(check())).toEqual({ presets: 3, pass: 2, fail: 1, unfinished: 0 })
    const more = [...check().presets, preset('New', 'waiting', []), preset('Odd', 'not_judged', [])]
    expect(presetCounts(check({ presets: more }))).toEqual({
      presets: 5,
      pass: 2,
      fail: 1,
      unfinished: 2,
    })
  })

  it('counts what the word before the count says', () => {
    const five = (...states: PresetState[]) => states.map((state, at) => photo(`P${at}`, state))
    const bad = photo('P9', 'fails', FAILING, { badly: true })
    const some = five('passes', 'passes', 'fails', 'photo_missing')
    expect(countOf(preset('A', 'passes', some))).toEqual({ n: 2, of: 4 })
    // Two do not pass, and one may.
    expect(countOf(preset('A', 'fails', some))).toEqual({ n: 2, of: 4 })
    expect(countOf(preset('A', 'fails', [bad, ...five('passes', 'passes')]))).toEqual({ badly: 1 })
    expect(countOf(preset('A', 'fails', [bad, ...some]))).toEqual({ n: 3, of: 5 })
    expect(countOf(preset('A', 'waiting', five('passes', 'fails', 'waiting')))).toEqual({
      n: 2,
      of: 3,
    })
    expect(countOf(preset('A', 'not_judged', five('not_judged')))).toBeNull()
    expect(countOf(preset(null, 'fails', [bad, ...some]))).toEqual({ n: 2, of: 5 })
    expect(countOf(preset(null, 'fails', [bad, ...five('passes', 'waiting')]))).toEqual({
      n: 2,
      of: 3,
    })
  })

  it('opens at the first failure, else at the first preset', () => {
    expect(firstPlace(check())).toEqual({ preset: 2, photo: 0 })
    expect(firstPlace(check({ presets: check().presets.slice(0, 2) }))).toEqual({
      preset: 1,
      photo: 1,
    })
    expect(firstPlace(check({ presets: [] }))).toEqual({ preset: 0, photo: 0 })
  })

  it('opens where there is something to see while a check runs', () => {
    const at = (running: PresetCheck['running'], ...presets: Preset[]) =>
      firstPlace(check({ running, presets }))
    const waits = [photo('a', 'waiting'), photo('b', 'waiting')]
    const some = [photo('a', 'waiting'), photo('b', 'passes', result('1'))]
    const empty = preset('A', 'waiting', waits)
    expect(at('judging', preset(null, 'waiting', some), empty)).toEqual({ preset: 0, photo: 1 })
    expect(
      at('judging', preset(null, 'waiting', some), empty, preset('B', 'waiting', some)),
    ).toEqual({ preset: 2, photo: 1 })
    expect(at('rendering', preset(null, 'waiting', waits), empty)).toEqual({ preset: 1, photo: 0 })
    const fails = preset('B', 'fails', [
      photo('a', 'passes', result('2')),
      photo('b', 'fails', FAILING),
    ])
    expect(at('judging', preset(null, 'waiting', some), empty, fails)).toEqual({
      preset: 2,
      photo: 1,
    })
    // A check that ended or stopped opens as it always did.
    expect(at(null, preset(null, 'waiting', some), empty)).toEqual({ preset: 1, photo: 0 })
  })

  it('opens at a bad photo before one that fails, and at that before one not compared', () => {
    const photos = [
      photo('a', 'passes'),
      photo('b', 'not_judged'),
      photo('c', 'fails'),
      photo('d', 'fails', FAILING, { badly: true }),
    ]
    const at = (some: PresetPhoto[]) => firstPlace(check({ presets: [preset('A', 'fails', some)] }))
    expect(at(photos).photo).toBe(3)
    expect(at(photos.slice(0, 3)).photo).toBe(2)
    expect(at(photos.slice(0, 2)).photo).toBe(1)
    expect(at(photos.slice(0, 1)).photo).toBe(0)
  })

  it('keeps the place in a newer check, by what it is and not by where it was', () => {
    const now = check({ presets: [preset('New', 'waiting', []), ...check().presets] })
    expect(samePlace(check(), { preset: 2, photo: 1 }, now)).toEqual({ preset: 3, photo: 1 })
    const fewer = check({ presets: check().presets.slice(0, 2) })
    expect(samePlace(check(), { preset: 2, photo: 1 }, fewer)).toEqual({ preset: 1, photo: 1 })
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
    expect(said(part('counts'))).toBe('3presets2pass1fails0not finished')
    expect(title()).toBe('Faded green Fails 1 badly DSCF4103 Fails badly')
    const scores = [...part('scores').querySelectorAll('[data-part="meter"]')].map(said)
    expect(scores).toEqual([
      'Typical7.0Another colour · more than twice the limit of 3. Half of the photo differs by no more than this.',
      'Worst spots9.4Another colour · over the limit of 8. 95% of the photo differs by no more than this.',
    ])
    expect(said(part('plain'))).toBe(
      'With no preset this photo has 0.1 and 0.6: it passes. The preset is the cause.',
    )
  })

  it('names four kinds of colour at most, and a way only from a score of 1', async () => {
    await open()
    const rows = [...part('where').querySelectorAll('dl > div')].map(said)
    expect(rows).toEqual([
      'Yellowsimage-roll is redder and paler8.2',
      'Greys5.5',
      'Blues0.9',
      'Reds0.5',
    ])
  })

  it('shows each preset with its word, and No preset with a count', async () => {
    await open()
    const words = [...document.querySelectorAll('[data-part="preset"]')].map(said)
    expect(words).toEqual([
      'No preset 2 of 2',
      'Clean sky Passes 1 of 2',
      'Faded green Fails 1 badly',
      'Soft mono Passes 1 of 2',
    ])
    expect(document.querySelectorAll('[data-part="preset"][aria-pressed="true"]')).toHaveLength(1)
  })

  it('draws a name as text, whatever it holds', async () => {
    const name = '<img src=x onerror=alert(1)>'
    await open(check({ presets: [preset(name, 'passes', [photo(name, 'fails', FAILING)])] }))
    expect(names()).toBe(`${name} ${name}`)
    expect(document.querySelector('img[src="x"]')).toBeNull()
  })

  it.each([
    ['Clean sky', 'Export missing', 'No export', 'DSCF4112 has no export with Clean sky'],
    ['Soft mono', 'Not compared', 'Not compared', 'the two pictures do not show the same photo'],
  ])('says why a photo of %s has no result, and shows no picture', async (name, word, box, why) => {
    const wrapper = await open()
    const buttons = wrapper.findAll('[data-part="preset"]')
    await buttons.find((each) => each.text().startsWith(name))!.trigger('click')
    await wrapper.findAll('[data-part="photo"]')[1]!.trigger('click')
    expect(said(part('of-photo'))).toBe(`DSCF4112 ${word}`)
    expect(part('of-photo').innerHTML).not.toContain('bg-ink')
    expect(said(part('no-photo'))).toBe(box)
    expect(said(part('why'))).toContain(why)
    expect(has('photo-box')).toBe(false)
    expect(has('scores')).toBe(false)
    expect([...part('view-tools').querySelectorAll('button')].every((each) => each.disabled)).toBe(
      true,
    )
  })

  it('says Rendering only while a check runs, and Not finished when it stopped', async () => {
    const waiting = [preset('Low lamp', 'waiting', [photo('DSCF4121', 'waiting')])]
    await open(check({ presets: waiting, running: 'fitting', finished_at: null }))
    expect(title()).toBe('Low lamp Rendering 0 of 1 DSCF4121 Rendering')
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
    expect(title()).toBe('Low lamp Not finished 0 of 1 DSCF4121 Not finished')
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
    expect(names()).toBe('Faded green DSCF4103')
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
    expect(names()).toBe('Faded green DSCF4103')
  })
})

describe('the verdict and its reasons', () => {
  /** A preset of 15 photos: the first ones as given, the rest pass. */
  const fifteen = (
    state: PresetState,
    some: PresetPhoto[],
    why: Partial<Preset> = {},
    name: string | null = 'Warm evening',
  ): Preset =>
    preset(
      name,
      state,
      [
        ...some,
        ...Array.from({ length: 15 - some.length }, (_, at) =>
          photo(`DSCF42${10 + at}`, 'passes', result('c')),
        ),
      ],
      { may_fail: 3, ...why },
    )
  const fails = (name: string) => photo(name, 'fails', result('f', { typical: 4.2, worst: 7 }))
  const bad = (name: string, found: Partial<PresetResult> = { typical: 7, worst: 9.4 }) =>
    photo(name, 'fails', result('b', found), { badly: true })
  const waits = (n: number) =>
    Array.from({ length: n }, (_, at) => photo(`DSCF43${10 + at}`, 'waiting'))
  const only = (each: Preset, more: Partial<PresetCheck> = {}) =>
    open(check({ presets: [each], ...more }))
  const heading = (name: string): string => said(part(name).querySelector('h3')!)
  const items = (name: string): string[] =>
    [...part(name).querySelectorAll('li, [data-part="fact"]')].map(said)

  it('says that a preset passes with photos that fail, and which one is on screen', async () => {
    await only(fifteen('passes', [fails('DSCF4142'), fails('DSCF4155')]))
    expect(title()).toBe('Warm evening Passes 13 of 15 DSCF4142 Fails')
    expect(said(part('preset'))).toBe('Warm evening Passes 13 of 15')
    expect(heading('reasons')).toBe('Why Warm evening passes')
    expect(items('reasons')).toEqual(['2 photos fail. Up to 3 of 15 may.', 'None fails badly.'])
  })

  it('counts what fails when that is too many', async () => {
    await only(fifteen('fails', ['a', 'b', 'c', 'd', 'e'].map(fails)))
    expect(title()).toBe('Warm evening Fails 5 of 15 a Fails')
    expect(heading('reasons')).toBe('Why Warm evening fails')
    expect(items('reasons')).toEqual(['5 photos fail. Up to 3 of 15 may.', 'None fails badly.'])
  })

  it('names a bad photo with the score and the limit that make it one', async () => {
    await only(fifteen('fails', [bad('DSCF4121')]))
    expect(title()).toBe('Warm evening Fails 1 badly DSCF4121 Fails badly')
    expect(items('reasons')).toEqual([
      'DSCF4121 fails badly: Typical is 7.0, over 6.',
      'No photo may fail badly.',
    ])
  })

  it('names three bad photos at most, and says how many photos fail when that is too many', async () => {
    const worst = { typical: 2, worst: 17.4 }
    await only(fifteen('fails', [bad('a', worst), bad('b'), bad('c'), bad('d'), bad('e')]))
    expect(title()).toBe('Warm evening Fails 5 of 15 a Fails badly')
    expect(items('reasons')).toEqual([
      'a fails badly: Worst spots is 17.4, over 16.',
      'b fails badly: Typical is 7.0, over 6.',
      'c fails badly: Typical is 7.0, over 6.',
      '2 more photos fail badly.',
      'No photo may fail badly.',
      '5 photos fail. Up to 3 of 15 may.',
    ])
  })

  it('counts a photo without a comparison and one without an export as failing', async () => {
    const lost = photo('DSCF4146', 'not_judged', null, { reason: 'They show two photos.' })
    await only(fifteen('passes', [fails('DSCF4142'), lost, photo('DSCF4150', 'photo_missing')], {}))
    expect(title()).toBe('Warm evening Passes 12 of 15 DSCF4142 Fails')
    expect(items('reasons')).toEqual([
      '1 photo fails.',
      '1 photo can’t be compared, and counts as failing.',
      '1 photo has no export, and counts as failing.',
      'That makes 3. Up to 3 of 15 may.',
      'None fails badly.',
    ])
  })

  it('counts an export that is missing when nothing else fails', async () => {
    await only(fifteen('passes', [photo('DSCF4150', 'photo_missing')]))
    expect(title()).toBe('Warm evening Passes 14 of 15 DSCF4150 Export missing')
    expect(items('reasons')).toEqual([
      '1 photo has no export, and counts as failing.',
      'That makes 1. Up to 3 of 15 may.',
      'None fails badly.',
    ])
  })

  it('says "so far" while the check runs, and gives a verdict that comes early', async () => {
    const running = { running: 'judging', finished_at: null } as const
    await only(fifteen('waiting', [fails('DSCF4108'), ...waits(6)]), running)
    expect(title()).toBe('Warm evening Rendering 9 of 15 DSCF4108 Fails')
    expect(heading('reasons')).toBe('Warm evening has no verdict yet')
    expect(items('reasons')).toEqual([
      '9 of 15 photos are done.',
      '1 photo fails so far. Up to 3 of 15 may.',
      'None fails badly so far.',
    ])

    fake.getPresets.mockResolvedValue(
      check({ presets: [fifteen('fails', [bad('DSCF4108'), ...waits(6)])], ...running }),
    )
    document.getElementById('presets-look')!.click()
    await flushPromises()
    expect(title()).toBe('Warm evening Fails 1 badly DSCF4108 Fails badly')
    expect(items('reasons')[0]).toBe('9 of 15 photos are done.')
  })

  it('shows the remarks on a preset as items of the same list, whatever the verdict', async () => {
    const remarks = ['Warm evening uses Clarity.', 'The chart needed --correct.']
    await only(fifteen('passes', [], { remarks }))
    expect(items('reasons')).toEqual([
      'No photo fails. Up to 3 of 15 may.',
      'None fails badly.',
      ...remarks,
    ])
    fake.getPresets.mockResolvedValue(
      check({ presets: [fifteen('not_judged', [], { remarks, reason: 'The chart is off.' })] }),
    )
    document.getElementById('presets-look')!.click()
    await flushPromises()
    expect(heading('reasons')).toBe('Warm evening has no verdict')
    expect(items('reasons')).toEqual(['The chart is off.', ...remarks])
  })

  it('gives a reason that is the preset’s once, and a photo’s own beside it', async () => {
    const reason = 'The chart is off.'
    const all = [
      photo('a', 'not_judged', null, { reason }),
      photo('b', 'not_judged', null, { reason: 'It is no TIFF.', hint: 'Export it again.' }),
    ]
    await only(preset('Warm evening', 'not_judged', all, { reason, hint: 'Export the chart.' }))
    expect(title()).toBe('Warm evening Not judged a Not compared')
    expect(said(part('reasons'))).toBe(`Warm evening has no verdict${reason}Export the chart.`)
    expect(has('why')).toBe(false)
    await press('l')
    expect(said(part('why'))).toBe('b can’t be comparedIt is no TIFF.Export it again.')

    const charts = [photo('a', 'chart_missing')]
    fake.getPresets.mockResolvedValue(
      check({ presets: [preset('Warm evening', 'chart_missing', charts, { reason })] }),
    )
    document.getElementById('presets-look')!.click()
    await flushPromises()
    expect(title()).toBe('Warm evening Chart missing a Chart missing')
    expect(has('why')).toBe(false)
  })

  it('says of each photo that it has no export when none of them has one', async () => {
    const reason = 'The folder holds no export of a photo.'
    const all = [photo('a', 'photo_missing'), photo('b', 'photo_missing')]
    await only(preset('Warm evening', 'not_judged', all, { reason, hint: 'Export the photos.' }))
    expect(said(part('reasons'))).toBe(`Warm evening has no verdict${reason}Export the photos.`)
    for (const name of ['a', 'b']) {
      expect(names()).toBe(`Warm evening ${name}`)
      expect(said(part('why').querySelector('h3')!)).toBe(`${name} has no export with Warm evening`)
      expect(said(part('hint'))).toMatch(/^Export the photo under its own name/)
      await press('l')
    }
  })

  it('never gives No preset the look of a verdict while a photo of it waits', async () => {
    for (const verdict of ['passes', 'fails'] as const) {
      const some = [photo('a', verdict, result('c')), photo('b', 'waiting')]
      await only(preset(null, verdict, some), { running: 'judging', finished_at: null })
      const word = part('of-preset').querySelector('[data-part="verdict"]')!
      expect(said(word)).toBe('Rendering')
      expect([...word.classList]).toContain('text-ink-secondary')
      expect([...word.classList]).not.toContain('label-small')
      mounted.pop()!.unmount()
      setActivePinia(createPinia())
    }
  })

  it('counts No preset and never judges it', async () => {
    await only(fifteen('fails', ['a', 'b', 'c', 'd'].map(fails), {}, null))
    expect(title()).toBe('No preset 11 of 15 pass a Fails')
    expect(said(part('preset'))).toBe('No preset 11 of 15')
    expect(has('reasons')).toBe(false)
    expect(has('rule')).toBe(true)
  })

  it('takes every number from the check: other limits change every one of them', async () => {
    const limits = { typical: 2.5, worst: 7, badly: { typical: 9, worst: 19 }, one_in: 4 }
    const odd = result('b', { typical: 9.1, worst: 18, within: 0.1, seen: 0.64, over: 0.26 })
    const photos = [photo('a', 'fails', odd, { badly: true }), photo('b', 'passes', result('c'))]
    const one = preset('Warm evening', 'fails', photos, { count: 40, may_fail: 10 })
    await only(one, { limits })
    await press('d')

    expect(items('reasons')[0]).toBe('a fails badly: Typical is 9.1, over 9.')
    expect(items('rule')).toEqual([
      'At most 1 in 4 photos fail: 10 of 40.',
      'No photo fails badly.',
      'A photo that can’t be compared, or has no export, counts as failing.',
      'Typical is 2.5 or less.',
      'Worst spots is 7 or less.',
      'It fails badly when Typical is over 9, or Worst spots over 19.',
    ])
    const meters = [...part('scores').querySelectorAll('[data-part="meter"]')]
    expect(meters.map(said)).toEqual([
      expect.stringContaining('over 9, where a photo fails badly.'),
      expect.stringContaining('over the limit of 7.'),
    ])
    expect(meters.map((each) => each.querySelector('i')!.style.left)).toEqual(['25%', '70%'])
    expect([...part('map-legend').querySelectorAll('li')].map(said)).toEqual([
      '2.5 or less, 10% of the photo',
      '2.5 to 7, 64%',
      'Over 7, 26%',
    ])
    // Nowhere on the page is one of the limits of now.
    const page = said(part('presets')).replace(/What the scores mean.*/, '')
    expect(page).not.toMatch(/\b(3|8|6|16) or less|over (6|16|3|8)\b|1 in 5|Over 8|3 to 8/)
  })

  it('has the rule before the first check, without a preset’s share', async () => {
    await open(check({ presets: [], finished_at: null }))
    expect(items('rule')[0]).toBe('At most 1 in 5 photos fail.')
    expect(said(part('scores-means'))).not.toContain('or less')
  })
})

describe('the row of photos', () => {
  const row = (): HTMLElement => part('photo-row')
  const buttons = (): HTMLButtonElement[] => [
    ...row().querySelectorAll<HTMLButtonElement>('button'),
  ]

  /** jsdom lays nothing out: 98px a photo in a row of 366px, as on a phone. */
  function layOut(): void {
    for (const [name, get] of [
      ['clientWidth', () => 366],
      ['offsetWidth', () => 94],
      [
        'offsetLeft',
        function (this: HTMLElement) {
          return 4 + 98 * [...(this.parentElement?.children ?? [])].indexOf(this)
        },
      ],
    ] as const) {
      vi.spyOn(HTMLElement.prototype, name, 'get').mockImplementation(get)
    }
  }
  const many = (state: PresetState = 'passes', name = 'Warm'): Preset =>
    preset(
      name,
      state,
      Array.from({ length: 15 }, (_, at) => photo(`P${at + 1}`, 'passes', result('c'))),
    )

  it('has each photo with its small picture, its name and its word', async () => {
    await open()
    expect(row().getAttribute('role')).toBe('group')
    expect(row().getAttribute('aria-label')).toBe('Photos')
    expect(buttons().map(said)).toEqual(['DSCF4103 Fails badly', 'DSCF4112 Passes'])
    expect(buttons().map((each) => each.getAttribute('aria-pressed'))).toEqual(['true', 'false'])
    const small = buttons().map((each) => each.querySelector('img')!)
    expect(small.map((each) => each.getAttribute('src'))).toEqual([
      `/api/presets/pictures/${key('b')}/small`,
      `/api/presets/pictures/${key('c')}/small`,
    ])
    expect(small.every((each) => each.alt === '')).toBe(true)
  })

  it('leaves the place empty when there is no picture, or none that loads', async () => {
    await open()
    await press('k')
    expect(names()).toBe('Clean sky DSCF4103')
    expect(said(buttons()[1]!)).toBe('DSCF4112 Export missing')
    expect(buttons().map((each) => each.querySelectorAll('img').length)).toEqual([1, 0])
    buttons()[0]!.querySelector('img')!.dispatchEvent(new Event('error'))
    await flushPromises()
    expect(buttons()[0]!.querySelector('img')).toBeNull()
    expect(buttons()[0]!.querySelector('[data-part="small"]')!.className).toContain('border')
    expect(said(buttons()[0]!)).toBe('DSCF4103 Passes')
    expect(shows()).toBe('ours')
  })

  /** Another answer of the server, asked for by the button. */
  async function answers(next: PresetCheck): Promise<void> {
    fake.getPresets.mockResolvedValue(next)
    document.getElementById('presets-look')!.click()
    await flushPromises()
  }
  const small = (at = 0): HTMLImageElement | null => buttons()[at]!.querySelector('img')
  const fault = async (): Promise<void> => {
    small()!.dispatchEvent(new Event('error'))
    await flushPromises()
    expect(small()).toBeNull()
  }

  it('asks for a small picture that failed once more when the check ends', async () => {
    await open(check({ running: 'judging', finished_at: null }))
    await fault()
    await answers(check())
    expect(small()?.getAttribute('src')).toBe(`/api/presets/pictures/${key('b')}/small`)
    await fault()
    await answers(check({ finished_at: '2026-12-23T14:00:00+00:00' }))
    expect(small()).toBeNull()
  })

  it('leaves a small picture that failed alone while the check runs, until its result is new', async () => {
    const running = (found: PresetResult) =>
      check({
        running: 'judging',
        finished_at: null,
        presets: [preset('Warm evening', 'fails', [photo('a', 'fails', found)])],
      })
    await open(running(FAILING))
    await fault()
    for (let times = 0; times < 3; times += 1) {
      await answers(running(FAILING))
      expect(small()).toBeNull()
    }
    await answers(running(result('d')))
    expect(small()?.getAttribute('src')).toBe(`/api/presets/pictures/${key('d')}/small`)
  })

  it('never shows one photo’s picture in the place of another’s', async () => {
    await open()
    const before = small()!
    await press('k')
    expect(names()).toBe('Clean sky DSCF4103')
    // A browser keeps what an <img> shows until its next picture is there.
    expect(small()).not.toBe(before)
  })

  it('draws what counts as failing darker than what passes or waits', async () => {
    const states = ['passes', 'waiting', 'not_judged', 'photo_missing'] as const
    const photos = states.map((state) =>
      photo(state, state, state === 'passes' ? result('c') : null),
    )
    await open(check({ presets: [preset('Warm evening', 'passes', photos)] }))
    const words = buttons().map((each) => each.querySelector('[data-part="verdict"]')!)
    expect(
      words.map((each) => [said(each), [...each.classList].find((is) => /^text-/.test(is))]),
    ).toEqual([
      ['Passes', 'text-ink-secondary'],
      ['Not finished', 'text-ink-secondary'],
      ['Not compared', 'text-ink'],
      ['Export missing', 'text-ink'],
    ])
  })

  it('shows the photo it opens on, and shows it again when a phone is turned', async () => {
    layOut()
    const warm = many('fails')
    warm.photos[14] = photo('P15', 'fails', FAILING)
    await open(check({ presets: [warm] }))
    expect(names()).toBe('Warm P15')
    expect(row().scrollLeft).toBe(1376 - 136)

    // The address bar changes the height alone: a row that somebody scrolled stays.
    row().scrollLeft = 0
    window.dispatchEvent(new Event('resize'))
    expect(row().scrollLeft).toBe(0)
    vi.stubGlobal('innerWidth', window.innerWidth - 200)
    window.dispatchEvent(new Event('resize'))
    vi.unstubAllGlobals()
    expect(row().scrollLeft).toBe(1376 - 136)
  })

  it('brings the photo on screen into view, and only when it is out of it', async () => {
    layOut()
    await open(check({ presets: [many(), many('passes', 'Cold')] }))
    for (let times = 0; times < 2; times += 1) await press('l')
    expect(row().scrollLeft).toBe(0)
    await press('l')
    // P4 is cut off at the edge: 298 to 392 of 366. It goes to the middle.
    expect(row().scrollLeft).toBe(298 - (366 - 94) / 2)
    buttons()[14]!.click()
    await flushPromises()
    expect(names()).toBe('Warm P15')
    expect(row().scrollLeft).toBe(1376 - 136)
    row().scrollLeft = 0
    await press('j')
    expect(names()).toBe('Cold P15')
    expect(row().scrollLeft).toBe(1376 - 136)
  })

  it('leaves a row that somebody scrolled where it is when only new results come', async () => {
    layOut()
    await open(check({ presets: [many()] }))
    row().scrollLeft = 700
    fake.getPresets.mockResolvedValue(
      check({ presets: [many()], finished_at: '2026-12-23T14:00:00+00:00' }),
    )
    document.getElementById('presets-look')!.click()
    await flushPromises()
    expect(said(part('said'))).toBe('New results.')
    expect(row().scrollLeft).toBe(700)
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

  describe('the place on screen while the first results come', () => {
    const waits = (): PresetPhoto[] => [photo('a', 'waiting'), photo('b', 'waiting')]
    const seen = (): PresetPhoto[] => [photo('a', 'waiting'), photo('b', 'passes', result('1'))]
    const stands = (plain: PresetPhoto[], named: PresetPhoto[]): PresetCheck =>
      check({
        running: 'judging',
        finished_at: null,
        presets: [preset(null, 'waiting', plain), preset('Warm', 'waiting', named)],
      })
    async function next(answer: PresetCheck): Promise<void> {
      fake.getPresets.mockResolvedValue(answer)
      await vi.advanceTimersByTimeAsync(CHECK_POLL_MS)
    }

    it('goes to the first result as it comes, and then stays', async () => {
      vi.useFakeTimers()
      fake.getPresets.mockResolvedValue(stands(waits(), waits()))
      const store = usePresetsStore()
      store.start()
      await vi.advanceTimersByTimeAsync(10)
      expect(store.place).toEqual({ preset: 1, photo: 0 })
      await next(stands(seen(), waits()))
      expect(store.place).toEqual({ preset: 0, photo: 1 })
      await next(stands(seen(), seen()))
      expect(store.place).toEqual({ preset: 0, photo: 1 })
    })

    it('stays on the photo of the last check until the new one has a result', async () => {
      vi.useFakeTimers()
      const fails = [photo('a', 'passes', result('3')), photo('b', 'fails', FAILING)]
      const named = (some: PresetPhoto[], state: PresetState): Preset[] => [
        preset('Cold', 'waiting', waits()),
        preset('Warm', state, some),
      ]
      const plain = preset(null, 'waiting', waits())
      fake.getPresets.mockResolvedValue(check({ presets: [plain, ...named(fails, 'fails')] }))
      const store = usePresetsStore()
      store.start()
      await vi.advanceTimersByTimeAsync(10)
      expect(store.place).toEqual({ preset: 2, photo: 1 })
      const begun = { running: 'rendering', finished_at: null } as const
      fake.getPresets.mockResolvedValue(
        check({ ...begun, presets: [plain, ...named(waits(), 'waiting')] }),
      )
      await store.load()
      expect(store.place).toEqual({ preset: 2, photo: 1 })
      await next(
        check({
          ...begun,
          presets: [preset(null, 'waiting', seen()), ...named(waits(), 'waiting')],
        }),
      )
      expect(store.place).toEqual({ preset: 0, photo: 1 })
    })

    it('goes to the first result in the preset on screen too', async () => {
      vi.useFakeTimers()
      const only = (photos: PresetPhoto[]): PresetCheck =>
        check({ running: 'judging', finished_at: null, presets: [preset(null, 'waiting', photos)] })
      fake.getPresets.mockResolvedValue(only(waits()))
      const store = usePresetsStore()
      store.start()
      await vi.advanceTimersByTimeAsync(10)
      await next(only(seen()))
      expect(store.place).toEqual({ preset: 0, photo: 1 })
      await next(only([photo('a', 'passes', result('4')), ...seen().slice(1)]))
      expect(store.place).toEqual({ preset: 0, photo: 1 })
    })

    it('stays where it is when no check runs', async () => {
      const fails = [photo('a', 'fails', FAILING), photo('b', 'waiting')]
      const stopped = (...more: Preset[]): PresetCheck =>
        check({ presets: [preset('Warm', 'waiting', waits()), ...more] })
      fake.getPresets.mockResolvedValue(stopped())
      const store = usePresetsStore()
      await store.load()
      fake.getPresets.mockResolvedValue(stopped(preset('Cold', 'fails', fails)))
      await store.load()
      expect(store.place).toEqual({ preset: 0, photo: 0 })
    })

    it.each([
      ['preset', (store: ReturnType<typeof usePresetsStore>) => store.toPreset(1)],
      ['photo', (store: ReturnType<typeof usePresetsStore>) => store.toPhoto(0)],
    ])('stays where the reader went by a %s', async (_, go) => {
      vi.useFakeTimers()
      fake.getPresets.mockResolvedValue(stands(waits(), waits()))
      const store = usePresetsStore()
      store.start()
      await vi.advanceTimersByTimeAsync(10)
      go(store)
      await next(stands(seen(), waits()))
      expect(store.place).toEqual({ preset: 1, photo: 0 })
    })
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
    const two = (n: number): string => String(n).padStart(2, '0')
    const clock = `${two(at.getHours())}:${two(at.getMinutes())}`
    expect(said(part('checked'))).toBe(`Checked on ${localDay(at.toISOString())} at ${clock}`)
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
          preset('Warm', 'not_judged', [], why),
        ],
      }),
    )
    expect(title()).toBe('Warm Not judged')
    expect(document.querySelectorAll('[data-part="preset"]')).toHaveLength(2)
    expect(said(part('no-photo'))).toBe('No photos')
    expect(said(part('reasons'))).toBe(`Warm has no photos${why.reason}${why.hint}`)
    expect(has('why')).toBe(false)
    expect(document.querySelectorAll('[data-part="view-tools"] button:enabled')).toHaveLength(0)
    await press('l')
    expect(names()).toBe('Warm')
    await press('k')
    expect(title()).toBe('No preset 1 of 1 pass DSCF4103 Passes')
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
    expect(names()).toBe('Soft mono DSCF4103')
    expect(before).not.toBe('')
    expect(part('no-photo').style.aspectRatio).toBe(before)
  })

  it('says what goes on when the only preset has no photos yet', async () => {
    const first = [preset(null, 'waiting', [])]
    await open(check({ presets: first, finished_at: null, running: 'fitting' }))
    expect(title()).toBe('No preset Rendering')
    expect(said(part('preset'))).toBe('No preset Rendering')
    expect(said(part('reasons'))).toContain('No photo is judged yet')
    expect(said(part('reasons'))).toContain('matching its colours')
    fake.getPresets.mockResolvedValue(
      check({ presets: first, finished_at: null, stopped: { message: 'Stopped.', hint: null } }),
    )
    document.getElementById('presets-look')!.click()
    await flushPromises()
    expect(said(part('reasons'))).toBe(
      'No photo is judged yetRun the preset check again on the server.',
    )
    expect(said(part('preset'))).toBe('No preset Not finished')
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
    expect(names()).toBe('Faded green DSCF4112')
    expect(said(part('said'))).toBe('New results.')
  })
})

describe('the keys', () => {
  it('moves by photo with L and H and by preset with J and K, and focuses the title', async () => {
    await open()
    await press('l')
    expect(names()).toBe('Faded green DSCF4112')
    expect(document.activeElement).toBe(part('photo-title'))
    await press('ArrowRight')
    expect(names()).toBe('Faded green DSCF4112')
    await press('j')
    expect(names()).toBe('Soft mono DSCF4112')
    await press('ArrowUp')
    await press('k')
    expect(names()).toBe('Clean sky DSCF4112')
    await press('h')
    expect(names()).toBe('Clean sky DSCF4103')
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
    expect(names()).toBe('Faded green DSCF4103')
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
    expect(names()).toBe('Soft mono DSCF4112')
    expect(document.activeElement).toBe(part('photo-title'))
  })

  it('shows the map with D in place of the split, with the shares of its three steps', async () => {
    await open()
    await press('s')
    await press('d')
    expect(shows()).toBe('map')
    expect(has('split-at')).toBe(false)
    expect([...part('map-legend').querySelectorAll('li')].map(said)).toEqual([
      '3 or less, 10% of the photo',
      '3 to 8, 64%',
      'Over 8, 26%',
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
    expect(names()).toBe('Faded green DSCF4103')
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
