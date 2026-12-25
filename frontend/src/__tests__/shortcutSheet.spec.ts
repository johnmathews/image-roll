// W3 (mockup 261213-shortcut-sheet, A): the sheet `?` opens, the bar after G, and ⇧A's focus on
// the confirm button. The sheet mounts with the real keyboard map.
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { nextTick } from 'vue'

import type { Counts } from '@/api/types'
import ApproveRoll from '@/components/ApproveRoll.vue'
import ShortcutBar from '@/components/ShortcutBar.vue'
import ShortcutSheet from '@/components/ShortcutSheet.vue'
import { goPending } from '@/composables/shortcuts'
import * as copy from '@/lib/copy'
import { shortcutGroups } from '@/lib/keymap'

import { rollHead } from './fixtures'

const groups = shortcutGroups({
  paletteKey: { k: '⌘K', name: 'Command K' },
  otherTheme: 'light',
  canLogOut: false,
})

const mounted: { unmount: () => void }[] = []

afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  goPending.value = false
  document.body.innerHTML = ''
})

async function openSheet() {
  const wrapper = mount(ShortcutSheet, {
    props: { open: true, groups, paletteKey: { k: '⌘K', name: 'Command K' } },
    attachTo: document.body,
  })
  mounted.push(wrapper)
  await flushPromises()
  await nextTick()
  return wrapper
}

const dialog = (): HTMLElement => document.querySelector<HTMLElement>('#shortcut-sheet')!
const field = (): HTMLInputElement => document.querySelector<HTMLInputElement>('#shortcut-filter')!

async function type(text: string): Promise<void> {
  field().value = text
  field().dispatchEvent(new Event('input'))
  await nextTick()
}

/** The rows on screen, as their names read. */
const rows = (): string[] =>
  [...dialog().querySelectorAll('[data-part="shortcut-row"] [data-part="name"]')].map(
    (name) => name.textContent ?? '',
  )

describe('the shortcut sheet', () => {
  it('opens on its filter, named by its title, with six groups as named sections', async () => {
    await openSheet()
    expect(dialog().getAttribute('role')).toBe('dialog')
    expect(document.getElementById(dialog().getAttribute('aria-labelledby')!)?.textContent).toBe(
      'Keyboard shortcuts',
    )
    expect(document.activeElement).toBe(field())
    expect(field().labels?.[0]?.textContent).toBe('Find a shortcut')
    expect(field().placeholder).toBe('full screen')

    const sections = [...dialog().querySelectorAll('section')]
    expect(
      sections.map(
        (section) => document.getElementById(section.getAttribute('aria-labelledby')!)?.textContent,
      ),
    ).toEqual(['Moving', 'Deciding', 'Viewing', 'Going to', 'Presets', 'Define preset', 'App'])
    expect(rows()).toHaveLength(41)
  })

  it('is a list, not a menu: rows are list items, and no row is a button', async () => {
    await openSheet()
    const row = dialog().querySelector('[data-part="shortcut-row"]')!
    expect(row.tagName).toBe('LI')
    expect(row.parentElement?.tagName).toBe('UL')
    expect(dialog().querySelectorAll('[data-part="shortcut-row"] button')).toHaveLength(0)
    expect([...dialog().querySelectorAll('button')].map((b) => b.textContent?.trim())).toEqual([
      'CloseEsc',
    ])
  })

  it('shows a row’s note, its keys with “or” and “then”, and fades Edit', async () => {
    await openSheet()
    const row = (name: string) =>
      [...dialog().querySelectorAll('[data-part="shortcut-row"]')].find(
        (each) => each.querySelector('[data-part="name"]')?.textContent === name,
      )!
    const keys = (name: string) =>
      row(name).querySelector('[data-part="keys"]')?.textContent?.replace(/\s+/g, '')
    expect(keys('Next shot')).toBe('Lor→Rightarrow')
    expect(keys('Shot below or above')).toBe('JorKor↓Downarrowor↑Uparrow')
    expect(keys('Clear keep')).toBe('UorX')
    expect(keys('Roll list')).toBe('GthenR')
    expect(row('Keep shot').querySelector('[data-part="note"]')?.textContent).toBe(
      'Then moves to the next shot',
    )
    expect(row('Edit shot').getAttribute('aria-disabled')).toBe('true')
    expect(row('Keep shot').getAttribute('aria-disabled')).toBeNull()
  })

  it('narrows to the rows that hold the words, marks the words and says how many', async () => {
    await openSheet()
    await type('full')
    // G goes back to the sheet from full screen too, and its note says so (call 88).
    expect(rows()).toEqual(['Full screen', 'Back to contact sheet'])
    const marked = [...dialog().querySelectorAll('mark')].map((mark) => mark.textContent)
    expect(marked).toEqual(['Full', 'full'])
    expect(document.getElementById('shortcut-sheet-count')?.textContent).toBe('2 shortcuts')
    expect(document.getElementById('shortcut-sheet-count')?.getAttribute('aria-live')).toBe(
      'polite',
    )
    await type('keep')
    // A star keeps the shot too, and Rate shot's note says so.
    expect(rows()).toEqual(['Keep shot', 'Rate shot', 'Clear keep'])
    expect(document.getElementById('shortcut-sheet-count')?.textContent).toBe('3 shortcuts')
    expect(dialog().querySelectorAll('section')).toHaveLength(1)
  })

  it('finds a key for one character, and marks the keycap it found', async () => {
    await openSheet()
    await type('g')
    expect(rows()).toEqual([
      'Back to contact sheet',
      'Roll list',
      'Contact sheet',
      'Settings',
      'Profile',
    ])
    const found = [...dialog().querySelectorAll('kbd[data-found]')].map((kbd) => kbd.textContent)
    expect(found).toEqual(['G', 'G', 'G', 'G', 'G'])
    expect(dialog().querySelectorAll('mark')).toHaveLength(0)
  })

  it('says so when nothing matches, and where the commands are', async () => {
    await openSheet()
    await type('rotate')
    expect(rows()).toEqual([])
    const none = dialog().querySelector('[data-part="none"]')!
    expect(none.textContent).toContain('No shortcut matches “rotate”.')
    expect(none.textContent).toContain('Every command, with a key or without, is in Commands:')
    expect(none.querySelector('kbd')?.textContent).toContain('⌘K')
  })

  it('draws what was typed as text, never as markup', async () => {
    await openSheet()
    await type('<img src=x onerror=alert(1)> screen')
    expect(dialog().querySelector('img')).toBeNull()
    expect(dialog().querySelector('[data-part="none"]')?.textContent).toContain(
      '<img src=x onerror=alert(1)> screen',
    )
  })

  it('names the palette in its foot: ⌘K Commands', async () => {
    await openSheet()
    expect(dialog().querySelector('footer')?.textContent).toContain('Commands')
    expect(dialog().querySelector('footer kbd')?.textContent).toContain('⌘K')
  })

  it('closes on Close', async () => {
    const wrapper = await openSheet()
    document.querySelector<HTMLButtonElement>('#shortcut-sheet-close')!.click()
    await flushPromises()
    expect(wrapper.emitted('update:open')?.at(-1)).toEqual([false])
  })
})

describe('the shortcut bar’s / Search (W7, mockup 261213-search)', () => {
  it('stands before Commands on every bar that names Commands', () => {
    const wrapper = mount(ShortcutBar, {
      props: {
        hints: [
          { keys: [{ k: 'P' }], does: 'Keep' },
          { keys: [{ k: '?', name: 'Question mark' }], does: 'Shortcuts' },
          { keys: [{ k: '⌘K', name: 'Command K' }], does: 'Commands' },
        ],
      },
    })
    mounted.push(wrapper)
    // What the bar shows: the keys' screen-reader names left out.
    const shown = (each: Element): string => {
      const copy = each.cloneNode(true) as Element
      copy.querySelectorAll('.sr-only').forEach((name) => name.remove())
      return (copy.textContent ?? '').replace(/\s+/g, '')
    }
    expect(wrapper.findAll('footer > span').map((each) => shown(each.element))).toEqual([
      'PKeep',
      '?Shortcuts',
      '/Search',
      '⌘KCommands',
    ])
  })

  it('is absent from a bar that names no Commands', () => {
    const wrapper = mount(ShortcutBar, { props: { hints: [{ keys: [{ k: 'P' }], does: 'Keep' }] } })
    mounted.push(wrapper)
    expect(wrapper.text()).not.toContain('Search')
  })
})

describe('the shortcut bar after G', () => {
  const hints = [
    { keys: [{ k: 'L' }, { k: 'H' }], does: 'Move' },
    { keys: [{ k: '?', name: 'Question mark' }], does: 'Shortcuts' },
  ]

  it('lists where G goes in place of its hints, in a polite live region', async () => {
    const wrapper = mount(ShortcutBar, { props: { hints } })
    mounted.push(wrapper)
    const live = wrapper.get('[data-part="go"]')
    expect(live.attributes('aria-live')).toBe('polite')
    expect(live.text()).toBe('')
    expect(wrapper.text()).toContain('Shortcuts')

    goPending.value = true
    await nextTick()
    expect(
      wrapper.findAll('[data-part="go"] > span').map((each) => each.text().replace(/\s+/g, '')),
    ).toEqual(['Gthen', 'RRolllist', 'CContactsheet', 'SSettings', 'PProfile', 'EscCancel'])
    expect(wrapper.text()).not.toContain('Shortcuts')

    goPending.value = false
    await nextTick()
    expect(wrapper.get('[data-part="go"]').text()).toBe('')
    expect(wrapper.text()).toContain('Shortcuts')
  })
})

describe('Approve roll’s first press from ⇧A', () => {
  const counts: Counts = { shots: 48, kept: 3, not_kept: 45, deleted: 0, videos: 0 }
  const action = (focusConfirm: boolean) => {
    const wrapper = mount(ApproveRoll, {
      props: {
        roll: rollHead({ counts }),
        step: 'idle' as const,
        figures: copy.approveFigures(counts, 14),
        showing: 'all' as const,
        blocked: 0,
        justApproved: false,
        focusConfirm,
      },
      attachTo: document.body,
    })
    mounted.push(wrapper)
    return wrapper
  }

  it('puts focus on the confirm button, so ⏎ approves', async () => {
    const wrapper = action(true)
    await wrapper.setProps({ step: 'confirming' })
    await flushPromises()
    expect(document.activeElement?.id).toBe('approve-confirm')
  })

  it('puts focus on Cancel at the keep-nothing step, even after ⇧A', async () => {
    const wrapper = action(true)
    await wrapper.setProps({ step: 'confirming' })
    await flushPromises()
    await wrapper.setProps({ step: 'approving' })
    await flushPromises()
    await wrapper.setProps({ step: 'confirmingNothing' })
    await flushPromises()
    expect(document.activeElement?.id).toBe('approve-cancel')
  })

  it('puts focus on Cancel when the screen opens on the keep-nothing step', async () => {
    const wrapper = mount(ApproveRoll, {
      props: {
        roll: rollHead({ counts }),
        step: 'confirmingNothing' as const,
        figures: copy.approveFigures(counts, 14),
        showing: 'all' as const,
        blocked: 0,
        justApproved: false,
        focusConfirm: true,
      },
      attachTo: document.body,
    })
    mounted.push(wrapper)
    await flushPromises()
    expect(document.activeElement?.id).not.toBe('approve-confirm')
  })

  it('puts focus on Cancel after a press of the button itself', async () => {
    const wrapper = action(false)
    await wrapper.setProps({ step: 'confirming' })
    await flushPromises()
    expect(document.activeElement?.id).toBe('approve-cancel')
  })

  it('puts focus on the confirm button when the screen opens on the confirm step', async () => {
    const wrapper = mount(ApproveRoll, {
      props: {
        roll: rollHead({ counts }),
        step: 'confirming' as const,
        figures: copy.approveFigures(counts, 14),
        showing: 'all' as const,
        blocked: 0,
        justApproved: false,
        focusConfirm: true,
      },
      attachTo: document.body,
    })
    mounted.push(wrapper)
    await flushPromises()
    expect(document.activeElement?.id).toBe('approve-confirm')
  })
})
