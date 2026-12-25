/**
 * The zoom of a photo in its box (components/ComparisonView/README.md): doubling from 1× to 8×,
 * and moved by a drag or by ⇧ and an arrow. Two pictures of one photo share one zoom, so they
 * always show the same place.
 */
import { type ComputedRef, type Ref, computed, onBeforeUnmount, onMounted, ref } from 'vue'

import type { KeyMap } from './shortcuts'

export const MAX_ZOOM = 8
/** How far ⇧ and an arrow move a zoomed photo, in shares of what shows. */
const PAN = 0.15

export interface PhotoZoom {
  zoom: Ref<number>
  /** The style that moves a picture inside its box. */
  moved: ComputedRef<{ transform: string }>
  zoomTo: (times: number) => void
  /** Brings a point of the photo to the middle, in shares of it. */
  lookAt: (x: number, y: number) => void
  reset: () => void
  /** The pointer goes down on a zoomed photo, and moves. The box is the one it is on. */
  startDrag: (event: PointerEvent) => void
  drag: (event: PointerEvent) => void
  /**
   * A finger comes down on the photo. On a zoomed one it is ours alone. A finger that lifts while
   * it moves is a fling to the browser, although nothing scrolls there, and Chromium takes the
   * next tap to end it. A photo that is not zoomed still scrolls the page.
   */
  touch: (event: TouchEvent) => void
  /** +, −, 0, and ⇧ with an arrow. An arrow alone is the page's. */
  keys: KeyMap
}

export function usePhotoZoom(can: () => boolean): PhotoZoom {
  const zoom = ref(1)
  /** The point of the photo in the middle of the box, in shares of it. */
  const middle = ref({ x: 0.5, y: 0.5 })
  let from: { x: number; y: number } | null = null

  const moved = computed(() => ({
    transform: `scale(${zoom.value}) translate(${(0.5 - middle.value.x) * 100}%, ${(0.5 - middle.value.y) * 100}%)`,
  }))

  function lookAt(x: number, y: number): void {
    // The photo always fills the box.
    const edge = 0.5 / zoom.value
    const inside = (at: number): number => Math.min(1 - edge, Math.max(edge, at))
    middle.value = { x: inside(x), y: inside(y) }
  }
  function zoomTo(times: number): void {
    if (!can()) return
    zoom.value = Math.min(MAX_ZOOM, Math.max(1, times))
    lookAt(middle.value.x, middle.value.y)
  }
  /** By shares of what shows, so a press moves as far on screen at every zoom. */
  const pan = (right: number, down: number): void =>
    lookAt(middle.value.x + right / zoom.value, middle.value.y + down / zoom.value)

  const panKey =
    (right: number, down: number) =>
    (event: KeyboardEvent): void => {
      if (!event.shiftKey) return
      event.preventDefault()
      if (zoom.value > 1) pan(right * PAN, down * PAN)
    }

  const endDrag = (): void => {
    from = null
  }
  onMounted(() => {
    window.addEventListener('pointerup', endDrag)
    window.addEventListener('pointercancel', endDrag)
  })
  onBeforeUnmount(() => {
    window.removeEventListener('pointerup', endDrag)
    window.removeEventListener('pointercancel', endDrag)
  })

  return {
    zoom,
    moved,
    zoomTo,
    lookAt,
    reset: () => {
      zoom.value = 1
      middle.value = { x: 0.5, y: 0.5 }
    },
    startDrag: (event) => {
      from = { x: event.clientX, y: event.clientY }
      ;(event.currentTarget as HTMLElement).setPointerCapture?.(event.pointerId)
    },
    drag: (event) => {
      if (from === null || zoom.value === 1) return
      const at = (event.currentTarget as HTMLElement).getBoundingClientRect()
      if (at.width === 0) return
      pan(-(event.clientX - from.x) / at.width, -(event.clientY - from.y) / at.height)
      from = { x: event.clientX, y: event.clientY }
    },
    touch: (event) => {
      if (zoom.value > 1) event.preventDefault()
    },
    keys: {
      '+': () => zoomTo(zoom.value * 2),
      '=': () => zoomTo(zoom.value * 2),
      '-': () => zoomTo(zoom.value / 2),
      '0': () => zoomTo(1),
      ArrowLeft: panKey(-1, 0),
      ArrowRight: panKey(1, 0),
      ArrowUp: panKey(0, -1),
      ArrowDown: panKey(0, 1),
    },
  }
}
