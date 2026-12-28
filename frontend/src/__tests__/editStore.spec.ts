// The edit of one photo while its view is open (docs/frontend.md §18): what a step back is, what
// becomes of what is not saved, and how the page waits for the RAW file.
import { flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { watch } from 'vue'

import { ApiError } from '@/api/client'
import type { RawFile, ShotFull } from '@/api/types'
import { keptEdit } from '@/lib/keptEdit'
import { POLL_MS, useEditStore } from '@/stores/edit'
import { useSheetStore } from '@/stores/sheet'

import { RAW_READY, ROLL, answer, edit, file, photo, raw, shotEdit } from './editFixtures'
import { demoRoll } from './fixtures'

const fake = vi.hoisted(() => ({
  getRoll: vi.fn(),
  getShot: vi.fn(),
  getRaw: vi.fn(),
  askRaw: vi.fn(),
  saveEdit: vi.fn(),
  undo: vi.fn(),
}))
vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const CROP = { left: 0.25, top: 0.25, width: 0.5, height: 0.5 }

async function opened(shot: ShotFull = photo(), how: RawFile = RAW_READY) {
  fake.getShot.mockResolvedValue(shot)
  fake.getRaw.mockResolvedValue(how)
  const store = useEditStore()
  await useSheetStore().load(ROLL)
  await store.open(3)
  await flushPromises()
  return store
}

beforeEach(() => {
  vi.useFakeTimers()
  setActivePinia(createPinia())
  sessionStorage.clear()
  for (const call of Object.values(fake)) call.mockReset()
  fake.getRoll.mockImplementation(async () => demoRoll())
})
afterEach(() => vi.useRealTimers())

describe('the wait for the RAW file', () => {
  it('asks for one that nobody asked for, and again until it is ready', async () => {
    fake.askRaw.mockResolvedValue(raw())
    const store = await opened(photo(), raw({ state: 'not_asked' }))
    expect(fake.askRaw).toHaveBeenCalledOnce()
    expect(store.rawState).toBe('waiting')

    fake.getRaw.mockResolvedValue(raw({ state: 'preparing' }))
    await vi.advanceTimersByTimeAsync(POLL_MS)
    fake.getRaw.mockResolvedValue(RAW_READY)
    await vi.advanceTimersByTimeAsync(POLL_MS)
    expect(store.rawState).toBe('ready')

    const asked = fake.getRaw.mock.calls.length
    await vi.advanceTimersByTimeAsync(10 * POLL_MS)
    expect(fake.getRaw).toHaveBeenCalledTimes(asked)
  })

  it('ends when it failed, and Retry asks anew', async () => {
    const store = await opened(photo(), raw({ state: 'failed' }))
    await vi.advanceTimersByTimeAsync(10 * POLL_MS)
    expect(store.rawState).toBe('failed')
    expect(fake.getRaw).toHaveBeenCalledOnce()
    expect(fake.askRaw).not.toHaveBeenCalled()

    fake.askRaw.mockResolvedValue(raw())
    void store.askForRaw(true)
    expect(store.rawState).toBe('waiting')
    await flushPromises()
    expect(fake.askRaw).toHaveBeenCalledOnce()
  })

  it('ends when the view is left', async () => {
    const store = await opened(photo(), raw())
    store.leave('page', () => {})
    await vi.advanceTimersByTimeAsync(10 * POLL_MS)
    expect(fake.getRaw).toHaveBeenCalledOnce()
  })

  it.each([
    ['silent', new ApiError(0, 'unreachable', 'No answer.')],
    ['busy', new ApiError(503, 'catalogue_busy', 'Another process held the catalogue.')],
    ['broken for a moment', new ApiError(500, 'operation_failed', 'No.')],
  ])('goes on while the server is %s', async (_how, failure) => {
    const store = await opened(photo(), raw({ state: 'preparing' }))
    fake.getRaw.mockRejectedValue(failure)
    await vi.advanceTimersByTimeAsync(2 * POLL_MS)
    expect(store.rawState).toBe('waiting')
    fake.getRaw.mockResolvedValue(RAW_READY)
    await vi.advanceTimersByTimeAsync(POLL_MS)
    expect(store.rawState).toBe('ready')
  })

  it('says a failure that stays after three in a row, and goes on asking until an answer comes', async () => {
    const store = await opened(photo(), raw({ state: 'preparing' }))
    const failure = new ApiError(503, 'dataset_not_ready', 'The dataset is not there.', 'Mount it.')
    fake.getRaw.mockRejectedValue(failure)
    await vi.advanceTimersByTimeAsync(3 * POLL_MS)
    expect(store.rawState).toBe('failed')
    expect(store.rawError).toBe(failure)

    // Quietly: the notice stands still between one question and the next.
    const states = new Set<string>()
    const stop = watch(
      () => store.rawState,
      (now) => states.add(now),
      { flush: 'sync' },
    )
    const asked = fake.getRaw.mock.calls.length
    await vi.advanceTimersByTimeAsync(4 * POLL_MS)
    expect(fake.getRaw).toHaveBeenCalledTimes(asked + 4)
    expect([...states]).toEqual([])

    fake.getRaw.mockResolvedValue(raw({ state: 'preparing' }))
    await vi.advanceTimersByTimeAsync(POLL_MS)
    expect(store.rawState).toBe('waiting')
    expect(store.rawError).toBeNull()
    stop()
  })

  it('counts anew after an answer', async () => {
    const store = await opened(photo(), raw({ state: 'preparing' }))
    const failure = new ApiError(503, 'catalogue_busy', 'Busy.')
    for (let round = 0; round < 3; round += 1) {
      fake.getRaw.mockRejectedValue(failure)
      await vi.advanceTimersByTimeAsync(2 * POLL_MS)
      fake.getRaw.mockResolvedValue(raw({ state: 'preparing' }))
      await vi.advanceTimersByTimeAsync(POLL_MS)
      expect(store.rawState).toBe('waiting')
    }
  })

  it('says after ten seconds that no answer comes, however few questions that was', async () => {
    const store = await opened(photo(), raw({ state: 'preparing' }))
    let no: (why: unknown) => void = () => {}
    fake.getRaw.mockReturnValue(new Promise((_, fail) => (no = fail)))
    await vi.advanceTimersByTimeAsync(POLL_MS + 9_900)
    expect(store.rawState).toBe('waiting')
    await vi.advanceTimersByTimeAsync(200)
    expect(store.rawState).toBe('failed')
    expect(store.rawError?.code).toBe('timeout')

    // The question itself is still open, and its end brings the next one.
    fake.getRaw.mockResolvedValue(RAW_READY)
    no(new ApiError(0, 'timeout', 'Late.'))
    await vi.advanceTimersByTimeAsync(POLL_MS)
    expect(store.rawState).toBe('ready')
  })

  it('turns into the wait again on Retry, which is sent until it gets through', async () => {
    const store = await opened(photo(), raw({ state: 'preparing' }))
    const failure = new ApiError(500, 'operation_failed', 'No.')
    fake.getRaw.mockRejectedValue(failure)
    fake.askRaw.mockRejectedValue(failure)
    await vi.advanceTimersByTimeAsync(3 * POLL_MS)
    void store.askForRaw(true)
    await flushPromises()
    expect(store.rawState).toBe('waiting')
    await vi.advanceTimersByTimeAsync(2 * POLL_MS)
    expect(store.rawState).toBe('failed')
    expect(fake.askRaw).toHaveBeenCalledTimes(3)
    fake.askRaw.mockResolvedValue(raw())
    await vi.advanceTimersByTimeAsync(POLL_MS)
    expect(store.rawState).toBe('waiting')
  })

  it('says nothing late in the view of another photo', async () => {
    const store = await opened(photo(), raw({ state: 'preparing' }))
    fake.getRaw.mockReturnValue(new Promise(() => {}))
    await vi.advanceTimersByTimeAsync(POLL_MS + 5_000)
    fake.getRaw.mockResolvedValue(raw({ state: 'failed' }))
    fake.getShot.mockResolvedValue(photo({ id: 4, name: 'DEMO0004' }))
    await store.open(4)
    await flushPromises()
    await vi.advanceTimersByTimeAsync(20_000)
    expect(store.rawError).toBeNull()
  })

  it('sends a Retry again that did not get through', async () => {
    const store = await opened(photo(), raw({ state: 'failed' }))
    fake.askRaw.mockRejectedValueOnce(new ApiError(503, 'catalogue_busy', 'Busy.'))
    fake.askRaw.mockResolvedValue(raw())
    await store.askForRaw(true)
    await vi.advanceTimersByTimeAsync(POLL_MS)
    expect(fake.askRaw).toHaveBeenCalledTimes(2)
    expect(store.rawState).toBe('waiting')
  })

  it('stops when the photo takes no RAW file any more', async () => {
    const store = await opened(photo(), raw())
    fake.getRaw.mockRejectedValue(new ApiError(409, 'roll_not_reviewable', 'Approved.'))
    await vi.advanceTimersByTimeAsync(5 * POLL_MS)
    expect(store.rawState).toBe('failed')
    expect(fake.getRaw).toHaveBeenCalledTimes(2)
  })

  it('asks for none without a RAW file, and the tones work at once', async () => {
    const jpg = photo({ files: [file(1, 'rendered', 'jpeg', 'DEMO0003.JPG')] })
    const store = await opened(jpg)
    expect(fake.getRaw).not.toHaveBeenCalled()
    expect(store.tonesWork).toBe(true)
  })

  it('shows the camera’s picture meanwhile, and says that a saved look is hidden', async () => {
    const store = await opened(
      photo({ edit: shotEdit({ version: 'v1', document: edit({ preset: 'Clean sky' }) }) }),
      raw(),
    )
    expect([store.wants, store.source, store.hidden]).toEqual(['raw', 'camera', true])
    fake.getRaw.mockResolvedValue(RAW_READY)
    await vi.advanceTimersByTimeAsync(POLL_MS)
    expect([store.source, store.hidden]).toEqual(['raw', false])
  })
})

describe('steps back', () => {
  it('takes a run of small moves on one slider for one step', async () => {
    const store = await opened()
    store.change({ exposure: 1 }, 'key-exposure')
    store.change({ exposure: 2 }, 'key-exposure')
    store.change({ contrast: 5 }, 'key-contrast')
    expect(store.changes).toBe(2)
    store.stepBack()
    expect(store.document).toEqual(edit({ exposure: 2 }))
    store.stepBack()
    expect(store.document).toEqual(edit())
    expect(store.canStepBack).toBe(false)
  })

  it('takes a visit to crop mode for one, and Esc there for none', async () => {
    const store = await opened()
    store.beginCrop()
    store.change({ crop: CROP }, 'drag')
    store.change({ straighten: 5 }, 'press')
    store.applyCrop()
    expect(store.changes).toBe(1)

    store.beginCrop()
    store.change({ straighten: 9 }, 'press')
    store.cancelCrop()
    expect(store.document.straighten).toBe(5)
    store.stepBack()
    expect(store.document).toEqual(edit())
  })

  it('says that a first tone brings the RAW file, and that the last one takes it away', async () => {
    const store = await opened()
    store.change({ exposure: 1 }, 'key-exposure')
    expect(store.toast).toMatchObject({ undo: true })
    expect(store.toast?.text).toContain('RAW')
    store.change({ exposure: 0 }, 'press')
    expect(store.toast).toMatchObject({ undo: false })
    // A crop reads the JPG, so it brings nothing.
    store.beginCrop()
    store.change({ crop: CROP }, 'press')
    store.applyCrop()
    expect(store.toast).toBeNull()
  })

  it('offers what Reset edits took away', async () => {
    const store = await opened()
    store.change({ preset: 'Clean sky', exposure: 3 }, 'preset')
    store.reset()
    expect(store.edited).toBe(false)
    expect(store.toast).toMatchObject({ text: expect.stringContaining('DEMO0003'), undo: true })
    store.stepBack()
    expect(store.document.preset).toBe('Clean sky')
  })
})

describe('redo', () => {
  it('brings each change back, until a new one is made', async () => {
    const store = await opened()
    expect(store.canStepForward).toBe(false)
    store.change({ exposure: 3 }, 'press')
    store.change({ turn: 1 }, 'press')
    store.stepBack()
    store.stepBack()
    expect(store.document).toEqual(edit())
    store.stepForward()
    expect(store.document).toEqual(edit({ exposure: 3 }))
    expect(store.toast).toBeNull()
    store.stepForward()
    expect(store.document).toEqual(edit({ exposure: 3, turn: 1 }))
    store.stepForward()
    expect(store.toast).toMatchObject({ text: 'Nothing to redo.', undo: false })

    store.stepBack()
    store.change({ straighten: 2 }, 'press')
    expect(store.canStepForward).toBe(false)
    expect(store.document).toEqual(edit({ exposure: 3, straighten: 2 }))
  })
})

describe('the steps of a crop', () => {
  it('are one move at a time in crop mode, and one in all after it', async () => {
    const store = await opened()
    store.change({ exposure: 3 }, 'press')
    store.beginCrop()
    store.change({ turn: 1 }, 'press')
    store.change({ straighten: 2 }, 'press')
    store.stepBack()
    expect(store.document).toEqual(edit({ exposure: 3, turn: 1 }))
    expect(store.cropping).toBe(true)
    store.stepForward()
    store.applyCrop()
    expect(store.document).toEqual(edit({ exposure: 3, turn: 1, straighten: 2 }))

    store.stepBack()
    expect(store.document).toEqual(edit({ exposure: 3 }))
    expect(store.cropping).toBe(false)
    store.stepForward()
    expect(store.document).toEqual(edit({ exposure: 3, turn: 1, straighten: 2 }))
  })

  it('never reach the changes made before crop mode', async () => {
    const store = await opened()
    store.change({ exposure: 3 }, 'press')
    store.stepBack()
    store.beginCrop()
    store.stepForward()
    expect(store.document).toEqual(edit())
    store.cancelCrop()
    // A visit that changed nothing ends nothing either.
    store.stepForward()
    expect(store.document).toEqual(edit({ exposure: 3 }))
    store.beginCrop()
    store.stepBack()
    expect(store.document).toEqual(edit({ exposure: 3 }))
  })

  it('push out no step made before the crop, however many there are', async () => {
    const store = await opened()
    store.change({ exposure: 3 }, 'press')
    store.beginCrop()
    for (let by = 1; by <= 210; by += 1) store.change({ straighten: by / 10 }, 'press')
    store.applyCrop()
    store.stepBack()
    expect(store.document).toEqual(edit({ exposure: 3 }))
    store.stepBack()
    expect(store.document).toEqual(edit())
  })

  it('end no redo when Esc takes them all back', async () => {
    const store = await opened()
    store.change({ exposure: 3 }, 'press')
    store.stepBack()
    store.beginCrop()
    store.change({ turn: 1 }, 'press')
    store.cancelCrop()
    store.stepForward()
    expect(store.document).toEqual(edit({ exposure: 3 }))
  })

  it('leave no step behind when Esc puts the crop back', async () => {
    const store = await opened()
    store.beginCrop()
    store.change({ turn: 1 }, 'press')
    store.cancelCrop()
    expect(store.canStepBack).toBe(false)
    expect(store.canStepForward).toBe(false)
  })
})

describe('Reset edits in crop mode', () => {
  it('is undone there, and Esc takes back the visit as before', async () => {
    const store = await opened()
    store.change({ exposure: 3 }, 'press')
    store.beginCrop()
    store.change({ crop: CROP }, 'press')
    store.reset()
    expect(store.edited).toBe(false)
    expect(store.cropping).toBe(true)

    store.stepBack()
    expect(store.document).toEqual(edit({ exposure: 3, crop: CROP }))
    expect(store.cropping).toBe(true)
    // The next step is the crop's own first move, and there is none before it here.
    store.stepBack()
    expect(store.document).toEqual(edit({ exposure: 3 }))
    store.stepBack()
    expect(store.document).toEqual(edit({ exposure: 3 }))
    expect(store.toast).toMatchObject({ text: 'Nothing to undo in this crop.', undo: false })
    store.stepForward()
    expect(store.document).toEqual(edit({ exposure: 3, crop: CROP }))
    store.cancelCrop()
    expect(store.document).toEqual(edit({ exposure: 3 }))
  })

  it('comes back with a redo, and Esc then goes back to no edits', async () => {
    const store = await opened()
    store.change({ exposure: 3 }, 'press')
    store.beginCrop()
    store.reset()
    store.stepBack()
    store.stepForward()
    expect(store.document).toEqual(edit())
    store.stepForward()
    expect(store.toast?.text).toBe('Nothing to redo in this crop.')
    store.change({ crop: CROP }, 'press')
    store.cancelCrop()
    expect(store.document).toEqual(edit())
    store.stepBack()
    expect(store.document).toEqual(edit({ exposure: 3 }))
  })

  it('is undone after crop mode too, one step at a time', async () => {
    const store = await opened()
    store.change({ exposure: 3 }, 'press')
    store.beginCrop()
    store.change({ crop: CROP }, 'press')
    store.reset()
    store.applyCrop()
    expect(store.document).toEqual(edit())
    store.stepBack()
    expect(store.document).toEqual(edit({ exposure: 3, crop: CROP }))
    store.stepBack()
    expect(store.document).toEqual(edit({ exposure: 3 }))
    store.stepBack()
    expect(store.document).toEqual(edit())
  })

  it('stays when Esc leaves crop mode after it', async () => {
    const store = await opened()
    store.change({ exposure: 3 }, 'press')
    store.beginCrop()
    store.reset()
    store.cancelCrop()
    expect(store.edited).toBe(false)
    store.stepBack()
    expect(store.document.exposure).toBe(3)
  })
})

describe('Save edits', () => {
  it('sends the version it was made on, tags the tile and offers Undo on the sheet', async () => {
    const store = await opened(photo({ edit: shotEdit({ version: 'v1' }) }))
    store.change({ exposure: 3 }, 'press')
    fake.saveEdit.mockResolvedValue(answer(edit({ exposure: 3 }), 'v2'))
    expect(await store.save()).toBe(true)
    expect(fake.saveEdit).toHaveBeenCalledWith(3, {
      version: 'v1',
      document: edit({ exposure: 3 }),
    })
    const sheet = useSheetStore()
    expect(sheet.shot(3)?.edited).toBe(true)
    expect(sheet.toast).toMatchObject({ text: 'Saved the edits on DEMO0003.', undo: true })
    expect(store.changes).toBe(0)
    expect(keptEdit(3)).toBeNull()

    // Undo on the sheet is the roll's undo.
    fake.undo.mockResolvedValue({
      roll: ROLL,
      restored: [],
      counts: demoRoll().roll.counts,
      undoable: 0,
      edit: { shot_id: 3, edited: false },
    })
    await sheet.undo()
    expect(sheet.shot(3)?.edited).toBe(false)
    expect(sheet.toast?.text).toBe('Undone. DEMO0003 has no edits again.')
  })

  it('takes the edit away when nothing is left of it, and sends nothing without a change', async () => {
    const stored = shotEdit({ version: 'v1', document: edit({ exposure: 3 }) })
    const store = await opened(photo({ edit: stored }))
    expect(await store.save()).toBe(true)
    expect(fake.saveEdit).not.toHaveBeenCalled()
    store.reset()
    fake.saveEdit.mockResolvedValue(answer(edit(), null))
    await store.save()
    expect(fake.saveEdit).toHaveBeenCalledWith(3, { version: 'v1', document: null })
  })

  describe('that changes nothing', () => {
    const WHOLE = { left: 0, top: 0, width: 1, height: 1 }
    const JPG = file(1, 'rendered', 'jpeg', 'DEMO0003.JPG')

    it('counts no crop of the whole photo on a shot with one file, and sends nothing', async () => {
      const store = await opened(photo({ files: [JPG] }))
      store.change({ crop: CROP }, 'press')
      expect(store.changes).toBe(1)
      store.change({ crop: WHOLE }, 'press')
      expect(store.changes).toBe(0)
      expect(store.unsaved).toBe(false)
      expect(keptEdit(3)).toBeNull()
      expect(await store.save()).toBe(true)
      expect(fake.saveEdit).not.toHaveBeenCalled()
      expect(useSheetStore().toast).toBeNull()
    })

    it('stores no trace of that crop beside another change', async () => {
      const store = await opened(photo({ files: [JPG] }))
      store.change({ crop: WHOLE, exposure: 3 }, 'press')
      expect(store.changes).toBe(1)
      fake.saveEdit.mockResolvedValue(answer(edit({ exposure: 3 }), 'v2'))
      await store.save()
      expect(fake.saveEdit).toHaveBeenCalledWith(3, {
        version: null,
        document: edit({ exposure: 3 }),
      })
    })

    it('counts it with two files, for the RAW can be larger than the camera’s picture', async () => {
      const store = await opened()
      store.change({ crop: WHOLE }, 'press')
      expect(store.changes).toBe(1)
    })

    it('leaves a crop of the whole photo that is stored alone, and takes it away on Reset', async () => {
      const stored = shotEdit({ version: 'v1', document: edit({ crop: WHOLE }) })
      const store = await opened(photo({ files: [JPG], edit: stored }))
      expect(store.changes).toBe(0)
      store.reset()
      expect(store.changes).toBe(1)
      fake.saveEdit.mockResolvedValue(answer(edit(), null))
      await store.save()
      expect(fake.saveEdit).toHaveBeenCalledWith(3, { version: 'v1', document: null })
    })

    it.each([
      ['has these edits', edit({ exposure: 3 }), 'DEMO0003 already had these edits.'],
      ['has none', edit(), 'DEMO0003 already had no edits.'],
    ])(
      'offers no Undo when the server %s, for that is of an earlier action',
      async (_, its, text) => {
        const store = await opened()
        store.change({ exposure: 3 }, 'press')
        fake.saveEdit.mockResolvedValue({ ...answer(its, 'v2'), action: null })
        await store.save()
        expect(useSheetStore().toast).toMatchObject({ text, undo: false })
      },
    )
  })

  it('keeps the changes when another tab saved first, and the next save is made on that one', async () => {
    const store = await opened()
    store.change({ exposure: 3 }, 'press')
    fake.saveEdit.mockRejectedValueOnce(new ApiError(409, 'edit_conflict', 'Changed.'))
    fake.getShot.mockResolvedValue(
      photo({ edit: shotEdit({ version: 'theirs', document: edit({ contrast: 9 }) }) }),
    )
    expect(await store.save()).toBe(false)
    expect(store.saveError?.code).toBe('edit_conflict')
    expect(store.document).toEqual(edit({ exposure: 3 }))

    fake.saveEdit.mockResolvedValue(answer(edit({ exposure: 3 }), 'v3'))
    expect(await store.save()).toBe(true)
    expect(fake.saveEdit).toHaveBeenLastCalledWith(3, {
      version: 'theirs',
      document: edit({ exposure: 3 }),
    })
  })

  it('takes no change while it is on its way', async () => {
    const store = await opened()
    store.change({ exposure: 3 }, 'press')
    fake.saveEdit.mockReturnValue(new Promise(() => {}))
    void store.save()
    store.change({ exposure: 9 }, 'press')
    store.stepBack()
    store.beginCrop()
    expect(store.document.exposure).toBe(3)
    expect(store.cropping).toBe(false)
  })
})

describe('what is not saved', () => {
  it('goes with Cancel, and Undo in the toast opens the view with it', async () => {
    const store = await opened()
    store.change({ exposure: 3 }, 'press')
    store.change({ contrast: 3 }, 'press')
    const reopen = vi.fn()
    store.leave('page', reopen)
    const sheet = useSheetStore()
    expect(sheet.toast).toMatchObject({ undo: true })
    expect(sheet.toast?.text).toMatch(/2 changes.*DEMO0003/)
    expect(keptEdit(3)).toBeNull()

    await sheet.undo()
    expect(reopen).toHaveBeenCalledOnce()
    expect(fake.undo).not.toHaveBeenCalled()
    await store.open(3)
    expect(store.document).toEqual(edit({ exposure: 3, contrast: 3 }))
    expect(store.changes).toBe(2)
  })

  it('is said by nothing when there is nothing', async () => {
    const store = await opened()
    store.leave('page', () => {})
    expect(useSheetStore().toast).toBeNull()
  })

  it('stays through a reload and a login, with the version it was made on', async () => {
    const store = await opened(photo({ edit: shotEdit({ version: 'v1' }) }))
    store.change({ exposure: 3 }, 'press')
    store.leave('login', () => {})
    setActivePinia(createPinia())
    const again = await opened(photo({ edit: shotEdit({ version: 'v2' }) }))
    expect(again.document.exposure).toBe(3)
    fake.saveEdit.mockReturnValue(new Promise(() => {}))
    void again.save()
    expect(fake.saveEdit).toHaveBeenCalledWith(3, expect.objectContaining({ version: 'v1' }))
  })

  it('goes for good with a logout', async () => {
    const store = await opened()
    store.change({ exposure: 3 }, 'press')
    store.forgetAll()
    expect(keptEdit(3)).toBeNull()
    await store.open(3)
    expect(store.changes).toBe(0)
  })

  it('does not come back when the photo is opened again without Undo', async () => {
    const store = await opened()
    store.change({ exposure: 3 }, 'press')
    store.leave('page', () => {})
    await store.open(3)
    expect(store.changes).toBe(0)
    // The toast about this photo went: its Undo would open what is open.
    expect(useSheetStore().toast).toBeNull()
  })

  it('is not offered back after a logout', async () => {
    const store = await opened()
    store.change({ exposure: 3 }, 'press')
    store.leave('page', () => {})
    expect(useSheetStore().toast).not.toBeNull()
    store.forgetAll()
    expect(useSheetStore().toast).toBeNull()
  })

  it('is asked about by the browser only while there is some', async () => {
    const store = await opened()
    expect(store.unsaved).toBe(false)
    store.change({ exposure: 3 }, 'press')
    expect(store.unsaved).toBe(true)
    store.leave('page', () => {})
    expect(store.unsaved).toBe(false)
  })
})

/** A save that is answered when the test says so. */
function held() {
  let yes: (answer: unknown) => void = () => {}
  let no: (why: unknown) => void = () => {}
  fake.saveEdit.mockReturnValueOnce(
    new Promise((done, fail) => {
      yes = done
      no = fail
    }),
  )
  return {
    yes: async (answer: unknown) => {
      yes(answer)
      await flushPromises()
    },
    no: async (why: unknown) => {
      no(why)
      await flushPromises()
    },
  }
}
const REFUSED = new ApiError(500, 'operation_failed', 'The disk is full.')

describe('a save that is still on its way when the reader leaves', () => {
  const other = () => photo({ id: 4, name: 'DEMO0004' })

  /** Photo 3 with a change on its way to the server, and the reader gone. */
  async function leftBehind(reopen: () => void = () => {}) {
    const store = await opened()
    fake.getShot.mockImplementation(async (id: number) => (id === 4 ? other() : photo()))
    store.change({ exposure: 3 }, 'press')
    const answers = held()
    const saving = store.save()
    store.leave('page', reopen)
    return { store, saving, ...answers }
  }

  it('says nothing yet, and leaves the next photo alone', async () => {
    const { store } = await leftBehind()
    expect(useSheetStore().toast).toBeNull()
    expect(store.unsaved).toBe(true)
    await store.open(4)
    expect(store.saving).toBe(false)
    store.change({ contrast: 5 }, 'press')
    expect(store.document).toEqual(edit({ contrast: 5 }))
  })

  it('says on whatever page that it failed and why, and the edits are there again', async () => {
    const reopen = vi.fn()
    const { store, no } = await leftBehind(reopen)
    await store.open(4)
    store.change({ contrast: 5 }, 'press')
    await no(REFUSED)
    // Photo 4 keeps its own.
    expect(store.document).toEqual(edit({ contrast: 5 }))
    expect(store.saveError).toBeNull()
    expect(store.notSaved?.text).toBe('The edits on DEMO0003 weren’t saved. The disk is full.')
    expect(store.notSaved?.label).toBe('Open edits')

    store.notSaved?.act?.()
    expect(reopen).toHaveBeenCalledOnce()
    store.leave('page', () => {})
    await store.open(3)
    expect(store.document).toEqual(edit({ exposure: 3 }))
    expect(store.changes).toBe(1)
    expect(store.saveError).toBe(REFUSED)
    expect(store.notSaved).toBeNull()
  })

  it('has the edits there again without the toast, and after a reload', async () => {
    const { store, no } = await leftBehind()
    await no(REFUSED)
    store.dismissNotSaved(store.notSaved!.id)
    expect(store.notSaved).toBeNull()
    expect(keptEdit(3)?.document).toEqual(edit({ exposure: 3 }))
    await store.open(3)
    expect(store.changes).toBe(1)
  })

  it('says one failure after the other', async () => {
    const { store, no } = await leftBehind()
    await store.open(4)
    store.change({ contrast: 5 }, 'press')
    const second = held()
    void store.save()
    store.leave('page', () => {})
    await second.no(new ApiError(0, 'unreachable', 'No answer.'))
    await no(REFUSED)
    expect(store.notSaved?.text).toContain('DEMO0004 weren’t saved. The server didn’t answer.')
    store.dismissNotSaved(store.notSaved!.id)
    expect(store.notSaved?.text).toContain('DEMO0003')
  })

  it.each([
    [new ApiError(401, 'login_required', 'No login.'), 'You were logged out.'],
    [new ApiError(409, 'edit_conflict', 'Changed.'), 'They were changed in another tab.'],
  ])('says in the app’s own words what ended it', async (why, words) => {
    const { store, no } = await leftBehind()
    await no(why)
    expect(store.notSaved?.text).toBe(`The edits on DEMO0003 weren’t saved. ${words}`)
  })

  it('goes on from the other tab’s edit once the reader has seen the conflict', async () => {
    const { store, no } = await leftBehind()
    await no(new ApiError(409, 'edit_conflict', 'Changed.'))
    fake.getShot.mockResolvedValue(
      photo({ edit: shotEdit({ version: 'theirs', document: edit({ contrast: 9 }) }) }),
    )
    await store.open(3)
    expect(store.saveError?.code).toBe('edit_conflict')
    fake.saveEdit.mockResolvedValue(answer(edit({ exposure: 3 }), 'v3'))
    await store.save()
    expect(fake.saveEdit).toHaveBeenLastCalledWith(3, {
      version: 'theirs',
      document: edit({ exposure: 3 }),
    })
  })

  it('is waited for when its photo is opened again, and then shows what is saved', async () => {
    const { store, saving, yes } = await leftBehind()
    const reads = fake.getShot.mock.calls.length
    const opening = store.open(3)
    await flushPromises()
    expect(store.status).toBe('loading')
    expect(fake.getShot).toHaveBeenCalledTimes(reads)

    const now = edit({ exposure: 3 })
    fake.getShot.mockResolvedValue(photo({ edit: shotEdit({ version: 'v2', document: now }) }))
    await yes(answer(now, 'v2'))
    await opening
    // The view that sent it is gone, so nothing tells this one to close.
    expect(await saving).toBe(false)
    expect(store.status).toBe('ready')
    expect(store.document).toEqual(now)
    expect(store.changes).toBe(0)
  })

  it('says in the view that waits for it that it failed, and needs no toast', async () => {
    const { store, no } = await leftBehind()
    const opening = store.open(3)
    await no(REFUSED)
    await opening
    expect(store.saveError).toBe(REFUSED)
    expect(store.changes).toBe(1)
    expect(store.notSaved).toBeNull()
  })

  it('does not bring its edits back after they were saved and undone', async () => {
    const { store, yes } = await leftBehind()
    await yes(answer(edit({ exposure: 3 }), 'v2'))
    expect(useSheetStore().toast?.text).toBe('Saved the edits on DEMO0003.')
    // Undone on the sheet: the server has none again.
    await store.open(3)
    expect(store.document).toEqual(edit())
    expect(store.changes).toBe(0)
  })

  it('offers no Undo in another roll, where that would take back something else', async () => {
    const { yes } = await leftBehind()
    useSheetStore().name = 'another-roll'
    await yes(answer(edit({ exposure: 3 }), 'v2'))
    expect(useSheetStore().toast).toMatchObject({ undo: false })
  })

  it('says and keeps nothing after a logout', async () => {
    const { store, no } = await leftBehind()
    store.forgetAll()
    await no(REFUSED)
    expect(store.notSaved).toBeNull()
    expect(keptEdit(3)).toBeNull()
    expect(store.unsaved).toBe(false)
  })

  it('takes a crop with it, and nothing of a visit to crop mode is lost', async () => {
    const store = await opened()
    store.beginCrop()
    store.change({ crop: CROP }, 'press')
    const { no } = held()
    void store.save()
    store.cancelCrop()
    store.applyCrop()
    expect(store.document.crop).toEqual(CROP)
    expect(store.cropping).toBe(true)
    store.leave('page', () => {})
    await no(REFUSED)
    await store.open(3)
    expect(store.document.crop).toEqual(CROP)
  })
})

describe('an answer that comes late', () => {
  it('is dropped when another photo is open by then', async () => {
    let late: (shot: ShotFull) => void = () => {}
    const store = await opened()
    fake.getShot.mockImplementation((id: number) =>
      id === 5
        ? new Promise((done) => (late = done))
        : Promise.resolve(photo({ id: 4, name: 'DEMO0004' })),
    )
    const slow = store.open(5)
    await store.open(4)
    late(photo({ id: 5, name: 'DEMO0005', edit: shotEdit({ document: edit({ exposure: 9 }) }) }))
    await slow
    expect(store.name).toBe('DEMO0004')
    expect(store.document).toEqual(edit())
  })
})
