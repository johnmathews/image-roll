// W31: how many kept photos are ready to edit (docs/api.md §4.23, docs/frontend.md §12.2), from
// option A of brand/design-system/mockups/261226-ready-to-edit/: the words of every state, and when
// the page asks the server.
import { type VueWrapper, flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'

import { ApiError } from '@/api/client'
import type { Counts, Decision, DecisionChange, ReadyToEdit } from '@/api/types'
import SheetHeader from '@/components/SheetHeader.vue'
import { AFTER_SAVE_MS, LATEST_MS, READY_POLL_MS, useReadyToEdit } from '@/composables/readyToEdit'
import * as copy from '@/lib/copy'
import { AFTER_QUIET_MS } from '@/lib/quietHours'
import { useReadyStore } from '@/stores/readyToEdit'
import { useSheetStore } from '@/stores/sheet'

import { demoRoll, group, shot } from './fixtures'

const fake = vi.hoisted(() => ({
  getRoll: vi.fn(),
  getReadyToEdit: vi.fn(),
  setDecision: vi.fn(),
  undo: vi.fn(),
}))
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
  const COUNTS = { shots: 48, kept: 17, not_kept: 31, not_viewed: 31, deleted: 0, videos: 2 }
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
      '0 rejected',
      '31 not viewed',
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
    // The server says when they end in every answer, and nothing more comes then.
    [
      'the quiet hours with only failed ones left',
      { ready: 16, waits_until: QUIET, given_up: 1 },
      'of 17 ready to edit, 1 couldn’t be prepared',
    ],
  ])('says why it stands still: %s', (_, its, words) => {
    expect(copy.header.ready(count(its))).toBe(words)
  })

  it('is not there when all are ready, or when there is nothing to say', () => {
    expect(said(count({ ready: 17 }))).toHaveLength(5)
    expect(said(count({ ready: 17, waits_until: QUIET }))).toHaveLength(5)
    expect(said(null)).toHaveLength(5)
  })

  it('is read out by nobody as it goes up', () => {
    expect(header(count()).find('[role="status"], [aria-live]').exists()).toBe(false)
  })
})

describe('when it asks', () => {
  const SHOTS = 130
  const first = (n: number): number[] => Array.from({ length: n }, (_, at) => at + 1)
  const tally = (kept: number): Counts => ({
    shots: SHOTS,
    kept,
    not_kept: SHOTS - kept,
    not_viewed: SHOTS - kept,
    deleted: 0,
    videos: 0,
  })
  /** The shots the server holds as kept, and the roll as it answers it. */
  let held = new Set<number>()
  function theRoll(reviewable = true) {
    const shots = first(SHOTS).map((id) =>
      shot(id, { decision: held.has(id) ? 'keep' : 'undecided' }),
    )
    const state = reviewable ? 'analysed' : 'approved'
    const { roll } = demoRoll({ reviewable, state, counts: tally(held.size) })
    return Promise.resolve({ roll, groups: [group(0, shots)], not_scored: [] })
  }
  const hold = (ids: readonly number[], decision: Decision): void =>
    ids.forEach((id) => (decision === 'keep' ? held.add(id) : held.delete(id)))
  function setDecision(roll: string, ids: readonly number[], decision: Decision) {
    hold(ids, decision)
    const counts = tally(held.size)
    return Promise.resolve({ roll, action: 'a', decision, changed: [], unchanged: [], counts })
  }
  /** Z, with the server's answer: these shots have the decision `to` again. */
  async function undo(sheet: Sheet, ids: readonly number[], to: Decision): Promise<void> {
    hold(ids, to)
    const restored = ids.map((shot_id) => ({ shot_id, to }) as DecisionChange)
    const counts = tally(held.size)
    fake.undo.mockResolvedValueOnce({ roll: ROLL, action: 'a', restored, counts, undoable: 1 })
    sheet.roll!.undoable = 1
    await sheet.undo()
    expect(fake.undo).toHaveBeenCalled()
    await flushPromises()
  }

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
    held = new Set(first(9))
    fake.getRoll.mockImplementation(() => theRoll(reviewable))
    fake.setDecision.mockImplementation(setDecision)
    if (answer instanceof Error) fake.getReadyToEdit.mockRejectedValue(answer)
    else fake.getReadyToEdit.mockResolvedValue(answer)
    const page = show()
    const sheet = useSheetStore()
    await sheet.load(ROLL)
    await flushPromises()
    return { page, sheet, ready: useReadyStore() }
  }
  type Sheet = ReturnType<typeof useSheetStore>
  /** A save that leaves the first `n` shots of the roll kept, and no other. */
  async function save(sheet: Sheet, n: number): Promise<void> {
    const ids = (from: Decision, wanted: (id: number) => boolean): number[] =>
      sheet.order.filter((each) => each.decision === from && wanted(each.id)).map(({ id }) => id)
    await sheet.decide(
      'keep',
      ids('undecided', (id) => id <= n),
    )
    await sheet.decide(
      'undecided',
      ids('keep', (id) => id > n),
    )
    await flushPromises()
  }
  /** Keeps one shot and clears another: as many are kept as before, and not the same ones. */
  async function swap(sheet: Sheet): Promise<void> {
    await sheet.decide('keep', [50])
    await sheet.decide('undecided', [9])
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

  it('asks once after a run of saves, and again after a keep and a clear', async () => {
    const { sheet } = await open(count({ ready: 17 }))
    for (const kept of [1, 2, 3, 4]) {
      await save(sheet, kept)
      await wait(AFTER_SAVE_MS.awake - 100)
    }
    expect(asked()).toBe(1)
    await wait(100)
    expect(asked()).toBe(2)

    await swap(sheet)
    await wait(AFTER_SAVE_MS.awake)
    expect(asked()).toBe(3)
  })

  it('asks nothing when the same shots are kept as when it asked', async () => {
    const { sheet, ready } = await open(count({ ready: 17 }))
    await save(sheet, 10)
    expect(ready.stale).toBe(true)
    await undo(sheet, [10], 'undecided')
    await sheet.rate(4, 1)
    await flushPromises()
    expect(fake.setDecision).toHaveBeenLastCalledWith(ROLL, [1], 'keep', { rating: 4 })
    expect(ready.stale).toBe(false)
    await wait(HOUR)
    expect(asked()).toBe(1)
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

  it('shows an answer from before a save by day, and asks again', async () => {
    const { sheet, ready } = await open(null)
    await save(sheet, 10)
    const answer = await slowly(AFTER_SAVE_MS.awake)
    await save(sheet, 11)
    await answer(count({ ready: 0, of: 10 }))
    expect(ready.shown?.of).toBe(10)
    fake.getReadyToEdit.mockResolvedValue(count({ ready: 0, of: 11 }))
    await wait(AFTER_SAVE_MS.awake)
    expect(ready.shown?.of).toBe(11)
    await wait(READY_POLL_MS - 1)
    expect(asked()).toBe(3)
  })

  // The last reviewer's run: every answer used to be thrown away by the next keep.
  it.each([
    [1_000, 1_200],
    [2_000, 1_000],
    [2_000, 2_500],
    [3_000, 1_600],
  ])(
    'has a new count in a run with a keep every %i ms and answers after %i ms',
    async (gap, ms) => {
      const { sheet, ready } = await open(count({ ready: 0, of: 9 }))
      let out = 0
      let mostOut = 0
      fake.getReadyToEdit.mockImplementation(async () => {
        const of = held.size
        mostOut = Math.max(mostOut, (out += 1))
        await new Promise((resolve) => setTimeout(resolve, ms))
        out -= 1
        return count({ ready: 0, of })
      })
      let last = Date.now()
      let seen = 9
      let longest = 0
      for (let n = 10; n <= 50; n += 1) {
        await save(sheet, n)
        for (let at = 0; at < gap; at += 200) {
          await wait(200)
          if (ready.shown!.of !== seen) {
            seen = ready.shown!.of
            last = Date.now()
          }
          longest = Math.max(longest, Date.now() - last)
        }
      }
      expect(longest).toBeLessThanOrEqual(15_000)
      expect(mostOut).toBe(1)
      await wait(AFTER_SAVE_MS.awake + 2 * ms)
      expect(ready.shown?.of).toBe(50)
    },
  )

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

    it.each<[string, Partial<ReadyToEdit>]>([
      ['only failed ones are left', { ready: 16, given_up: 1 }],
      ['all are ready', { ready: 17 }],
    ])('asks nothing more until they are over when %s', async (_, its) => {
      const { page } = await open(count({ waits_until: QUIET, ...its }))
      for (let n = 0; n < 5; n += 1) {
        turnTo(true)
        turnTo(false)
      }
      page.unmount()
      show()
      await wait(8 * HOUR)
      expect(asked()).toBe(1)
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

    it('shows no answer from before a save, whatever it says', async () => {
      const { sheet, ready } = await open(SLEEPS)
      await save(sheet, 10)
      const answer = await slowly(AFTER_SAVE_MS.quiet)
      await save(sheet, 11)
      await answer(count({ of: 18 }))
      expect(ready.shown).toBeNull()
      fake.getReadyToEdit.mockResolvedValue(count({ of: 19, waits_until: QUIET }))
      await wait(AFTER_SAVE_MS.quiet - 1)
      expect(asked()).toBe(2)
      await wait(1)
      expect(ready.shown?.of).toBe(19)
    })

    it('shows no first answer from before a save either', async () => {
      const { sheet, ready } = await open(null)
      turnTo(true)
      const answer = await slowly(0, () => turnTo(false))
      await save(sheet, 10)
      await answer(SLEEPS)
      expect(ready.shown).toBeNull()
      await wait(AFTER_SAVE_MS.quiet)
      expect(asked()).toBe(3)
    })

    it('asks nothing on a way back after a question that failed', async () => {
      const { page, sheet, ready } = await open(SLEEPS)
      fake.getReadyToEdit.mockRejectedValue(new ApiError(503, 'dataset_not_ready', 'No.'))
      await save(sheet, 10)
      await wait(AFTER_SAVE_MS.quiet)
      expect(asked()).toBe(2)
      expect(ready.shown).toBeNull()
      for (let i = 0; i < 5; i += 1) {
        turnTo(true)
        turnTo(false)
        await wait(60_000)
      }
      page.unmount()
      show()
      await wait(HOUR)
      expect(asked()).toBe(2)
      // Once they are over, the next way back asks.
      vi.setSystemTime(new Date('2026-12-27T09:02:00+01:00'))
      turnTo(true)
      turnTo(false)
      await flushPromises()
      expect(asked()).toBe(3)
    })

    it('hides the count of the night no more once they are over', async () => {
      vi.setSystemTime(new Date('2026-12-27T08:30:00+01:00'))
      // Nothing follows this answer by itself: a person has to do something first.
      const night = count({ held_up_by: 'no_room', waits_until: QUIET })
      const { sheet, ready } = await open(night)
      await wait(2 * HOUR)
      await save(sheet, 10)
      expect(ready.shown).toEqual(night)
      await wait(AFTER_SAVE_MS.awake)
      expect(asked()).toBe(2)
    })

    it('shows the count again in a run of keeps that goes on past their end', async () => {
      vi.setSystemTime(new Date('2026-12-27T08:59:50+01:00'))
      const { sheet, ready } = await open(SLEEPS)
      await save(sheet, 10)
      expect(ready.shown).toBeNull()
      for (let n = 11; n < 15; n += 1) {
        await wait(20_000)
        await save(sheet, n)
      }
      expect(new Date().toISOString()).toBe('2026-12-27T08:01:10.000Z')
      expect(ready.shown).toEqual(SLEEPS)
      await wait(0)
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

  /** A question that comes in `ms`, or as `act` is done, and stays out until `answer` is called. */
  async function slowly(
    ms = READY_POLL_MS,
    act?: () => void,
  ): Promise<(value: ReadyToEdit) => Promise<void>> {
    let done!: (value: unknown) => void
    fake.getReadyToEdit.mockReturnValueOnce(new Promise((resolve) => (done = resolve)))
    act?.()
    await wait(ms)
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
    await swap(sheet)
    page.unmount()
    show()
    await flushPromises()
    expect(asked()).toBe(2)
  })

  describe('after a change while another page was shown', () => {
    // As many shots are kept as before, by day and by night.
    type Change = (sheet: Sheet) => Promise<unknown>
    const CHANGES: [string, Change][] = [
      ['one kept and another one cleared', swap],
      [
        'one rated and another one cleared',
        async (sheet) => {
          await sheet.rate(3, 50)
          await sheet.decide('undecided', [9])
        },
      ],
      [
        'one kept and a clear of another one undone',
        async (sheet) => {
          await sheet.decide('keep', [50, 51])
          await sheet.decide('undecided', [8, 9])
          await sheet.decide('undecided', [7])
          await undo(sheet, [7], 'keep')
        },
      ],
      [
        'another tab’s change, read again',
        async (sheet) => {
          held = new Set([...first(8), 50])
          await sheet.refresh()
        },
      ],
    ]
    it.each(CHANGES)('asks by day: %s', async (_, change) => {
      const { page, sheet, ready } = await open(count({ ready: 17 }))
      page.unmount()
      await change(sheet)
      fake.getReadyToEdit.mockResolvedValue(count({ ready: 16 }))
      show()
      await flushPromises()
      expect(asked()).toBe(2)
      expect(ready.shown?.ready).toBe(16)
    })

    it.each(CHANGES)('asks by night: %s', async (_, change) => {
      vi.setSystemTime(new Date('2026-12-27T00:30:00+01:00'))
      const { page, sheet, ready } = await open(count({ waits_until: QUIET }))
      page.unmount()
      await change(sheet)
      const now = count({ ready: 11, waits_until: QUIET })
      fake.getReadyToEdit.mockResolvedValue(now)
      show()
      await flushPromises()
      expect(ready.shown).toBeNull()
      await wait(AFTER_SAVE_MS.quiet)
      expect(asked()).toBe(2)
      expect(ready.shown).toEqual(now)
    })
  })
})
