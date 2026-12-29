// The marks on the real screens (docs/frontend.md §6.4; contract of 2026-12-29, section 2 items 3 to 5):
// the same lists as `viewed.spec.ts`, by the keys and the buttons a reviewer presses, on the contact
// sheet, in the shot view and in the large view.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

import type { RollDetail, Shot, ShotFull } from '@/api/types'
import { readSheetLayout } from '@/composables/sheetLayout'
import { stateIs } from '@/lib/shot'
import { MARKS_PAUSE_MS } from '@/stores/viewed'
import { useSheetStore } from '@/stores/sheet'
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
  approve: vi.fn(),
}))
vi.mock('@/api/client', async (original) => {
  const real = await original<typeof import('@/api/client')>()
  // What these tests do not follow is never answered, so nothing here talks to a server.
  const silent = Object.fromEntries(
    Object.keys(real.api).map((name) => [name, () => new Promise(() => {})]),
  )
  return { ...real, api: { ...silent, ...fake } }
})

const ROLL = '2026-12-11_demo_01'
type Place = 'the sheet' | 'the shot view' | 'the large view'
const PLACES: Place[] = ['the sheet', 'the shot view', 'the large view']

let server: FakeServer
let sheet: ReturnType<typeof useSheetStore>
let wrapper: VueWrapper
let router: ReturnType<typeof createRouter>

const everyShot = (roll: RollDetail): Shot[] => [
  ...roll.groups.flatMap((group) => group.shots),
  ...roll.not_scored,
]

/** Opens the demo roll in one of the three places, with shot 3 in focus unless another is named. */
async function open(place: Place, detail = demoRoll(), id = 3): Promise<void> {
  server = new FakeServer(detail)
  for (const name of ['getRoll', 'setDecision', 'setViewed', 'undo', 'redo'] as const) {
    fake[name].mockImplementation(server[name] as never)
  }
  fake.getShot.mockImplementation(async (asked: number) => {
    const shot = everyShot(detail).find((each) => each.id === asked)!
    return {
      ...shot,
      roll: ROLL,
      make: 'DEMO',
      model: 'Demo One',
      files: [],
    } as unknown as ShotFull
  })
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'rolls', component: { template: '<div />' } },
      { path: '/rolls/:name', name: 'sheet', component: SheetView, props: true },
      { path: '/rolls/:name/shots/:id', name: 'shot', component: ShotView, props: true },
      { path: '/rolls/:name/shots/:id/edit', name: 'edit', component: { template: '<div />' } },
    ],
  })
  await router.push(place === 'the shot view' ? `/rolls/${ROLL}/shots/${id}` : `/rolls/${ROLL}`)
  wrapper = mount(RouterView, { global: { plugins: [router] }, attachTo: document.body })
  await flushPromises()
  sheet = useSheetStore()
  expect(sheet.status).toBe('ready')
  sheet.focus(id)
  if (place === 'the large view') await press('e')
  await flushPromises()
  expect(sheet.large).toBe(place === 'the large view')
  server.log.length = 0
}

async function press(key: string, init: KeyboardEventInit = {}): Promise<KeyboardEvent> {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init })
  ;(document.activeElement ?? document.body).dispatchEvent(event)
  await flushPromises()
  return event
}
async function click(selector: string): Promise<void> {
  document.querySelector<HTMLElement>(selector)!.click()
  await flushPromises()
}
const button = (words: RegExp): HTMLElement =>
  [...document.querySelectorAll<HTMLElement>('button')].find((each) =>
    words.test(each.getAttribute('aria-label') ?? each.textContent ?? ''),
  )!
const crosses = (): number[] =>
  sheet.all.filter((each) => stateIs(each) === 'rejected').map(({ id }) => id)
/** The word for the shot in focus where the reviewer is. */
const word = (): string =>
  (sheet.large
    ? document.querySelector('[data-part="large-id"] [data-part="state"]')
    : (document.querySelector('[aria-current="true"] [data-part="state"]') ??
      document.querySelector('[data-part="state"]'))
  )?.textContent?.trim() ?? ''
const settle = async (): Promise<void> => {
  await vi.advanceTimersByTimeAsync(MARKS_PAUSE_MS + 10)
  await flushPromises()
}

beforeEach(() => {
  vi.useFakeTimers()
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
  vi.useRealTimers()
  vi.clearAllMocks()
})

describe.each(PLACES)('in %s', (place) => {
  describe('these mark the shot that is left', () => {
    it.each([
      ['L', 'l'],
      ['→', 'ArrowRight'],
      ['X', 'x'],
      ['U', 'u'],
    ])('%s', async (_, key) => {
      await open(place)
      await press(key)
      expect(crosses()).toEqual([3])
      expect(sheet.focusedId).toBe(4)
      await settle()
      expect(server.log).toEqual(['viewed 3 true'])
    })
    it.each([
      ['H', 'h'],
      ['←', 'ArrowLeft'],
    ])('%s', async (_, key) => {
      await open(place, demoRoll(), 4)
      await press(key)
      expect(crosses()).toEqual([4])
      expect(sheet.focusedId).toBe(3)
    })
    it('a keep, seen once the keep is cleared', async () => {
      await open(place)
      await press('p')
      await press('h')
      expect(word()).toBe('Kept')
      await press('x')
      await press('h')
      expect(crosses()).toContain(3)
      expect(word()).toBe('Rejected')
    })
    it('a star, seen once the keep is cleared', async () => {
      await open(place)
      await press('4')
      expect(crosses()).toEqual([])
      await press('h')
      await press('u')
      expect(crosses()).toContain(3)
    })
  })

  describe('these mark nothing', () => {
    it('getting focus alone', async () => {
      await open(place)
      expect(word()).toBe('Not viewed')
      await press('l')
      expect(sheet.focusedId).toBe(4)
      expect(word()).toBe('Not viewed')
    })
    it.each([
      ['L', 'l', 3, [3], 2],
      ['→', 'ArrowRight', 3, [3], 2],
      ['H', 'h', 2, [2], 3],
      ['←', 'ArrowLeft', 2, [2], 3],
    ])('a held %s, but for the shot it starts from', async (_, key, from, marked, to) => {
      await open(place, demoRoll(), from)
      await press(key)
      await press(key, { repeat: true })
      expect(sheet.focusedId).toBe(to)
      expect(crosses()).toEqual(marked)
      await settle()
      expect(server.log).toEqual([`viewed ${from} true`])
      // The shot it stopped at was seen: the next press leaves it.
      await press(key === 'l' || key === 'ArrowRight' ? 'l' : 'x')
      expect(crosses()).toContain(to)
      expect(crosses()).not.toContain(4)
    })
    it('moving on from a kept shot', async () => {
      const roll = demoRoll()
      everyShot(roll).find((each) => each.id === 3)!.decision = 'keep'
      await open(place, roll)
      await press('l')
      expect(crosses()).toEqual([])
      await settle()
      expect(server.log).toEqual([])
    })
    it('undo and redo', async () => {
      await open(place)
      await press('p')
      await press('z')
      expect(crosses()).toEqual([])
      expect(sheet.focusedId).toBe(3)
      expect(word()).toBe('Not viewed')
      await press('Z', { shiftKey: true })
      expect(crosses()).toEqual([])
      await settle()
      expect(server.log).toEqual(['keep 3', 'undo', 'redo'])
    })
    it('opening and leaving the large view, and leaving the roll', async () => {
      await open(place)
      await press('e')
      await press('e')
      await router.push('/')
      await settle()
      expect(crosses()).toEqual([])
      expect(server.log).toEqual([])
    })
    it('a roll past review', async () => {
      const roll = demoRoll()
      roll.roll.state = 'approved'
      roll.roll.reviewable = false
      for (const each of everyShot(roll)) each.outcome = 'kept'
      await open(place, roll)
      for (const key of ['l', 'x', 'h', 'p', 'u']) await press(key)
      expect(crosses()).toEqual([])
      await settle()
      expect(server.log).toEqual([])
    })
    it('a key pressed in a field, or with ⌘ or Ctrl', async () => {
      await open(place)
      const field = document.createElement('input')
      ;(document.querySelector('[data-part="large-view"]') ?? document.body).append(field)
      field.focus()
      for (const key of ['l', 'x', 'u', 'f', 'v', '-', '=', '+']) await press(key)
      field.remove()
      for (const key of ['-', '=', '+', 'f', 'v', 'x', 'l']) {
        expect((await press(key, { metaKey: true })).defaultPrevented, `⌘${key}`).toBe(false)
        expect((await press(key, { ctrlKey: true })).defaultPrevented, `⌃${key}`).toBe(false)
      }
      expect(crosses()).toEqual([])
      expect(sheet.keptOnly).toBe(false)
      expect(localStorage).toHaveLength(0)
    })
  })

  describe('undo', () => {
    it('of X takes back the cross that X drew, and says so', async () => {
      await open(place)
      await press('x')
      expect(crosses()).toEqual([3])
      await press('z')
      expect(crosses()).toEqual([])
      expect(sheet.focusedId).toBe(3)
      expect(word()).toBe('Not viewed')
      expect(document.body.textContent).toContain('Back to DEMO0003. It has no mark again.')
      await settle()
      expect(server.viewed(3)).toBe(false)
    })
    it('of X leaves a cross that was there', async () => {
      const roll = demoRoll()
      everyShot(roll).find((each) => each.id === 3)!.viewed = true
      await open(place, roll)
      expect(word()).toBe('Rejected')
      await press('x')
      await press('z')
      expect(crosses()).toEqual([3])
      expect(document.body.textContent).toContain('Back to DEMO0003. It was rejected already.')
    })
    it('of a keep gives back a cross that was there', async () => {
      const roll = demoRoll()
      everyShot(roll).find((each) => each.id === 3)!.viewed = true
      await open(place, roll)
      await press('p')
      expect(crosses()).toEqual([])
      await press('z')
      expect(crosses()).toEqual([3])
      expect(document.body.textContent).toContain('Undone. DEMO0003 is rejected again.')
    })
    it('passes over the cross of moving on, which is no action', async () => {
      await open(place)
      await press('p') // keeps 3
      await press('l') // moves on from 4
      await press('z')
      expect(crosses()).toEqual([4])
      expect(sheet.shot(3)!.decision).toBe('undecided')
      await settle()
      expect(server.log).toEqual(['keep 3', 'viewed 4 true', 'undo'])
    })
  })
})

describe('by a click or a button', () => {
  it('a click on another photo of the sheet marks the one that is left', async () => {
    await open('the sheet')
    const tile = document.querySelector<HTMLElement>('[data-shot-id="7"]')!
    tile.click()
    await flushPromises()
    expect(sheet.focusedId).toBe(7)
    expect(crosses()).toEqual([3])
  })
  it('a click on the photo in focus opens it, and marks nothing', async () => {
    await open('the sheet')
    document.querySelector<HTMLElement>('[data-shot-id="3"]')!.click()
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('shot')
    expect(crosses()).toEqual([])
  })
  it('the large view’s next, previous and Reject buttons', async () => {
    await open('the large view')
    await click('#large-next')
    expect(crosses()).toEqual([3])
    await click('#large-previous')
    expect(crosses()).toEqual([3, 4])
    sheet.focus(7)
    await flushPromises()
    await click('#large-reject')
    expect(crosses()).toEqual([3, 4, 7])
  })
  it('the shot view’s next and previous buttons', async () => {
    await open('the shot view')
    button(/^Next shot/).click()
    await flushPromises()
    expect(crosses()).toEqual([3])
    button(/^Previous shot/).click()
    await flushPromises()
    expect(crosses()).toEqual([3, 4])
  })
})

describe('on the sheet', () => {
  it('draws the cross in red with its word, and nothing on a photo nobody viewed', async () => {
    await open('the sheet')
    await press('l')
    const tile = (id: number) =>
      document.querySelector(`[data-shot-id="${id}"]`)!.closest('article')!
    expect(tile(3).querySelectorAll('svg.pencil[data-state="reject"]')).toHaveLength(1)
    expect(tile(3).querySelector('[data-part="state"]')!.textContent).toBe('Rejected')
    expect(tile(4).querySelector('svg.pencil')).toBeNull()
    expect(tile(4).querySelector('[data-part="state"]')!.textContent).toBe('Not viewed')
    expect(document.querySelectorAll('svg.pencil[data-state="reject"]')).toHaveLength(1)
  })
  it('keeps the photo itself clean in the shot view and in the large view', async () => {
    const roll = demoRoll()
    everyShot(roll).find((each) => each.id === 3)!.viewed = true
    await open('the shot view', roll)
    expect(document.querySelector('svg.pencil')).toBeNull()
    await press('e')
    expect(document.querySelector('[data-part="large-view"] svg.pencil')).toBeNull()
    expect(document.querySelector('[data-part="large-view"] [data-mark]')).toBeNull()
  })
  it('the photo size, the rows, Kept only and "Show shot" mark nothing', async () => {
    await open('the sheet')
    for (const key of ['-', '-', '=', '+', 'v', 'v', 'f', 'f']) await press(key)
    for (const id of ['photos-larger', 'photos-smaller', 'group-rows', 'kept-only', 'kept-only']) {
      await click(`#${id}`)
    }
    expect(sheet.keptOnly).toBe(false)
    expect(crosses()).toEqual([])
    await settle()
    expect(server.log).toEqual([])
  })
  it('no press between the two of Approve roll marks anything', async () => {
    await open('the sheet')
    sheet.focus(4)
    sheet.beginApprove()
    await flushPromises()
    for (const key of ['l', 'x', 'h', 'u', 'j', 'k', 'p']) await press(key)
    document.querySelector<HTMLElement>('[data-shot-id="7"]')!.click()
    await flushPromises()
    expect(crosses()).toEqual([])
    expect(document.querySelector<HTMLButtonElement>('#kept-only')!.disabled).toBe(true)
    await press('f')
    expect(sheet.keptOnly).toBe(false)
    await press('Escape')
    expect(sheet.approval.step).toBe('idle')
    await settle()
    expect(server.log).toEqual([])
  })
})

describe('the keys for how the sheet shows', () => {
  const KEYS = ['f', 'v', '-', '=', '+', 'j', 'k']
  it('work on the sheet, one press each', async () => {
    await open('the sheet')
    for (const key of ['=', '+', '-', 'v']) {
      expect((await press(key)).defaultPrevented, key).toBe(true)
    }
    expect(localStorage.getItem('image-roll-photo-size')).toBe('270')
    expect(localStorage.getItem('image-roll-group-rows')).toBe('off')
  })
  it.each(['the shot view', 'the large view'] as const)('do nothing in %s', async (place) => {
    await open(place)
    for (const key of KEYS) await press(key)
    expect(localStorage).toHaveLength(0)
    expect(sheet.keptOnly).toBe(false)
    expect(sheet.focusedId).toBe(3)
    expect(crosses()).toEqual([])
  })
})

describe('Kept only', () => {
  /** Shots 4, 7 and 11 are kept. */
  const kept = (): RollDetail => {
    const roll = demoRoll()
    for (const each of everyShot(roll)) {
      if ([4, 7, 11].includes(each.id)) each.decision = 'keep'
    }
    return roll
  }
  /** The style sheet hides the rest, which jsdom doesn't read: e2e/how-it-shows.spec.ts looks. */
  const showing = (): number[] => {
    const only = document.querySelector('.sheet-grid')!.getAttribute('data-layout') === 'kept'
    const tiles = document.querySelectorAll(
      only ? '[data-shot-id][data-mark="keep"]' : '[data-shot-id]',
    )
    return [...tiles].map((each) => Number(each.getAttribute('data-shot-id')))
  }
  const line = (): string =>
    document.querySelector('[data-part="showing"]')?.textContent?.trim() ?? ''

  it('F shows the kept photos alone, and says how many', async () => {
    await open('the sheet', kept(), 7)
    await press('f')
    expect(showing()).toEqual([4, 7, 11])
    expect(line()).toBe('Showing the 3 photos you kept.')
    expect(document.querySelector<HTMLButtonElement>('#group-rows')!.disabled).toBe(true)
    await press('v')
    expect(localStorage.getItem('image-roll-group-rows')).toBeNull()
    await press('f')
    expect(showing()).toHaveLength(8)
  })
  it('X takes the photo out, focus goes to the next, and Undo brings it back with focus', async () => {
    await open('the sheet', kept(), 7)
    await press('f')
    await press('x')
    expect(showing()).toEqual([4, 11])
    expect(sheet.focusedId).toBe(11)
    expect(line()).toBe('Showing the 2 photos you kept.')
    await press('z')
    expect(showing()).toEqual([4, 7, 11])
    expect(sheet.focusedId).toBe(7)
    await press('x')
    await press('f')
    // The whole sheet has its cross again.
    expect(crosses()).toEqual([7])
  })
  it.each(['the shot view', 'the large view'] as const)(
    'H and L walk only the kept photos in %s',
    async (place) => {
      await open('the sheet', kept(), 4)
      await press('f')
      if (place === 'the large view') await press('e')
      else await router.push(`/rolls/${ROLL}/shots/4`)
      await flushPromises()
      await press('l')
      expect(sheet.focusedId).toBe(7)
      await press('l')
      expect(sheet.focusedId).toBe(11)
      await press('l')
      expect(sheet.focusedId).toBe(11)
      await press('x')
      expect(sheet.focusedId).toBe(7)
      expect(sheet.keptOnly).toBe(true)
      expect(crosses()).toEqual([11])
    },
  )
  it('says so when none is left, with the way back', async () => {
    const roll = demoRoll()
    everyShot(roll).find((each) => each.id === 7)!.decision = 'keep'
    await open('the sheet', roll, 7)
    await press('f')
    await press('x')
    expect(document.querySelector('[data-part="none-kept"]')!.textContent).toContain(
      'You haven’t kept a photo yet.',
    )
    await click('#show-all-photos')
    expect(sheet.keptOnly).toBe(false)
    expect(sheet.focused).not.toBeNull()
  })
})
