// W22 (ADR-0013): a shot is undecided or kept, and the server stores no reject. These tests mount
// the real screens and check their keys, buttons, counts and words, and that U and Z give the way back.
// The words are those of 2026-12-29 (brand-design.md §10, calls 176 to 187): Kept, Rejected once a shot
// was viewed, Not viewed until then. No button and no command says Reject but the bars' X.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import type { Counts, DecisionResult, RollDetail, RollHead, Shot, ShotFull } from '@/api/types'
import ApproveRoll from '@/components/ApproveRoll.vue'
import SheetHeader from '@/components/SheetHeader.vue'
import ShortcutBar from '@/components/ShortcutBar.vue'
import * as copy from '@/lib/copy'
import { localDay } from '@/lib/format'
import type { ApprovalStep } from '@/stores/sheet'
import { useSheetStore } from '@/stores/sheet'
import SheetView from '@/views/SheetView.vue'
import ShotView from '@/views/ShotView.vue'

import { demoRoll, rollHead } from './fixtures'

const fake = vi.hoisted(() => ({
  listRolls: vi.fn(),
  getRoll: vi.fn(),
  getShot: vi.fn(),
  setDecision: vi.fn(),
  undo: vi.fn(),
  approve: vi.fn(),
}))

vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const ROLL = '2026-12-11_demo_01'
const SET_ASIDE_PATH = `_rejected/${ROLL}`

const everyShot = (roll: RollDetail): Shot[] => [
  ...roll.groups.flatMap((group) => group.shots),
  ...roll.not_scored,
]

/** The demo roll with shot 4 marked keep. Focus opens on shot 3, which is undecided. */
function reviewed(): RollDetail {
  const roll = demoRoll({ undoable: 1 })
  everyShot(roll).find((each) => each.id === 4)!.decision = 'keep'
  // One of each hint, so every tag the analysis can give is on the page.
  everyShot(roll).find((each) => each.id === 2)!.analysis!.suggestion = 'skip'
  everyShot(roll).find((each) => each.id === 2)!.analysis!.suggestion_reason = 'Blurry'
  everyShot(roll).find((each) => each.id === 3)!.analysis!.suggestion = 'pick'
  roll.roll.counts = { shots: 8, kept: 1, not_kept: 7, not_viewed: 7, deleted: 0, videos: 2 }
  return roll
}

function closed(): RollDetail {
  const roll = demoRoll({
    state: 'closed',
    reviewable: false,
    closed: true,
    counts: { shots: 8, kept: 5, not_kept: 3, not_viewed: 3, deleted: 1, videos: 2 },
    set_aside: {
      path: SET_ASIDE_PATH,
      files: 3,
      shots: 2,
      set_aside_at: '2026-12-12T09:30:00.123456+00:00',
      delete_after: '2026-12-26T09:30:00.123456+00:00',
    },
  })
  const outcomes: Record<number, Shot['outcome']> = {
    4: 'set_aside',
    2: 'set_aside',
    38: 'deleted',
  }
  for (const each of everyShot(roll)) {
    each.outcome = outcomes[each.id] ?? 'kept'
    if (each.outcome !== 'kept') Object.assign(each, { thumb_url: null, preview_url: null })
  }
  return roll
}

const answer = (decision: DecisionResult['decision'], counts: Counts): DecisionResult => ({
  roll: ROLL,
  action: '3f9c1a2b4d5e',
  decision,
  changed: [],
  unchanged: [],
  counts,
  undoable: 2,
})

const full = (shot: Shot): ShotFull =>
  ({
    ...shot,
    roll: ROLL,
    make: 'DEMO',
    model: 'Demo One',
    files: [{ id: 1, name: `${shot.name}.JPG`, kind: 'rendered', format: 'jpeg', size: 1000 }],
    analysis: shot.analysis ? { ...shot.analysis, signals: [] } : null,
  }) as ShotFull

const Blank = defineComponent({ template: '<div />' })
const mounted: { unmount: () => void }[] = []

/** Mounts a screen on its own address, with the roll the fake server holds, loaded. */
async function screen(view: 'sheet' | 'shot', roll: RollDetail, shotId = 3) {
  fake.getRoll.mockImplementation(async () => JSON.parse(JSON.stringify(roll)) as RollDetail)
  fake.getShot.mockImplementation(async (id: number) =>
    full(everyShot(roll).find((each) => each.id === id)!),
  )
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/rolls', name: 'rolls', component: Blank },
      { path: '/rolls/:name', name: 'sheet', component: Blank },
      { path: '/rolls/:name/shots/:id', name: 'shot', component: Blank },
    ],
  })
  await router.push(view === 'sheet' ? `/rolls/${ROLL}` : `/rolls/${ROLL}/shots/${shotId}`)
  const wrapper =
    view === 'sheet'
      ? mount(SheetView, {
          props: { name: ROLL },
          global: { plugins: [router] },
          attachTo: document.body,
        })
      : mount(ShotView, {
          props: { name: ROLL, id: String(shotId) },
          global: { plugins: [router] },
          attachTo: document.body,
        })
  mounted.push(wrapper)
  await flushPromises()
  const sheet = useSheetStore()
  expect(sheet.status).toBe('ready')
  return { wrapper, sheet }
}

/** A message's lines as the eye reads them: its heading, each fact, then what to do. */
const lines = (element: { findAll: (selector: string) => { text: () => string }[] }): string[] =>
  element
    .findAll(
      '[data-part="heading"], [data-part="facts"] > li, [data-part="fact"], [data-part="closing"]',
    )
    .map((each) => each.text())

/** A key pressed on the page, as the keyboard sends it. Answers the event, to read it after. */
async function press(key: string): Promise<KeyboardEvent> {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true })
  document.body.dispatchEvent(event)
  await flushPromises()
  return event
}

/**
 * Everything the reader can meet on the page: its words, labels, titles, ids and classes. The
 * templates' own comments are left out: a development build keeps them in the page, the built
 * app does not, and they name the folder.
 */
const page = (): string =>
  document.body.innerHTML.replace(/<!--[\s\S]*?-->/g, '').replaceAll(SET_ASIDE_PATH, '')

beforeEach(() => {
  setActivePinia(createPinia())
  for (const call of Object.values(fake)) call.mockReset()
  fake.listRolls.mockResolvedValue([])
  Element.prototype.scrollIntoView = vi.fn()
})

afterEach(() => {
  for (const each of mounted.splice(0)) each.unmount()
  document.body.innerHTML = ''
})

describe.each(['sheet', 'shot'] as const)('the keys of the %s screen', (view) => {
  it('clears the keep on X, as U does: never a reject (call 87)', async () => {
    const { sheet } = await screen(view, reviewed(), 4)
    sheet.focus(4)
    fake.setDecision.mockResolvedValue(
      answer('undecided', { shots: 8, kept: 0, not_kept: 8, not_viewed: 8, deleted: 0, videos: 2 }),
    )

    const event = await press('x')

    expect(fake.setDecision).toHaveBeenCalledTimes(1)
    expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [4], 'undecided')
    expect(sheet.shot(4)?.decision).toBe('undecided')
    expect(sheet.toast).toMatchObject({ text: 'Cleared the keep on DEMO0004.', undo: true })
    expect(sheet.focusedId).toBe(2)
    expect(event.defaultPrevented).toBe(true)
  })

  it('changes nothing on X for a shot with no keep, Caps Lock or not, and moves on, as U', async () => {
    const { sheet } = await screen(view, reviewed())

    await press('X') // Caps Lock: a capital with no Shift

    expect(sheet.focusedId).toBe(4)
    expect(fake.setDecision).not.toHaveBeenCalled()
    expect(sheet.toast).toBeNull()
  })

  it('moves to the next shot on L and the previous on H, as → and ← do', async () => {
    const { sheet } = await screen(view, reviewed())

    const next = await press('l')
    expect(sheet.focusedId).toBe(4)
    expect(next.defaultPrevented).toBe(true)
    await press('L') // Caps Lock
    expect(sheet.focusedId).toBe(2)
    await press('h')
    expect(sheet.focusedId).toBe(4)
    await press('ArrowLeft')
    expect(sheet.focusedId).toBe(3)
    await press('h') // the first shot: H stays, as ← does
    expect(sheet.focusedId).toBe(3)
    expect(fake.setDecision).not.toHaveBeenCalled()
  })

  it('keeps the shot on P', async () => {
    const { sheet } = await screen(view, reviewed())
    fake.setDecision.mockResolvedValue(
      answer('keep', { shots: 8, kept: 2, not_kept: 6, not_viewed: 6, deleted: 0, videos: 2 }),
    )

    const event = await press('p')

    expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [3], 'keep')
    expect(sheet.shot(3)?.decision).toBe('keep')
    expect(sheet.toast).toMatchObject({ text: 'Kept DEMO0003.', undo: true })
    expect(sheet.focusedId).toBe(4) // and on to the next shot
    expect(event.defaultPrevented).toBe(true)
  })

  it('leaves a kept shot kept on P, with no toast, and moves on: Keep is no toggle', async () => {
    const { sheet } = await screen(view, reviewed(), 4)
    sheet.focus(4)

    await press('p')

    expect(fake.setDecision).not.toHaveBeenCalled()
    expect(sheet.shot(4)?.decision).toBe('keep')
    expect(sheet.toast).toBeNull()
    expect(sheet.focusedId).toBe(2)
  })

  it('clears the keep on U, and says so with an Undo', async () => {
    const { sheet } = await screen(view, reviewed(), 4)
    sheet.focus(4)
    fake.setDecision.mockResolvedValue(
      answer('undecided', { shots: 8, kept: 0, not_kept: 8, not_viewed: 8, deleted: 0, videos: 2 }),
    )

    const event = await press('u')

    expect(fake.setDecision).toHaveBeenCalledTimes(1)
    expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [4], 'undecided')
    expect(sheet.shot(4)?.decision).toBe('undecided')
    expect(sheet.toast).toMatchObject({ text: 'Cleared the keep on DEMO0004.', undo: true })
    expect(document.body.textContent).toContain('Cleared the keep on DEMO0004.')
    expect(sheet.focusedId).toBe(2)
    expect(event.defaultPrevented).toBe(true)
  })

  it('changes nothing on U for a shot with no keep: no write and no toast, and moves on', async () => {
    const { sheet } = await screen(view, reviewed())

    await press('u')

    expect(sheet.focusedId).toBe(4)
    expect(fake.setDecision).not.toHaveBeenCalled()
    expect(sheet.toast).toBeNull()
  })

  it('undoes a keep on Z', async () => {
    const { sheet } = await screen(view, reviewed())
    fake.setDecision.mockResolvedValue(
      answer('keep', { shots: 8, kept: 2, not_kept: 6, not_viewed: 6, deleted: 0, videos: 2 }),
    )
    await press('p')
    fake.undo.mockResolvedValue({
      roll: ROLL,
      action: '3f9c1a2b4d5e',
      restored: [
        { shot_id: 3, from: 'keep', to: 'undecided', from_viewed: true, to_viewed: false },
      ],
      counts: { shots: 8, kept: 1, not_kept: 7, not_viewed: 7, deleted: 0, videos: 2 },
      undoable: 1,
    })

    await press('z')

    expect(fake.undo).toHaveBeenCalledTimes(1)
    expect(sheet.shot(3)?.decision).toBe('undecided')
    expect(sheet.toast?.text).toBe('Undone. DEMO0003 has no mark again.')
    expect(sheet.focusedId).toBe(3) // focus back on the shot the undo restored
  })

  it('undoes a clear on Z: the shot is kept again', async () => {
    const { sheet } = await screen(view, reviewed(), 4)
    sheet.focus(4)
    fake.setDecision.mockResolvedValue(
      answer('undecided', { shots: 8, kept: 0, not_kept: 8, not_viewed: 8, deleted: 0, videos: 2 }),
    )
    await press('u')
    fake.undo.mockResolvedValue({
      roll: ROLL,
      action: '3f9c1a2b4d5e',
      restored: [
        { shot_id: 4, from: 'undecided', to: 'keep', from_viewed: false, to_viewed: true },
      ],
      counts: { shots: 8, kept: 1, not_kept: 7, not_viewed: 7, deleted: 0, videos: 2 },
      undoable: 1,
    })

    await press('z')

    expect(fake.undo).toHaveBeenCalledTimes(1)
    expect(sheet.shot(4)?.decision).toBe('keep')
    expect(sheet.toast?.text).toBe('Undone. DEMO0004 is kept again.')
  })

  it('names P, X, E and ⇧E in its key hints: U is X’s second key, off the bar', async () => {
    const { wrapper } = await screen(view, reviewed())
    const caps = wrapper.findAll('kbd').map((cap) => cap.text())
    expect(caps).toEqual(expect.arrayContaining(['P', 'X', 'E']))
    // Off a Mac ⇧E is drawn "Shift E", and carries the same words for a screen reader.
    expect(caps).toContain('Shift EShift E')
    const bar = wrapper.getComponent(ShortcutBar)
    expect(bar.text()).toMatch(/X\s*Reject/)
    expect(bar.findAll('kbd').map((cap) => cap.text())).not.toContain('U')
  })

  it('calls no shot rejected that nobody has viewed, and names the old states nowhere', async () => {
    const { wrapper } = await screen(view, reviewed(), 2)
    expect(page()).toContain('Suggested skip')
    // A kept shot that is cleared is undecided on the server, so data-state may say it.
    const said = page().replaceAll('data-state="undecided"', '')
    expect(said).not.toMatch(/undecided|not kept|\bpicks?\b/i)
    expect(wrapper.find('svg.pencil[data-state="reject"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-part="state"]').map((each) => each.text())).not.toContain(
      'Rejected',
    )
    // The bar's X and the header's count are the only places with the word.
    for (const button of wrapper.findAll('button')) expect(button.text()).not.toMatch(/reject/i)
  })

  it('says rejected on a closed roll only of what the approval did, and offers no reject', async () => {
    const { wrapper } = await screen(view, closed(), 4)
    expect(document.body.innerHTML).toContain(SET_ASIDE_PATH)
    expect(page()).toContain('Set aside')
    expect(page()).toContain('Rejected')
    expect(page()).not.toMatch(/discard|not kept/i)
    for (const button of wrapper.findAll('button')) expect(button.text()).not.toMatch(/reject/i)
  })
})

/**
 * Lays the sheet's tiles out two to a row, in reading order, as a browser would: jsdom draws
 * nothing, so every tile would sit at 0,0.
 */
function twoColumns(): void {
  const tiles = [...document.querySelectorAll<HTMLElement>('article[data-shot-id]')]
  tiles.forEach((tile, at) => {
    const [left, top] = [(at % 2) * 200, Math.floor(at / 2) * 200]
    tile.getBoundingClientRect = () =>
      ({ left, right: left + 180, top, bottom: top + 180, width: 180, height: 180 }) as DOMRect
  })
}

describe('J and K, as ↓ and ↑ (call 87)', () => {
  it('move a row down and up on the contact sheet, and never to the next shot', async () => {
    const { sheet } = await screen('sheet', reviewed())
    twoColumns() // rows: 3 4, 2 7, 10 11, 18 38

    const down = await press('j')
    expect(sheet.focusedId).toBe(2)
    expect(down.defaultPrevented).toBe(true)
    await press('J') // Caps Lock
    expect(sheet.focusedId).toBe(10)
    await press('k')
    expect(sheet.focusedId).toBe(2)
    await press('ArrowUp')
    expect(sheet.focusedId).toBe(3)
    await press('k') // the top row: K stays, as ↑ does
    expect(sheet.focusedId).toBe(3)
    await press('ArrowDown')
    expect(sheet.focusedId).toBe(2)
    expect(fake.setDecision).not.toHaveBeenCalled()
  })

  it('do nothing on the shot detail view, where ↓ and ↑ do nothing', async () => {
    const { sheet } = await screen('shot', reviewed())

    for (const key of ['j', 'k', 'ArrowDown', 'ArrowUp']) {
      expect(await press(key), key).toHaveProperty('defaultPrevented', false)
      expect(sheet.focusedId, key).toBe(3)
    }
  })
})

describe('the sheet, step by step through an approval', () => {
  it('counts the other photos at the confirm step, and shows them as the discarded shots', async () => {
    const { wrapper, sheet } = await screen('sheet', reviewed())
    const text = (): string => wrapper.text()

    sheet.beginApprove()
    await flushPromises()
    expect(text()).toContain('Approve 1 shot')
    expect(lines(wrapper.get('[data-part="approve-note"]'))).toEqual([
      'This can’t be undone.',
      '1 kept photo goes to Immich and the library.',
      '7 other photos are deleted 14 days after the upload finishes.',
      '7 of those you haven’t viewed.',
    ])
    expect(wrapper.getComponent(ShortcutBar).text()).not.toMatch(/reject|kept only/i)

    await wrapper.get('#approve-show-discarded').trigger('click')
    expect(sheet.approval.showing).toBe('notKept')
    expect(text()).toContain('Showing the 7 discarded shots. To change a decision, cancel first.')
    expect(wrapper.findAll('article[data-shot-id]')).toHaveLength(7)
    expect(wrapper.find('article[data-shot-id="4"]').exists()).toBe(false)
    expect(wrapper.get('#approve-show-discarded').text()).toBe('Show all shots')
  })

  it('asks a second time, in its own words, for a roll with nothing kept', async () => {
    const roll = demoRoll()
    const { wrapper, sheet } = await screen('sheet', roll)
    const { ApiError } = await import('@/api/client')
    fake.approve.mockRejectedValueOnce(
      new ApiError(409, 'no_shot_kept', 'No shot is marked keep.', 'Send keep_nothing.'),
    )

    expect(lines(wrapper.get('[data-part="approve-note"]'))).toEqual([
      'Approving this roll',
      'Nothing goes to Immich.',
      'All 8 photos are deleted 14 days after the roll is closed.',
      '8 of those you haven’t viewed.',
    ])
    await wrapper.get('#approve-roll').trigger('click')
    expect(wrapper.get('#approve-confirm').text()).toBe('Approve and upload nothing')
    // Every shot is discarded, so the filter would change nothing and is not offered.
    expect(wrapper.find('#approve-show-discarded').exists()).toBe(false)

    await wrapper.get('#approve-confirm').trigger('click')
    await flushPromises()

    expect(sheet.approval.step).toBe('confirmingNothing')
    expect(wrapper.get('#approve-confirm').text()).toBe('Approve and keep nothing')
    expect(lines(wrapper.get('[data-part="approve-note"]'))).toEqual([
      'No photo on this roll is kept.',
      'Nothing goes to Immich.',
      'All 8 photos are deleted 14 days after the roll is closed.',
      '8 of those you haven’t viewed.',
      'Press again to approve.',
    ])
    expect(fake.approve).toHaveBeenCalledTimes(1)
    expect(fake.approve).toHaveBeenLastCalledWith(ROLL)
  })
})

describe('the shot detail of a rejected shot on a closed roll', () => {
  it('lists where a set-aside shot’s files are, and when they go', async () => {
    const { wrapper } = await screen('shot', closed(), 4)
    const place = wrapper.get('[data-part="set-aside"]')
    expect(lines(place)).toEqual([
      'The files are in _rejected/2026-12-11_demo_01/ on the server.',
      `They are deleted on ${localDay('2026-12-26T09:30:00.123456+00:00')}.`,
    ])
    expect(place.get('[data-part="facts"] code').text()).toBe('_rejected/2026-12-11_demo_01/')
  })

  it('lists why a deleted shot’s photo is gone', async () => {
    const { wrapper } = await screen('shot', closed(), 38)
    expect(lines(wrapper.get('[data-part="deleted"]'))).toEqual([
      'This shot was rejected.',
      'Its files were deleted after the roll was closed.',
    ])
  })
})

describe('the header’s counts', () => {
  const counts: Counts = { shots: 48, kept: 17, not_kept: 31, not_viewed: 9, deleted: 0, videos: 2 }
  const read = (pastReview: boolean): string[] =>
    mount(SheetHeader, { props: { name: ROLL, counts, pastReview } })
      .findAll('[data-count]')
      .map((item) => `${item.attributes('data-count')}: ${item.text()}`)

  it('are shots, kept, rejected, not viewed and videos while the roll is in review', () => {
    expect(read(false)).toEqual([
      'shots: 48shots',
      'kept: 17kept',
      'rejected: 22rejected',
      'not-viewed: 9not viewed',
      'videos: 2videos',
    ])
  })

  it('count every shot that was not kept as rejected once the roll is approved', () => {
    expect(read(true)).toEqual([
      'shots: 48shots',
      'kept: 17kept',
      'rejected: 31rejected',
      'videos: 2videos',
    ])
  })
})

describe('the approve action', () => {
  const action = (
    step: ApprovalStep,
    kept: number,
    notKept: number,
    showing: 'all' | 'notKept' = 'all',
  ) => {
    const counts: Counts = {
      shots: kept + notKept,
      kept,
      not_kept: notKept,
      not_viewed: notKept,
      deleted: 0,
      videos: 0,
    }
    const roll: RollHead = rollHead({ counts })
    return mount(ApproveRoll, {
      props: {
        roll,
        step,
        figures: copy.approveFigures(counts, 14),
        showing,
        blocked: 0,
        justApproved: false,
      },
    })
  }
  const buttons = (wrapper: ReturnType<typeof action>): string[] =>
    wrapper.findAll('button').map((button) => button.text())

  it('offers Show discarded at the confirm step when some shots are kept and some are not', async () => {
    const wrapper = action('confirming', 3, 45)
    expect(buttons(wrapper)).toEqual(['Approve 3 shots', 'Show discarded', 'Cancel'])
    expect(wrapper.get('#approve-show-discarded').attributes('aria-pressed')).toBe('false')
    await wrapper.get('#approve-show-discarded').trigger('click')
    expect(wrapper.emitted('toggleNotKept')).toHaveLength(1)
  })

  it('reads Show all shots, pressed, while only the discarded shots show', () => {
    const wrapper = action('confirming', 3, 45, 'notKept')
    expect(buttons(wrapper)).toEqual(['Approve 3 shots', 'Show all shots', 'Cancel'])
    expect(wrapper.get('#approve-show-discarded').attributes('aria-pressed')).toBe('true')
  })

  it('leaves the filter out when it would change nothing: every shot kept, or none', () => {
    expect(buttons(action('confirming', 48, 0))).toEqual(['Approve 48 shots', 'Cancel'])
    expect(buttons(action('confirming', 0, 48))).toEqual(['Approve and upload nothing', 'Cancel'])
    expect(buttons(action('confirmingNothing', 0, 48))).toEqual([
      'Approve and keep nothing',
      'Cancel',
    ])
  })

  it('has no filter before the first press', () => {
    const wrapper = action('idle', 3, 45)
    expect(buttons(wrapper)).toEqual(['Approve roll'])
    expect(lines(wrapper.get('[data-part="approve-note"]'))).toEqual([
      'Approving this roll',
      '3 kept photos go to Immich and the library.',
      '45 other photos are deleted 14 days after the upload finishes.',
      '45 of those you haven’t viewed.',
    ])
  })
})
