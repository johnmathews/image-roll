import { afterEach, describe, expect, it, vi } from 'vitest'

import { isPaletteKey, keyName, onControl, paletteOpen, resolve } from '@/composables/shortcuts'

function press(key: string, init: KeyboardEventInit = {}, target: Element = document.body) {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init })
  Object.defineProperty(event, 'target', { value: target })
  return event
}

afterEach(() => {
  paletteOpen.value = false
  document.body.innerHTML = ''
})

describe('the keyboard', () => {
  const keys = { j: vi.fn(), Enter: vi.fn(), Escape: vi.fn() }

  it('finds a letter in either case and a named key by its name', () => {
    expect(resolve(keys, press('j'))).toBe(keys.j)
    expect(resolve(keys, press('J', { shiftKey: true }))).toBe(keys.j)
    expect(resolve(keys, press('Enter'))).toBe(keys.Enter)
    expect(resolve(keys, press('q'))).toBeNull()
    expect(keyName(press('ArrowDown'))).toBe('ArrowDown')
  })

  it('does nothing while the reviewer types in a field', () => {
    document.body.innerHTML = '<input id="field" /><textarea id="area"></textarea>'
    expect(resolve(keys, press('j', {}, document.getElementById('field')!))).toBeNull()
    expect(resolve(keys, press('j', {}, document.getElementById('area')!))).toBeNull()
  })

  it('does nothing while the command palette is open', () => {
    paletteOpen.value = true
    expect(resolve(keys, press('j'))).toBeNull()
    expect(resolve(keys, press('Escape'))).toBeNull()
  })

  it('leaves the browser’s own shortcuts alone', () => {
    expect(resolve(keys, press('j', { metaKey: true }))).toBeNull()
    expect(resolve(keys, press('j', { ctrlKey: true }))).toBeNull()
    expect(resolve(keys, press('j', { altKey: true }))).toBeNull()
  })

  it('leaves a key another handler has taken', () => {
    const event = press('Escape')
    event.preventDefault()
    expect(resolve(keys, event)).toBeNull()
  })

  it('knows a press on a button from a press on a shot', () => {
    document.body.innerHTML =
      '<button id="b"><span id="inner">Retry</span></button><article id="shot"></article>'
    expect(onControl(press('Enter', {}, document.getElementById('inner')!))).toBe(true)
    expect(onControl(press('Enter', {}, document.getElementById('shot')!))).toBe(false)
  })

  it('opens the palette on ⌘K and Ctrl+K, in a field too', () => {
    expect(isPaletteKey(press('k', { metaKey: true }))).toBe(true)
    expect(isPaletteKey(press('K', { ctrlKey: true }))).toBe(true)
    expect(isPaletteKey(press('k'))).toBe(false)
  })
})
