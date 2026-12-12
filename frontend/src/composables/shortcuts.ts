/**
 * The keyboard, handled once per screen. A screen names its keys and what each does. Nothing
 * runs while the reviewer types in a field, while the command palette is open, or with ⌘, Ctrl
 * or Alt held, so the browser's own shortcuts keep working.
 *
 * A held key repeats for movement only. Every other key acts once per press: a held Z would
 * undo every action, and nothing brings an undone action back.
 */
import { onBeforeUnmount, onMounted, ref } from 'vue'

/** True while the command palette is open. It takes the keyboard for itself. */
export const paletteOpen = ref(false)

export type KeyMap = Record<string, (event: KeyboardEvent) => void>

/** The keys that move focus. Holding one walks the sheet. */
const MOVES: ReadonlySet<string> = new Set([
  'j',
  'k',
  'ArrowLeft',
  'ArrowRight',
  'ArrowUp',
  'ArrowDown',
])

const FIELDS = 'input, textarea, select, [contenteditable="true"]'
const CONTROLS = 'button, a[href], summary'

/** True when the key was pressed in a field that takes typing. */
export const isTyping = (event: KeyboardEvent): boolean =>
  event.target instanceof Element && event.target.closest(FIELDS) !== null

/** True when the key was pressed on a control that acts on ⏎ itself. */
export const onControl = (event: KeyboardEvent): boolean =>
  event.target instanceof Element && event.target.closest(CONTROLS) !== null

/** The name a key map uses for the key: a letter in lower case, or the key's own name. */
export const keyName = (event: KeyboardEvent): string =>
  event.key.length === 1 ? event.key.toLowerCase() : event.key

/** Finds what a key press runs, or nothing when the press belongs to someone else. */
export function resolve(
  keys: KeyMap,
  event: KeyboardEvent,
): ((event: KeyboardEvent) => void) | null {
  if (event.defaultPrevented || paletteOpen.value) return null
  if (event.metaKey || event.ctrlKey || event.altKey) return null
  if (isTyping(event)) return null
  const key = keyName(event)
  if (event.repeat && !MOVES.has(key)) return null
  return keys[key] ?? null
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
 * taken from the browser, and does nothing more.
 */
export function onPaletteKey(event: KeyboardEvent): void {
  if (!isPaletteKey(event)) return
  event.preventDefault()
  if (!event.repeat) paletteOpen.value = !paletteOpen.value
}

/** What the keycap for the palette shows on this machine. */
export function paletteKeycap(): { k: string; name: string } {
  const mac = /mac|iphone|ipad/i.test(navigator.platform || navigator.userAgent)
  return mac ? { k: '⌘K', name: 'Command K' } : { k: 'Ctrl K', name: 'Control K' }
}
