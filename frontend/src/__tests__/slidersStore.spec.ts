// The sliders of a preset while they move (docs/frontend.md §16): saved, left, undone, and what
// a slow or refused answer does.
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import type { Preset, PresetCheck, PresetPhoto, PresetLook } from '@/api/types'
import { NO_LOOK } from '@/lib/tone'
import { usePresetsStore } from '@/stores/presets'
import { useSlidersStore } from '@/stores/sliders'

const fake = vi.hoisted(() => ({ getPresets: vi.fn(), savePresetLook: vi.fn() }))
vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

/** Sliders, a curve and a black point: what holds for the one holds for the others. */
const LOOK: PresetLook = {
  shadows: 20,
  midtone_contrast: 35,
  highlights: -25,
  darkest: 10,
  lightest: null,
  points: [
    [72, 74],
    [180, 190],
  ],
  black_point: 40,
  white_point: 0,
}

const photo = (name: string): PresetPhoto => ({
  name,
  state: 'waiting',
  badly: false,
  reason: null,
  hint: null,
  result: null,
})
const preset = (id: string, look: PresetLook | null = NO_LOOK): Preset => ({
  id,
  name: look === null ? null : `Preset ${id}`,
  state: 'passes',
  verdict: 'passes',
  count: 1,
  not_passing: 0,
  may_fail: 0,
  unjudged: 0,
  remarks: [],
  reason: null,
  hint: null,
  look,
  photos: ['P1', 'P2', 'P3'].map(photo),
})
const check = (warm: PresetLook = NO_LOOK, more: Partial<PresetCheck> = {}): PresetCheck => ({
  folder: 'lightroom-exports',
  running: null,
  finished_at: null,
  stopped: null,
  limits: { typical: 3, worst: 8, badly: { typical: 6, worst: 16 }, one_in: 5 },
  presets: [preset('none', null), preset('warm', warm), preset('mono')],
  ...more,
})
const SILENT = new ApiError(0, 'unreachable', 'The server did not answer.')
const REFUSED = new ApiError(503, 'catalogue_busy', 'The catalogue is busy.', 'Try again.')

/** An answer that comes when the test says so. */
function later<T>() {
  let answer!: (value: T) => void
  let fail!: (error: unknown) => void
  const promise = new Promise<T>((yes, no) => ([answer, fail] = [yes, no]))
  return { promise, answer, fail }
}

async function opened(saved: PresetLook = NO_LOOK) {
  fake.getPresets.mockResolvedValue(check(saved))
  const presets = usePresetsStore()
  await presets.load()
  const sliders = useSlidersStore()
  const warm = () => presets.check!.presets[1]!
  sliders.open(warm())
  return { presets, sliders, warm }
}
const move = (store: ReturnType<typeof useSlidersStore>, to: PresetLook = LOOK): void => {
  store.set('shadows', to.shadows)
  store.set('midtone_contrast', to.midtone_contrast)
  store.set('highlights', to.highlights)
  store.set('black_point', to.black_point)
  store.set('white_point', to.white_point)
  const { darkest, lightest, points } = to
  store.change({ ...store.values, darkest, lightest, points }, 'press')
}

beforeEach(() => {
  setActivePinia(createPinia())
  fake.getPresets.mockReset()
  fake.savePresetLook.mockReset()
  sessionStorage.clear()
})

describe('the sliders of a preset', () => {
  it('start at what is saved, and moving one is a change until it is back', async () => {
    const { sliders } = await opened(LOOK)
    expect(sliders.values).toEqual(LOOK)
    expect(sliders.changed).toBe(false)
    sliders.set('shadows', 21)
    expect(sliders.changed).toBe(true)
    sliders.set('shadows', 20)
    expect(sliders.changed).toBe(false)
    sliders.zero()
    expect(sliders.values).toEqual(NO_LOOK)
    expect(sliders.changed).toBe(true)
    expect(fake.savePresetLook).not.toHaveBeenCalled()
  })

  it('are saved for the preset, and the check on screen has them', async () => {
    const { presets, sliders, warm } = await opened()
    move(sliders)
    const sent = later<PresetLook>()
    fake.savePresetLook.mockReturnValue(sent.promise)
    const saving = sliders.save()
    expect(sliders.saving).toBe(true)
    // A second press waits for the first.
    await sliders.save()
    expect(fake.savePresetLook.mock.calls).toEqual([['warm', LOOK]])
    sent.answer(LOOK)
    await saving
    expect(sliders.saving).toBe(false)
    expect(sliders.justSaved).toBe(true)
    expect(sliders.changed).toBe(false)
    expect(warm().look).toEqual(LOOK)
    expect(presets.check!.presets[2]!.look).toEqual(NO_LOOK)
    sliders.set('shadows', 0)
    expect(sliders.justSaved).toBe(false)
  })

  it('keep what moved while the save was on its way', async () => {
    const { sliders, warm } = await opened()
    move(sliders)
    const sent = later<PresetLook>()
    fake.savePresetLook.mockReturnValue(sent.promise)
    const saving = sliders.save()
    sliders.set('shadows', 50)
    sent.answer(LOOK)
    await saving
    expect(warm().look).toEqual(LOOK)
    expect(sliders.values).toEqual({ ...LOOK, shadows: 50 })
    expect(sliders.changed).toBe(true)
    expect(sliders.justSaved).toBe(false)
  })

  it('stay as they are when the server refuses, until the next save', async () => {
    const { sliders, warm } = await opened()
    move(sliders)
    fake.savePresetLook.mockRejectedValueOnce(REFUSED)
    await sliders.save()
    expect(sliders.saveError).toBe(REFUSED)
    expect(sliders.values).toEqual(LOOK)
    expect(sliders.changed).toBe(true)
    expect(warm().look).toEqual(NO_LOOK)
    fake.savePresetLook.mockResolvedValueOnce(LOOK)
    await sliders.save()
    expect(sliders.saveError).toBeNull()
  })

  it('are saved when the answer was lost and the server kept them', async () => {
    const { sliders } = await opened()
    move(sliders)
    fake.savePresetLook.mockRejectedValueOnce(SILENT)
    fake.getPresets.mockResolvedValue(check(LOOK))
    await sliders.save()
    expect(sliders.saveError).toBeNull()
    expect(sliders.justSaved).toBe(true)

    move(sliders, NO_LOOK)
    fake.savePresetLook.mockRejectedValueOnce(SILENT)
    await sliders.save()
    expect(sliders.saveError).toBe(SILENT)
  })

  it('are not put back by an answer that left before they were saved', async () => {
    const { presets, sliders, warm } = await opened()
    move(sliders)
    const poll = later<PresetCheck>()
    fake.getPresets.mockReturnValueOnce(poll.promise)
    const loading = presets.load()
    fake.savePresetLook.mockResolvedValueOnce(LOOK)
    await sliders.save()
    poll.answer(check(NO_LOOK))
    await loading
    expect(warm().look).toEqual(LOOK)
  })
})

describe('leaving', () => {
  it('puts unsaved sliders back and says so, and Undo returns to them and their photo', async () => {
    const { sliders, warm } = await opened()
    move(sliders)
    sliders.leave('page', 'warm', { at: 2, name: 'P3' })
    expect(sliders.toast).toMatchObject({ text: 'Left Preset warm’s changes unsaved.', undo: true })
    expect(warm().look).toEqual(NO_LOOK)

    expect(sliders.undo()).toEqual({
      name: 'define',
      params: { id: 'warm' },
      query: { photo: '3' },
    })
    expect(sliders.toast).toBeNull()
    sliders.open(warm())
    expect(sliders.values).toEqual(LOOK)
    expect(sliders.undone).toBe(true)
  })

  it('says nothing when nothing is unsaved', async () => {
    const { sliders } = await opened(LOOK)
    sliders.leave('page', 'warm', null)
    expect(sliders.toast).toBeNull()
    expect(sliders.undo()).toBeNull()
  })

  it('leaves Undo after the toast has gone, until sliders are opened again', async () => {
    const { sliders, warm } = await opened()
    move(sliders)
    sliders.leave('page', 'warm', null)
    sliders.dismiss(sliders.toast!.id)
    expect(sliders.toast).toBeNull()
    expect(sliders.canUndo).toBe(true)
    sliders.open(warm())
    expect(sliders.canUndo).toBe(false)
    expect(sliders.values).toEqual(NO_LOOK)
  })

  it('takes back one preset’s while another’s are not saved, and loses neither', async () => {
    const { presets, sliders, warm } = await opened()
    move(sliders)
    sliders.leave('page', 'warm', null)
    sliders.open(presets.check!.presets[2]!)
    sliders.set('shadows', 5)
    expect(sliders.toast?.text).toBe('Left Preset warm’s changes unsaved.')
    expect(sliders.undo()).toMatchObject({ params: { id: 'warm' } })
    sliders.leave('page', 'mono', null)
    sliders.open(warm())
    expect(sliders.values).toEqual(LOOK)
    expect(sliders.toast?.text).toBe('Left Preset mono’s changes unsaved.')
    sliders.undo()
    expect(sliders.values).toEqual({ ...NO_LOOK, shadows: 5 })
  })

  it('keeps them for the login that follows a session’s end, with no toast', async () => {
    const { sliders, warm } = await opened()
    move(sliders)
    sliders.leave('login', 'warm', null)
    expect(sliders.toast).toBeNull()
    sliders.open(warm())
    expect(sliders.values).toEqual(LOOK)
  })

  it('says so when a login leads to another preset', async () => {
    const { presets, sliders } = await opened()
    move(sliders)
    sliders.leave('login', 'warm', null)
    sliders.open(presets.check!.presets[2]!)
    expect(sliders.values).toEqual(NO_LOOK)
    expect(sliders.toast?.text).toBe('Left Preset warm’s changes unsaved.')
    sliders.undo()
    expect(sliders.values).toEqual(LOOK)
  })

  it('forgets them when the reader logs out', async () => {
    const { sliders, warm } = await opened()
    move(sliders)
    sliders.leave('logout', 'warm', null)
    expect(sliders.toast).toBeNull()
    expect(sliders.canUndo).toBe(false)
    sliders.open(warm())
    expect(sliders.values).toEqual(NO_LOOK)
  })

  it('leaves no draft in the tab at a logout, also none of the release before the curve', async () => {
    const { sliders } = await opened()
    move(sliders)
    sessionStorage.setItem('image-roll-sliders:warm', '{}')
    sessionStorage.setItem('another', '1')
    sliders.forgetAll()
    expect(Object.keys(sessionStorage)).toEqual(['another'])
  })

  it('waits for a save on its way, and says it only when that fails', async () => {
    const { sliders } = await opened()
    for (const kept of [true, false]) {
      move(sliders, kept ? LOOK : NO_LOOK)
      const sent = later<PresetLook>()
      fake.savePresetLook.mockReturnValueOnce(sent.promise)
      const saving = sliders.save()
      sliders.leave('page', 'warm', null)
      expect(sliders.toast).toBeNull()
      if (kept) sent.answer(LOOK)
      else sent.fail(REFUSED)
      await saving
      if (kept) {
        expect(sliders.toast).toBeNull()
        sliders.open(usePresetsStore().check!.presets[1]!)
      } else expect(sliders.toast?.undo).toBe(true)
    }
  })
})

describe('leaving while a save is on its way', () => {
  const LATER: PresetLook = { ...LOOK, shadows: 60 }
  const sending = async () => {
    const all = await opened()
    move(all.sliders)
    const sent = later<PresetLook>()
    fake.savePresetLook.mockReturnValueOnce(sent.promise)
    const saving = all.sliders.save()
    return { ...all, sent, saving }
  }

  it.each([
    ['moved on', LATER],
    // Back at what was saved before: the save on its way makes it a change.
    ['put back to 0', NO_LOOK],
  ])('offers Undo for a slider that was %s after the save', async (_, to) => {
    const { sliders, sent, saving, warm } = await sending()
    move(sliders, to)
    sliders.leave('page', 'warm', null)
    expect(sliders.toast).toBeNull()
    sent.answer(LOOK)
    await saving
    expect(warm().look).toEqual(LOOK)
    expect(sliders.toast?.text).toBe('Left Preset warm’s changes unsaved.')
    sliders.undo()
    sliders.open(warm())
    expect(sliders.values).toEqual(to)
    expect(sliders.changed).toBe(true)
  })

  it.each([true, false])('loses neither of two presets when the save works: %s', async (kept) => {
    const { presets, sliders, sent, saving } = await sending()
    sliders.leave('page', 'warm', null)
    sliders.open(presets.check!.presets[2]!)
    // Another preset's save does not keep this one waiting.
    expect(sliders.saving).toBe(false)
    sliders.set('shadows', 5)
    sliders.leave('page', 'mono', null)
    expect(sliders.toast?.text).toBe('Left Preset mono’s changes unsaved.')
    if (kept) sent.answer(LOOK)
    else sent.fail(REFUSED)
    await saving
    if (!kept) {
      expect(sliders.toast?.text).toBe('Left Preset warm’s changes unsaved.')
      expect(sliders.undo()).toMatchObject({ params: { id: 'warm' } })
      expect(sliders.values).toEqual(LOOK)
      sliders.leave('page', 'warm', null)
      sliders.dismiss(sliders.toast!.id)
    }
    expect(sliders.toast?.text).toBe('Left Preset mono’s changes unsaved.')
    expect(sliders.undo()).toMatchObject({ params: { id: 'mono' } })
    expect(sliders.values).toEqual({ ...NO_LOOK, shadows: 5 })
  })

  it.each([true, false])('says nothing at an Undo until the save ends: %s', async (kept) => {
    const { presets, sliders, warm } = await opened()
    // What Undo returns to was left before.
    sliders.leave('page', 'warm', null)
    sliders.open(presets.check!.presets[2]!)
    sliders.set('shadows', 5)
    sliders.leave('page', 'mono', null)
    sliders.open(warm())
    move(sliders)
    const sent = later<PresetLook>()
    fake.savePresetLook.mockReturnValueOnce(sent.promise)
    const saving = sliders.save()
    expect(sliders.undo()).toMatchObject({ params: { id: 'mono' } })
    expect(sliders.toast).toBeNull()
    if (kept) sent.answer(LOOK)
    else sent.fail(REFUSED)
    await saving
    expect(sliders.toast?.text).toBe(kept ? undefined : 'Left Preset warm’s changes unsaved.')
    expect(sliders.canUndo).toBe(!kept)
    expect(sliders.values).toEqual({ ...NO_LOOK, shadows: 5 })
  })

  it('saves a second preset while the first is on its way', async () => {
    const { presets, sliders, sent, saving } = await sending()
    sliders.leave('page', 'warm', null)
    sliders.open(presets.check!.presets[2]!)
    sliders.set('shadows', 5)
    fake.savePresetLook.mockResolvedValueOnce({ ...NO_LOOK, shadows: 5 })
    await sliders.save()
    expect(sliders.justSaved).toBe(true)
    sent.answer(LOOK)
    await saving
    expect(presets.check!.presets.map((each) => each.look?.shadows)).toEqual([undefined, 20, 5])
    expect(sliders.toast).toBeNull()
  })

  it.each([true, false])('has them as they stood on the way back: %s', async (kept) => {
    const { sliders, sent, saving, warm } = await sending()
    sliders.leave('page', 'warm', null)
    sliders.open(warm())
    expect(sliders.values).toEqual(LOOK)
    expect(sliders.saving).toBe(true)
    if (kept) sent.answer(LOOK)
    else sent.fail(REFUSED)
    await saving
    expect(sliders.values).toEqual(LOOK)
    expect(sliders.changed).toBe(!kept)
    expect(sliders.saveError).toBe(kept ? null : REFUSED)
    expect(sliders.toast).toBeNull()
  })

  it('keeps a slider put back to 0 on the page while the save was on its way', async () => {
    const { sliders, sent, saving } = await sending()
    sliders.zero()
    sent.answer(LOOK)
    await saving
    expect(sliders.values).toEqual(NO_LOOK)
    expect(sliders.saved).toEqual(LOOK)
    expect(sliders.changed).toBe(true)
  })
})

describe('another tab saved', () => {
  const NEW: PresetLook = { ...NO_LOOK, shadows: 70, points: [[128, 90]] }
  const comes = async (saved: PresetLook) => {
    fake.getPresets.mockResolvedValue(check(saved))
    await usePresetsStore().load()
  }

  it('gives untouched sliders the new values, with nothing to save', async () => {
    const { sliders } = await opened(LOOK)
    await comes(NEW)
    expect(sliders.values).toEqual(NEW)
    expect(sliders.changed).toBe(false)
  })

  it('leaves moved ones as they stand, against the new values', async () => {
    const { sliders } = await opened()
    move(sliders)
    await comes(NEW)
    expect(sliders.values).toEqual(LOOK)
    expect(sliders.saved).toEqual(NEW)
    expect(sliders.changed).toBe(true)
    // Put back to the first values they are still moved: what is saved is another.
    move(sliders, NO_LOOK)
    await comes(NEW)
    expect(sliders.values).toEqual(NO_LOOK)
  })

  it('takes each part that nobody moved here, and a save keeps it', async () => {
    const { sliders } = await opened()
    sliders.set('shadows', 40)
    const curve = { darkest: 5, points: [[128, 90]] as PresetLook['points'] }
    await comes({ ...NO_LOOK, ...curve, shadows: 70, highlights: 10 })
    const both = { ...NO_LOOK, ...curve, shadows: 40, highlights: 10 }
    expect(sliders.values).toEqual(both)
    expect(sliders.saved.shadows).toBe(70)
    // Z would lead to a look without the other tab's curve.
    expect(sliders.canStepBack).toBe(false)
    fake.savePresetLook.mockImplementation(async (_: string, look: PresetLook) => look)
    await sliders.save()
    expect(fake.savePresetLook.mock.calls).toEqual([['warm', both]])
  })

  it('takes them too when a save fails after the reader left, and Undo keeps them', async () => {
    const { sliders } = await opened()
    sliders.set('shadows', 40)
    const sent = later<PresetLook>()
    fake.savePresetLook.mockReturnValueOnce(sent.promise)
    const saving = sliders.save()
    sliders.leave('page', 'warm', null)
    const curve = { darkest: 5, points: [[128, 90]] as PresetLook['points'] }
    await comes({ ...NO_LOOK, ...curve })
    sent.fail(REFUSED)
    await saving
    expect(sliders.toast?.undo).toBe(true)
    sliders.undo()
    expect(sliders.values).toEqual({ ...NO_LOOK, ...curve, shadows: 40 })
  })

  it('takes the black and the white point each by itself', async () => {
    const { sliders } = await opened({ ...NO_LOOK, black_point: 10, white_point: 10 })
    sliders.set('black_point', 60)
    await comes({ ...NO_LOOK, black_point: 20, white_point: 30, points: [[128, 90]] })
    expect(sliders.values).toEqual({
      ...NO_LOOK,
      black_point: 60,
      white_point: 30,
      points: [[128, 90]],
    })
  })

  it('keeps a curve that was moved here whole, and takes the sliders', async () => {
    const { sliders } = await opened({ ...NO_LOOK, darkest: 20, points: [[100, 100]] })
    sliders.change({ ...sliders.values, points: [[100, 30]] }, 'press')
    await comes({ ...NO_LOOK, shadows: 15, darkest: 60, lightest: 200, points: [[90, 95]] })
    // One part: a level of the other curve could lie past a point of this one.
    expect(sliders.values).toEqual({
      ...NO_LOOK,
      shadows: 15,
      darkest: 20,
      points: [[100, 30]],
    })
  })

  it('does the same for what was left or kept in the tab, when it comes back', async () => {
    const { presets, sliders, warm } = await opened()
    sliders.set('shadows', 40)
    sliders.leave('page', 'warm', null)
    await comes({ ...NO_LOOK, points: [[128, 90]] })
    sliders.undo()
    sliders.open(warm())
    expect(sliders.values).toEqual({ ...NO_LOOK, shadows: 40, points: [[128, 90]] })

    // A reload of the page: a new store, and the same tab.
    setActivePinia(createPinia())
    fake.getPresets.mockResolvedValue(check({ ...NO_LOOK, highlights: 9, points: [[128, 60]] }))
    await usePresetsStore().load()
    const again = useSlidersStore()
    again.open(usePresetsStore().check!.presets[1]!)
    expect(again.values).toEqual({ ...NO_LOOK, shadows: 40, highlights: 9, points: [[128, 60]] })
    expect(presets).not.toBe(usePresetsStore())
  })

  it('leaves them alone while a check does not have their preset', async () => {
    const { sliders } = await opened(LOOK)
    fake.getPresets.mockResolvedValue(check(NO_LOOK, { presets: [preset('none', null)] }))
    await usePresetsStore().load()
    expect(sliders.values).toEqual(LOOK)
  })
})

/** Drafts with a curve that the server would turn down. */
const BENT = [
  {
    points: [
      [72, 74],
      [60, 90],
    ],
  },
  {
    points: [
      [72, 74],
      [180, 60],
    ],
  },
  { points: [[0, 0]] },
  { points: [[72, 256]] },
  { points: [[72]] },
  { points: 'none' },
  { points: [10, 20, 30, 40, 50, 60].map((tone) => [tone, tone]) },
  { points: [[1, 20]] },
  { points: [[254, 200]] },
  { darkest: 300 },
  { lightest: '9' },
  { darkest: undefined },
  { black_point: 101 },
  { white_point: -1 },
  { black_point: 0.5 },
  { white_point: null },
].map((odd) => JSON.stringify({ look: { ...LOOK, ...odd }, from: NO_LOOK }))

describe('a reload', () => {
  /** The page loads again: new stores, and the tab's own storage. */
  const reload = async (saved: PresetLook = NO_LOOK) => {
    setActivePinia(createPinia())
    return opened(saved)
  }

  it('has unsaved sliders as they stood', async () => {
    move((await opened()).sliders)
    const { sliders } = await reload()
    expect(sliders.values).toEqual(LOOK)
    expect(sliders.changed).toBe(true)
  })

  it.each<[string, (store: ReturnType<typeof useSlidersStore>) => unknown]>([
    ['were saved', (store) => store.save()],
    ['were left', (store) => store.leave('page', 'warm', null)],
    ['were there at a logout', (store) => store.leave('logout', 'warm', null)],
    ['waited for a login that a logout followed', (store) => store.forgetAll()],
    ['were put back', (store) => move(store, NO_LOOK)],
  ])('has the saved values when they %s', async (_, end) => {
    fake.savePresetLook.mockResolvedValue(LOOK)
    const { sliders } = await opened()
    move(sliders)
    await end(sliders)
    expect(sessionStorage).toHaveLength(0)
    expect((await reload()).sliders.changed).toBe(false)
  })

  it('has them after a session ended and the page loaded again', async () => {
    const { sliders } = await opened()
    move(sliders)
    sliders.leave('login', 'warm', null)
    expect((await reload()).sliders.values).toEqual(LOOK)
  })

  describe('while a save was on its way', () => {
    /** A save that this page never hears of, and what was moved after it. */
    const cutShort = async (after: PresetLook, saved = NO_LOOK) => {
      const { sliders } = await opened(saved)
      move(sliders)
      fake.savePresetLook.mockReturnValueOnce(new Promise(() => {}))
      void sliders.save()
      move(sliders, after)
    }

    it('has a slider that was put back, and the rest as the save left it', async () => {
      await cutShort({ ...LOOK, shadows: 0 })
      const { sliders } = await reload(LOOK)
      expect(sliders.values).toEqual({ ...LOOK, shadows: 0 })
      expect(sliders.saved).toEqual(LOOK)
      expect(sliders.changed).toBe(true)
    })

    it('has all of them when all were put back', async () => {
      await cutShort(NO_LOOK)
      const { sliders } = await reload(LOOK)
      expect(sliders.values).toEqual(NO_LOOK)
      expect(sliders.changed).toBe(true)
    })

    it('has the changes of a save that did not get there', async () => {
      await cutShort({ ...LOOK, highlights: 60 })
      const { sliders } = await reload()
      expect(sliders.values).toEqual({ ...LOOK, highlights: 60 })
      expect(sliders.changed).toBe(true)
    })

    it('keeps nothing of a save that failed once all is put back', async () => {
      const { sliders } = await opened()
      move(sliders)
      const sent = later<PresetLook>()
      fake.savePresetLook.mockReturnValueOnce(sent.promise)
      const saving = sliders.save()
      move(sliders, NO_LOOK)
      expect(sessionStorage).toHaveLength(1)
      sent.fail(REFUSED)
      await saving
      expect(sessionStorage).toHaveLength(0)
    })

    it('takes no sent look that is nothing this app wrote', async () => {
      await cutShort(NO_LOOK)
      const [at] = Object.keys(sessionStorage)
      const draft = JSON.parse(sessionStorage.getItem(at!)!)
      sessionStorage.setItem(at!, JSON.stringify({ ...draft, sent: { shadows: 900 } }))
      expect((await reload(LOOK)).sliders.values).toEqual(LOOK)
    })
  })

  it('compares them with what is saved now', async () => {
    move((await opened()).sliders)
    const now = { ...NO_LOOK, shadows: 9 }
    const { sliders } = await reload(now)
    expect(sliders.values).toEqual(LOOK)
    expect(sliders.saved).toEqual(now)
  })

  it.each(['no JSON', '{}', '{"look":{"shadows":900},"from":{}}', 'null', ...BENT])(
    'takes nothing from a kept %s',
    async (odd) => {
      move((await opened()).sliders)
      const [at] = Object.keys(sessionStorage)
      sessionStorage.setItem(at!, odd)
      expect((await reload(LOOK)).sliders.values).toEqual(LOOK)
      expect((await reload(NO_LOOK)).sliders.values).toEqual(NO_LOOK)
    },
  )

  it('has a draft of the release before the black and white points, with both off', async () => {
    move((await opened()).sliders)
    const [at] = Object.keys(sessionStorage)
    const { look, from } = JSON.parse(sessionStorage.getItem(at!)!)
    for (const each of [look, from]) {
      delete each.black_point
      delete each.white_point
    }
    sessionStorage.setItem(at!, JSON.stringify({ look, from }))
    expect((await reload()).sliders.values).toEqual({ ...LOOK, black_point: 0 })
  })

  it('never brings back an older draft when the newer one had no room', async () => {
    const { sliders } = await opened()
    move(sliders)
    const full = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('full')
    })
    sliders.set('shadows', 60)
    full.mockRestore()
    expect((await reload()).sliders.values).toEqual(NO_LOOK)
  })

  it('works in a browser that keeps nothing', async () => {
    const no = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('full')
    })
    const { sliders } = await opened()
    move(sliders)
    expect(sliders.values).toEqual(LOOK)
    no.mockRestore()
  })
})

describe('Undo after a newer check', () => {
  it('returns to the photo by its name', async () => {
    const { presets, sliders } = await opened()
    move(sliders)
    sliders.leave('page', 'warm', { at: 2, name: 'P3' })
    const now = check()
    now.presets[1]!.photos.unshift(photo('P0'))
    fake.getPresets.mockResolvedValue(now)
    await presets.load()
    expect(sliders.undo()).toMatchObject({ query: { photo: '4' } })
  })
})

describe('the button that checks for new results', () => {
  it('does not call saved sliders a new result', async () => {
    const { presets, sliders } = await opened()
    move(sliders)
    fake.savePresetLook.mockResolvedValueOnce(LOOK)
    await sliders.save()
    fake.getPresets.mockResolvedValue(check(NO_LOOK))
    await presets.look()
    expect(presets.found).toBe('none')
    fake.getPresets.mockResolvedValue(check(NO_LOOK, { finished_at: '2026-12-25T10:00:00+00:00' }))
    await presets.look()
    expect(presets.found).toBe('new')
  })
})

describe('steps back', () => {
  /** A clock that the test moves: small moves within a second are one step. */
  beforeEach(() => void vi.useFakeTimers())
  afterEach(() => void vi.useRealTimers())

  const point = (x: number, y: number): PresetLook => ({ ...NO_LOOK, points: [[x, y]] })

  it('take one change back at a time, and none is left after the first', async () => {
    const { sliders } = await opened(LOOK)
    expect(sliders.canStepBack).toBe(false)
    sliders.set('shadows', 30)
    sliders.set('highlights', 10)
    sliders.change({ ...sliders.values, points: [] }, 'press')
    sliders.stepBack()
    expect(sliders.values).toEqual({ ...LOOK, shadows: 30, highlights: 10 })
    sliders.stepBack()
    expect(sliders.values).toEqual({ ...LOOK, shadows: 30 })
    sliders.stepBack()
    expect(sliders.values).toEqual(LOOK)
    expect(sliders.changed).toBe(false)
    expect(sliders.canStepBack).toBe(false)
    sliders.stepBack()
    expect(sliders.values).toEqual(LOOK)
    expect(sliders.stepToast).toMatchObject({ text: 'Nothing to undo.', undo: false })
    sliders.stepForward()
    sliders.stepForward()
    expect(sliders.values).toEqual({ ...LOOK, shadows: 30, highlights: 10 })
    sliders.set('highlights', 12)
    expect(sliders.canStepForward).toBe(false)
    sliders.stepForward()
    expect(sliders.values.highlights).toBe(12)
    expect(sliders.stepToast).toMatchObject({ text: 'Nothing to redo.', undo: false })
  })

  it('count a drag as one, however long, and the next drag as another', async () => {
    const { sliders } = await opened()
    sliders.change(point(100, 100), 'drag')
    vi.advanceTimersByTime(5000)
    sliders.change(point(100, 120), 'drag')
    sliders.rest()
    sliders.change(point(100, 140), 'drag')
    sliders.stepBack()
    expect(sliders.values).toEqual(point(100, 120))
    sliders.stepBack()
    expect(sliders.values).toEqual(NO_LOOK)
  })

  it('count a run of one key as one, until a second has passed or another key comes', async () => {
    const { sliders } = await opened()
    for (const shadows of [1, 2, 3]) sliders.set('shadows', shadows)
    vi.advanceTimersByTime(1000)
    sliders.set('shadows', 4)
    sliders.set('highlights', 1)
    const seen = []
    while (sliders.canStepBack) {
      sliders.stepBack()
      seen.push([sliders.values.shadows, sliders.values.highlights])
    }
    expect(seen).toEqual([
      [4, 0],
      [3, 0],
      [0, 0],
    ])
  })

  it('come with a toast when a press took something away, until something moves', async () => {
    const { sliders } = await opened(LOOK)
    sliders.take({ ...LOOK, points: [[180, 190]] }, 'Removed point 1 of 2.')
    expect(sliders.toast).toMatchObject({ text: 'Removed point 1 of 2.', undo: true })
    sliders.zero()
    expect(sliders.toast?.text).toBe('Reset Preset warm.')
    sliders.stepBack()
    expect(sliders.toast).toBeNull()
    expect(sliders.values.points).toEqual([[180, 190]])
    sliders.zero()
    sliders.set('shadows', 5)
    expect(sliders.toast).toBeNull()
  })

  it('stand before a toast of another preset, which comes back after them', async () => {
    const { presets, sliders } = await opened()
    move(sliders)
    sliders.leave('page', 'warm', null)
    sliders.open(presets.check!.presets[2]!)
    sliders.set('shadows', 5)
    sliders.zero()
    expect(sliders.toast?.text).toBe('Reset Preset mono.')
    sliders.dismiss(sliders.toast!.id)
    expect(sliders.toast?.text).toBe('Left Preset warm’s changes unsaved.')
  })

  it('are gone after leaving, and when another tab’s save took the place of the look', async () => {
    const { presets, sliders, warm } = await opened()
    sliders.set('shadows', 5)
    sliders.leave('page', 'warm', null)
    sliders.undo()
    sliders.open(warm())
    expect(sliders.values.shadows).toBe(5)
    expect(sliders.canStepBack).toBe(false)

    sliders.set('shadows', 6)
    sliders.set('shadows', 0)
    expect(sliders.changed).toBe(false)
    fake.getPresets.mockResolvedValue(check(LOOK))
    await presets.load()
    expect(sliders.values).toEqual(LOOK)
    expect(sliders.canStepBack).toBe(false)
  })
})
