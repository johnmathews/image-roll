// W13 (#7, mockup 261216-star-ratings, John's picks of 2026-12-16): stars on keepers. 1 to 5 keep
// the shot with that many stars and move on, as P does; 0 clears the stars and keeps the shot; U
// or X clears the keep and its stars; the rating a shot already has changes nothing; an approved
// or closed roll shows its keepers' stars and takes no new rating. These tests mount the real
// screens against a fake client and read what each key sends.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import { ApiError } from '@/api/client'
import type { Counts, DecisionResult, RollDetail, Shot, ShotFull, UndoResult } from '@/api/types'
import ShotTile from '@/components/ShotTile.vue'
import { useSheetStore } from '@/stores/sheet'
import SheetView from '@/views/SheetView.vue'
import ShotView from '@/views/ShotView.vue'

import { demoRoll, shot } from './fixtures'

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

const everyShot = (roll: RollDetail): Shot[] => [
  ...roll.groups.flatMap((group) => group.shots),
  ...roll.not_scored,
]

/**
 * The demo roll with shot 4 kept with 3 stars and shot 7 kept with none. Focus opens on shot 3,
 * which is undecided; in reading order the shots are 3, 4, 2, 7, 10, 11, 18, 38.
 */
function reviewed(): RollDetail {
  const roll = demoRoll({ undoable: 2 })
  Object.assign(
    everyShot(roll).find((each) => each.id === 4)!,
    { decision: 'keep', rating: 3 },
  )
  Object.assign(
    everyShot(roll).find((each) => each.id === 7)!,
    { decision: 'keep', rating: null },
  )
  roll.roll.counts = { shots: 8, kept: 2, not_kept: 6, not_viewed: 6, deleted: 0, videos: 2 }
  return roll
}

/** The same roll, closed: the keepers kept their stars. */
function closed(): RollDetail {
  const roll = reviewed()
  Object.assign(roll.roll, { state: 'closed', reviewable: false, closed: true, undoable: 0 })
  for (const each of everyShot(roll)) each.outcome = each.decision === 'keep' ? 'kept' : 'set_aside'
  return roll
}

const COUNTS: Counts = { shots: 8, kept: 3, not_kept: 5, not_viewed: 5, deleted: 0, videos: 2 }

const answer = (overrides: Partial<DecisionResult> = {}): DecisionResult => ({
  roll: ROLL,
  action: '3f9c1a2b4d5e',
  decision: 'keep',
  changed: [],
  unchanged: [],
  counts: COUNTS,
  undoable: 3,
  ...overrides,
})

const full = (each: Shot): ShotFull =>
  ({
    ...each,
    roll: ROLL,
    make: 'DEMO',
    model: 'Demo One',
    files: [{ id: 1, name: `${each.name}.JPG`, kind: 'rendered', format: 'jpeg', size: 1000 }],
    analysis: each.analysis ? { ...each.analysis, signals: [] } : null,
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
  const wrapper = mount(view === 'sheet' ? SheetView : ShotView, {
    props: view === 'sheet' ? { name: ROLL } : { name: ROLL, id: String(shotId) },
    global: { plugins: [router] },
    attachTo: document.body,
  })
  mounted.push(wrapper)
  await flushPromises()
  const sheet = useSheetStore()
  expect(sheet.status).toBe('ready')
  return { wrapper, sheet }
}

/** A key pressed on the page, as the keyboard sends it. Answers the event, to read it after. */
async function press(key: string, init: KeyboardEventInit = {}): Promise<KeyboardEvent> {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init })
  document.body.dispatchEvent(event)
  await flushPromises()
  return event
}

/** What the stars after Kept say on a tile: "3 stars", or null for none. */
const tileStars = (id: number): string | null =>
  document
    .querySelector(`[data-shot-id="${id}"] [data-part="stars"]`)
    ?.getAttribute('aria-label') ?? null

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

describe.each(['sheet', 'shot'] as const)('the star keys of the %s screen', (view) => {
  it('keeps an undecided shot with 3 stars on 3, says so, and moves on as P does', async () => {
    const { sheet } = await screen(view, reviewed())
    fake.setDecision.mockResolvedValue(
      answer({
        changed: [
          {
            shot_id: 3,
            from: 'undecided',
            to: 'keep',
            from_rating: null,
            to_rating: 3,
            from_viewed: false,
            to_viewed: true,
          },
        ],
      }),
    )

    const event = await press('3')

    expect(fake.setDecision).toHaveBeenCalledTimes(1)
    expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [3], 'keep', { rating: 3 })
    expect(sheet.shot(3)).toMatchObject({ decision: 'keep', rating: 3 })
    expect(sheet.toast).toMatchObject({ text: 'Kept DEMO0003 with 3 stars.', undo: true })
    expect(sheet.focusedId).toBe(4)
    expect(event.defaultPrevented).toBe(true)
  })

  it('rates a keeper with other stars, and names the rating in the toast', async () => {
    const { sheet } = await screen(view, reviewed(), 4)
    sheet.focus(4)
    fake.setDecision.mockResolvedValue(answer())

    await press('1')

    expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [4], 'keep', { rating: 1 })
    expect(sheet.shot(4)).toMatchObject({ decision: 'keep', rating: 1 })
    expect(sheet.toast?.text).toBe('Rated DEMO0004 1 star.')
    expect(sheet.focusedId).toBe(2)
  })

  it('clears the stars on 0 and keeps the shot', async () => {
    const { sheet } = await screen(view, reviewed(), 4)
    sheet.focus(4)
    fake.setDecision.mockResolvedValue(answer())

    await press('0')

    expect(fake.setDecision).toHaveBeenCalledTimes(1)
    expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [4], 'keep', { rating: null })
    expect(sheet.shot(4)).toMatchObject({ decision: 'keep', rating: null })
    expect(sheet.toast).toMatchObject({ text: 'Cleared the stars on DEMO0004.', undo: true })
    expect(sheet.focusedId).toBe(2)
  })

  it.each(['u', 'x'])('clears the keep and its stars on %s, and sends no rating', async (key) => {
    const { sheet } = await screen(view, reviewed(), 4)
    sheet.focus(4)
    fake.setDecision.mockResolvedValue(answer({ decision: 'undecided' }))

    await press(key)

    expect(fake.setDecision).toHaveBeenCalledTimes(1)
    expect(fake.setDecision.mock.calls[0]).toEqual([ROLL, [4], 'undecided'])
    expect(sheet.shot(4)).toMatchObject({ decision: 'undecided', rating: null })
    expect(sheet.toast?.text).toBe('Cleared the keep and the 3 stars on DEMO0004.')
    expect(sheet.focusedId).toBe(2)
  })

  it('sends nothing for the rating a shot already has, with no toast, and moves on', async () => {
    const { sheet } = await screen(view, reviewed(), 4)
    sheet.focus(4)

    await press('3')

    expect(fake.setDecision).not.toHaveBeenCalled()
    expect(sheet.shot(4)).toMatchObject({ decision: 'keep', rating: 3 })
    expect(sheet.toast).toBeNull()
    expect(sheet.focusedId).toBe(2)
  })

  it('sends nothing for 0 on a keeper with no stars, or on an undecided shot, and moves on', async () => {
    const { sheet } = await screen(view, reviewed(), 7)
    sheet.focus(7)

    await press('0')
    expect(sheet.focusedId).toBe(10)
    sheet.focus(3)
    await press('0')

    expect(fake.setDecision).not.toHaveBeenCalled()
    expect(sheet.shot(7)).toMatchObject({ decision: 'keep', rating: null })
    expect(sheet.shot(3)).toMatchObject({ decision: 'undecided', rating: null })
    expect(sheet.toast).toBeNull()
    expect(sheet.focusedId).toBe(4)
  })

  it('leaves the stars alone on P: a rated keeper stays rated', async () => {
    const { sheet } = await screen(view, reviewed(), 4)
    sheet.focus(4)

    await press('p')

    expect(fake.setDecision).not.toHaveBeenCalled()
    expect(sheet.shot(4)?.rating).toBe(3)
  })

  it('undoes a rating on Z: the shot is undecided again, its stars gone', async () => {
    const { sheet } = await screen(view, reviewed())
    fake.setDecision.mockResolvedValue(answer())
    await press('3')
    const restored: UndoResult = {
      roll: ROLL,
      action: '3f9c1a2b4d5e',
      restored: [
        {
          shot_id: 3,
          from: 'keep',
          to: 'undecided',
          from_rating: 3,
          to_rating: null,
          from_viewed: true,
          to_viewed: false,
        },
      ],
      counts: { shots: 8, kept: 2, not_kept: 6, not_viewed: 6, deleted: 0, videos: 2 },
      undoable: 2,
    }
    fake.undo.mockResolvedValue(restored)

    await press('z')

    expect(fake.undo).toHaveBeenCalledWith(ROLL)
    expect(sheet.shot(3)).toMatchObject({ decision: 'undecided', rating: null })
    expect(sheet.focusedId).toBe(3)
    expect(sheet.toast?.text).toBe('Undone. DEMO0003 has no mark again.')
  })

  it('brings the stars back on Z after a cleared keep', async () => {
    const { sheet } = await screen(view, reviewed(), 4)
    sheet.focus(4)
    fake.setDecision.mockResolvedValue(answer({ decision: 'undecided' }))
    await press('u')
    fake.undo.mockResolvedValue({
      roll: ROLL,
      action: '3f9c1a2b4d5e',
      restored: [
        {
          shot_id: 4,
          from: 'undecided',
          to: 'keep',
          from_rating: null,
          to_rating: 3,
          from_viewed: false,
          to_viewed: true,
        },
      ],
      counts: { shots: 8, kept: 2, not_kept: 6, not_viewed: 6, deleted: 0, videos: 2 },
      undoable: 2,
    } satisfies UndoResult)

    await press('z')

    expect(sheet.shot(4)).toMatchObject({ decision: 'keep', rating: 3 })
    expect(sheet.toast?.text).toBe('Undone. DEMO0004 is kept with 3 stars again.')
  })

  it('takes no rating on a closed roll, says why once, and still shows the stars', async () => {
    const { sheet } = await screen(view, closed(), 4)
    sheet.focus(4)

    for (const key of ['1', '3', '5', '0']) await press(key)

    expect(fake.setDecision).not.toHaveBeenCalled()
    expect(sheet.focusedId).toBe(4)
    expect(sheet.shot(4)?.rating).toBe(3)
    expect(sheet.toast?.text).toBe('Decisions on this roll can no longer change.')
    // The stars after Kept, and no control to change them.
    expect(document.querySelector('[role="radiogroup"]')).toBeNull()
    expect(document.body.textContent).not.toContain('Clear stars')
    if (view === 'sheet') expect(tileStars(4)).toBe('3 stars')
    else expect(document.querySelector('[data-part="state"] [data-part="stars"]')).not.toBeNull()
  })

  it('takes no rating between the two presses of Approve roll', async () => {
    const { sheet } = await screen(view, reviewed())
    sheet.beginApprove()

    await press('3')
    await press('0')

    expect(fake.setDecision).not.toHaveBeenCalled()
    expect(sheet.focusedId).toBe(3)
    expect(sheet.toast?.text).toBe(
      'Approve roll is waiting for its second press. Cancel it to change a decision.',
    )
  })

  it('leaves a digit pressed with ⌘, Ctrl or Alt to the browser', async () => {
    const { sheet } = await screen(view, reviewed())

    await press('3', { metaKey: true })
    await press('3', { ctrlKey: true })
    await press('3', { altKey: true })

    expect(fake.setDecision).not.toHaveBeenCalled()
    expect(sheet.focusedId).toBe(3)
  })

  it('acts once for a held star key', async () => {
    const { sheet } = await screen(view, reviewed())
    fake.setDecision.mockResolvedValue(answer())

    await press('3')
    await press('3', { repeat: true })
    await press('3', { repeat: true })

    expect(fake.setDecision).toHaveBeenCalledTimes(1)
    expect(sheet.focusedId).toBe(4)
  })
})

describe('a rating the server refuses', () => {
  it('shows the shot as the server has it, says the stars were not saved, and retries them', async () => {
    const { sheet } = await screen('sheet', reviewed())
    fake.setDecision.mockRejectedValueOnce(
      new ApiError(409, 'catalogue_busy', 'Another process holds the catalogue.', 'Try again.'),
    )

    await press('3')

    expect(sheet.shot(3)).toMatchObject({ decision: 'undecided', rating: null })
    expect(sheet.refusals).toHaveLength(1)
    expect(sheet.refusals[0]!.copy.failed).toBe('The stars for DEMO0003 weren’t saved.')
    expect(sheet.refusals[0]!.retryLabel).toBe('Retry stars')
    expect(document.querySelector('[data-shot-id="3"] [data-part="refused"]')?.textContent).toBe(
      'Stars weren’t saved',
    )

    fake.setDecision.mockResolvedValueOnce(answer())
    await sheet.retryRefusal(sheet.refusals[0]!.id)
    await flushPromises()

    expect(fake.setDecision).toHaveBeenLastCalledWith(ROLL, [3], 'keep', { rating: 3 })
    expect(sheet.shot(3)).toMatchObject({ decision: 'keep', rating: 3 })
    expect(sheet.refusals).toHaveLength(0)
  })
})

describe('the stars on a tile', () => {
  const tile = (overrides: Partial<Shot>) =>
    mount(ShotTile, { props: { shot: shot(22, overrides), ranked: 5, focused: false } })

  it('draws as many filled stars after Kept as the rating, in its state line', () => {
    const wrapper = tile({ decision: 'keep', rating: 3 })
    const stars = wrapper.find('[data-part="state"] [data-part="stars"]')

    expect(stars.attributes()).toMatchObject({ role: 'img', 'aria-label': '3 stars' })
    expect(stars.findAll('svg')).toHaveLength(3)
    expect(wrapper.find('[data-part="state"]').text()).toBe('Kept')
    expect(wrapper.find('article').attributes('aria-label')).toBe(
      'Shot 22, DEMO0022, kept, 3 stars, score 90, 1 of 5 in its group',
    )
  })

  it('says 1 star for one', () => {
    const stars = tile({ decision: 'keep', rating: 1 }).find('[data-part="stars"]')
    expect(stars.attributes('aria-label')).toBe('1 star')
    expect(stars.findAll('svg')).toHaveLength(1)
  })

  it('draws no star for a keeper with no stars, which looks as it always did', () => {
    const wrapper = tile({ decision: 'keep', rating: null })
    expect(wrapper.find('[data-part="stars"]').exists()).toBe(false)
    expect(wrapper.find('article').attributes('aria-label')).toBe(
      'Shot 22, DEMO0022, kept, score 90, 1 of 5 in its group',
    )
  })

  it('draws no star for an undecided shot, whatever the server sends', () => {
    expect(tile({ decision: 'undecided', rating: 4 }).find('[data-part="stars"]').exists()).toBe(
      false,
    )
  })

  it('draws a closed roll’s keeper with its stars', () => {
    const wrapper = tile({ decision: 'keep', outcome: 'kept', rating: 5 })
    expect(wrapper.find('[data-part="stars"]').findAll('svg')).toHaveLength(5)
  })
})

describe('the rating controls', () => {
  it('rates from the side panel’s stars, then loads the next shot', async () => {
    const { sheet } = await screen('shot', reviewed())
    fake.setDecision.mockResolvedValue(answer())
    const control = document.querySelector('#detail-stars')!

    expect(control.getAttribute('role')).toBe('radiogroup')
    expect(control.getAttribute('aria-label')).toBe('Stars for DEMO0003')
    const stars = [...control.querySelectorAll('[role="radio"]')]
    expect(stars.map((each) => each.getAttribute('aria-label'))).toEqual([
      '1 star',
      '2 stars',
      '3 stars',
      '4 stars',
      '5 stars',
    ])
    expect(stars.every((each) => each.getAttribute('aria-checked') === 'false')).toBe(true)
    ;(document.querySelector('#detail-stars-4') as HTMLButtonElement).click()
    await flushPromises()

    expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [3], 'keep', { rating: 4 })
    expect(sheet.focusedId).toBe(4)
  })

  it('marks the rating checked and lit, and switches Clear stars on only for a rated keeper', async () => {
    const { sheet } = await screen('shot', reviewed(), 4)
    const control = document.querySelector('#detail-stars')!
    const checked = control.querySelector('[aria-checked="true"]')
    const clear = () => document.querySelector('#detail-clear-stars') as HTMLButtonElement

    expect(checked?.getAttribute('aria-label')).toBe('3 stars')
    expect(control.querySelectorAll('[data-lit]')).toHaveLength(3)
    expect(clear().disabled).toBe(false)

    fake.setDecision.mockResolvedValue(answer())
    clear().click()
    await flushPromises()
    expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [4], 'keep', { rating: null })
    expect(sheet.focusedId).toBe(2)

    sheet.focus(7) // kept, no stars
    await flushPromises()
    expect(clear().disabled).toBe(true)
  })

  it('gives the phone a star row under the shot detail, each star a button that rates', async () => {
    const { sheet } = await screen('shot', reviewed())
    fake.setDecision.mockResolvedValue(answer())
    const row = document.querySelector('#phone-stars')!

    expect(row.closest('[data-part="phone-bar"]')).not.toBeNull()
    expect(row.getAttribute('role')).toBe('radiogroup')
    expect(row.querySelectorAll('[role="radio"]')).toHaveLength(5)
    ;(document.querySelector('#phone-stars-2') as HTMLButtonElement).click()
    await flushPromises()

    expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [3], 'keep', { rating: 2 })
    expect(sheet.focusedId).toBe(4)
  })

  it('changes nothing for a press on the star the shot already has, and moves on', async () => {
    const { sheet } = await screen('shot', reviewed(), 4)

    ;(document.querySelector('#phone-stars-3') as HTMLButtonElement).click()
    await flushPromises()

    expect(fake.setDecision).not.toHaveBeenCalled()
    expect(sheet.focusedId).toBe(2)
  })

  it('leaves the contact sheet’s phone bar without stars', async () => {
    await screen('sheet', reviewed())
    expect(document.querySelector('[data-part="phone-bar"]')).not.toBeNull()
    expect(document.querySelector('#phone-stars')).toBeNull()
  })

  it('lists 1 to 5 Rate in the shortcut bar while the roll takes decisions, and leaves 0 out', async () => {
    await screen('sheet', reviewed())
    const bar = [...document.querySelectorAll('footer')]
      .map((each) => each.textContent?.replace(/\s+/g, ''))
      .join(' ')
    expect(bar).toContain('1to5Rate')
    expect(bar).not.toContain('Clear stars')
  })

  it('gives the large view the stars, and the control, and leaves 0 out', async () => {
    const { sheet } = await screen('sheet', reviewed())
    sheet.focus(4)
    sheet.openLarge()
    await flushPromises()

    const bar = document.querySelector('[data-part="large-bar"]')!
    expect(
      bar.querySelector('[data-part="state"] [data-part="stars"]')?.getAttribute('aria-label'),
    ).toBe('3 stars')
    expect(bar.querySelector('#large-stars')?.getAttribute('role')).toBe('radiogroup')
    // The key works without a hint in the bar (mockup 261228-turn-and-auto, 1B).
    expect(bar.textContent).not.toContain('Clear stars')

    fake.setDecision.mockResolvedValue(answer())
    ;(bar.querySelector('#large-stars-5') as HTMLButtonElement).click()
    await flushPromises()
    expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [4], 'keep', { rating: 5 })
    expect(sheet.focusedId).toBe(2)
  })

  it('gives a closed roll’s large view the stars and no control', async () => {
    const { sheet } = await screen('sheet', closed())
    sheet.focus(4)
    sheet.openLarge()
    await flushPromises()

    const bar = document.querySelector('[data-part="large-bar"]')!
    expect(bar.querySelector('[data-part="stars"]')?.getAttribute('aria-label')).toBe('3 stars')
    expect(bar.querySelector('#large-stars')).toBeNull()
  })
})
