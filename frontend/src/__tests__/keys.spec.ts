// What a keycap says off a Mac (docs/frontend.md §5; brand-design.md call 196): ⏎ and ⇧ come from a pale
// fallback font there, so the key's name stands in their place. On a Mac nothing changes.
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { afterEach, describe, expect, it, vi } from 'vitest'

import KeyCap from '@/components/KeyCap.vue'
import ShortcutSheet from '@/components/ShortcutSheet.vue'
import * as copy from '@/lib/copy'
import { CAPS, paletteCap, printed, redoCap, shortcutGroups, undoCap } from '@/lib/keymap'

const on = (platform: string): void => {
  vi.spyOn(navigator, 'platform', 'get').mockReturnValue(platform)
}
afterEach(() => vi.restoreAllMocks())
const drawn = (cap: { k: string; name?: string }): string =>
  mount(KeyCap, { props: cap }).find('kbd').find('[aria-hidden]').text()

const SIGNS = /[⏎⇧⌫⌘⇥⌥⌃⎋]/

describe('off a Mac', () => {
  it.each([
    ['⏎', 'Enter'],
    ['⇧', 'Shift'],
    ['⌫', 'Backspace'],
    ['⇥', 'Tab'],
    ['⇧E', 'Shift E'],
    ['⇧←', 'Shift ←'],
    ['Ctrl ⇧Z', 'Ctrl Shift Z'],
    ['Press ⏎ to ask again.', 'Press Enter to ask again.'],
    ['With ⇧ by 5 steps', 'With Shift by 5 steps'],
    ['Esc', 'Esc'],
    ['↑', '↑'],
  ])('%s is written %s', (sign, word) => {
    on('Win32')
    expect(printed(sign)).toBe(word)
  })

  it.each(['Win32', 'Linux x86_64'])('no keycap has a sign on %s', (platform) => {
    on(platform)
    for (const cap of [...Object.values(CAPS), paletteCap(), undoCap(), redoCap()]) {
      const named = { name: undefined, ...cap }
      const text = named.name ? drawn(named as { k: string; name: string }) : printed(cap.k)
      expect(text).not.toMatch(SIGNS)
    }
    expect(drawn(CAPS.shiftE)).toBe('Shift E')
    expect(drawn(CAPS.enter)).toBe('Enter')
    expect(drawn(redoCap())).toBe('Ctrl Shift Z')
  })

  it('a screen reader still hears the key’s own name', () => {
    on('Win32')
    expect(mount(KeyCap, { props: CAPS.enter }).find('.sr-only').text()).toBe('Enter')
    expect(mount(KeyCap, { props: redoCap() }).find('.sr-only').text()).toBe('Control Shift Z')
  })

  it('the sheet of shortcuts holds no sign, in its keys or its notes, and typing still finds a key', async () => {
    on('Win32')
    const groups = shortcutGroups({
      paletteKey: paletteCap(),
      otherTheme: 'light',
      canLogOut: true,
    })
    const sheet = mount(ShortcutSheet, {
      props: { open: true, groups, paletteKey: paletteCap() },
      attachTo: document.body,
    })
    await flushPromises()
    await nextTick()
    expect(document.body.textContent).toContain('Enter approves, Esc cancels')
    expect(document.body.textContent).not.toMatch(SIGNS)
    const field = document.querySelector<HTMLInputElement>('#shortcut-filter')!
    field.value = 'j'
    field.dispatchEvent(new Event('input'))
    await nextTick()
    const found = [...document.querySelectorAll('kbd[data-found]')].map((each) =>
      (each.querySelector('[aria-hidden]') ?? each).textContent!.trim(),
    )
    expect([...new Set(found)]).toEqual(['J', 'Shift J'])
    sheet.unmount()
  })
})

describe('on a Mac', () => {
  it('nothing changes', () => {
    on('MacIntel')
    for (const text of ['⏎', '⇧E', '⌫', '⇧⌘Z', copy.search.askAgain]) {
      expect(printed(text)).toBe(text)
    }
    expect(drawn(CAPS.shiftE)).toBe('⇧E')
    expect(drawn(undoCap())).toBe('⌘Z')
  })
})
