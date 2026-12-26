// W31: how many kept photos are ready to edit (docs/api.md §4.23, docs/frontend.md §12.2), from
// option A of brand/design-system/mockups/261226-ready-to-edit/: the words of every state, and when
// the page asks the server.
import { type VueWrapper, flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'

import { ApiError } from '@/api/client'
import type { ReadyToEdit } from '@/api/types'
import SheetHeader from '@/components/SheetHeader.vue'
import { AFTER_SAVE_MS, LATEST_MS, READY_POLL_MS, useReadyToEdit } from '@/composables/readyToEdit'
import * as copy from '@/lib/copy'
import { AFTER_QUIET_MS } from '@/lib/quietHours'
import { useReadyStore } from '@/stores/readyToEdit'
import { useSheetStore } from '@/stores/sheet'

import { demoRoll } from './fixtures'

const fake = vi.hoisted(() => ({ getRoll: vi.fn(), getReadyToEdit: vi.fn() }))
vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const ROLL = '2026-12-11_demo_01'
const QUIET = '2026-12-27T09:00:00+01:00'
const HOUR = 3_600_000
const count = (its: Partial<ReadyToEdit> = {}): ReadyToEdit => ({
  ready: 12,
  of: 17,
  given_up: 0,
  waits_until: null,
  held_up_by: null,
  ...its,
})

const mounted: VueWrapper[] = []
let hidden = false

beforeEach(() => {
  setActivePinia(createPinia())
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-12-26T12:00:00Z'))
  hidden = false
  vi.spyOn(document, 'hidden', 'get').mockImplementation(() => hidden)
  for (const call of Object.values(fake)) call.mockReset()
})
afterEach(() => {
  for (const each of mounted.splice(0)) each.unmount()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('the count in the header', () => {
  const COUNTS = { shots: 48, kept: 17, not_kept: 31, deleted: 0, videos: 2 }
  function header(ready: ReadyToEdit | null): VueWrapper {
    const wrapper = mount(SheetHeader, { props: { name: ROLL, counts: COUNTS, ready } })
    mounted.push(wrapper)
    return wrapper
  }
  const said = (ready: ReadyToEdit | null): string[] =>
    header(ready)
      .findAll('[data-part="counts"] > li')
      .map((each) => `${each.get('b').text()} ${each.text().slice(each.get('b').text().length)}`)

  it('stands after the kept shots', () => {
    expect(said(count())).toEqual([
      '48 shots',
      '17 kept',
      '12 of 17 ready to edit',
      '31 undecided',
      '2 videos',
    ])
  })

  it.each<[string, Partial<ReadyToEdit>, string]>([
    ['the quiet hours', { waits_until: QUIET }, 'of 17 ready to edit, more from 09:00'],
    ['no room', { held_up_by: 'no_room' }, 'of 17 ready to edit, no room on the server for more'],
    [
      'a program',
      { held_up_by: 'program' },
      'of 17 ready to edit, a program on the server is missing or wrong',
    ],
    [
      'nobody at work',
      { held_up_by: 'not_started' },
      'of 17 ready to edit, the server hasn’t started on the rest',
    ],
    ['one that failed', { given_up: 1 }, 'of 17 ready to edit, 1 couldn’t be prepared'],
    // The end of the quiet hours alone changes nothing then, so "more from 09:00" would be false.
    [
      'all of it at once',
      { held_up_by: 'no_room', waits_until: QUIET, given_up: 2 },
      'of 17 ready to edit, no room on the server for more, 2 couldn’t be prepared',
    ],
  ])('says why it stands still: %s', (_, its, words) => {
    expect(copy.header.ready(count(its))).toBe(words)
  })

  it('is not there when all are ready, or when there is nothing to say', () => {
    expect(said(count({ ready: 17 }))).toHaveLength(4)
    expect(said(null)).toHaveLength(4)
  })

  it('is read out by nobody as it goes up', () => {
    expect(header(count()).find('[role="status"], [aria-live]').exists()).toBe(false)
  })
})

describe('when it asks', () => {
  const Page = defineComponent({
    setup: () => {
      useReadyToEdit()
      return () => null
    },
  })
  function show(): VueWrapper {
    const wrapper = mount(Page)
    mounted.push(wrapper)
    return wrapper
  }
  async function open(answer: ReadyToEdit | null | Error = count(), reviewable = true) {
    const detail = demoRoll({ reviewable, state: reviewable ? 'analysed' : 'approved' })
    detail.roll.counts.kept = 9
    fake.getRoll.mockResolvedValue(detail)
    if (answer instanceof Error) fake.getReadyToEdit.mockRejectedValue(answer)
    else fake.getReadyToEdit.mockResolvedValue(answer)
    const page = show()
    const sheet = useSheetStore()
    await sheet.load(ROLL)
    await flushPromises()
    return { page, sheet, ready: useReadyStore() }
  }
  /** What a saved keep, or a saved undo, does to the roll on screen. */
  const save = async (sheet: ReturnType<typeof useSheetStore>, kept: number): Promise<void> => {
    sheet.roll!.counts = { ...sheet.roll!.counts, kept }
    await flushPromises()
  }
  const wait = (ms: number) => vi.advanceTimersByTimeAsync(ms)
  const turnTo = (away: boolean): void => {
    hidden = away
    document.dispatchEvent(new Event('visibilitychange'))
  }
  const asked = () => fake.getReadyToEdit.mock.calls.length

  it('asks once as the roll opens, and follows the count while it goes up by itself', async () => {
    const { ready } = await open()
    expect(asked()).toBe(1)
    expect(fake.getReadyToEdit).toHaveBeenCalledWith(ROLL)
    fake.getReadyToEdit.mockResolvedValue(count({ ready: 17 }))
    await wait(READY_POLL_MS - 1)
    expect(asked()).toBe(1)
    await wait(1)
    expect(ready.count?.ready).toBe(17)
    await wait(24 * HOUR)
    expect(asked()).toBe(2)
  })

  it.each<[string, ReadyToEdit | null]>([
    ['there is nothing to say', null],
    ['the rest has failed', count({ given_up: 5 })],
    ['a person has to do something', count({ held_up_by: 'no_room' })],
    ['that and the quiet hours', count({ held_up_by: 'program', waits_until: QUIET })],
  ])('asks no more by itself when %s', async (_, answer) => {
    await open(answer)
    await wait(24 * HOUR)
    expect(asked()).toBe(1)
  })

  it('asks nothing about a roll past review', async () => {
    await open(count(), false)
    await wait(HOUR)
    expect(asked()).toBe(0)
  })

  it('leaves the count out when the server fails, and does not ask on', async () => {
    const { ready } = await open(new ApiError(503, 'dataset_not_ready', 'No.'))
    expect(ready.count).toBeNull()
    await wait(HOUR)
    expect(asked()).toBe(1)
  })

  it('takes the count away when a later question fails', async () => {
    const { ready } = await open()
    fake.getReadyToEdit.mockRejectedValue(new ApiError(0, 'unreachable', 'No.'))
    await wait(READY_POLL_MS)
    expect(ready.count).toBeNull()
  })

  it('asks once after a run of saves, and again when a clear puts the number back', async () => {
    const { sheet } = await open(count({ ready: 17 }))
    for (const kept of [1, 2, 3, 4]) {
      await save(sheet, kept)
      await wait(AFTER_SAVE_MS.awake - 100)
    }
    expect(asked()).toBe(1)
    await wait(100)
    expect(asked()).toBe(2)

    await save(sheet, 5)
    await save(sheet, 4)
    await wait(AFTER_SAVE_MS.awake)
    expect(asked()).toBe(3)
  })

  it('asks once about a save with all photos ready, and no more in the hour after', async () => {
    const { sheet } = await open(count({ ready: 17 }))
    await save(sheet, 10)
    await wait(HOUR)
    expect(asked()).toBe(2)
  })

  it('asks by day during a run of saves too, and shows the old count until the answer', async () => {
    const { sheet, ready } = await open()
    const saves = async (n: number): Promise<void> => {
      for (let i = 0; i < n; i += 1) {
        await save(sheet, sheet.roll!.counts.kept + 1)
        expect(ready.shown).not.toBeNull()
        await wait(1_000)
      }
    }
    await saves(LATEST_MS / 1_000 - 1)
    expect(asked()).toBe(1)
    await saves(1)
    expect(asked()).toBe(2)
    await saves(LATEST_MS / 1_000)
    expect(asked()).toBe(3)
  })

  it('drops an answer from before a save', async () => {
    const { sheet, ready } = await open(null)
    let late!: (value: unknown) => void
    fake.getReadyToEdit.mockReturnValueOnce(new Promise((resolve) => (late = resolve)))
    await save(sheet, 1)
    await wait(AFTER_SAVE_MS.awake)
    await save(sheet, 2)
    late(count({ ready: 0, of: 1 }))
    await flushPromises()
    expect(ready.count).toBeNull()
    fake.getReadyToEdit.mockResolvedValue(count({ ready: 0, of: 2 }))
    await wait(AFTER_SAVE_MS.awake)
    expect(ready.count?.of).toBe(2)
  })

  describe('in the quiet hours', () => {
    beforeEach(() => vi.setSystemTime(new Date('2026-12-27T00:30:00+01:00')))
    const SLEEPS = count({ waits_until: QUIET })

    it('asks once, whatever the reader does, and again when they are over', async () => {
      const { page } = await open(SLEEPS)
      await wait(HOUR)
      turnTo(true)
      turnTo(false)
      // To a photo and back to the page.
      page.unmount()
      await wait(HOUR)
      show()
      await flushPromises()
      expect(useReadyStore().count).toEqual(SLEEPS)
      await wait(6.5 * HOUR)
      expect(new Date().toISOString()).toBe('2026-12-27T08:00:00.000Z')
      expect(asked()).toBe(1)

      fake.getReadyToEdit.mockResolvedValue(count({ ready: 13 }))
      await wait(AFTER_QUIET_MS)
      expect(asked()).toBe(2)
    })

    it('asks four times an hour when the browser’s clock is ahead of the server’s', async () => {
      vi.setSystemTime(new Date('2026-12-27T09:30:00+01:00'))
      const { page } = await open(SLEEPS)
      await wait(HOUR)
      expect(asked()).toBe(1 + 4)
      // Nor does each way back ask.
      turnTo(true)
      turnTo(false)
      page.unmount()
      show()
      await flushPromises()
      expect(asked()).toBe(1 + 4)
    })

    it('shows no count from before a save, and the new one once the run of keeps is over', async () => {
      const { sheet, ready } = await open(SLEEPS)
      expect(ready.shown).toEqual(SLEEPS)
      const now = count({ of: 100, waits_until: QUIET })
      fake.getReadyToEdit.mockResolvedValue(now)
      for (let kept = 10; kept < 110; kept += 1) {
        await save(sheet, kept)
        expect(ready.shown).toBeNull()
        await wait(20_000)
      }
      expect(asked()).toBe(1)
      await wait(10_000)
      expect(asked()).toBe(2)
      expect(ready.shown).toEqual(now)
      await wait(HOUR)
      expect(asked()).toBe(2)
    })

    it('goes by the clock when the computer slept and the timer comes early', async () => {
      vi.setSystemTime(new Date('2026-12-27T08:30:00+01:00'))
      await open(SLEEPS)
      vi.setSystemTime(new Date('2026-12-27T03:00:00+01:00'))
      await wait(HOUR)
      expect(asked()).toBe(1)
    })

    it('asks after a keep once nobody has kept a shot for a while', async () => {
      const { sheet } = await open(SLEEPS)
      for (const kept of [1, 2, 3]) {
        await save(sheet, kept)
        await wait(AFTER_SAVE_MS.quiet - 1_000)
      }
      expect(asked()).toBe(1)
      await wait(1_000)
      expect(asked()).toBe(2)
    })
  })

  it('asks once more when the page or the tab is shown again, for a failed one may be ready', async () => {
    const { page, ready } = await open(count({ ready: 16, given_up: 1 }))
    page.unmount()
    fake.getReadyToEdit.mockResolvedValue(count({ ready: 17 }))
    show()
    await flushPromises()
    expect(asked()).toBe(2)
    expect(ready.count?.ready).toBe(17)
    // All are ready: nothing is left to ask.
    turnTo(true)
    turnTo(false)
    await flushPromises()
    expect(asked()).toBe(2)
  })

  it('asks nothing in the background and nothing once the page is left', async () => {
    const { page } = await open()
    turnTo(true)
    await wait(HOUR)
    expect(asked()).toBe(1)
    turnTo(false)
    await flushPromises()
    expect(asked()).toBe(2)
    page.unmount()
    await wait(HOUR)
    expect(asked()).toBe(2)
  })

  it('asks no further when the tab goes to the background while a question is out', async () => {
    await open()
    let answer!: (value: unknown) => void
    fake.getReadyToEdit.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)))
    await wait(READY_POLL_MS)
    turnTo(true)
    answer(count())
    await wait(HOUR)
    expect(asked()).toBe(2)
  })

  /** A question that stays out until `answer` is called. */
  async function slowly(): Promise<(value: ReadyToEdit) => Promise<void>> {
    let done!: (value: unknown) => void
    fake.getReadyToEdit.mockReturnValueOnce(new Promise((resolve) => (done = resolve)))
    await wait(READY_POLL_MS)
    return async (value) => {
      done(value)
      await flushPromises()
    }
  }

  it('asks no further when the page is left while a question is out', async () => {
    const { page } = await open()
    const answer = await slowly()
    page.unmount()
    await answer(count())
    await wait(HOUR)
    expect(asked()).toBe(2)
  })

  it('drops an answer about the roll that was open before', async () => {
    const { sheet, ready } = await open()
    const answer = await slowly()
    fake.getRoll.mockReturnValue(new Promise(() => {}))
    void sheet.load('2026-12-12_demo_02')
    await flushPromises()
    await answer(count())
    expect(ready.count).toBeNull()
  })

  it('asks about a save that the page was left with', async () => {
    const { page, sheet } = await open(count({ ready: 17 }))
    // One shot kept and another one cleared: the same number, and maybe another count.
    await save(sheet, 10)
    await save(sheet, 9)
    page.unmount()
    show()
    await flushPromises()
    expect(asked()).toBe(2)
  })
})
