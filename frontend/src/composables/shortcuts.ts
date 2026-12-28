/**
 * The keyboard, handled once per screen. A screen names its keys and what each does. Nothing
 * runs while the reviewer types in a field, while the command palette, the search panel or the
 * shortcut sheet is open, or with ⌘, Ctrl or Alt held, so the browser's own shortcuts keep working.
 * ⌘Z and ⇧⌘Z are the app's: they are `z` and `shift+z`, as Z and ⇧Z are. Shift is let through: a
 * letter pressed with it is a key of its own, `shift+e` (⇧E, Edit) beside `e` (E, the large view).
 *
 * A held key repeats for movement only. Every other key acts once per press: a held Z would
 * undo every action.
 */
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { type Keycap, paletteCap } from '@/lib/keymap'

/** True while the command palette is open. It takes the keyboard for itself. */
export const paletteOpen = ref(false)

/** True while the shortcut sheet is open. It takes the keyboard for itself too. */
export const sheetOpen = ref(false)

/** True while the search panel `/` opens is open (docs/frontend.md §14). It takes the keyboard too. */
export const searchOpen = ref(false)

/** True for the 1.5 seconds after G, while the next key is a place (docs/frontend.md §5). */
export const goPending = ref(false)

/** How long G waits for its place. */
export const GO_WAIT_MS = 1500

/**
 * True when ⇧A began Approve roll's confirm step: focus goes to the confirm button, so ⏎ is the
 * second press. A press of the button or the palette's row leaves it false, and focus goes to
 * Cancel (brand-design.md §10, call 71).
 */
export const approveByKey = ref(false)

export type KeyMap = Record<string, (event: KeyboardEvent) => void>

/** The keys that move focus. Holding one walks the sheet. */
const MOVES: ReadonlySet<string> = new Set([
  'h',
  'j',
  'k',
  'l',
  'ArrowLeft',
  'ArrowRight',
  'ArrowUp',
  'ArrowDown',
])

const FIELDS = 'input, textarea, select, [contenteditable="true"]'
const CONTROLS = 'button, a[href], summary'

/** The keys a slider moves by. */
const SLIDER_KEYS: ReadonlySet<string> = new Set([
  'ArrowLeft',
  'ArrowRight',
  'ArrowUp',
  'ArrowDown',
  'Home',
  'End',
  'PageUp',
  'PageDown',
])

/** The app's windows open from a slider and a number field: neither takes these two keys. */
const NEVER_TYPED: ReadonlySet<string> = new Set(['?', '/'])

/**
 * True when the key was pressed in a field that takes it. `?` and `/` are typed only in a field of
 * words. A slider with `data-keys="screen"`
 * takes only the keys that move it and leaves the rest to the screen: the split line's, where
 * S must still put the line away. A number field with it takes all but the letters and Esc, for
 * no number has a letter: Z must still undo a point's move from there. An "e" can be a number's.
 */
export function isTyping(event: KeyboardEvent): boolean {
  const field = event.target instanceof Element ? event.target.closest(FIELDS) : null
  if (field === null) return false
  if (NEVER_TYPED.has(event.key) && field.matches('input[type="range"], input[type="number"]')) {
    return false
  }
  if (field.matches('input[type="range"][data-keys="screen"]')) return SLIDER_KEYS.has(event.key)
  if (field.matches('input[type="number"][data-keys="screen"]')) {
    return !/^([a-df-z]|Escape)$/i.test(event.key)
  }
  return true
}

/** True when the key was pressed on a control that acts on ⏎ itself. */
export const onControl = (event: KeyboardEvent): boolean =>
  event.target instanceof Element && event.target.closest(CONTROLS) !== null

/**
 * The name a key map uses for the key: a letter in lower case, `shift+` and the letter when
 * Shift is held, or the key's own name. Caps Lock alone gives the plain letter. A symbol typed
 * with Shift, such as `?`, keeps its own name.
 */
export function keyName(event: KeyboardEvent): string {
  if (event.key.length !== 1) return event.key
  const key = event.key.toLowerCase()
  return event.shiftKey && /^[a-z]$/.test(key) ? `shift+${key}` : key
}

/** ⌘Z and ⇧⌘Z on a Mac, Ctrl+Z and Ctrl+⇧+Z elsewhere: undo and redo. */
const isHistoryKey = (event: KeyboardEvent): boolean =>
  (event.metaKey || event.ctrlKey) && !event.altKey && event.key.toLowerCase() === 'z'

/**
 * Finds what a key press runs, or nothing when the press belongs to someone else. The repeats of a
 * held ⌘Z are taken from the browser, which has a use of its own for it, and do nothing.
 */
export function resolve(
  keys: KeyMap,
  event: KeyboardEvent,
): ((event: KeyboardEvent) => void) | null {
  if (event.defaultPrevented || paletteOpen.value || sheetOpen.value || searchOpen.value) {
    return null
  }
  const history = isHistoryKey(event)
  if (!history && (event.metaKey || event.ctrlKey || event.altKey)) return null
  if (isTyping(event)) return null
  const key = keyName(event)
  if (history && event.repeat && keys[key]) return () => event.preventDefault()
  if (event.repeat && !MOVES.has(key)) return null
  return keys[key] ?? null
}

/**
 * A held ⏎ on a button presses it once (docs/frontend.md §5 item 10). A browser clicks a focused
 * button again for every repeat of a held ⏎, so a keydown handler on the button, or on a box of
 * buttons, drops the repeats. `AppButton.vue` uses it on every button.
 */
export function dropHeldEnter(event: KeyboardEvent): void {
  if (event.repeat && event.key === 'Enter') event.preventDefault()
}

/**
 * The star keys, 1 to 5 and 0, for a screen's key map (mockup 261216-star-ratings): each rates
 * the focused shot through `rate` with its figure, 0 for none. `taking` is the screen's own guard,
 * which leaves the press alone when there is no shot to act on.
 */
export function starKeys(
  taking: (action: () => void) => (event: KeyboardEvent) => void,
  rate: (stars: number) => void,
): KeyMap {
  return Object.fromEntries(
    [0, 1, 2, 3, 4, 5].map((stars) => [String(stars), taking(() => rate(stars))]),
  )
}

/** Listens for the screen's keys while the screen is shown. */
export function useShortcuts(keys: KeyMap): void {
  function onKeydown(event: KeyboardEvent): void {
    const run = resolve(keys, event)
    if (!run) return
    run(event)
  }
  onMounted(() => window.addEventListener('keydown', onKeydown))
  onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
}

/** ⌘K on a Mac, Ctrl+K elsewhere. It works everywhere, a field included. */
export const isPaletteKey = (event: KeyboardEvent): boolean =>
  (event.metaKey || event.ctrlKey) && !event.altKey && event.key.toLowerCase() === 'k'

/**
 * The palette's shortcut: opens it, or closes it, once per press. A held shortcut is still
 * taken from the browser, and does nothing more. Over the shortcut sheet or the search panel it
 * closes that and opens the palette: one window at a time.
 */
export function onPaletteKey(event: KeyboardEvent): void {
  if (!isPaletteKey(event)) return
  event.preventDefault()
  if (event.repeat) return
  if (sheetOpen.value || searchOpen.value) {
    sheetOpen.value = false
    searchOpen.value = false
    paletteOpen.value = true
  } else paletteOpen.value = !paletteOpen.value
}

/** What the keycap for the palette shows on this machine. */
export function paletteKeycap(): Keycap {
  return paletteCap()
}

/** Keys that are only half a key: they wait for the letter. */
const MODIFIERS: ReadonlySet<string> = new Set(['Shift', 'Control', 'Alt', 'Meta', 'CapsLock'])

let goTimer: ReturnType<typeof setTimeout> | undefined

function endGo(): void {
  clearTimeout(goTimer)
  goPending.value = false
}

// A window opening ends the wait: what is typed there is typing, never a place.
watch(
  [paletteOpen, sheetOpen, searchOpen],
  ([palette, sheet, search]) => {
    if (palette || sheet || search) endGo()
  },
  { flush: 'sync' },
)

/**
 * The app's own keys, ahead of the screen's: `?`, `/`, ⇧A, ⇧J, ⇧K, ⇧T, and G with its places. They
 * follow `resolve`'s rules. After G the next key is a place and only that: a place in `places`
 * goes there, Esc or any other key ends the wait and does nothing else, and the 1.5 seconds end
 * it too. A held G's repeats leave the wait as it is. A key typed in a field, or in the palette
 * or the sheet, ends the wait and types as usual. A key the app runs, and the key after G, are
 * marked handled, so the screen leaves them.
 *
 * `leave` is what G does at once besides starting the wait: in the shot view and the large view it
 * goes back to the contact sheet (call 88). When it answers a promise, a place pressed before the
 * promise settles goes once it has, so G then R from full screen ends on the roll list.
 */
export function appKeydown(
  keys: KeyMap,
  places: KeyMap,
  active: () => boolean = () => true,
  leave: () => Promise<void> | void = () => {},
  /** The keys that rest on this screen, which has another use for them or none. */
  rests: (key: string) => boolean = () => false,
): (event: KeyboardEvent) => void {
  let leaving: Promise<void> | null = null
  const begin = (): void => {
    clearTimeout(goTimer)
    goPending.value = true
    goTimer = setTimeout(endGo, GO_WAIT_MS)
    const way = leave()
    if (way instanceof Promise) {
      const settled: Promise<void> = way
        .catch(() => {})
        .finally(() => {
          if (leaving === settled) leaving = null
        })
      leaving = settled
    }
  }
  return (event) => {
    // The login screen has none of these keys.
    if (!active()) {
      endGo()
      return
    }
    if (goPending.value) {
      if (MODIFIERS.has(event.key)) return
      if (event.repeat) {
        event.preventDefault()
        return
      }
      endGo()
      // A key with ⌘, Ctrl or Alt is the browser's or the palette's, as always, and a key in a
      // field or an open window is typing.
      if (event.metaKey || event.ctrlKey || event.altKey) return
      if (isTyping(event) || paletteOpen.value || sheetOpen.value || searchOpen.value) return
      event.preventDefault()
      const go = places[keyName(event)]
      if (!go) return
      if (leaving) void leaving.then(() => go(event))
      else go(event)
      return
    }
    const run = resolve({ ...keys, g: begin }, event)
    if (!run || rests(keyName(event))) return
    event.preventDefault()
    run(event)
  }
}

/**
 * Listens for the app's keys while the app is shown. It listens in the capture phase, so it
 * hears a key before any screen does.
 */
export function useAppShortcuts(
  keys: KeyMap,
  places: KeyMap,
  active: () => boolean,
  leave?: () => Promise<void> | void,
  rests?: (key: string) => boolean,
): void {
  const onKeydown = appKeydown(keys, places, active, leave, rests)
  onMounted(() => window.addEventListener('keydown', onKeydown, { capture: true }))
  onBeforeUnmount(() => {
    window.removeEventListener('keydown', onKeydown, { capture: true })
    endGo()
  })
}
