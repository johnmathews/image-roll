import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  isPaletteKey,
  keyName,
  onControl,
  onPaletteKey,
  paletteOpen,
  resolve,
} from '@/composables/shortcuts'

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

  it('repeats a held key for movement, and for nothing else', () => {
    const held = {
      j: vi.fn(),
      k: vi.fn(),
      ArrowLeft: vi.fn(),
      ArrowRight: vi.fn(),
      ArrowUp: vi.fn(),
      ArrowDown: vi.fn(),
      p: vi.fn(),
      x: vi.fn(),
      z: vi.fn(),
      Enter: vi.fn(),
      Escape: vi.fn(),
    }
    const moves = ['j', 'k', 'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'] as const
    const acts = ['p', 'x', 'z', 'Enter', 'Escape'] as const

    for (const key of moves) expect(resolve(held, press(key, { repeat: true }))).toBe(held[key])
    for (const key of acts) {
      expect(resolve(held, press(key)), key).toBe(held[key])
      expect(resolve(held, press(key, { repeat: true })), key).toBeNull()
    }
    expect(resolve(held, press('Z', { repeat: true, shiftKey: true }))).toBeNull()
  })

  it('toggles the palette once for a held ⌘K, and keeps the key from the browser', () => {
    const first = press('k', { metaKey: true })
    onPaletteKey(first)
    expect(paletteOpen.value).toBe(true)
    expect(first.defaultPrevented).toBe(true)

    const repeat = press('k', { metaKey: true, repeat: true })
    onPaletteKey(repeat)
    onPaletteKey(press('k', { ctrlKey: true, repeat: true }))
    expect(paletteOpen.value).toBe(true)
    expect(repeat.defaultPrevented).toBe(true)

    onPaletteKey(press('k', { metaKey: true }))
    expect(paletteOpen.value).toBe(false)
    onPaletteKey(press('k'))
    expect(paletteOpen.value).toBe(false)
  })

  it('opens the palette on ⌘K and Ctrl+K, in a field too', () => {
    expect(isPaletteKey(press('k', { metaKey: true }))).toBe(true)
    expect(isPaletteKey(press('K', { ctrlKey: true }))).toBe(true)
    expect(isPaletteKey(press('k'))).toBe(false)
  })
})
