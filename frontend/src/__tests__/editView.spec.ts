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
    // Z and the tabs rest here.
    await press('z')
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
    await press('c')
    expect(text('edit-showing')).toBe('Showing what is clipped')
    await press('\\')
    expect(text('edit-showing')).toBe('Showing the original, the camera’s JPG')
    await press('t')
    await press('ArrowRight')
    expect(store.document.exposure).toBe(1)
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
