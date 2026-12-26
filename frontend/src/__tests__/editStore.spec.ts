// The edit of one photo while its view is open (docs/frontend.md §18): what a step back is, what
// becomes of what is not saved, and how the page waits for the RAW file.
import { flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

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

  it('goes on while the server is silent, and stops when it says no', async () => {
    fake.getShot.mockResolvedValue(photo())
    fake.getRaw.mockRejectedValue(new ApiError(0, 'unreachable', 'No answer.'))
    const store = useEditStore()
    await store.open(3)
    await flushPromises()
    expect(store.rawState).toBe('waiting')
    fake.getRaw.mockRejectedValue(new ApiError(500, 'operation_failed', 'No.'))
    await vi.advanceTimersByTimeAsync(3 * POLL_MS)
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

  it('is offered back when a save fails after the view was left', async () => {
    const store = await opened()
    store.change({ exposure: 3 }, 'press')
    let fail: (why: unknown) => void = () => {}
    fake.saveEdit.mockReturnValue(new Promise((_, no) => (fail = no)))
    const saving = store.save()
    store.leave('page', () => {})
    expect(useSheetStore().toast).toBeNull()
    fail(new ApiError(500, 'operation_failed', 'No.'))
    expect(await saving).toBe(false)
    expect(useSheetStore().toast).toMatchObject({ undo: true })
  })
})
