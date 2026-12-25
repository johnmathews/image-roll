/**
 * The switch between image-roll's version and Lightroom's (components/ComparisonView/README.md):
 * F, a button and a press on the photo follow one rule. A short press switches, and one held for
 * more than 300 ms looks and lets go. A window that loses the keyboard, and a touch that turns
 * into a scroll, let go too.
 */
import { type Ref, onBeforeUnmount, onMounted, ref } from 'vue'

export type Version = 'ours' | 'lightroom'

/** A press longer than this looks and lets go. */
const HOLD_MS = 300

export interface PhotoSwitch {
  shown: Ref<Version>
  /** F, or a pointer on the photo, goes down. */
  press: () => void
  /** A pointer goes down on the button. */
  pressButton: (event: PointerEvent) => void
  /** The button by the keyboard or a screen reader. A pointer's press has `press` already. */
  click: (event: MouseEvent) => void
  /** Back to image-roll's version, with nothing held. */
  reset: () => void
}

/** `can` says whether there are two versions to switch between, one at a time. */
export function usePhotoSwitch(can: () => boolean): PhotoSwitch {
  const shown = ref<Version>('ours')
  let held: { since: number; was: Version } | null = null

  const flip = (): void => {
    shown.value = shown.value === 'ours' ? 'lightroom' : 'ours'
  }
  function press(): void {
    if (held !== null || !can()) return
    held = { since: performance.now(), was: shown.value }
    flip()
  }
  function letGo(always: boolean): void {
    if (held === null) return
    if (always || performance.now() - held.since > HOLD_MS) shown.value = held.was
    held = null
  }

  const up = (): void => letGo(false)
  const cancel = (): void => letGo(true)
  const keyUp = (event: KeyboardEvent): void => {
    if (event.key.toLowerCase() === 'f') letGo(false)
  }
  onMounted(() => {
    window.addEventListener('pointerup', up)
    window.addEventListener('pointercancel', cancel)
    window.addEventListener('keyup', keyUp)
    window.addEventListener('blur', cancel)
  })
  onBeforeUnmount(() => {
    window.removeEventListener('pointerup', up)
    window.removeEventListener('pointercancel', cancel)
    window.removeEventListener('keyup', keyUp)
    window.removeEventListener('blur', cancel)
  })

  return {
    shown,
    press,
    pressButton: (event) => {
      if (event.button === 0) press()
    },
    click: (event) => {
      if (event.detail === 0) flip()
    },
    reset: () => {
      held = null
      shown.value = 'ours'
    },
  }
}
