// The sliders of a preset while they move (docs/frontend.md §16): saved, left, undone, and what
// a slow or refused answer does.
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import type { Preset, PresetCheck, PresetPhoto, PresetSliders } from '@/api/types'
import { ZERO } from '@/lib/tone'
import { usePresetsStore } from '@/stores/presets'
import { useSlidersStore } from '@/stores/sliders'

const fake = vi.hoisted(() => ({ getPresets: vi.fn(), savePresetSliders: vi.fn() }))
vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const LOOK: PresetSliders = { shadows: 20, midtone_contrast: 35, highlights: -25 }

const photo = (name: string): PresetPhoto => ({
  name,
  state: 'waiting',
  badly: false,
  reason: null,
  hint: null,
  result: null,
})
const preset = (id: string, sliders: PresetSliders | null = ZERO): Preset => ({
  id,
  name: sliders === null ? null : `Preset ${id}`,
  state: 'passes',
  verdict: 'passes',
  count: 1,
  not_passing: 0,
  may_fail: 0,
  unjudged: 0,
  remarks: [],
  reason: null,
  hint: null,
  sliders,
  photos: ['P1', 'P2', 'P3'].map(photo),
})
const check = (warm: PresetSliders = ZERO, more: Partial<PresetCheck> = {}): PresetCheck => ({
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

async function opened(saved: PresetSliders = ZERO) {
  fake.getPresets.mockResolvedValue(check(saved))
  const presets = usePresetsStore()
  await presets.load()
  const sliders = useSlidersStore()
  const warm = () => presets.check!.presets[1]!
  sliders.open(warm())
  return { presets, sliders, warm }
}
const move = (store: ReturnType<typeof useSlidersStore>, to: PresetSliders = LOOK): void => {
  store.set('shadows', to.shadows)
  store.set('midtone_contrast', to.midtone_contrast)
  store.set('highlights', to.highlights)
}

beforeEach(() => {
  setActivePinia(createPinia())
  fake.getPresets.mockReset()
  fake.savePresetSliders.mockReset()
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
    expect(sliders.values).toEqual(ZERO)
    expect(sliders.changed).toBe(true)
    expect(fake.savePresetSliders).not.toHaveBeenCalled()
  })

  it('are saved for the preset, and the check on screen has them', async () => {
    const { presets, sliders, warm } = await opened()
    move(sliders)
    const sent = later<PresetSliders>()
    fake.savePresetSliders.mockReturnValue(sent.promise)
    const saving = sliders.save()
    expect(sliders.saving).toBe(true)
    // A second press waits for the first.
    await sliders.save()
    expect(fake.savePresetSliders.mock.calls).toEqual([['warm', LOOK]])
    sent.answer(LOOK)
    await saving
    expect(sliders.saving).toBe(false)
    expect(sliders.justSaved).toBe(true)
    expect(sliders.changed).toBe(false)
    expect(warm().sliders).toEqual(LOOK)
    expect(presets.check!.presets[2]!.sliders).toEqual(ZERO)
    sliders.set('shadows', 0)
    expect(sliders.justSaved).toBe(false)
  })

  it('keep what moved while the save was on its way', async () => {
    const { sliders, warm } = await opened()
    move(sliders)
    const sent = later<PresetSliders>()
    fake.savePresetSliders.mockReturnValue(sent.promise)
    const saving = sliders.save()
    sliders.set('shadows', 50)
    sent.answer(LOOK)
    await saving
    expect(warm().sliders).toEqual(LOOK)
    expect(sliders.values).toEqual({ ...LOOK, shadows: 50 })
    expect(sliders.changed).toBe(true)
    expect(sliders.justSaved).toBe(false)
  })

  it('stay as they are when the server refuses, until the next save', async () => {
    const { sliders, warm } = await opened()
    move(sliders)
    fake.savePresetSliders.mockRejectedValueOnce(REFUSED)
    await sliders.save()
    expect(sliders.saveError).toBe(REFUSED)
    expect(sliders.values).toEqual(LOOK)
    expect(sliders.changed).toBe(true)
    expect(warm().sliders).toEqual(ZERO)
    fake.savePresetSliders.mockResolvedValueOnce(LOOK)
    await sliders.save()
    expect(sliders.saveError).toBeNull()
  })

  it('are saved when the answer was lost and the server kept them', async () => {
    const { sliders } = await opened()
    move(sliders)
    fake.savePresetSliders.mockRejectedValueOnce(SILENT)
    fake.getPresets.mockResolvedValue(check(LOOK))
    await sliders.save()
    expect(sliders.saveError).toBeNull()
    expect(sliders.justSaved).toBe(true)

    move(sliders, ZERO)
    fake.savePresetSliders.mockRejectedValueOnce(SILENT)
    await sliders.save()
    expect(sliders.saveError).toBe(SILENT)
  })

  it('are not put back by an answer that left before they were saved', async () => {
    const { presets, sliders, warm } = await opened()
    move(sliders)
    const poll = later<PresetCheck>()
    fake.getPresets.mockReturnValueOnce(poll.promise)
    const loading = presets.load()
    fake.savePresetSliders.mockResolvedValueOnce(LOOK)
    await sliders.save()
    poll.answer(check(ZERO))
    await loading
    expect(warm().sliders).toEqual(LOOK)
  })
})

describe('leaving', () => {
  it('puts unsaved sliders back and says so, and Undo returns to them and their photo', async () => {
    const { sliders, warm } = await opened()
    move(sliders)
    sliders.leave('page', 'warm', { at: 2, name: 'P3' })
    expect(sliders.toast).toMatchObject({ text: 'Left Preset warm’s sliders unsaved.', undo: true })
    expect(warm().sliders).toEqual(ZERO)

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
    expect(sliders.values).toEqual(ZERO)
  })

  it('takes back one preset’s while another’s are not saved, and loses neither', async () => {
    const { presets, sliders, warm } = await opened()
    move(sliders)
    sliders.leave('page', 'warm', null)
    sliders.open(presets.check!.presets[2]!)
    sliders.set('shadows', 5)
    expect(sliders.toast?.text).toBe('Left Preset warm’s sliders unsaved.')
    expect(sliders.undo()).toMatchObject({ params: { id: 'warm' } })
    sliders.leave('page', 'mono', null)
    sliders.open(warm())
    expect(sliders.values).toEqual(LOOK)
    expect(sliders.toast?.text).toBe('Left Preset mono’s sliders unsaved.')
    sliders.undo()
    expect(sliders.values).toEqual({ ...ZERO, shadows: 5 })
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
    expect(sliders.values).toEqual(ZERO)
    expect(sliders.toast?.text).toBe('Left Preset warm’s sliders unsaved.')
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
    expect(sliders.values).toEqual(ZERO)
  })

  it('waits for a save on its way, and says it only when that fails', async () => {
    const { sliders } = await opened()
    for (const kept of [true, false]) {
      move(sliders, kept ? LOOK : ZERO)
      const sent = later<PresetSliders>()
      fake.savePresetSliders.mockReturnValueOnce(sent.promise)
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
  const LATER: PresetSliders = { ...LOOK, shadows: 60 }
  const sending = async () => {
    const all = await opened()
    move(all.sliders)
    const sent = later<PresetSliders>()
    fake.savePresetSliders.mockReturnValueOnce(sent.promise)
    const saving = all.sliders.save()
    return { ...all, sent, saving }
  }

  it.each([
    ['moved on', LATER],
    // Back at what was saved before: the save on its way makes it a change.
    ['put back to 0', ZERO],
  ])('offers Undo for a slider that was %s after the save', async (_, to) => {
    const { sliders, sent, saving, warm } = await sending()
    move(sliders, to)
    sliders.leave('page', 'warm', null)
    expect(sliders.toast).toBeNull()
    sent.answer(LOOK)
    await saving
    expect(warm().sliders).toEqual(LOOK)
    expect(sliders.toast?.text).toBe('Left Preset warm’s sliders unsaved.')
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
    expect(sliders.toast?.text).toBe('Left Preset mono’s sliders unsaved.')
    if (kept) sent.answer(LOOK)
    else sent.fail(REFUSED)
    await saving
    if (!kept) {
      expect(sliders.toast?.text).toBe('Left Preset warm’s sliders unsaved.')
      expect(sliders.undo()).toMatchObject({ params: { id: 'warm' } })
      expect(sliders.values).toEqual(LOOK)
      sliders.leave('page', 'warm', null)
      sliders.dismiss(sliders.toast!.id)
    }
    expect(sliders.toast?.text).toBe('Left Preset mono’s sliders unsaved.')
    expect(sliders.undo()).toMatchObject({ params: { id: 'mono' } })
    expect(sliders.values).toEqual({ ...ZERO, shadows: 5 })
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
    const sent = later<PresetSliders>()
    fake.savePresetSliders.mockReturnValueOnce(sent.promise)
    const saving = sliders.save()
    expect(sliders.undo()).toMatchObject({ params: { id: 'mono' } })
    expect(sliders.toast).toBeNull()
    if (kept) sent.answer(LOOK)
    else sent.fail(REFUSED)
    await saving
    expect(sliders.toast?.text).toBe(kept ? undefined : 'Left Preset warm’s sliders unsaved.')
    expect(sliders.canUndo).toBe(!kept)
    expect(sliders.values).toEqual({ ...ZERO, shadows: 5 })
  })

  it('saves a second preset while the first is on its way', async () => {
    const { presets, sliders, sent, saving } = await sending()
    sliders.leave('page', 'warm', null)
    sliders.open(presets.check!.presets[2]!)
    sliders.set('shadows', 5)
    fake.savePresetSliders.mockResolvedValueOnce({ ...ZERO, shadows: 5 })
    await sliders.save()
    expect(sliders.justSaved).toBe(true)
    sent.answer(LOOK)
    await saving
    expect(presets.check!.presets.map((each) => each.sliders?.shadows)).toEqual([undefined, 20, 5])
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
    expect(sliders.values).toEqual(ZERO)
    expect(sliders.saved).toEqual(LOOK)
    expect(sliders.changed).toBe(true)
  })
})

describe('another tab saved', () => {
  const NEW: PresetSliders = { shadows: 70, midtone_contrast: 0, highlights: 0 }
  const comes = async (saved: PresetSliders) => {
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
    move(sliders, ZERO)
    await comes(NEW)
    expect(sliders.values).toEqual(ZERO)
  })

  it('leaves them alone while a check does not have their preset', async () => {
    const { sliders } = await opened(LOOK)
    fake.getPresets.mockResolvedValue(check(ZERO, { presets: [preset('none', null)] }))
    await usePresetsStore().load()
    expect(sliders.values).toEqual(LOOK)
  })
})

describe('a reload', () => {
  /** The page loads again: new stores, and the tab's own storage. */
  const reload = async (saved: PresetSliders = ZERO) => {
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
    ['were put back', (store) => move(store, ZERO)],
  ])('has the saved values when they %s', async (_, end) => {
    fake.savePresetSliders.mockResolvedValue(LOOK)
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

  it('compares them with what is saved now', async () => {
    move((await opened()).sliders)
    const now = { ...ZERO, shadows: 9 }
    const { sliders } = await reload(now)
    expect(sliders.values).toEqual(LOOK)
    expect(sliders.saved).toEqual(now)
  })

  it.each(['no JSON', '{}', '{"sliders":{"shadows":900},"from":{}}', 'null'])(
    'takes nothing from a kept %s',
    async (odd) => {
      move((await opened()).sliders)
      const [at] = Object.keys(sessionStorage)
      sessionStorage.setItem(at!, odd)
      expect((await reload(LOOK)).sliders.values).toEqual(LOOK)
      expect((await reload(ZERO)).sliders.values).toEqual(ZERO)
    },
  )

  it('never brings back an older draft when the newer one had no room', async () => {
    const { sliders } = await opened()
    move(sliders)
    const full = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('full')
    })
    sliders.set('shadows', 60)
    full.mockRestore()
    expect((await reload()).sliders.values).toEqual(ZERO)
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
    fake.savePresetSliders.mockResolvedValueOnce(LOOK)
    await sliders.save()
    fake.getPresets.mockResolvedValue(check(ZERO))
    await presets.look()
    expect(presets.found).toBe('none')
    fake.getPresets.mockResolvedValue(check(ZERO, { finished_at: '2026-12-25T10:00:00+00:00' }))
    await presets.look()
    expect(presets.found).toBe('new')
  })
})
