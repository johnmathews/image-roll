// The suggested photo (docs/frontend.md §5.2; brand-design.md calls 193 to 195): a blue border until the shot is
// kept or rejected, then the small tag alone, and neither on a photo that is alone in its group.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

import type { RollDetail, Shot, ShotFull } from '@/api/types'
import { readSheetLayout } from '@/composables/sheetLayout'
import { useSheetStore } from '@/stores/sheet'
import { useTuningStore } from '@/stores/tuning'
import SheetView from '@/views/SheetView.vue'
import ShotView from '@/views/ShotView.vue'

import { FakeServer } from './fakeServer'
import { demoRoll } from './fixtures'

const fake = vi.hoisted(() => ({
  listRolls: vi.fn(),
  getRoll: vi.fn(),
  getShot: vi.fn(),
  getOverlay: vi.fn(),
  setDecision: vi.fn(),
  setViewed: vi.fn(),
  undo: vi.fn(),
  redo: vi.fn(),
}))
vi.mock('@/api/client', async (original) => {
  const real = await original<typeof import('@/api/client')>()
  const silent = Object.fromEntries(
    Object.keys(real.api).map((name) => [name, () => new Promise(() => {})]),
  )
  return { ...real, api: { ...silent, ...fake } }
})

const ROLL = '2026-12-11_demo_01'
let sheet: ReturnType<typeof useSheetStore>
let wrapper: VueWrapper

type Analysis = NonNullable<Shot['analysis']>
const suggest = (shot: Shot, suggestion: Analysis['suggestion']): void => {
  shot.analysis = { ...shot.analysis!, suggestion }
}
/** The demo roll with 3 suggested of its three, 7 alone in its group, and 10 suggested of its two. */
function roll(change: (shots: Map<number, Shot>) => void = () => {}): RollDetail {
  const detail = demoRoll()
  const shots = new Map(detail.groups.flatMap((each) => each.shots).map((each) => [each.id, each]))
  for (const id of [3, 7, 10]) suggest(shots.get(id)!, 'pick')
  detail.groups.forEach((each) => (each.pick_shot_id = each.shots[0]!.id))
  change(shots)
  return detail
}

async function open(detail = roll(), path = `/rolls/${ROLL}`): Promise<void> {
  const server = new FakeServer(detail)
  for (const name of ['getRoll', 'setDecision', 'setViewed', 'undo', 'redo'] as const) {
    fake[name].mockImplementation(server[name] as never)
  }
  fake.getShot.mockImplementation(async (id: number) => {
    const shot = detail.groups.flatMap((each) => each.shots).find((each) => each.id === id)!
    return {
      ...shot,
      roll: ROLL,
      make: 'DEMO',
      model: 'Demo One',
      files: [],
    } as unknown as ShotFull
  })
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'rolls', component: { template: '<div />' } },
      { path: '/rolls/:name', name: 'sheet', component: SheetView, props: true },
      { path: '/rolls/:name/shots/:id', name: 'shot', component: ShotView, props: true },
      { path: '/rolls/:name/shots/:id/edit', name: 'edit', component: { template: '<div />' } },
    ],
  })
  await router.push(path)
  wrapper = mount(RouterView, { global: { plugins: [router] }, attachTo: document.body })
  await flushPromises()
  sheet = useSheetStore()
  expect(sheet.status).toBe('ready')
}
async function press(key: string): Promise<void> {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true })
  ;(document.activeElement ?? document.body).dispatchEvent(event)
  await flushPromises()
}
const tile = (id: number): HTMLElement => document.querySelector(`[data-shot-id="${id}"]`)!
const BORDER = '[data-part="suggested-border"]'
/** The shots with the blue border, by id. */
const bordered = (): number[] =>
  [...document.querySelectorAll(BORDER)].map((each) =>
    Number(each.closest('[data-shot-id]')!.getAttribute('data-shot-id')),
  )
/** How the tag at the top left of a shot's photo reads and looks: "Suggested on blue". */
function tagOf(id: number): string | null {
  const tag = [...tile(id).querySelectorAll('[data-part="tag"]')].find((each) =>
    each.textContent!.trim().startsWith('Suggested'),
  )
  if (!tag) return null
  const on = ['suggested', 'ink', 'canvas'].find((each) => tag.classList.contains(`bg-${each}`))
  return `${tag.textContent!.trim()} on ${on}`
}

beforeEach(() => {
  setActivePinia(createPinia())
  fake.listRolls.mockResolvedValue([])
  fake.getOverlay.mockResolvedValue(null)
  Element.prototype.scrollIntoView = vi.fn()
  localStorage.clear()
  readSheetLayout()
})
afterEach(() => {
  wrapper.unmount()
  document.body.innerHTML = ''
})

describe('the border of a suggested photo', () => {
  it('shows on a photo that is not viewed, with its tag in the same colour', async () => {
    await open()
    expect(bordered()).toEqual([3, 10])
    expect(tagOf(3)).toBe('Suggested on suggested')
    expect(tagOf(4)).toBeNull()
    // Rounded as the focus ring is, and the photo with it, so that no corner sticks out.
    const border = tile(3).querySelector(BORDER)!
    expect(border.classList).toContain('rounded-lg')
    expect(border.getAttribute('aria-hidden')).toBe('true')
    expect(border.classList).toContain('pointer-events-none')
    expect(tile(3).querySelector('.overflow-hidden')!.classList).toContain('rounded-lg')
    expect(tile(4).querySelector('.overflow-hidden')!.classList).toContain('rounded-xs')
  })

  it('stays with focus alone, goes once focus moves on, and an undo of X brings it back', async () => {
    await open()
    sheet.focus(3)
    await flushPromises()
    expect(bordered()).toContain(3)
    await press('l')
    expect(bordered()).toEqual([10])
    expect(tagOf(3)).toBe('Suggested on ink')
    expect(tile(3).querySelector('svg.pencil[data-state="reject"]')).not.toBeNull()

    sheet.focus(10)
    await flushPromises()
    await press('x')
    expect(bordered()).toEqual([])
    await sheet.undo()
    await flushPromises()
    expect(bordered()).toEqual([10])
    expect(tagOf(10)).toBe('Suggested on suggested')
  })

  it('goes with P, and the undo that takes the mark away brings it back', async () => {
    await open()
    sheet.focus(3)
    await press('p')
    expect(bordered()).toEqual([10])
    expect(tagOf(3)).toBe('Suggested on ink')
    await sheet.undo()
    await flushPromises()
    expect(bordered()).toEqual([3, 10])
  })

  it('shows on nothing past the review, and on nothing in Kept only', async () => {
    const past = roll((shots) => shots.forEach((each) => (each.outcome = 'not_kept')))
    past.roll = { ...past.roll, state: 'approved', reviewable: false }
    await open(past)
    expect(bordered()).toEqual([])
    expect(tagOf(3)).toBe('Suggested on ink')
    wrapper.unmount()

    setActivePinia(createPinia())
    await open(roll((shots) => Object.assign(shots.get(3)!, { decision: 'keep', viewed: true })))
    await press('f')
    expect(tile(3).querySelector(BORDER)).toBeNull()
  })

  it('follows a slider’s preview with the tag', async () => {
    await open()
    const tuning = useTuningStore()
    const weights = { weights: { sharpness: 0 }, blur_floor: 1 }
    const moved = roll((shots) => {
      suggest(shots.get(3)!, 'none')
      suggest(shots.get(4)!, 'pick')
    })
    tuning.open = true
    await flushPromises()
    tuning.preview = {
      values: weights,
      roll: ROLL,
      result: { ...moved, roll: moved.roll, tuning: weights, saved: false },
    } as never
    await flushPromises()
    expect(bordered()).toEqual([4, 10])
    expect([tagOf(3), tagOf(4)]).toEqual([null, 'Suggested on suggested'])
    tuning.preview = null
    await flushPromises()
    expect(bordered()).toEqual([3, 10])
  })
})

describe('a photo alone in its group', () => {
  it('has no tag, no border and no word on the sheet', async () => {
    await open()
    expect(tagOf(7)).toBeNull()
    expect(tile(7).querySelector(BORDER)).toBeNull()
    expect(tile(7).getAttribute('aria-label')).not.toContain('uggested')
    expect(tile(3).getAttribute('aria-label')).toContain('suggested')
  })
  it('keeps "Suggested skip"', async () => {
    await open(roll((shots) => suggest(shots.get(7)!, 'skip')))
    expect(tagOf(7)).toBe('Suggested skip on canvas')
  })
  it('has no tag in the shot view, nor in the large view', async () => {
    await open(roll(), `/rolls/${ROLL}/shots/7`)
    expect(document.body.textContent).toContain('DEMO0007')
    expect(document.body.textContent).not.toContain('Suggested')
    await press('e')
    expect(sheet.large).toBe(true)
    expect(document.body.textContent).not.toContain('Suggested')
  })
  it('of a group of more, the shot view has the tag', async () => {
    await open(roll(), `/rolls/${ROLL}/shots/3`)
    expect(document.body.textContent).toContain('Suggested')
  })
  it('is about the group: a shot that "Show discarded" leaves by itself keeps its tag', async () => {
    const kept = { decision: 'keep', viewed: true } as const
    await open(roll((shots) => [2, 4].forEach((id) => Object.assign(shots.get(id)!, kept))))
    sheet.approval.step = 'confirming'
    sheet.approval.showing = 'notKept'
    await flushPromises()
    expect(tile(4)).toBeNull()
    expect(tagOf(3)).toBe('Suggested on suggested')
  })
})
