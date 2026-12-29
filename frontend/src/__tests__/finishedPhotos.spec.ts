// The finished photos of a roll's edits (docs/api.md §4.22, docs/frontend.md §12.1): the words of
// every state, the message with "Try again", and when the page asks the server how far it is. Built
// from option A of brand/design-system/mockups/261226-finished-photos/, in its words.
import { type VueWrapper, flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import { ApiError } from '@/api/client'
import type { FinishedPhotoFailure, FinishedPhotos, RollHead } from '@/api/types'
import ApproveRoll from '@/components/ApproveRoll.vue'
import FinishedPhotosMessages from '@/components/FinishedPhotosMessages.vue'
import { POLL_MS, useFinishedPhotos } from '@/composables/finishedPhotos'
import * as copy from '@/lib/copy'
import { AFTER_QUIET_MS } from '@/lib/quietHours'
import { useSheetStore } from '@/stores/sheet'
import SheetView from '@/views/SheetView.vue'

import { demoRoll, rollHead } from './fixtures'

const fake = vi.hoisted(() => ({
  listRolls: vi.fn(),
  getRoll: vi.fn(),
  retryFinishedPhotos: vi.fn(),
}))
vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const ROLL = '2026-12-11_demo_01'
const F = copy.finished

const failure = (its: Partial<FinishedPhotoFailure> = {}): FinishedPhotoFailure => ({
  id: 1,
  shot_key: 'DCIM/100DEMO/DEMO0003',
  name: 'DEMO0003',
  kind: 'no_room',
  reason: 'A disk of the server is too full. Free some room on it.',
  next_try_at: null,
  can_retry: true,
  ...its,
})
const photos = (its: Partial<FinishedPhotos> = {}): FinishedPhotos => ({
  in_immich: 0,
  making: 0,
  waiting: 0,
  failed: its.failures?.length ?? 0,
  waits_until: null,
  not_started: null,
  failures: [],
  ...its,
})
const closed = (its: FinishedPhotos | null, more: Partial<RollHead> = {}): RollHead =>
  rollHead({
    state: 'closed',
    reviewable: false,
    closed: true,
    counts: { shots: 48, kept: 17, not_kept: 31, not_viewed: 31, deleted: 31, videos: 2 },
    finished_photos: its,
    ...more,
  })
const QUIET = '2026-12-27T09:00:00+01:00'
const NOT_STARTED = { message: 'The server has not started.', hint: 'Check the service.' }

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

describe('the line in the result', () => {
  it.each<[string, Partial<FinishedPhotos>, string | null]>([
    // The mockup's.
    [
      'the last one is made',
      { in_immich: 3, making: 1 },
      '3 of 4 finished photos are in Immich. The last one is being made.',
    ],
    ['all are there', { in_immich: 4 }, '4 finished photos are in Immich.'],
    ['the only one is there', { in_immich: 1 }, 'The finished photo is in Immich.'],
    [
      'one is made and others wait',
      { making: 1, waiting: 3 },
      'None of the 4 finished photos is in Immich yet. 1 is being made, and 3 wait.',
    ],
    [
      'one is made and another waits',
      { in_immich: 1, making: 1, waiting: 1 },
      '1 of 3 finished photos is in Immich. 1 is being made, and 1 waits.',
    ],
    [
      'the last one is made and waits to be sent',
      { in_immich: 3, waiting: 1 },
      '3 of 4 finished photos are in Immich. The last one is on its way.',
    ],
    [
      'the others wait',
      { in_immich: 1, waiting: 3 },
      '1 of 4 finished photos is in Immich. The other 3 are on their way.',
    ],
    [
      'all wait',
      { waiting: 4 },
      'None of the 4 finished photos is in Immich yet. They are on their way.',
    ],
    ['the only one is made', { making: 1 }, 'The finished photo is being made.'],
    ['the only one waits', { waiting: 1 }, 'The finished photo is on its way to Immich.'],
    // The quiet hours, in the time of the server's owner.
    [
      'the last one waits for the disks',
      { in_immich: 3, waiting: 1, waits_until: QUIET },
      '3 of 4 finished photos are in Immich. The last one waits until 09:00, while the server’s disks sleep.',
    ],
    [
      'others wait for the disks',
      { in_immich: 1, waiting: 3, waits_until: QUIET },
      '1 of 4 finished photos is in Immich. The other 3 wait until 09:00, while the server’s disks sleep.',
    ],
    [
      'the only one waits for the disks',
      { waiting: 1, waits_until: QUIET },
      'The finished photo waits until 09:00, while the server’s disks sleep.',
    ],
    // The service does not come: nothing is on its way.
    [
      'nobody makes them',
      { in_immich: 1, waiting: 3, not_started: NOT_STARTED },
      '1 of 4 finished photos is in Immich. The other 3 wait.',
    ],
    [
      'nobody makes the only one',
      { waiting: 1, not_started: NOT_STARTED },
      'The finished photo waits to be made.',
    ],
    // Beside failed ones, "the last one" would be untrue.
    [
      'one is made beside a failed one',
      { in_immich: 2, making: 1, failures: [failure()] },
      '2 of 4 finished photos are in Immich. 1 is being made.',
    ],
    ['only failed ones are left', { in_immich: 3, failures: [failure()] }, null],
    ['there is none', {}, null],
  ])('%s', (_, its, says) => {
    expect(F.line(photos(its), true)).toBe(says)
  })

  it('says that they come after the close, before it', () => {
    expect(F.line(photos({ waiting: 4 }), false)).toBe(
      '4 finished photos are made once the roll is closed.',
    )
    expect(F.line(photos({ waiting: 1 }), false)).toBe(
      '1 finished photo is made once the roll is closed.',
    )
  })

  it('says how it stood when the roll went off the list', () => {
    expect(F.line(photos({ in_immich: 3, making: 1 }), true, true)).toBe(
      '3 of 4 finished photos were in Immich when the server took this roll off its list. The server goes on with it.',
    )
    expect(F.line(photos({ waiting: 4 }), false, true)).toBe(
      'None of the 4 finished photos was in Immich yet when the server took this roll off its list. The server goes on with them.',
    )
    expect(F.line(photos({ waiting: 1 }), false, true)).toBe(
      'The finished photo wasn’t in Immich yet when the server took this roll off its list. The server goes on with it.',
    )
  })

  it('stands after the shots of the result, and a roll without edits has none', () => {
    const its = mount(ApproveRoll, {
      props: {
        roll: closed(photos({ in_immich: 3, making: 1 })),
        step: 'idle',
        figures: copy.approveFigures(rollHead().counts, 14),
        showing: 'all',
        blocked: 0,
        justApproved: false,
      },
    })
    mounted.push(its)
    expect(its.findAll('li').map((each) => each.text())).toEqual([
      '17 shots are in Immich.',
      '3 of 4 finished photos are in Immich. The last one is being made.',
      'The 31 rejected shots were deleted.',
    ])
    expect(its.find('#finished-photos-line').exists()).toBe(true)
    expect(copy.approve.result(closed(null))?.items).toEqual([
      '17 shots are in Immich.',
      'The 31 rejected shots were deleted.',
    ])
  })
})

it.each<[string, Partial<RollHead>]>([
  ['approved', { state: 'approved', closed: false }],
  ['uploaded', { state: 'uploaded', closed: false }],
  [
    'closed with files set aside',
    {
      set_aside: {
        path: '_rejected/roll',
        files: 52,
        shots: 31,
        set_aside_at: '2026-12-12T09:30:00+00:00',
        delete_after: '2026-12-26T09:30:00+00:00',
      },
    },
  ],
])('stands in the result of a roll that is %s', (_, more) => {
  const items = copy.approve.result(closed(photos({ waiting: 4 }), more))!.items
  expect(items[1]).toMatchObject({ id: 'finished-photos-line' })
})

describe('the message for failed photos', () => {
  /** A time of the reader's own clock in December 2026. The words are in it, whatever the zone. */
  const here = (day: number, hour: number, minute = 0): string =>
    new Date(2026, 11, day, hour, minute).toISOString()
  beforeEach(() => void vi.setSystemTime(new Date(here(26, 13))))

  const says = (its: Partial<FinishedPhotos>, roll = closed(null)) =>
    F.failed(photos(its), { state: roll.state, originalsInImmich: true })

  it('says what is safe, as the mockup does', () => {
    expect(says({ in_immich: 3, failures: [failure()] })).toEqual({
      failed: '1 finished photo couldn’t be made.',
      items: [
        'Its originals are in Immich and in the library.',
        'Its edits are kept.',
        '3 other finished photos are in Immich.',
      ],
    })
  })

  it('names what went wrong as far as it is one thing', () => {
    const heading = (...kinds: FinishedPhotoFailure['kind'][]): string =>
      says({ failures: kinds.map((kind, id) => failure({ kind, id })) }).failed
    expect(heading('program', 'preset_gone')).toBe('2 finished photos couldn’t be made.')
    expect(heading('in_trash')).toBe('1 finished photo is in Immich’s trash.')
    expect(heading('refused')).toBe('1 finished photo isn’t in Immich.')
    expect(heading('no_room', 'no_answer')).toBe('2 finished photos aren’t in Immich.')
  })

  it('claims only what is true of the originals and the edits', () => {
    expect(says({ failures: [failure({ kind: 'original' })] }).items).toEqual([
      'Its originals are in Immich.',
      'Its edits are kept.',
    ])
    expect(says({ failures: [failure({ kind: 'no_picture' })] }).items).toEqual([
      'Its originals are in Immich and in the library.',
    ])
    expect(
      F.failed(photos({ failures: [failure()] }), { state: 'closed', originalsInImmich: false })
        .items[0],
    ).toBe('Its originals are in the library.')
  })

  it.each([
    ['later today', here(26, 14, 15), 'after 14:15'],
    ['on another day', here(27, 14, 15), 'after 27 December 2026, 14:15'],
    ['at a time that has passed', here(26, 12), 'with its next run'],
  ])('says that the server tries again by itself, %s', (day, at, when) => {
    const items = says({ failures: [failure({ next_try_at: at })] }).items
    expect(items.at(-1)?.replace('again by itself, ', '')).toMatch(/^The server tries it /)
    expect(items.at(-1)).toContain('by itself')
    if (day !== 'on another day') expect(items.at(-1)).toContain(when)
    else expect(items.at(-1)).toMatch(/after .*27.*14:15\.$/)
  })

  it('takes the day and the time from the reader’s own clock, just after midnight too', () => {
    // vitest.config.ts runs this file a second time in a zone of its own. It has to be in force.
    if (process.env.TZ) {
      expect(Intl.DateTimeFormat().resolvedOptions().timeZone).toBe(process.env.TZ)
    }
    const items = says({ failures: [failure({ next_try_at: here(27, 0, 15) })] }).items
    expect(items.at(-1)).toBe('The server tries it again by itself, after 27 Dec, 00:15.')
  })

  it('names the end of the quiet hours, before which nothing is tried', () => {
    const past = failure({ next_try_at: here(26, 12) })
    expect(says({ failures: [past], waits_until: QUIET }).items.at(-1)).toBe(
      'The server tries it again by itself, after 09:00.',
    )
    // One whose time comes later waits for that.
    const later = failure({ next_try_at: here(28, 12) })
    expect(says({ failures: [later], waits_until: QUIET }).items.at(-1)).toMatch(/12:00\.$/)
  })

  it('says of two of three when the first is tried again', () => {
    const failures = [
      failure({ id: 1, next_try_at: here(26, 17, 15) }),
      failure({ id: 2, next_try_at: here(26, 14, 15) }),
      failure({ id: 3 }),
    ]
    expect(says({ failures }).items.at(-1)).toBe(
      'The server tries 2 of them again by itself, after 14:15.',
    )
  })

  it('says when another try doesn’t help', () => {
    const stuck = failure({ kind: 'preset_gone', can_retry: false })
    expect(says({ failures: [stuck] }).closing).toBe(
      'Trying again won’t help. The reason below says what will.',
    )
    expect(says({ failures: [stuck, failure({ id: 2 })] }).closing).toBe(
      'Trying again won’t help DEMO0003. The reason below says what will.',
    )
  })

  function message(its: Partial<FinishedPhotos>, more = {}): VueWrapper {
    const wrapper = mount(FinishedPhotosMessages, {
      props: {
        photos: photos(its),
        roll: closed(null),
        retrying: false,
        failure: null,
        ...more,
      },
      attachTo: document.body,
    })
    mounted.push(wrapper)
    return wrapper
  }

  it('gives each its name and the server’s reason, and a button', async () => {
    const its = message({ failures: [failure()] })
    expect(its.get('[data-part="finished-photo-failed"] code').text()).toBe('DEMO0003')
    expect(its.get('[data-part="finished-photo-reason"]').text()).toBe(failure().reason)
    await its.get('#finished-photos-retry').trigger('click')
    expect(its.emitted('retry')).toHaveLength(1)
  })

  it('has no button when it can’t help any of them', () => {
    const its = message({ failures: [failure({ kind: 'recipe', can_retry: false })] })
    expect(its.find('#finished-photos-retry').exists()).toBe(false)
    expect(its.text()).toContain('Trying again won’t help. The reason below says what will.')
  })

  it('shows 10, counts the rest and puts focus on the first new one', async () => {
    const failures = Array.from({ length: 13 }, (_, id) => failure({ id, name: `DEMO${id}` }))
    const its = message({ failures })
    const rows = () => its.findAll('[data-part="finished-photo-failed"]')
    expect(rows()).toHaveLength(10)
    expect(its.get('[data-part="finished-photos-more"]').text()).toContain('and 3 more')
    await its.get('#finished-photos-show-all').trigger('click')
    await flushPromises()
    expect(rows()).toHaveLength(13)
    expect(document.activeElement).toBe(rows()[10]!.element)
  })

  it('is busy while it runs', () => {
    const button = message({ failures: [failure()] }, { retrying: true }).get(
      '#finished-photos-retry',
    )
    expect(button.text()).toBe('Trying again…')
    expect(button.attributes('aria-busy')).toBe('true')
  })

  const LEFT_OUT = (path: string): Partial<RollHead> => ({
    not_in_immich: { count: 1, files: [{ path, library_path: null, reason: 'discarded' }] },
  })
  it.each<[string, string, string]>([
    ['the shot’s own file', 'DCIM/100DEMO/DEMO0003', 'DCIM/100DEMO/DEMO0003.JPG'],
    [
      'a file of a shot whose name another one has too',
      'DCIM/100DEMO/DEMO0003~2',
      'DCIM/100DEMO/DEMO0003.JPG',
    ],
    ['its sidecar', 'DCIM/100DEMO/DEMO0003', 'DCIM/100DEMO/DEMO0003.RAF.xmp'],
    [
      'a Live Photo’s video with a name of its own',
      'DCIM/100DEMO/DEMO0003',
      'DCIM/101DEMO/CLIP0001.MOV',
    ],
  ])('claims no originals in Immich when it left out %s', (_, shot_key, path) => {
    const failures = [failure({ shot_key })]
    expect(message({ failures }).text()).toContain(
      'Its originals are in Immich and in the library.',
    )
    const text = message({ failures }, { roll: closed(null, LEFT_OUT(path)) }).text()
    expect(text).toContain('Its originals are in the library.')
  })

  it.each<[string, Partial<RollHead>, string | null]>([
    ['closed', {}, 'The originals are in Immich and in the library.'],
    ['closed with a file left out', LEFT_OUT('DEMO0009.MOV'), 'The originals are in the library.'],
    ['uploaded', { state: 'uploaded', closed: false }, 'The originals are in Immich.'],
    ['approved', { state: 'approved', closed: false }, 'The originals go to Immich all the same.'],
    [
      'uploaded with a file left out',
      { state: 'uploaded', closed: false, ...LEFT_OUT('DEMO0009.MOV') },
      null,
    ],
  ])('says where the originals are when nobody makes them and the roll is %s', (_, its, says) => {
    const items = message({ waiting: 4, not_started: NOT_STARTED }, { roll: closed(null, its) })
      .findAll('#finished-photos-not-started :is(li, [data-part="fact"])')
      .map((each) => each.text())
    expect(items).toEqual([...(says === null ? [] : [says]), 'The edits are kept.'])
  })

  it('says it when the service does not come, in the server’s words', () => {
    const its = message({ waiting: 4, not_started: NOT_STARTED })
    const text = its.get('#finished-photos-not-started').text()
    expect(text).toContain(NOT_STARTED.message)
    expect(text).toContain(NOT_STARTED.hint)
    expect(its.find('#finished-photos-retry').exists()).toBe(false)
  })
})

describe('following them', () => {
  /** The roll on screen, with the composable at work as the sheet has it. */
  async function open(its: FinishedPhotos | null, more: Partial<RollHead> = {}) {
    const detail = demoRoll()
    detail.roll = closed(its, more)
    fake.getRoll.mockResolvedValue(detail)
    const sheet = useSheetStore()
    await sheet.load(ROLL)
    let followed!: ReturnType<typeof useFinishedPhotos>
    const wrapper = mount(
      defineComponent({
        setup: () => {
          followed = useFinishedPhotos()
          return () => null
        },
      }),
    )
    mounted.push(wrapper)
    await flushPromises()
    return { sheet, followed, wrapper }
  }
  const answers = (its: FinishedPhotos, more: Partial<RollHead> = {}): void => {
    fake.listRolls.mockResolvedValue([closed(its, more)])
  }
  const wait = (ms: number) => vi.advanceTimersByTimeAsync(ms)
  const HOUR = 3_600_000

  it('takes the new counts while one is made, and stops when all are there', async () => {
    const { sheet, followed } = await open(photos({ in_immich: 3, making: 1 }))
    answers(photos({ in_immich: 4 }))

    await wait(POLL_MS.making - 1)
    expect(fake.listRolls).not.toHaveBeenCalled()
    await wait(1)
    expect(sheet.roll?.finished_photos?.in_immich).toBe(4)
    expect(followed.said.value).toBe('All 4 finished photos are in Immich.')

    await wait(24 * HOUR)
    expect(fake.listRolls).toHaveBeenCalledTimes(1)
  })

  it('asks less often while they only wait', async () => {
    await open(photos({ waiting: 1 }))
    answers(photos({ waiting: 1 }))
    await wait(POLL_MS.waiting - 1)
    expect(fake.listRolls).not.toHaveBeenCalled()
    await wait(1)
    expect(fake.listRolls).toHaveBeenCalledTimes(1)
    await wait(POLL_MS.waiting)
    expect(fake.listRolls).toHaveBeenCalledTimes(2)
  })

  it.each<[string, FinishedPhotos | null]>([
    ['no finished photo', null],
    ['all in Immich', photos({ in_immich: 4 })],
    ['only failed ones that stay', photos({ failures: [failure()] })],
  ])('asks nothing with %s', async (_, its) => {
    await open(its)
    await wait(24 * HOUR)
    expect(fake.listRolls).not.toHaveBeenCalled()
  })

  it('asks nothing in the quiet hours, for that wakes the disks, and once they are over it does', async () => {
    vi.setSystemTime(new Date('2026-12-27T00:30:00+01:00'))
    await open(photos({ in_immich: 3, waiting: 1, waits_until: QUIET }))
    answers(photos({ in_immich: 4 }))

    // Nor when the reader leaves the tab and comes back to it.
    await wait(HOUR)
    document.dispatchEvent(new Event('visibilitychange'))
    await wait(7.5 * HOUR)
    expect(new Date().toISOString()).toBe('2026-12-27T08:00:00.000Z')
    expect(fake.listRolls).not.toHaveBeenCalled()

    await wait(AFTER_QUIET_MS)
    expect(fake.listRolls).toHaveBeenCalledTimes(1)
  })

  it('asks a minute after a failed one is tried again, and slowly from then on', async () => {
    const failures = [
      failure({ id: 1, next_try_at: '2026-12-26T16:00:00Z' }),
      failure({ id: 2, next_try_at: '2026-12-26T12:15:00Z' }),
      failure({ id: 3 }),
    ]
    const { sheet } = await open(photos({ failures }))
    answers(photos({ failures }))
    await wait(16 * 60_000 - 1)
    expect(fake.listRolls).not.toHaveBeenCalled()
    await wait(1)
    expect(fake.listRolls).toHaveBeenCalledTimes(1)
    await wait(POLL_MS.failed - 1)
    expect(fake.listRolls).toHaveBeenCalledTimes(1)
    answers(photos({ in_immich: 1, failures: [failure()] }))
    await wait(1)
    expect(sheet.roll?.finished_photos?.in_immich).toBe(1)
    await wait(24 * HOUR)
    expect(fake.listRolls).toHaveBeenCalledTimes(2)
  })

  it('waits for the end of the quiet hours with a failed one too, on the way back as well', async () => {
    vi.setSystemTime(new Date('2026-12-27T01:00:00+01:00'))
    const failures = [failure({ next_try_at: '2026-12-26T23:30:00Z' })]
    await open(photos({ failures, waits_until: QUIET }))
    answers(photos({ in_immich: 1 }))
    await wait(4 * HOUR)
    document.dispatchEvent(new Event('visibilitychange'))
    await wait(4 * HOUR + AFTER_QUIET_MS - 1)
    expect(fake.listRolls).not.toHaveBeenCalled()
    await wait(1)
    expect(fake.listRolls).toHaveBeenCalledTimes(1)
  })

  it('asks four times an hour when the browser’s clock is ahead of the server’s', async () => {
    vi.setSystemTime(new Date('2026-12-27T09:30:00+01:00'))
    const its = photos({ waiting: 1, waits_until: QUIET })
    await open(its)
    // Each answer is a new object, as from the server.
    fake.listRolls.mockImplementation(async () => [closed({ ...its })])
    await wait(HOUR)
    expect(fake.listRolls).toHaveBeenCalledTimes(4)
    document.dispatchEvent(new Event('visibilitychange'))
    await flushPromises()
    expect(fake.listRolls).toHaveBeenCalledTimes(4)
  })

  /** The next question to the server stays out until `answer` is called. */
  const slowly = (): ((its: FinishedPhotos) => Promise<void>) => {
    let done!: (value: unknown) => void
    fake.listRolls.mockReturnValueOnce(new Promise((resolve) => (done = resolve)))
    return async (its) => {
      done([closed(its)])
      await flushPromises()
    }
  }

  it('drops an answer that is older than what is on screen', async () => {
    const { sheet } = await open(photos({ in_immich: 1, making: 1, waiting: 1 }))
    const answer = slowly()
    await wait(POLL_MS.making)
    const newer = demoRoll()
    newer.roll = closed(photos({ in_immich: 2, making: 1 }))
    fake.getRoll.mockResolvedValue(newer)
    await sheet.refresh()
    await answer(photos({ in_immich: 1, making: 1, waiting: 1 }))
    expect(sheet.roll?.finished_photos?.in_immich).toBe(2)
  })

  it('has one question out at a time', async () => {
    await open(photos({ making: 1 }))
    const answer = slowly()
    await wait(POLL_MS.making)
    hidden = true
    document.dispatchEvent(new Event('visibilitychange'))
    hidden = false
    document.dispatchEvent(new Event('visibilitychange'))
    await wait(HOUR)
    expect(fake.listRolls).toHaveBeenCalledTimes(1)
    answers(photos({ making: 1 }))
    await answer(photos({ making: 1 }))
    await wait(POLL_MS.making)
    expect(fake.listRolls).toHaveBeenCalledTimes(2)
  })

  describe('another roll', () => {
    const OTHER = '2026-12-12_demo_02'
    async function goTo(sheet: ReturnType<typeof useSheetStore>, its: FinishedPhotos) {
      const detail = demoRoll()
      detail.roll = closed(its, { name: OTHER })
      fake.getRoll.mockResolvedValue(detail)
      await sheet.load(OTHER)
      await flushPromises()
    }

    it('starts anew: nothing of the one before is said of it', async () => {
      const { sheet, followed } = await open(photos({ in_immich: 3, making: 1 }))
      answers(photos({ in_immich: 4 }))
      await wait(POLL_MS.making)
      expect(followed.said.value).not.toBe('')
      fake.retryFinishedPhotos.mockRejectedValue(new ApiError(0, 'unreachable', 'No answer.'))
      sheet.takeProgress({ finished_photos: photos({ failures: [failure()] }) })
      await followed.retry()
      expect(followed.failure.value).not.toBeNull()

      await goTo(sheet, photos({ failures: [failure()] }))
      expect(followed.said.value).toBe('')
      expect(followed.failure.value).toBeNull()
    })

    it('is followed, also after one that left the list', async () => {
      const { sheet, followed } = await open(photos({ making: 1 }))
      fake.listRolls.mockResolvedValue([])
      await wait(POLL_MS.making)
      expect(followed.left.value).toBe(true)
      await goTo(sheet, photos({ making: 1 }))
      expect(followed.left.value).toBe(false)
      fake.listRolls.mockResolvedValue([closed(photos({ in_immich: 1 }), { name: OTHER })])
      await wait(POLL_MS.making)
      expect(sheet.roll?.finished_photos?.in_immich).toBe(1)
    })

    it('is not told what a press on the one before did', async () => {
      const { sheet, followed } = await open(photos({ failures: [failure()] }))
      let done!: (value: unknown) => void
      fake.retryFinishedPhotos.mockReturnValue(new Promise((resolve) => (done = resolve)))
      const pressed = followed.retry()
      await goTo(sheet, photos({ in_immich: 7 }))
      expect(followed.retrying.value).toBe(false)
      done({ roll: ROLL, retried: 1, finished_photos: photos({ waiting: 1 }) })
      await pressed
      expect(sheet.roll?.finished_photos?.in_immich).toBe(7)
      expect(sheet.toast).toBeNull()
    })
  })

  it('goes by the clock when the computer slept and the timer comes early', async () => {
    vi.setSystemTime(new Date('2026-12-27T08:30:00+01:00'))
    await open(photos({ waiting: 1, waits_until: QUIET }))
    vi.setSystemTime(new Date('2026-12-27T03:00:00+01:00'))
    await wait(HOUR)
    expect(fake.listRolls).not.toHaveBeenCalled()
  })

  it('asks nothing in a tab in the background, and at once on the way back', async () => {
    await open(photos({ making: 1 }))
    answers(photos({ making: 1 }))
    hidden = true
    document.dispatchEvent(new Event('visibilitychange'))
    await wait(HOUR)
    expect(fake.listRolls).not.toHaveBeenCalled()
    hidden = false
    document.dispatchEvent(new Event('visibilitychange'))
    await flushPromises()
    expect(fake.listRolls).toHaveBeenCalledTimes(1)
  })

  it('asks no further when the tab goes to the background while a question is out', async () => {
    await open(photos({ making: 1 }))
    let answer!: (value: unknown) => void
    fake.listRolls.mockReturnValue(new Promise((resolve) => (answer = resolve)))
    await wait(POLL_MS.making)
    hidden = true
    document.dispatchEvent(new Event('visibilitychange'))
    answer([closed(photos({ making: 1 }))])
    await wait(HOUR)
    expect(fake.listRolls).toHaveBeenCalledTimes(1)
  })

  it('asks once about a failed one when the reader comes back', async () => {
    await open(photos({ failures: [failure({ next_try_at: '2026-12-26T12:15:00Z' })] }))
    answers(photos({ in_immich: 1 }))
    document.dispatchEvent(new Event('visibilitychange'))
    await wait(HOUR)
    expect(fake.listRolls).toHaveBeenCalledTimes(1)
  })

  it('stops when the page is left', async () => {
    const { wrapper } = await open(photos({ making: 1 }))
    wrapper.unmount()
    await wait(HOUR)
    expect(fake.listRolls).not.toHaveBeenCalled()
  })

  it('keeps what is on screen when the server does not answer, and asks again', async () => {
    const { sheet } = await open(photos({ in_immich: 3, making: 1 }))
    fake.listRolls.mockRejectedValue(new ApiError(0, 'unreachable', 'No answer.'))
    await wait(POLL_MS.making)
    expect(sheet.roll?.finished_photos?.in_immich).toBe(3)
    await wait(POLL_MS.making)
    expect(fake.listRolls).toHaveBeenCalledTimes(2)
  })

  it('says the result once: an update changes it in silence, and moves no focus', async () => {
    const { sheet } = await open(photos({ in_immich: 2, making: 1, waiting: 1 }))
    sheet.approval.justApproved = true
    const focused = sheet.focusedId
    answers(photos({ in_immich: 3, making: 1 }))
    await wait(POLL_MS.making)
    expect(sheet.approval.justApproved).toBe(false)
    expect(sheet.focusedId).toBe(focused)
  })

  it('reads the whole roll when it is closed meanwhile', async () => {
    const { sheet } = await open(photos({ waiting: 4 }), { state: 'uploaded', closed: false })
    answers(photos({ making: 1, waiting: 3 }))
    const after = demoRoll()
    after.roll = closed(photos({ making: 1, waiting: 3 }))
    fake.getRoll.mockResolvedValue(after)
    await wait(POLL_MS.waiting)
    expect(sheet.roll?.state).toBe('closed')
  })

  it('says so and stops when the roll leaves the list', async () => {
    const { followed } = await open(photos({ in_immich: 3, making: 1 }))
    fake.listRolls.mockResolvedValue([])
    await wait(POLL_MS.making)
    expect(followed.left.value).toBe(true)
    await wait(HOUR)
    expect(fake.listRolls).toHaveBeenCalledTimes(1)
  })

  it('tells the header that the roll left the list, so its line stops promising', async () => {
    const detail = demoRoll()
    detail.roll = closed(photos({ in_immich: 3, making: 1 }))
    fake.getRoll.mockResolvedValue(detail)
    fake.listRolls.mockResolvedValue([detail.roll])
    const Blank = defineComponent({ template: '<div />' })
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/rolls', name: 'rolls', component: Blank },
        { path: '/rolls/:name', name: 'sheet', component: Blank },
        { path: '/rolls/:name/shots/:id', name: 'shot', component: Blank },
      ],
    })
    await router.push(`/rolls/${ROLL}`)
    const page = mount(SheetView, { props: { name: ROLL }, global: { plugins: [router] } })
    mounted.push(page)
    await flushPromises()
    fake.listRolls.mockResolvedValue([])
    await wait(POLL_MS.making)
    expect(page.get('#finished-photos-line').text()).toContain(
      'when the server took this roll off its list',
    )
  })

  describe('try again', () => {
    const FAILED = photos({ in_immich: 3, failures: [failure()] })

    it('sends one call for two presses, says so and follows the photo', async () => {
      const { sheet, followed } = await open(FAILED)
      const now = photos({ in_immich: 3, waiting: 1 })
      let answer!: (value: unknown) => void
      fake.retryFinishedPhotos.mockReturnValue(new Promise((resolve) => (answer = resolve)))
      const first = followed.retry()
      void followed.retry()
      expect(followed.retrying.value).toBe(true)
      answer({ roll: ROLL, retried: 1, finished_photos: now })
      await first

      expect(fake.retryFinishedPhotos).toHaveBeenCalledTimes(1)
      expect(fake.retryFinishedPhotos).toHaveBeenCalledWith(ROLL)
      expect(followed.retrying.value).toBe(false)
      expect(sheet.toast?.text).toBe('Put 1 finished photo back in the queue.')
      answers(now)
      await wait(POLL_MS.waiting)
      expect(fake.listRolls).toHaveBeenCalledTimes(1)
    })

    it.each<[string, ApiError, Partial<copy.ErrorCopy>, number]>([
      [
        'is away',
        new ApiError(0, 'unreachable', 'No answer.'),
        {
          failed: 'No photo was tried again.',
          closing: 'Check that image-roll is running on the server, then try again.',
        },
        0,
      ],
      [
        'refuses',
        new ApiError(503, 'catalogue_busy', 'The catalogue is in use.'),
        { failed: 'No photo was tried again.', reason: 'The catalogue is in use.' },
        0,
      ],
      [
        'answers too late',
        new ApiError(0, 'timeout', 'Too late.'),
        { failed: 'It isn’t known whether the server tries again.' },
        1, // The roll says whether it does.
      ],
    ])('says it when the server %s', async (_, error, says, asked) => {
      const { followed, sheet } = await open(FAILED)
      fake.listRolls.mockResolvedValue([closed(FAILED)])
      fake.retryFinishedPhotos.mockRejectedValue(error)
      await followed.retry()
      expect(followed.failure.value).toMatchObject(says)
      expect(followed.retrying.value).toBe(false)
      await flushPromises()
      expect(fake.listRolls).toHaveBeenCalledTimes(asked)
      expect(sheet.roll?.finished_photos?.failed).toBe(1)
    })
  })
})
