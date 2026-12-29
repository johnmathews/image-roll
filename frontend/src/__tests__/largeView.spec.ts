// W2 (mockup 261213-keyboard-review-flow, 2A): E shows the focused shot over the whole window,
// P and U there decide and show the next shot still large, E or Esc goes back with the shot on
// screen focused, and ⇧E is Edit. These tests mount the real screens.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import { ApiError } from '@/api/client'
import type { DecisionResult, RollDetail, Shot, ShotFull } from '@/api/types'
import { useSheetStore } from '@/stores/sheet'
import SheetView from '@/views/SheetView.vue'
import ShotView from '@/views/ShotView.vue'

import { demoRoll } from './fixtures'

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

const accepted = (): DecisionResult => ({
  roll: ROLL,
  action: '3f9c1a2b4d5e',
  decision: 'keep',
  changed: [],
  unchanged: [],
  counts: { shots: 8, kept: 1, not_kept: 7, not_viewed: 7, deleted: 0, videos: 2 },
  undoable: 1,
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

async function screen(view: 'sheet' | 'shot', roll: RollDetail = demoRoll(), shotId = 3) {
  fake.getRoll.mockImplementation(async () => JSON.parse(JSON.stringify(roll)) as RollDetail)
  fake.getShot.mockImplementation(async (id: number) =>
    full(everyShot(roll).find((each) => each.id === id)!),
  )
  fake.setDecision.mockResolvedValue(accepted())
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/rolls', name: 'rolls', component: Blank },
      { path: '/rolls/:name', name: 'sheet', component: Blank },
      { path: '/rolls/:name/shots/:id', name: 'shot', component: Blank },
      { path: '/rolls/:name/shots/:id/edit', name: 'edit', component: Blank },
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
  return { wrapper, sheet, router }
}

async function press(key: string, init: KeyboardEventInit = {}): Promise<KeyboardEvent> {
  const target = document.activeElement ?? document.body
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init })
  target.dispatchEvent(event)
  await flushPromises()
  return event
}

const dialog = (): HTMLElement | null => document.querySelector('[data-part="large-view"]')
const bar = (): HTMLElement => document.querySelector<HTMLElement>('[data-part="large-bar"]')!
const button = (id: string): HTMLButtonElement =>
  document.querySelector<HTMLButtonElement>(`#${id}`)!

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

describe.each(['sheet', 'shot'] as const)('the large view from the %s screen', (view) => {
  it('opens on E, as a modal dialog named by the file name, with the shot in words in its bar', async () => {
    await screen(view)
    expect(dialog()).toBeNull()

    await press('e')

    const large = dialog()!
    expect(large.getAttribute('role')).toBe('dialog')
    const title = document.getElementById(large.getAttribute('aria-labelledby')!)!
    expect(title.textContent).toBe('DEMO0003, full screen')
    expect(bar().textContent).toContain('3DEMO0003')
    expect(bar().textContent).toContain('Not viewed')
    expect(bar().textContent).toContain('Group 1 · 1 of 3')
    expect(large.contains(document.activeElement)).toBe(true)
    expect(large.querySelector('img')?.getAttribute('src')).toBe(
      '/api/shots/3/preview?size=preview',
    )
  })

  it('keeps on P and shows the next shot, still large, with the toast naming the kept shot', async () => {
    const { sheet } = await screen(view)
    await press('e')

    await press('p')

    expect(sheet.shot(3)?.decision).toBe('keep')
    expect(sheet.focusedId).toBe(4)
    expect(sheet.large).toBe(true)
    expect(bar().textContent).toContain('DEMO0004')
    expect(dialog()!.textContent).toContain('Kept DEMO0003.')
  })

  it('moves on L and H without deciding, and the live description follows', async () => {
    const { sheet } = await screen(view)
    await press('e')
    const described = document.getElementById(dialog()!.getAttribute('aria-describedby')!)!
    expect(described.getAttribute('aria-live')).toBe('polite')

    await press('l')
    await press('l')
    await press('h')

    expect(sheet.focusedId).toBe(4)
    expect(described.textContent).toContain('DEMO0004')
    expect(fake.setDecision).not.toHaveBeenCalled()
  })

  it('does nothing on J and K, as on ↓ and ↑: the large view has no rows (call 87)', async () => {
    const { sheet } = await screen(view)
    await press('e')

    for (const key of ['j', 'k', 'ArrowDown', 'ArrowUp']) {
      expect(await press(key), key).toHaveProperty('defaultPrevented', false)
      expect(sheet.focusedId, key).toBe(3)
    }
    expect(sheet.large).toBe(true)
  })

  it('goes back on Esc, and on E, with the shot on screen focused', async () => {
    const { sheet } = await screen(view)
    await press('e')
    await press('l')
    await press('Escape')
    expect(dialog()).toBeNull()
    expect(sheet.large).toBe(false)
    expect(sheet.focusedId).toBe(4)

    await press('e')
    expect(dialog()).not.toBeNull()
    await press('e')
    expect(dialog()).toBeNull()
  })

  it('takes Esc for itself: the screen under it does not also act on it', async () => {
    const { router } = await screen(view)
    const before = router.currentRoute.value.name
    await press('e')
    await press('Escape')
    expect(router.currentRoute.value.name).toBe(before)
  })

  it('puts the bar’s keys on buttons for the mouse', async () => {
    const { sheet } = await screen(view)
    await press('e')

    button('large-next').click()
    await flushPromises()
    expect(sheet.focusedId).toBe(4)
    button('large-previous').click()
    await flushPromises()
    expect(sheet.focusedId).toBe(3)
    button('large-keep').click()
    await flushPromises()
    expect(sheet.shot(3)?.decision).toBe('keep')
    expect(sheet.focusedId).toBe(4)
    button('large-back').click()
    await flushPromises()
    expect(dialog()).toBeNull()
  })

  it('goes back on a click on the photo', async () => {
    await screen(view)
    await press('e')
    document.querySelector<HTMLElement>('[data-part="large-photo"]')!.click()
    await flushPromises()
    expect(dialog()).toBeNull()
  })

  it('opens the Edit view on ⇧E, from full screen and from its own button too', async () => {
    const { sheet, router } = await screen(view)
    const id = sheet.focusedId
    await press('e')
    expect(button('large-edit').textContent).toMatch(/Edit$/)
    await press('E', { shiftKey: true })
    expect(router.currentRoute.value).toMatchObject({ name: 'edit', params: { id: String(id) } })
    expect(sheet.order.every((shot) => shot.decision === 'undecided')).toBe(true)
  })

  it('drops Keep and Clear from its bar on a roll past review', async () => {
    await screen(
      view,
      demoRoll({ state: 'approved', reviewable: false, upload: { status: 'ready', reason: null } }),
    )
    await press('e')
    expect(document.querySelector('#large-keep')).toBeNull()
    expect(document.querySelector('#large-reject')).toBeNull()
    expect(document.querySelector('#large-next')).not.toBeNull()
  })

  it('shows a video’s poster', async () => {
    const roll = demoRoll()
    roll.not_scored[0]!.preview_url = '/api/shots/18/preview?size=preview'
    const { sheet } = await screen(view, roll, 18)
    sheet.focus(18)
    await flushPromises()
    await press('e')
    expect(dialog()!.querySelector('img')?.getAttribute('src')).toBe(
      '/api/shots/18/preview?size=preview',
    )
    expect(dialog()!.querySelector('[data-part="play"]')).not.toBeNull()
    expect(bar().textContent).toContain('Videos · 1 of 2')
  })
})

describe.each(['sheet', 'shot'] as const)(
  'the large view over the %s screen, beyond the mockup',
  (view) => {
    it('presses a bar button once for a held ⏎: the repeats are dropped', async () => {
      await screen(view)
      await press('e')
      for (const id of [
        'large-next',
        'large-previous',
        'large-keep',
        'large-reject',
        'large-back',
      ]) {
        button(id).focus()
        expect(await press('Enter'), id).toHaveProperty('defaultPrevented', false)
        expect(await press('Enter', { repeat: true }), id).toHaveProperty('defaultPrevented', true)
      }
    })

    it('names L and H by the key each shows, then what it does', async () => {
      await screen(view)
      await press('e')
      expect(button('large-next').getAttribute('aria-label')).toBe('L Next shot')
      expect(button('large-previous').getAttribute('aria-label')).toBe('H Previous shot')
      expect(button('large-next').textContent).toBe('L')
      expect(button('large-previous').textContent).toBe('H')
    })

    it('says a refused decision inside itself, once on the page, and the screen says it after', async () => {
      const { sheet } = await screen(view)
      fake.setDecision.mockRejectedValue(
        new ApiError(503, 'catalogue_busy', 'Another process holds the catalogue.', 'Try again.'),
      )
      await press('e')
      await press('p')

      expect(sheet.focusedId).toBe(4)
      const alerts = dialog()!.querySelectorAll('[role="alert"][data-part="error"]')
      expect(alerts).toHaveLength(1)
      const said = alerts[0]!.textContent
      expect(said).toContain('The keep for DEMO0003 wasn’t saved.')
      expect(said).toContain('DEMO0003 isn’t kept.')
      expect(document.querySelectorAll('[data-part="error"]')).toHaveLength(1)

      await press('Escape')
      const after = document.querySelectorAll('[data-part="error"]')
      expect(after).toHaveLength(1)
      expect(after[0]!.textContent).toBe(said)
    })

    it('shows the refused shot, still large, on Show shot', async () => {
      const { sheet } = await screen(view)
      fake.setDecision.mockRejectedValue(new ApiError(503, 'catalogue_busy', 'Busy.'))
      await press('e')
      await press('p')
      dialog()!.querySelector<HTMLButtonElement>('[data-action="show"]')!.click()
      await flushPromises()
      expect(sheet.focusedId).toBe(3)
      expect(sheet.large).toBe(true)
    })

    it('keeps one toast: it moves into the view and back, the same element', async () => {
      await screen(view)
      await press('p')
      const shown = document.querySelector('[data-part="toast"]')!
      expect(shown.textContent).toContain('Kept DEMO0003.')

      await press('e')
      expect(dialog()!.contains(shown)).toBe(true)
      expect(document.querySelectorAll('[data-part="toast"]')).toHaveLength(1)

      await press('Escape')
      expect(dialog()).toBeNull()
      expect(shown.isConnected).toBe(true)
      expect(document.querySelector('[data-part="toast"]')).toBe(shown)
    })

    it('leaves focus where a command put it when it closes', async () => {
      const { sheet } = await screen(view)
      await press('e')
      const elsewhere = document.createElement('button')
      document.body.append(elsewhere)

      sheet.closeLarge()
      await flushPromises()
      elsewhere.focus()
      await new Promise((resolve) => setTimeout(resolve, 20))

      expect(document.activeElement).toBe(elsewhere)
    })

    it('pin: puts focus back on the shot when it closes and nothing else took focus', async () => {
      await screen(view)
      await press('e')
      await press('Escape')
      await new Promise((resolve) => setTimeout(resolve, 20))
      const home = document.activeElement as HTMLElement
      expect(home.matches('[data-shot-id], [data-focus-home]')).toBe(true)
    })
  },
)

describe('a photo that can’t be shown with its edits', () => {
  it('says so on the tile and in the bar, with why in the bar and in the tile’s spoken name', async () => {
    const roll = demoRoll()
    const [first, second] = everyShot(roll)
    const picture = { thumb_url: '/t', preview_url: '/p' }
    const message = `${first!.name} is shown without its edit: its preset doesn't fit it any more.`
    const problem = { code: 'preset_missing' as const, message, hint: 'Choose another preset.' }
    Object.assign(first!, { edited: true, edited_pictures: { ...picture, problem } })
    Object.assign(second!, { edited: true, edited_pictures: { ...picture, problem: null } })
    const { sheet } = await screen('sheet', roll)
    const tile = document.querySelector(`[data-shot-id="${first!.id}"]`)!
    expect(tile.getAttribute('aria-label')).toMatch(/, edit not shown, .*\. DEMO.* any more\.$/)
    const tag = (id: number) =>
      document.querySelector(`[data-shot-id="${id}"] [data-tag="edited"]`)?.textContent?.trim()
    expect(tag(first!.id)).toBe('Edit not shown')
    expect(tag(second!.id)).toBe('Edited')

    sheet.focus(first!.id)
    sheet.openLarge()
    await flushPromises()
    const word = () => bar().querySelector('[data-part="edited"]')!.textContent
    expect(word()).toBe('Edit not shown')
    const said = bar().querySelector('[data-part="edit-problem"]')!
    expect([...said.querySelectorAll('p')].map((each) => each.textContent)).toEqual([
      message,
      'Choose another preset.',
    ])
    expect(said.closest('[role="status"]')).not.toBeNull()

    sheet.focus(second!.id)
    await flushPromises()
    expect(bar().querySelector('[data-part="edit-problem"]')).toBeNull()
    expect(word()).toBe('Edited')
  })

  it('says "Edited" where no photo is shown at all, so that Retry preview has its room', async () => {
    const roll = demoRoll()
    const first = everyShot(roll)[0]!
    const problem = { code: 'raw_not_ready' as const, message: 'Not ready.', hint: '' }
    Object.assign(first, {
      edited: true,
      edited_pictures: { thumb_url: '/t', preview_url: '/p', problem },
    })
    await screen('sheet', roll)
    const tile = document.querySelector(`[data-shot-id="${first.id}"]`)!
    const tag = () => tile.querySelector('[data-tag="edited"]')!.textContent!.trim()
    expect(tag()).toBe('Edit not shown')
    tile.querySelector('img')!.dispatchEvent(new Event('error'))
    await flushPromises()
    // The edited address failed first, so the plain photo had its try.
    tile.querySelector('img')?.dispatchEvent(new Event('error'))
    await flushPromises()
    expect(tile.textContent).toContain('Retry preview')
    expect(tag()).toBe('Edited')
    // A screen reader hears the same word.
    expect(tile.getAttribute('aria-label')).toMatch(/, edited, /)
    expect(tile.getAttribute('aria-label')).not.toContain('Not ready.')
  })

  it('keeps the newest answer about the shot, whichever comes last', async () => {
    const roll = demoRoll()
    const third = everyShot(roll).find((each) => each.id === 3)!
    const { sheet, wrapper } = await screen('shot', roll)
    const answers: ((shot: ShotFull) => void)[] = []
    fake.getShot.mockImplementation(() => new Promise<ShotFull>((done) => answers.push(done)))
    const named = (name: string): ShotFull => {
      const answer = full(third)
      return { ...answer, files: answer.files.map((file) => ({ ...file, name })) }
    }
    sheet.editsChanged += 1
    await flushPromises()
    sheet.editsChanged += 1
    await flushPromises()
    answers[1]!(named('NEW.JPG'))
    await flushPromises()
    answers[0]!(named('OLD.JPG'))
    await flushPromises()
    expect(wrapper.text()).toContain('NEW.JPG')
    expect(wrapper.text()).not.toContain('OLD.JPG')
  })

  it('says so on the shot, until the shot’s own answer says that it can be shown', async () => {
    const roll = demoRoll()
    const third = everyShot(roll).find((each) => each.id === 3)!
    const pictures = { thumb_url: '/t', preview_url: '/p' }
    const problem = { code: 'raw_not_ready' as const, message: 'Not ready yet.', hint: '' }
    Object.assign(third, { edited: true, edited_pictures: { ...pictures, problem } })
    const { sheet, wrapper } = await screen('shot', roll)
    const tag = () => wrapper.get('[data-tag="edited"]').text()
    expect(tag()).toBe('Edit not shown')

    // The RAW file got ready while Edit was open, and the roll on screen is from before that.
    const ready = { ...full(third), edited_pictures: { ...pictures, problem: null } }
    let answer: (shot: ShotFull) => void = () => {}
    fake.getShot.mockImplementation(() => new Promise<ShotFull>((done) => (answer = done)))
    sheet.editsChanged += 1
    await flushPromises()
    const late = answer
    // An answer from before another change of the edit is not taken.
    sheet.editsChanged += 1
    await flushPromises()
    late(ready)
    await flushPromises()
    expect(tag()).toBe('Edit not shown')
    answer(ready)
    await flushPromises()
    expect(tag()).toBe('Edited')
    expect(sheet.shot(3)!.edited_pictures!.problem).toBeNull()
  })
})

describe('the shot detail view', () => {
  it('opens the large view on a click on its photo', async () => {
    await screen('shot')
    document.querySelector<HTMLElement>('[data-part="detail-photo"]')!.click()
    await flushPromises()
    expect(dialog()).not.toBeNull()
  })

  it('opens nothing on a tap on its photo below 640px: the palette is a phone’s way in', async () => {
    const asked: string[] = []
    window.matchMedia = vi.fn((query: string) => {
      asked.push(query)
      return { matches: false, media: query } as MediaQueryList
    })
    try {
      await screen('shot')
      document.querySelector<HTMLElement>('[data-part="detail-photo"]')!.click()
      await flushPromises()
      expect(dialog()).toBeNull()
      expect(asked).toEqual(['(min-width: 640px)'])
    } finally {
      // jsdom has no matchMedia of its own.
      Reflect.deleteProperty(window, 'matchMedia')
    }
  })

  it('shows Edit shot with ⇧E in its side panel', async () => {
    const { wrapper } = await screen('shot')
    const edit = wrapper.findAll('button').find((each) => each.text().startsWith('Edit shot'))!
    // Off a Mac, as here, the key is written out.
    expect(edit.text()).toContain('Shift E')
  })

  it('loads the next shot after Keep shot in the side panel', async () => {
    const { wrapper, sheet } = await screen('shot')
    await wrapper
      .findAll('button')
      .find((each) => each.text().startsWith('Keep shot'))!
      .trigger('click')
    expect(sheet.shot(3)?.decision).toBe('keep')
    expect(sheet.focusedId).toBe(4)
  })
})

describe('the contact sheet', () => {
  it('moves focus to the next shot after the phone’s Keep shot', async () => {
    const { wrapper, sheet } = await screen('sheet')
    const phone = wrapper.get('[data-part="phone-bar"]')
    await phone
      .findAll('button')
      .find((each) => each.text() === 'Keep shot')!
      .trigger('click')
    expect(sheet.shot(3)?.decision).toBe('keep')
    expect(sheet.focusedId).toBe(4)
  })
})
