import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  GO_WAIT_MS,
  appKeydown,
  dropHeldEnter,
  goPending,
  isPaletteKey,
  keyName,
  onControl,
  onPaletteKey,
  paletteOpen,
  resolve,
  searchOpen,
  sheetOpen,
} from '@/composables/shortcuts'

function press(key: string, init: KeyboardEventInit = {}, target: Element = document.body) {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init })
  Object.defineProperty(event, 'target', { value: target })
  return event
}

afterEach(() => {
  paletteOpen.value = false
  sheetOpen.value = false
  searchOpen.value = false
  goPending.value = false
  document.body.innerHTML = ''
  vi.useRealTimers()
})

describe('the keyboard', () => {
  const keys = { j: vi.fn(), Enter: vi.fn(), Escape: vi.fn() }

  it('finds a letter in either case and a named key by its name', () => {
    expect(resolve(keys, press('j'))).toBe(keys.j)
    expect(resolve(keys, press('J'))).toBe(keys.j) // Caps Lock: a capital with no Shift
    expect(resolve(keys, press('Enter'))).toBe(keys.Enter)
    expect(resolve(keys, press('q'))).toBeNull()
    expect(keyName(press('ArrowDown'))).toBe('ArrowDown')
  })

  it('names a letter pressed with Shift apart from the letter alone: ⇧E is not E', () => {
    const edit = { e: vi.fn(), 'shift+e': vi.fn() }
    expect(keyName(press('E', { shiftKey: true }))).toBe('shift+e')
    expect(resolve(edit, press('E', { shiftKey: true }))).toBe(edit['shift+e'])
    expect(resolve(edit, press('e'))).toBe(edit.e)
    expect(resolve(keys, press('J', { shiftKey: true }))).toBeNull()
    // A symbol typed with Shift keeps its own name.
    expect(keyName(press('?', { shiftKey: true }))).toBe('?')
  })

  it('does nothing while the reviewer types in a field', () => {
    document.body.innerHTML = '<input id="field" /><textarea id="area"></textarea>'
    expect(resolve(keys, press('j', {}, document.getElementById('field')!))).toBeNull()
    expect(resolve(keys, press('j', {}, document.getElementById('area')!))).toBeNull()
  })

  it('takes ? and / from a slider and a number field, which type neither, and no other key', () => {
    document.body.innerHTML =
      '<input id="slider" type="range" /><input id="number" type="number" /><input id="words" />'
    const app = { '?': vi.fn(), '/': vi.fn(), p: vi.fn() }
    for (const id of ['slider', 'number']) {
      const field = document.getElementById(id)!
      expect(resolve(app, press('?', { shiftKey: true }, field))).toBe(app['?'])
      expect(resolve(app, press('/', {}, field))).toBe(app['/'])
      expect(resolve(app, press('p', {}, field))).toBeNull()
    }
    const words = document.getElementById('words')!
    expect(resolve(app, press('?', { shiftKey: true }, words))).toBeNull()
    expect(resolve(app, press('/', {}, words))).toBeNull()
  })

  it('does nothing while the command palette is open', () => {
    paletteOpen.value = true
    expect(resolve(keys, press('j'))).toBeNull()
    expect(resolve(keys, press('Escape'))).toBeNull()
  })

  it('does nothing while the shortcut sheet is open', () => {
    sheetOpen.value = true
    expect(resolve(keys, press('j'))).toBeNull()
    expect(resolve(keys, press('Escape'))).toBeNull()
  })

  it('does nothing while the search panel is open (W7)', () => {
    searchOpen.value = true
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
      h: vi.fn(),
      j: vi.fn(),
      k: vi.fn(),
      l: vi.fn(),
      ArrowLeft: vi.fn(),
      ArrowRight: vi.fn(),
      ArrowUp: vi.fn(),
      ArrowDown: vi.fn(),
      p: vi.fn(),
      u: vi.fn(),
      x: vi.fn(),
      z: vi.fn(),
      Enter: vi.fn(),
      Escape: vi.fn(),
      e: vi.fn(),
      'shift+e': vi.fn(),
    }
    const moves = ['h', 'j', 'k', 'l', 'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'] as const
    const acts = ['p', 'u', 'x', 'z', 'Enter', 'Escape', 'e'] as const

    for (const key of moves) expect(resolve(held, press(key, { repeat: true }))).toBe(held[key])
    for (const key of acts) {
      expect(resolve(held, press(key)), key).toBe(held[key])
      expect(resolve(held, press(key, { repeat: true })), key).toBeNull()
    }
    expect(resolve(held, press('Z', { repeat: true, shiftKey: true }))).toBeNull()
    expect(resolve(held, press('E', { shiftKey: true }))).toBe(held['shift+e'])
    expect(resolve(held, press('E', { repeat: true, shiftKey: true }))).toBeNull()
  })

  it('takes ⌘Z and Ctrl+Z as Z, and with Shift as ⇧Z, but not with Alt or in a text field', () => {
    const keys = { z: vi.fn(), 'shift+z': vi.fn(), a: vi.fn() }
    for (const held of [{}, { metaKey: true }, { ctrlKey: true }]) {
      expect(resolve(keys, press('z', held))).toBe(keys.z)
      expect(resolve(keys, press('Z', { ...held, shiftKey: true }))).toBe(keys['shift+z'])
    }
    expect(resolve(keys, press('z', { metaKey: true, altKey: true }))).toBeNull()
    expect(resolve(keys, press('a', { metaKey: true }))).toBeNull()
    expect(resolve({ a: vi.fn() }, press('z', { metaKey: true }))).toBeNull()
    const field = document.createElement('input')
    document.body.append(field)
    let typed: KeyboardEvent | null = null
    field.addEventListener('keydown', (event) => (typed = event))
    field.dispatchEvent(new KeyboardEvent('keydown', { key: 'z', metaKey: true, bubbles: true }))
    expect(resolve(keys, typed!)).toBeNull()
    field.remove()
  })

  it('keeps a held ⌘Z from the browser and does nothing with it', () => {
    const z = vi.fn()
    const repeat = press('z', { metaKey: true, repeat: true })
    resolve({ z }, repeat)!(repeat)
    expect(repeat.defaultPrevented).toBe(true)
    expect(z).not.toHaveBeenCalled()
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

  it('closes the shortcut sheet and opens the palette on ⌘K: one window at a time', () => {
    sheetOpen.value = true
    onPaletteKey(press('k', { metaKey: true }))
    expect(sheetOpen.value).toBe(false)
    expect(paletteOpen.value).toBe(true)
  })

  it('closes the search panel and opens the palette on ⌘K (W7)', () => {
    searchOpen.value = true
    onPaletteKey(press('k', { metaKey: true }))
    expect(searchOpen.value).toBe(false)
    expect(paletteOpen.value).toBe(true)
  })

  it('opens the palette on ⌘K and Ctrl+K, in a field too', () => {
    expect(isPaletteKey(press('k', { metaKey: true }))).toBe(true)
    expect(isPaletteKey(press('K', { ctrlKey: true }))).toBe(true)
    expect(isPaletteKey(press('k'))).toBe(false)
  })
})

describe('a held ⏎ on a button', () => {
  it('drops the repeats, so the browser clicks the button once', () => {
    const first = press('Enter')
    dropHeldEnter(first)
    expect(first.defaultPrevented).toBe(false)
    const repeat = press('Enter', { repeat: true })
    dropHeldEnter(repeat)
    expect(repeat.defaultPrevented).toBe(true)
  })

  it('leaves every other key alone, held or not', () => {
    for (const key of [' ', 'j', 'Escape']) {
      const held = press(key, { repeat: true })
      dropHeldEnter(held)
      expect(held.defaultPrevented, key).toBe(false)
    }
  })
})

describe('the app’s keys (mockup 261213-shortcut-sheet)', () => {
  function app() {
    const keys = {
      '?': vi.fn(),
      'shift+a': vi.fn(),
      'shift+j': vi.fn(),
      'shift+k': vi.fn(),
      'shift+t': vi.fn(),
    }
    const places = { r: vi.fn(), c: vi.fn() }
    return { keys, places, handle: appKeydown(keys, places) }
  }
  /** What a screen's own handler would do with the same event, after the app's. */
  const screen = { p: vi.fn(), j: vi.fn(), Escape: vi.fn() }

  it('runs ?, ⇧A, ⇧J, ⇧K and ⇧T, and takes the press from the screen', () => {
    const { keys, handle } = app()
    for (const [key, name, shiftKey] of [
      ['?', '?', true],
      ['A', 'shift+a', true],
      ['J', 'shift+j', true],
      ['K', 'shift+k', true],
      ['T', 'shift+t', true],
    ] as const) {
      const event = press(key, { shiftKey })
      handle(event)
      expect(keys[name], name).toHaveBeenCalledOnce()
      expect(event.defaultPrevented, name).toBe(true)
    }
    // A plain J is the screen's.
    const j = press('j')
    handle(j)
    expect(j.defaultPrevented).toBe(false)
    expect(resolve(screen, j)).toBe(screen.j)
  })

  it('does nothing in a field, with ⌘, Ctrl or Alt, while a window is open, or when held', () => {
    const { keys, handle } = app()
    document.body.innerHTML = '<input id="field" />'
    handle(press('?', { shiftKey: true }, document.getElementById('field')!))
    handle(press('g', {}, document.getElementById('field')!))
    handle(press('A', { shiftKey: true, metaKey: true }))
    handle(press('T', { shiftKey: true, ctrlKey: true }))
    handle(press('J', { shiftKey: true, altKey: true }))
    handle(press('A', { shiftKey: true, repeat: true }))
    handle(press('g', { repeat: true }))
    paletteOpen.value = true
    handle(press('T', { shiftKey: true }))
    handle(press('g'))
    paletteOpen.value = false
    sheetOpen.value = true
    handle(press('?', { shiftKey: true }))
    for (const run of Object.values(keys)) expect(run).not.toHaveBeenCalled()
    expect(goPending.value).toBe(false)
  })

  it('waits after G for a place, which the second key names, for 1.5 seconds', () => {
    vi.useFakeTimers()
    const { places, handle } = app()
    const g = press('g')
    handle(g)
    expect(g.defaultPrevented).toBe(true)
    expect(goPending.value).toBe(true)
    vi.advanceTimersByTime(GO_WAIT_MS - 1)
    expect(goPending.value).toBe(true)

    const r = press('r')
    handle(r)
    expect(places.r).toHaveBeenCalledOnce()
    expect(goPending.value).toBe(false)
    expect(r.defaultPrevented).toBe(true)
    expect(resolve(screen, r)).toBeNull()
    expect(GO_WAIT_MS).toBe(1500)
  })

  // Call 88: in the shot view and the large view G goes back to the sheet at once, as Esc does,
  // and the same press starts the wait.
  it('runs G’s way back at once, once per press, and still waits for a place', () => {
    const places = { r: vi.fn() }
    const leave = vi.fn()
    const handle = appKeydown({}, places, () => true, leave)

    handle(press('g'))
    expect(leave).toHaveBeenCalledOnce()
    expect(goPending.value).toBe(true)
    handle(press('g', { repeat: true })) // a held G leaves once
    expect(leave).toHaveBeenCalledOnce()
    handle(press('r'))
    expect(places.r).toHaveBeenCalledOnce()
    expect(leave).toHaveBeenCalledOnce()
  })

  it('goes to a place only once G’s way back has arrived', async () => {
    const places = { r: vi.fn() }
    let arrive = (): void => {}
    const leave = vi.fn(() => new Promise<void>((done) => (arrive = done)))
    const handle = appKeydown({}, places, () => true, leave)

    handle(press('g'))
    const r = press('r')
    handle(r)
    expect(r.defaultPrevented).toBe(true)
    await Promise.resolve()
    expect(places.r).not.toHaveBeenCalled()
    arrive()
    await vi.waitFor(() => expect(places.r).toHaveBeenCalledOnce())

    // With nothing on its way, a place goes at once.
    leave.mockReturnValueOnce(undefined as unknown as Promise<void>)
    handle(press('g'))
    handle(press('r'))
    expect(places.r).toHaveBeenCalledTimes(2)
  })

  it('does not go back on G in a field, with a modifier, or while a window is open', () => {
    const leave = vi.fn()
    const handle = appKeydown({}, {}, () => true, leave)
    document.body.innerHTML = '<input id="field" />'
    handle(press('g', {}, document.getElementById('field')!))
    handle(press('g', { metaKey: true }))
    handle(press('G', { shiftKey: true }))
    paletteOpen.value = true
    handle(press('g'))
    paletteOpen.value = false
    expect(leave).not.toHaveBeenCalled()
    expect(goPending.value).toBe(false)
  })

  it('goes once per G: a second C after the place does nothing', () => {
    const { places, handle } = app()
    handle(press('g'))
    handle(press('c'))
    const again = press('c')
    handle(again)
    expect(places.c).toHaveBeenCalledOnce()
    expect(again.defaultPrevented).toBe(false)
  })

  it('lets a stray G time out, and the next key is the screen’s again', () => {
    vi.useFakeTimers()
    const { places, handle } = app()
    handle(press('g'))
    vi.advanceTimersByTime(GO_WAIT_MS)
    expect(goPending.value).toBe(false)
    const p = press('p')
    handle(p)
    expect(p.defaultPrevented).toBe(false)
    expect(resolve(screen, p)).toBe(screen.p)
    expect(places.r).not.toHaveBeenCalled()
  })

  it('ends the wait on Esc, and on any other key, which then does nothing: G then P never keeps', () => {
    const { places, keys, handle } = app()
    for (const key of ['Escape', 'p', 'J', 'x']) {
      handle(press('g'))
      const second = press(key, { shiftKey: key === 'J' })
      handle(second)
      expect(goPending.value, key).toBe(false)
      expect(second.defaultPrevented, key).toBe(true)
      expect(resolve(screen, second), key).toBeNull()
    }
    expect(keys['shift+j']).not.toHaveBeenCalled()
    expect(places.r).not.toHaveBeenCalled()
    expect(places.c).not.toHaveBeenCalled()
  })

  it('waits through Shift alone, and lets a key with ⌘ or Ctrl through, ending the wait', () => {
    const { places, handle } = app()
    handle(press('g'))
    const shift = press('Shift', { shiftKey: true })
    handle(shift)
    expect(goPending.value).toBe(true)
    expect(shift.defaultPrevented).toBe(false)

    const palette = press('k', { metaKey: true })
    handle(palette)
    expect(goPending.value).toBe(false)
    expect(palette.defaultPrevented).toBe(false)
    expect(places.r).not.toHaveBeenCalled()
  })

  it('ignores a held G: its repeats leave the wait as it is', () => {
    const { places, handle } = app()
    handle(press('g'))
    const repeat = press('g', { repeat: true })
    handle(repeat)
    expect(goPending.value).toBe(true)
    expect(repeat.defaultPrevented).toBe(true)
    handle(press('r'))
    expect(places.r).toHaveBeenCalledOnce()
  })

  it('never takes a key typed in a field as the place: the wait ends and the field types', () => {
    const { places, handle } = app()
    document.body.innerHTML = '<input id="field" />'
    handle(press('g'))
    const typed = press('r', {}, document.getElementById('field')!)
    handle(typed)
    expect(goPending.value).toBe(false)
    expect(typed.defaultPrevented).toBe(false)
    expect(places.r).not.toHaveBeenCalled()
  })

  it('ends the wait when the palette or the sheet opens', () => {
    const { handle } = app()
    handle(press('g'))
    paletteOpen.value = true
    expect(goPending.value).toBe(false)
    paletteOpen.value = false
    handle(press('g'))
    sheetOpen.value = true
    expect(goPending.value).toBe(false)
    sheetOpen.value = false
    handle(press('g'))
    searchOpen.value = true
    expect(goPending.value).toBe(false)
  })
})
