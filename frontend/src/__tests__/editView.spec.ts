// The Edit view on its own (components/EditView/README.md): what is on screen, every key of its
// table, and where Save and Cancel lead. The drawing itself is held in e2e/edit.spec.ts, for jsdom
// has no graphics card.
import { type VueWrapper, flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import { ApiError } from '@/api/client'
import type { RawFile, ShotFull } from '@/api/types'
import { editCommands } from '@/composables/openEdit'
import * as copy from '@/lib/copy'
import { useEditStore } from '@/stores/edit'
import { useSheetStore } from '@/stores/sheet'
import EditView from '@/views/EditView.vue'

import { RAW_READY, ROLL, answer, edit, file, photo, raw, shotEdit } from './editFixtures'
import { demoRoll } from './fixtures'

const fake = vi.hoisted(() => ({
  getRoll: vi.fn(),
  getShot: vi.fn(),
  getRaw: vi.fn(),
  askRaw: vi.fn(),
  saveEdit: vi.fn(),
  getAutoExposure: vi.fn(),
  turnPhoto: vi.fn(),
}))
vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const Blank = defineComponent({ template: '<div />' })
const mounted: VueWrapper[] = []

async function view(shot: ShotFull = photo(), how: RawFile = RAW_READY, roll = demoRoll()) {
  fake.getRoll.mockResolvedValue(roll)
  fake.getShot.mockResolvedValue(shot)
  fake.getRaw.mockResolvedValue(how)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/rolls/:name', name: 'sheet', component: Blank },
      { path: '/rolls/:name/shots/:id', name: 'shot', component: Blank },
      { path: '/rolls/:name/shots/:id/edit', name: 'edit', component: Blank },
    ],
  })
  await router.push(`/rolls/${ROLL}/shots/3/edit`)
  const wrapper = mount(EditView, {
    props: { name: ROLL, id: '3' },
    global: { plugins: [router] },
    attachTo: document.body,
  })
  mounted.push(wrapper)
  await flushPromises()
  return { wrapper, router, store: useEditStore() }
}

async function press(key: string, init: KeyboardEventInit = {}): Promise<KeyboardEvent> {
  const target = document.activeElement ?? document.body
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init })
  target.dispatchEvent(event)
  await flushPromises()
  return event
}
/** jsdom draws nothing, so the camera's picture stands in for the drawing until it fails as well. */
async function withoutStandIn(): Promise<void> {
  document.querySelector('[data-part="camera-picture"]')!.dispatchEvent(new Event('error'))
  await flushPromises()
}
const chosenTab = (): string =>
  document.querySelector('[data-part="edit-panel"] [aria-selected="true"]')?.textContent?.trim() ??
  ''
const text = (part: string): string =>
  document.querySelector(`[data-part="${part}"]`)?.textContent?.replace(/\s+/g, ' ').trim() ?? ''

beforeEach(() => {
  setActivePinia(createPinia())
  sessionStorage.clear()
  for (const call of Object.values(fake)) call.mockReset()
  Element.prototype.scrollIntoView = vi.fn()
})
afterEach(() => {
  for (const each of mounted.splice(0)) each.unmount()
  document.body.innerHTML = ''
})

describe('the Edit view', () => {
  it('is named by the photo, has the focus itself and says that nothing changed', async () => {
    const { wrapper } = await view()
    expect(document.activeElement).toBe(wrapper.element)
    expect(document.getElementById('edit-title')?.textContent).toContain('DEMO0003')
    expect(text('unsaved-changes')).toBe('No changes')
    expect(chosenTab()).toBe('Preset')
  })

  it('chooses presets, tabs and sliders from the keyboard', async () => {
    const { store } = await view()
    await press('ArrowDown')
    expect(store.document.preset).toBe('Clean sky')
    await press('j')
    expect(store.document.preset).toBe('Warm evening')
    await press('ArrowUp')
    expect(store.document.preset).toBe('Clean sky')

    await press('t')
    expect(chosenTab()).toBe('Light')
    await press('ArrowRight')
    await press('L', { shiftKey: true })
    expect(store.document.exposure).toBe(6)
    await press('ArrowDown')
    await press('h')
    expect(store.document).toMatchObject({ exposure: 6, contrast: -1 })
    await press('Backspace')
    expect(store.document.contrast).toBe(0)
    expect(text('unsaved-changes')).toBe('2 changes not saved')
    await press('z')
    expect(store.document.contrast).toBe(-1)

    await press('t')
    expect(chosenTab()).toBe('Curve')
    await press('ArrowRight')
    expect(store.document.black_point).toBe(1)
    await press('p')
    expect(chosenTab()).toBe('Preset')
  })

  it('puts a preset’s own black point back', async () => {
    const { store } = await view(
      photo({ edit: shotEdit({ document: edit({ preset: 'Warm evening' }) }) }),
    )
    store.tab = 'curve'
    await flushPromises()
    await press('ArrowRight')
    expect(store.document.black_point).toBe(21)
    await press('Backspace')
    expect(store.document.black_point).toBeNull()
  })

  it('leaves the turn of a photo whose crop is reset, and Esc puts the crop back', async () => {
    const document = edit({ turn: 1, straighten: 12, ratio: '1:1' })
    const { store } = await view(photo({ edit: shotEdit({ document }) }))
    await press('r')
    await press('Backspace')
    expect(store.document).toEqual(edit({ turn: 1 }))
    await press('Escape')
    expect(store.document).toEqual(document)
  })

  it('crops from the keyboard, and Esc takes back the whole visit', async () => {
    const { store } = await view()
    await press('r')
    expect(store.cropping).toBe(true)
    await press('v')
    await press('ArrowRight', { shiftKey: true })
    expect(store.document.vertical).toBe(5)
    await press('s')
    await press('ArrowLeft')
    expect(store.document.straighten).toBe(-1)
    // ⌘Z takes back the crop's own last move, and ⇧⌘Z brings it back. The tabs rest here.
    await press('z', { metaKey: true })
    expect(store.document.straighten).toBe(0)
    expect(store.document.vertical).toBe(5)
    await press('Z', { metaKey: true, shiftKey: true })
    await press('t')
    expect(store.document.straighten).toBe(-1)
    await press('Enter')
    expect(store.cropping).toBe(false)
    expect(store.changes).toBe(1)
    expect(fake.saveEdit).not.toHaveBeenCalled()

    await press('r')
    await press('h')
    await press('ArrowRight')
    await press('Escape')
    expect(store.cropping).toBe(false)
    expect(store.document.horizontal).toBe(0)
  })

  it('shows the original or what is clipped, never both, and a change ends the original', async () => {
    const { store } = await view()
    expect(text('edit-showing')).toBe('Showing the original, the camera’s JPG')
    await withoutStandIn()
    await press('c')
    expect(text('edit-showing')).toBe('Showing what is clipped')
    await press('\\')
    expect(text('edit-showing')).toBe('Showing the original, the camera’s JPG')
    await press('t')
    await press('ArrowRight')
    expect(store.document.exposure).toBe(1)
    expect(text('edit-showing')).toBe('')
  })

  it('undoes Reset edits in crop mode, with the toast’s button and with Z', async () => {
    const { store } = await view()
    store.change({ exposure: 3 }, 'press')
    for (const undo of [
      () => press('z'),
      async () => {
        document.querySelector<HTMLElement>('[data-part="toast"] button')!.click()
        await flushPromises()
      },
    ]) {
      await press('r')
      editCommands.value?.reset?.()
      await flushPromises()
      expect(store.edited).toBe(false)
      await undo()
      expect(store.document.exposure).toBe(3)
      expect(store.cropping).toBe(true)
      await press('Escape')
    }
  })

  it('ends Show clipping with crop mode', async () => {
    await view()
    await withoutStandIn()
    await press('c')
    await press('r')
    await press('Enter')
    expect(text('edit-showing')).toBe('')
  })

  it('leaves ⏎ to a control that Tab reached, and takes the focus back from a click', async () => {
    const { wrapper } = await view()
    const crop = document.querySelector<HTMLElement>('[data-act="original"]')!
    crop.focus()
    expect((await press('Enter')).defaultPrevented).toBe(false)
    expect(fake.saveEdit).not.toHaveBeenCalled()
    crop.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }))
    await flushPromises()
    expect(document.activeElement).toBe(wrapper.element)
  })

  it('moves no tone while the RAW file is prepared, and crops all the same', async () => {
    const { store } = await view(photo(), raw({ state: 'preparing' }))
    expect(document.querySelector('[data-part="edit-panel"]')?.textContent).toContain(
      'Preparing the RAW file',
    )
    await press('ArrowDown')
    await press('t')
    await press('ArrowRight')
    expect(store.changes).toBe(0)
    await press('r')
    await press('s')
    await press('ArrowRight')
    expect(store.document.straighten).toBe(1)
  })
})

describe('Turn photo in crop mode', () => {
  const hintsShown = () => document.querySelector('footer')?.textContent ?? ''
  it('turns on R after R opened the crop, and Esc takes the turn back too', async () => {
    const { store } = await view()
    await press('r')
    expect(store.document.turn).toBe(0)
    await press('r')
    await press('r')
    expect(store.document.turn).toBe(2)
    expect(store.changes).toBe(1)
    expect(document.querySelector('[data-act="turn"]')?.textContent).toMatch(/Turn photo\s*R/)
    ;(document.querySelector('[data-act="turn"]') as HTMLButtonElement).click()
    await flushPromises()
    expect(store.document.turn).toBe(3)
    await press('Escape')
    expect(store.document.turn).toBe(0)
    expect(fake.turnPhoto).not.toHaveBeenCalled()
  })

  it('turns the crop with the photo, and keeps the turn with Reset crop and with ⏎', async () => {
    const crop = { left: 0, top: 0, width: 0.5, height: 1 }
    const stored = edit({ crop, ratio: 'free' })
    const { store } = await view(photo({ edit: shotEdit({ document: stored }) }))
    await press('r')
    await press('r')
    // The left half of a photo is the top half once it is turned clockwise.
    expect(store.document).toMatchObject({
      turn: 1,
      crop: { left: 0, top: 0, width: 1, height: 0.5 },
    })
    await press('Backspace')
    await press('Enter')
    expect(store.cropping).toBe(false)
    expect(store.document).toEqual(edit({ turn: 1 }))
  })

  it('has a Reset crop button that keeps the turn, as ⌫ does', async () => {
    const stored = edit({ turn: 1, straighten: 12, ratio: '1:1' })
    const { store } = await view(photo({ edit: shotEdit({ document: stored }) }))
    await press('r')
    ;(document.querySelector('[data-act="reset-crop"]') as HTMLButtonElement).click()
    await flushPromises()
    expect(store.document).toEqual(edit({ turn: 1 }))
  })

  it.each(['the key', 'the button'])(
    'leaves a turned photo its cut from a ratio to Free, by %s',
    async (by) => {
      const { store } = await view(photo({ edit: shotEdit({ document: edit({ turn: 1 }) }) }))
      // In tens of pixels, for a cut is rounded by a few.
      const size = () =>
        text('crop-size')
          .match(/\d+/g)!
          .map((side) => Math.round(+side / 10))
      await press('r')
      const to = async (ratio: string) => {
        const button = document.querySelector(`[data-ratio="${ratio}"]`) as HTMLButtonElement
        if (by === 'the button') button.click()
        else while (store.document.ratio !== ratio) await press('a')
        await flushPromises()
      }
      await to('16:9')
      // Of 4000 by 6000 pixels, as the photo is seen. "Free" draws the crop that the ratio gave.
      expect(size()).toEqual([337, 600])
      await to('free')
      expect(store.document.crop).not.toBeNull()
      expect(size()).toEqual([337, 600])
    },
  )

  it('says each turn to a screen reader, with the size that the crop has then', async () => {
    const { store } = await view()
    await press('r')
    vi.useFakeTimers()
    try {
      const heard = async () => {
        await vi.advanceTimersByTimeAsync(600)
        return text('heard')
      }
      const size = () => text('crop-size').replace(/^\D+/, '')
      await press('r')
      expect(store.document.turn).toBe(1)
      expect(await heard()).toBe(`Turned 90° clockwise. Crop, ${size()}`)
      await press('r')
      await press('r')
      expect(await heard()).toBe(`Turned 270° clockwise. Crop, ${size()}`)
      await press('r')
      expect(await heard()).toBe(`Not turned. Crop, ${size()}`)
      // Another change of the crop says its size alone.
      await press('a')
      await press('a')
      expect(await heard()).toBe(`Crop, ${size()}`)
    } finally {
      vi.useRealTimers()
    }
  })

  it('leaves A to the ratio, and says its keys', async () => {
    const { store } = await view()
    expect(hintsShown()).toContain('Auto exposure')
    await press('r')
    expect(hintsShown()).toContain('Turn')
    expect(hintsShown()).not.toContain('Auto exposure')
    const before = store.document.ratio
    await press('a')
    expect(store.document.ratio).not.toBe(before)
    expect(fake.getAutoExposure).not.toHaveBeenCalled()
  })

  it('opens with the turn that R on the sheet had not saved yet', async () => {
    let done!: (value: unknown) => void
    fake.turnPhoto.mockReturnValue(new Promise((resolve) => (done = resolve)))
    fake.getRoll.mockResolvedValue(demoRoll())
    const sheet = useSheetStore()
    await sheet.load(ROLL)
    void sheet.turnPhoto(3)
    const turned = shotEdit({ version: 'v1', document: edit({ turn: 1 }) })
    const { store } = await view(photo({ edit: turned }))
    expect(fake.getShot).not.toHaveBeenCalled()
    done(answer(edit({ turn: 1 }), 'v1'))
    await flushPromises()
    expect(fake.getShot).toHaveBeenCalled()
    expect(store.document.turn).toBe(1)
  })
})

describe('Auto exposure', () => {
  const auto = () => document.querySelector<HTMLButtonElement>('[data-act="auto-exposure"]')

  it('moves the slider from every part, and Z takes it back', async () => {
    fake.getAutoExposure.mockResolvedValue({ exposure: 13 })
    const { store } = await view()
    expect(chosenTab()).toBe('Preset')
    await press('a')
    expect(fake.getAutoExposure).toHaveBeenCalledWith(3)
    expect(store.document.exposure).toBe(13)
    expect(store.changes).toBe(1)
    expect(fake.saveEdit).not.toHaveBeenCalled()
    await press('z')
    expect(store.document.exposure).toBe(0)
  })

  it('has a button beside the slider, which is no part of the slider’s name', async () => {
    fake.getAutoExposure.mockResolvedValue({ exposure: -4 })
    const { store } = await view()
    await press('t')
    expect(auto()!.textContent.replace(/\s+/g, ' ').trim()).toBe('Auto exposureA')
    expect(auto()!.querySelector('.sr-only')!.textContent.trim()).toBe('exposure')
    expect(auto()!.closest('label')).toBeNull()
    auto()!.click()
    await flushPromises()
    expect(store.document.exposure).toBe(-4)
  })

  it('takes back an A that still waits for its figure, and not the change before it', async () => {
    const { store } = await view()
    store.change({ straighten: 2 }, 'press')
    let done: (value: object) => void = () => undefined
    fake.getAutoExposure.mockReturnValueOnce(new Promise((resolve) => (done = resolve)))
    await press('a')
    await press('z', { metaKey: true })
    done({ exposure: 13 })
    await flushPromises()
    expect(store.document).toEqual(edit({ straighten: 2 }))
    // A change made since is what an undo takes back, and the A goes on.
    fake.getAutoExposure.mockReturnValueOnce(new Promise((resolve) => (done = resolve)))
    await press('a')
    store.change({ straighten: 4 }, 'press')
    await press('z')
    expect(store.document.straighten).toBe(2)
    done({ exposure: 5 })
    await flushPromises()
    expect(store.document).toEqual(edit({ straighten: 2, exposure: 5 }))
    await press('z')
    expect(store.document).toEqual(edit({ straighten: 2 }))
    // And A works again.
    fake.getAutoExposure.mockResolvedValueOnce({ exposure: 13 })
    await press('a')
    expect(store.document.exposure).toBe(13)
  })

  it('says that nothing had to change, and leaves a move made meanwhile', async () => {
    fake.getAutoExposure.mockResolvedValueOnce({ exposure: 0 })
    const { store } = await view()
    await press('a')
    expect(store.toast).toMatchObject({
      text: 'The exposure of DEMO0003 needed no change.',
      undo: false,
    })
    expect(store.changes).toBe(0)

    fake.getAutoExposure.mockResolvedValueOnce({ exposure: 0, held_back: true })
    await press('a')
    expect(store.toast).toMatchObject({
      text: 'DEMO0003 stays as it is: a lighter exposure would turn too much of it white.',
      undo: false,
    })
    expect(store.changes).toBe(0)

    let done!: (value: unknown) => void
    fake.getAutoExposure.mockReturnValueOnce(new Promise((resolve) => (done = resolve)))
    await press('a')
    store.change({ exposure: 7 }, 'press')
    done({ exposure: 13 })
    await flushPromises()
    expect(store.document.exposure).toBe(7)
  })

  it('says beside the sliders that the server gave none, until the next change', async () => {
    fake.getAutoExposure.mockRejectedValue(new ApiError(503, 'dataset_not_ready', 'Not mounted.'))
    const { store } = await view()
    await press('a')
    const notice = () => document.getElementById('edit-not-exposed')
    expect(notice()?.textContent).toContain('The exposure of DEMO0003 wasn’t set.')
    expect(notice()?.textContent).toContain('Not mounted.')
    expect(store.document.exposure).toBe(0)
    store.change({ exposure: 1 }, 'press')
    await flushPromises()
    expect(notice()).toBeNull()
  })

  it('is off while the RAW file is prepared, as the sliders are', async () => {
    const { store } = await view(photo(), raw())
    store.tab = 'light'
    await flushPromises()
    expect(auto()!.disabled).toBe(true)
    await press('a')
    expect(fake.getAutoExposure).not.toHaveBeenCalled()
  })
})

describe('a server that has no RAW file to give', () => {
  /** Every notice, for jsdom draws no photo and there is one about that too. */
  const notice = (): string =>
    [...document.querySelectorAll('[data-part="panel-notice"]')]
      .map((each) => each.textContent)
      .join(' ')

  it('has its message and its hint in the notice, with Retry', async () => {
    const { store } = await view(photo(), raw({ state: 'preparing' }))
    store.rawError = new ApiError(503, 'dataset_not_ready', 'The dataset is gone.', 'Mount it.')
    await flushPromises()
    expect(notice()).toContain('The RAW file couldn’t be prepared.')
    expect(notice()).toContain('The dataset is gone. Mount it.')
    expect(document.querySelector('[data-act="retry-raw"]')).not.toBeNull()

    // An answer takes it away and the focus stays where the keys work.
    document.querySelector<HTMLElement>('[data-act="retry-raw"]')!.focus()
    store.raw = RAW_READY
    store.rawError = null
    await flushPromises()
    expect(notice()).not.toContain('The RAW file couldn’t be prepared.')
    expect(document.activeElement?.getAttribute('data-part')).toBe('edit-view')
  })

  it('has the app’s own words when no answer comes', async () => {
    const { store } = await view(photo(), raw({ state: 'preparing' }))
    store.rawError = new ApiError(0, 'unreachable', 'No answer.')
    await flushPromises()
    expect(notice()).toContain('The server didn’t answer.')
    expect(notice()).toContain('Check that image-roll is running on the server.')
  })
})

describe('a preset that is gone', () => {
  const gone = () =>
    photo({ edit: shotEdit({ document: edit({ preset: 'Gone away' }), preset_missing: true }) })
  const stops = (): (string | undefined)[] =>
    [...document.querySelectorAll<HTMLElement>('[data-part="preset"][tabindex="0"]')].map(
      (each) => each.dataset.preset,
    )

  it('leaves the row reachable with Tab, at its first choice', async () => {
    await view(gone())
    expect(stops()).toEqual([''])
  })

  it.each([
    ['ArrowUp', 'Warm evening'],
    ['ArrowDown', null],
  ])('%s in the view and in the row chooses from the end it comes from', async (key, preset) => {
    const { store } = await view(gone())
    await press(key)
    expect(store.document.preset).toBe(preset)
    store.stepBack()
    await flushPromises()
    document.querySelector<HTMLElement>('[data-part="preset"]')!.focus()
    await press(key)
    expect(store.document.preset).toBe(preset)
  })
})

describe('leaving it', () => {
  it('saves on ⏎ and goes to the sheet for who came by the address', async () => {
    const { store, router } = await view()
    store.change({ exposure: 3 }, 'press')
    fake.saveEdit.mockResolvedValue(answer(edit({ exposure: 3 }), 'v1'))
    await press('Enter')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('sheet')
    expect(useSheetStore().toast?.text).toBe('Saved the edits on DEMO0003.')
  })

  it('stays with the changes and the reason when the save fails', async () => {
    const { store, router } = await view()
    store.change({ exposure: 3 }, 'press')
    fake.saveEdit.mockRejectedValue(new ApiError(0, 'unreachable', 'No answer.'))
    await press('Enter')
    expect(router.currentRoute.value.name).toBe('edit')
    expect(document.body.textContent).toContain('The edits on DEMO0003 weren’t saved.')
    expect(store.changes).toBe(1)
  })

  /** A save that is answered when the test says so. */
  function held() {
    let yes: (now: unknown) => void = () => {}
    fake.saveEdit.mockReturnValueOnce(new Promise((done) => (yes = done)))
    return async () => {
      yes(answer(edit({ exposure: 3 }), 'v1'))
      await flushPromises()
    }
  }

  it('goes nowhere when the answer finds the reader somewhere else', async () => {
    const { wrapper, store, router } = await view()
    store.change({ exposure: 3 }, 'press')
    const come = held()
    await press('Enter')
    wrapper.unmount()
    await router.push(`/rolls/${ROLL}/shots/7`)
    await come()
    expect(router.currentRoute.value.fullPath).toBe(`/rolls/${ROLL}/shots/7`)
  })

  it('leaves the view open that was opened again meanwhile', async () => {
    const { wrapper, store, router } = await view()
    store.change({ exposure: 3 }, 'press')
    const come = held()
    await press('Enter')
    wrapper.unmount()
    const again = mount(EditView, {
      props: { name: ROLL, id: '3' },
      global: { plugins: [router] },
      attachTo: document.body,
    })
    mounted.push(again)
    await flushPromises()
    await come()
    expect(router.currentRoute.value.name).toBe('edit')
    expect(store.status).toBe('ready')
  })

  it('leaves on Esc during a save, from crop mode too, and the crop goes with the save', async () => {
    const { store, router } = await view()
    await press('r')
    await press('s')
    await press('ArrowRight')
    held()
    document.querySelector<HTMLElement>('[data-act="save"]')!.click()
    await press('Escape')
    expect(router.currentRoute.value.name).toBe('sheet')
    expect(store.document.straighten).toBe(1)
    expect(fake.saveEdit).toHaveBeenCalledWith(
      3,
      expect.objectContaining({ document: edit({ straighten: 1 }) }),
    )
  })

  it('says here that another photo’s save failed, and Z stays this photo’s', async () => {
    const { store } = await view()
    store.change({ exposure: 3 }, 'press')
    let no: (why: unknown) => void = () => {}
    fake.saveEdit.mockReturnValueOnce(new Promise((_, fail) => (no = fail)))
    void store.save()
    const reopen = vi.fn()
    store.leave('page', reopen)
    fake.getShot.mockResolvedValue(photo({ id: 4, name: 'DEMO0004' }))
    await store.open(4)
    store.change({ contrast: 5 }, 'press')
    store.change({ contrast: 9 }, 'press')
    no(new ApiError(500, 'operation_failed', 'The disk is full.'))
    await flushPromises()
    expect(text('toast')).toBe('The edits on DEMO0003 weren’t saved. The disk is full.Open edits')
    await press('z')
    expect(store.document.contrast).toBe(5)
    expect(reopen).not.toHaveBeenCalled()
    document.querySelector<HTMLElement>('[data-part="toast"] button')!.click()
    expect(reopen).toHaveBeenCalledOnce()
  })

  it('still offers what another photo’s Cancel left, as it opens', async () => {
    const act = vi.fn()
    fake.getRoll.mockResolvedValue(demoRoll())
    await useSheetStore().load(ROLL)
    useSheetStore().say('Discarded 1 change on DEMO0007.', true, act)
    await view()
    // Z is not on the button: here it is this photo's own step back.
    expect(text('toast')).toBe('Discarded 1 change on DEMO0007.Undo')
    document.querySelector<HTMLElement>('[data-part="toast"] button')!.click()
    expect(act).toHaveBeenCalledOnce()
  })

  it('cancels on Esc, and Undo there opens it again', async () => {
    const { wrapper, store, router } = await view()
    store.change({ exposure: 3 }, 'press')
    await press('Escape')
    expect(router.currentRoute.value.name).toBe('sheet')
    wrapper.unmount()
    const sheet = useSheetStore()
    expect(sheet.toast?.undo).toBe(true)
    await sheet.undo()
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe(`/rolls/${ROLL}/shots/3/edit`)
  })
})

// W30: `looks_problem` (docs/api.md §4.21). The view used to blame the camera, or nothing at all.
describe('damaged presets', () => {
  const SAYS =
    'The LUT of Soft mono is damaged. Nothing can be drawn with it. Run the preset check again on the server.'
  const damaged = (looks = RAW_READY.drawing!.looks): RawFile =>
    raw({ ...RAW_READY, drawing: { ...RAW_READY.drawing!, looks, looks_problem: SAYS } })
  const notice = (): HTMLElement | null => document.querySelector('#edit-presets-damaged')

  it('says why one is missing, beside the list, in the server’s words', async () => {
    const { store } = await view(photo(), damaged())
    const said = notice()?.textContent ?? ''
    expect(said).toContain('Check the presets')
    expect(said).toContain('A preset with a damaged LUT isn’t in the list.')
    expect(said).toContain(SAYS)
    store.tab = 'light'
    await flushPromises()
    expect(notice()).toBeNull()
  })

  it('doesn’t blame the camera when every one is damaged', async () => {
    const none = { presets: [], presets_off: 'damaged' as const }
    await view(photo({ edit: shotEdit(none) }), damaged([RAW_READY.drawing!.looks[0]!]))
    expect(notice()).not.toBeNull()
    expect(document.body.textContent).not.toContain('another camera')
    expect(document.body.textContent).toContain('Off: damaged on the server')
  })

  it.each([
    ['waits', raw({ state: 'preparing' })],
    ['failed', raw({ state: 'failed', reason: { code: 'disk', message: 'No.', hint: '' } })],
  ])('doesn’t blame it either while the RAW file %s', async (_, how) => {
    const none = { presets: [], presets_off: 'damaged' as const }
    const { store } = await view(photo({ edit: shotEdit(none) }), how)
    expect(document.body.textContent).not.toContain('another camera')
    expect(text('edit-preset')).toBe('Off: damaged on the server')
    const said = notice()?.textContent ?? ''
    expect(said).toContain('The server has damaged LUTs for this camera.')
    // Nothing that needs the RAW file is said to work.
    expect(said).toContain('Crop works now. Tones need the RAW file first.')
    expect(said).not.toContain('Tones and crop work.')
    // It is the part's one notice, as with another camera's RAW file.
    expect(document.body.textContent).not.toContain('Preparing the RAW file')
    expect(document.body.textContent).not.toContain('couldn’t be prepared')
    store.tab = 'light'
    await flushPromises()
    expect(notice()).toBeNull()
  })

  it('says one thing when no preset fits and the LUT of no preset is damaged', async () => {
    const none = { presets: [], presets_off: 'no_preset_fits' as const }
    await view(photo({ edit: shotEdit(none) }), damaged([RAW_READY.drawing!.looks[0]!]))
    expect(notice()).not.toBeNull()
    expect(document.body.textContent).not.toContain('No preset fits this camera')
  })

  it('has no such notice while the presets are whole', async () => {
    await view()
    expect(notice()).toBeNull()
  })
})

describe('what can’t be edited', () => {
  it('shows a video’s own screen, with the reason', async () => {
    const { router } = await view(
      photo({
        shape: 'video',
        formats: [{ kind: 'video', format: 'mov' }],
        files: [file(1, 'video', 'mov', 'DEMO0003.MOV')],
        edit: null,
      }),
    )
    expect(router.currentRoute.value.name).toBe('shot')
    expect(useSheetStore().toast?.text).toBe('Videos aren’t edited.')
  })

  it('shows the photo of a roll past review, which takes no edit', async () => {
    const roll = demoRoll({ state: 'approved', reviewable: false })
    const { router } = await view(photo(), RAW_READY, roll)
    expect(router.currentRoute.value.name).toBe('shot')
    expect(useSheetStore().toast?.text).toBe(copy.toast.readOnly)
  })

  it('says that a photo is not there, with Cancel as the way out', async () => {
    fake.getShot.mockRejectedValue(new ApiError(404, 'unknown_shot', 'No.'))
    fake.getRoll.mockResolvedValue(demoRoll())
    const shot = photo({ roll: 'another-roll' })
    const { router } = await view(shot)
    expect(document.querySelector('[data-part="error"]')).not.toBeNull()
    await press('Escape')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('sheet')
  })
})
