// What the reader hears of edits that are not saved, away from the Edit view: a save that failed after
// they left (components/Toast/README.md), and the browser's question before the tab closes.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import { ApiError } from '@/api/client'
import SlidersToast from '@/components/SlidersToast.vue'
import { useCloseQuestion } from '@/composables/closeQuestion'
import { whyNotSaved } from '@/lib/failures'
import { useEditStore } from '@/stores/edit'
import { useSheetStore } from '@/stores/sheet'

import { RAW_READY, photo } from './editFixtures'

const fake = vi.hoisted(() => ({ getShot: vi.fn(), getRaw: vi.fn(), saveEdit: vi.fn() }))
vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

beforeEach(() => {
  setActivePinia(createPinia())
  sessionStorage.clear()
  fake.getShot.mockResolvedValue(photo())
  fake.getRaw.mockResolvedValue(RAW_READY)
})
afterEach(() => (document.body.innerHTML = ''))

/** Photo 3 with a change, the reader gone, and the save refused. */
async function refused(reopen: () => void) {
  const store = useEditStore()
  await store.open(3)
  store.change({ exposure: 3 }, 'press')
  fake.saveEdit.mockRejectedValue(new ApiError(500, 'operation_failed', 'The disk is full.'))
  void store.save()
  store.leave('page', reopen)
  await flushPromises()
  return store
}

describe('the toast about a save that failed', () => {
  it.each(['sheet', 'settings'])('comes first on the page "%s", with no key', async (name) => {
    const reopen = vi.fn()
    await refused(reopen)
    const act = vi.fn()
    useSheetStore().say('Discarded 1 change on DEMO0007.', true, act)
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/', name, component: SlidersToast }],
    })
    await router.push('/')
    const wrapper = mount(SlidersToast, { global: { plugins: [router] }, attachTo: document.body })
    await flushPromises()
    const toasts = [...document.querySelectorAll('[data-part="toast"]')]
    expect(toasts.map((each) => each.textContent)).toEqual([
      'The edits on DEMO0003 weren’t saved. The disk is full.Open edits',
    ])
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'z', cancelable: true }))
    expect(reopen).not.toHaveBeenCalled()
    toasts[0]!.querySelector('button')!.click()
    expect(reopen).toHaveBeenCalledOnce()
    wrapper.unmount()
  })

  it.each([
    [new ApiError(0, 'timeout', 'Late.'), 'The server didn’t answer.'],
    [new ApiError(401, 'login_required', 'No.'), 'You were logged out.'],
    [new ApiError(409, 'edit_conflict', 'No.'), 'They were changed in another tab.'],
    [new ApiError(409, 'roll_not_reviewable', 'The roll is approved.'), 'The roll is approved.'],
  ])('gives the reason in one sentence', (error, words) => {
    expect(whyNotSaved(error)).toBe(words)
  })
})

describe('the browser’s question before the tab closes', () => {
  /** Whether the browser would ask now. */
  const asks = (): boolean => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }))

  it('comes only while there are edits that are not saved', async () => {
    const scope = effectScope()
    scope.run(useCloseQuestion)
    const store = useEditStore()
    await store.open(3)
    expect(asks()).toBe(false)
    store.change({ exposure: 3 }, 'press')
    await nextTick()
    expect(asks()).toBe(true)
    store.stepBack()
    await nextTick()
    expect(asks()).toBe(false)

    // A save that failed after its view was left is still not saved.
    await refused(() => {})
    expect(asks()).toBe(true)
    scope.stop()
    expect(asks()).toBe(false)
  })
})
