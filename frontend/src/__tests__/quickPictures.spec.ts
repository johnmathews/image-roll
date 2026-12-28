// When the page asks for the exact pictures of its quick versions (docs/api.md §4.25,
// docs/frontend.md §18.6).
import { type VueWrapper, flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'

import { ApiError } from '@/api/client'
import type { EditedPictures, EditedPicturesNow, RollDetail } from '@/api/types'
import {
  AFTER_CHANGE_MS,
  AFTER_FAILURE_MS,
  MOST_AT_ONCE,
  useQuickPictures,
} from '@/composables/quickPictures'
import { useSheetStore } from '@/stores/sheet'

import { demoRoll, group, shot } from './fixtures'

const fake = vi.hoisted(() => ({ getRoll: vi.fn(), getEditedPictures: vi.fn() }))
vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const ROLL = '2026-12-11_demo_01'
const mounted: VueWrapper[] = []
let hidden = false

const picture = (id: number, name: string, quick = false): EditedPictures => ({
  thumb_url: `/api/shots/${id}/preview?size=thumb&edit=${name}`,
  preview_url: `/api/shots/${id}/preview?size=preview&edit=${name}`,
  problem: null,
  quick,
})
const answer = (
  pictures: Record<string, EditedPictures | null>,
  ask_again_after: number | null,
): EditedPicturesNow => ({ edited_pictures: pictures, ask_again_after })

/** The demo roll with quick versions of these shots, and an exact picture of shot 7. */
function quick(...ids: number[]): RollDetail {
  const roll = demoRoll()
  for (const each of [...roll.groups.flatMap((one) => one.shots), ...roll.not_scored]) {
    if (ids.includes(each.id)) {
      Object.assign(each, { edited: true, edited_pictures: picture(each.id, 'q', true) })
    }
    if (each.id === 7) Object.assign(each, { edited: true, edited_pictures: picture(7, 'x') })
  }
  return roll
}
async function page(roll: RollDetail = quick(3, 4)) {
  fake.getRoll.mockResolvedValue(roll)
  const sheet = useSheetStore()
  const wrapper = mount(
    defineComponent({
      setup() {
        useQuickPictures()
        return () => null
      },
    }),
  )
  mounted.push(wrapper)
  await sheet.load(ROLL)
  await vi.advanceTimersByTimeAsync(0)
  return { sheet, wrapper }
}
const show = (to: boolean): void => {
  hidden = !to
  document.dispatchEvent(new Event('visibilitychange'))
}
const seconds = (count: number) => vi.advanceTimersByTimeAsync(count * 1000)
const asked = () => fake.getEditedPictures.mock.calls.map(([, ids]) => ids as number[])

beforeEach(() => {
  setActivePinia(createPinia())
  vi.useFakeTimers()
  hidden = false
  vi.spyOn(document, 'hidden', 'get').mockImplementation(() => hidden)
  for (const call of Object.values(fake)) call.mockReset()
  fake.getEditedPictures.mockResolvedValue(answer({}, 5))
})
afterEach(() => {
  for (const each of mounted.splice(0)) each.unmount()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('the exact pictures of quick versions', () => {
  it('asks on load for those that are quick alone, and again when the server says', async () => {
    const { sheet } = await page()
    expect(asked()).toEqual([[3, 4]])
    await seconds(4.9)
    expect(asked()).toHaveLength(1)
    fake.getEditedPictures.mockResolvedValue(
      answer({ 3: picture(3, 'exact'), 4: picture(4, 'q', true) }, 15),
    )
    await seconds(0.1)
    expect(sheet.shot(3)!.edited_pictures).toEqual(picture(3, 'exact'))
    // Shot 4 is quick still, and asked for alone.
    await seconds(14.9)
    expect(asked()).toHaveLength(2)
    fake.getEditedPictures.mockResolvedValue(answer({ 4: picture(4, 'exact') }, null))
    await seconds(0.1)
    expect(asked().at(-1)).toEqual([4])
    await seconds(3600)
    expect(asked()).toHaveLength(3)
  })

  it('asks for an edit with a preset that waits for its RAW file, and for no other problem', async () => {
    const roll = quick()
    const problem = (id: number, code: 'raw_not_ready' | 'preset_missing') => ({
      ...picture(id, 'p'),
      problem: { code, message: '', hint: '' },
    })
    for (const each of roll.groups.flatMap((one) => one.shots)) {
      const code = each.id === 3 ? 'raw_not_ready' : each.id === 4 ? 'preset_missing' : null
      if (code) Object.assign(each, { edited: true, edited_pictures: problem(each.id, code) })
    }
    const { sheet } = await page(roll)
    expect(asked()).toEqual([[3]])
    fake.getEditedPictures.mockResolvedValue(answer({ 3: picture(3, 'exact') }, null))
    await seconds(5)
    expect(sheet.shot(3)!.edited_pictures).toEqual(picture(3, 'exact'))
  })

  it('asks nothing for a roll without quick versions', async () => {
    await page(quick())
    await seconds(3600)
    expect(asked()).toEqual([])
  })

  it('stops at null until a new quick version is on the page, on the next screen too', async () => {
    fake.getEditedPictures.mockResolvedValue(answer({ 3: picture(3, 'q', true) }, null))
    const { sheet, wrapper } = await page(quick(3))
    await seconds(3600)
    show(false)
    show(true)
    wrapper.unmount()
    await page(quick(3))
    await seconds(3600)
    expect(asked()).toHaveLength(1)

    Object.assign(sheet.shot(4)!, { edited: true, edited_pictures: picture(4, 'new', true) })
    await vi.advanceTimersByTimeAsync(AFTER_CHANGE_MS)
    expect(asked()).toEqual([[3], [3, 4]])
  })

  it('asks nothing while the page is hidden, and at once when it shows again', async () => {
    await page()
    show(false)
    await seconds(3600)
    expect(asked()).toHaveLength(1)
    show(true)
    await seconds(0)
    expect(asked()).toHaveLength(2)
  })

  it('asks no more when the page was hidden before the answer came', async () => {
    let done!: (now: EditedPicturesNow) => void
    fake.getEditedPictures.mockReturnValueOnce(new Promise((resolve) => (done = resolve)))
    await page()
    show(false)
    done(answer({}, 5))
    await seconds(3600)
    expect(asked()).toHaveLength(1)
  })

  it('asks for 500 at a time, and waits as short as any of the answers says', async () => {
    const roll = demoRoll()
    const many = Array.from({ length: MOST_AT_ONCE + 20 }, (_, i) =>
      shot(1000 + i, { edited: true, edited_pictures: picture(1000 + i, 'q', true) }),
    )
    roll.groups = [group(1, many)]
    roll.not_scored = []
    fake.getEditedPictures
      .mockResolvedValueOnce(answer({}, 60))
      .mockResolvedValueOnce(answer({}, 5))
    await page(roll)
    expect(asked().map((ids) => ids.length)).toEqual([500, 20])
    await seconds(5)
    expect(asked()).toHaveLength(4)
  })

  it('leaves alone a photo whose edit changed since the question', async () => {
    let done!: (now: EditedPicturesNow) => void
    fake.getEditedPictures.mockReturnValueOnce(new Promise((resolve) => (done = resolve)))
    const { sheet } = await page(quick(3))
    Object.assign(sheet.shot(3)!, { edited_pictures: picture(3, 'newer', true) })
    done(answer({ 3: picture(3, 'exact') }, null))
    await flushPromises()
    expect(sheet.shot(3)!.edited_pictures).toEqual(picture(3, 'newer', true))
    // That one is asked for, though the server had no more to say of the one before.
    await vi.advanceTimersByTimeAsync(AFTER_CHANGE_MS)
    expect(asked()).toHaveLength(2)
  })

  it('shows the photo without an edit that was taken off elsewhere', async () => {
    fake.getEditedPictures.mockResolvedValue(answer({ 3: null }, null))
    const { sheet } = await page(quick(3))
    expect(sheet.shot(3)).toMatchObject({ edited: false, edited_pictures: null })
  })

  it('waits a minute after a failure, and gives up at the third in a row', async () => {
    fake.getEditedPictures.mockRejectedValue(new ApiError(0, 'unreachable', 'no answer'))
    const { sheet } = await page()
    await vi.advanceTimersByTimeAsync(AFTER_FAILURE_MS - 1)
    expect(asked()).toHaveLength(1)
    await vi.advanceTimersByTimeAsync(1 + 10 * AFTER_FAILURE_MS)
    expect(asked()).toHaveLength(3)
    expect(sheet.problem).toBeNull()
  })

  it('stops when the screen goes', async () => {
    const { wrapper } = await page()
    wrapper.unmount()
    await seconds(3600)
    expect(asked()).toHaveLength(1)
  })
})
