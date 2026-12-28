<script setup lang="ts">
/**
 * The part of a photo that stays, on the whole photo (components/CropOverlay/README.md): its edge,
 * a grid, a shade over the rest and eight handles. A drag inside moves the crop, one on a handle
 * moves that side or corner, and both stop at the photo's edge. The arrows do the same.
 *
 * It keeps nothing: every move is the shape as it would be, for the store to take.
 */
import { computed, useTemplateRef } from 'vue'

import type { CropPlacing } from '@/composables/editPhoto'
import * as copy from '@/lib/copy'
import { HANDLES, type Handle, dragged, moved } from '@/lib/crop'
import { type Lying, turnedLying } from '@/lib/edit'
import { type Point, type Shape, isStraight } from '@/lib/shape'

const props = defineProps<{
  shape: Shape
  lies: Lying
  placing: CropPlacing
  /** "5410 × 4057", or null while nobody knows it. */
  size: string | null
  phone: boolean
}>()
const emit = defineEmits<{ change: [shape: Shape, kind: 'drag' | 'key-crop']; rest: [] }>()

/** How near a press has to be to take a handle, each way, in px: with a pointer, with a finger. */
const REACH = { pointer: 13, finger: 22 } as const
/** An arrow moves by this share of the photo, and with ⇧ by five times that. */
const STEP = 0.01

const root = useTemplateRef<HTMLElement>('root')
const box = useTemplateRef<HTMLElement>('box')
defineExpose({ focus: (): void => box.value?.focus({ preventScroll: true }), nudge })

/** Where a handle stands, in shares of the box that this fills. */
function placeOf(handle: Handle): Point {
  const { left, top, width, height } = props.placing.crop
  const x = handle.includes('w') ? 0 : handle.includes('e') ? 1 : 0.5
  const y = handle.includes('n') ? 0 : handle.includes('s') ? 1 : 0.5
  return [left + width * x, top + height * y]
}
const percent = (share: number): string => `${share * 100}%`
const cropStyle = computed(() => {
  const { left, top, width, height } = props.placing.crop
  return {
    left: percent(left),
    top: percent(top),
    width: percent(width),
    height: percent(height),
  }
})
const lines = computed(() => (isStraight(props.shape) ? 3 : 6))

// ---- By hand --------------------------------------------------------------------------------
let drag: { id: number; x: number; y: number; handle: Handle | null; from: Shape } | null = null

function handleAt(event: PointerEvent, bounds: DOMRect): Handle | null {
  const reach = REACH[props.phone || event.pointerType === 'touch' ? 'finger' : 'pointer']
  let nearest: Handle | null = null
  let least = Infinity
  for (const handle of HANDLES) {
    const [x, y] = placeOf(handle)
    const across = Math.abs(event.clientX - bounds.left - x * bounds.width)
    const down = Math.abs(event.clientY - bounds.top - y * bounds.height)
    const far = Math.hypot(across, down)
    if (across <= reach && down <= reach && far < least) [nearest, least] = [handle, far]
  }
  return nearest
}
function pointerDown(event: PointerEvent): void {
  if (event.button !== 0 || drag !== null || root.value === null) return
  const handle = handleAt(event, root.value.getBoundingClientRect())
  if (handle === null && !(event.target instanceof Node && box.value?.contains(event.target)))
    return
  event.preventDefault()
  drag = { id: event.pointerId, x: event.clientX, y: event.clientY, handle, from: props.shape }
  root.value.setPointerCapture?.(event.pointerId)
  if (handle === null) box.value?.focus({ preventScroll: true })
  else
    root.value
      .querySelector<HTMLElement>(`[data-handle="${handle}"]`)
      ?.focus({ preventScroll: true })
}
function pointerMove(event: PointerEvent): void {
  if (drag === null || event.pointerId !== drag.id) return
  const by: Point = [
    (event.clientX - drag.x) / props.placing.frame.width,
    (event.clientY - drag.y) / props.placing.frame.height,
  ]
  emit('change', asked(drag.from, drag.handle, by), 'drag')
}
function letGo(event: PointerEvent): void {
  if (drag === null || event.pointerId !== drag.id) return
  drag = null
  emit('rest')
}
function asked(from: Shape, handle: Handle | null, by: Point): Shape {
  const { frame, place } = turnedLying(props.lies, from.turn)
  return handle === null ? moved(from, frame, by, place) : dragged(from, frame, handle, by, place)
}

// ---- By keyboard ----------------------------------------------------------------------------
const WAYS: Readonly<Record<string, Point>> = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, -1],
  ArrowDown: [0, 1],
}
/** Moves the crop, or the handle that has the focus. True for a key that does. */
function nudge(event: KeyboardEvent, handle: Handle | null = null): boolean {
  if (event.metaKey || event.ctrlKey || event.altKey) return false
  const way = WAYS[event.key]
  if (way === undefined) return false
  event.preventDefault()
  const by = event.shiftKey ? 5 * STEP : STEP
  emit('change', asked(props.shape, handle, [way[0] * by, way[1] * by]), 'key-crop')
  return true
}
</script>

<template>
  <!-- eslint-disable-next-line vuejs-accessibility/no-static-element-interactions -->
  <div
    ref="root"
    class="absolute inset-0 touch-none select-none [-webkit-touch-callout:none]"
    data-part="crop"
    @pointerdown="pointerDown"
    @pointermove="pointerMove"
    @pointerup="letGo"
    @pointercancel="letGo"
    @lostpointercapture="letGo"
    @mousedown.prevent
    @contextmenu.prevent
  >
    <!-- The shade is the box's own shadow, so it ends where the crop does. -->
    <!-- eslint-disable-next-line vuejs-accessibility/no-static-element-interactions -->
    <div
      ref="box"
      class="crop-box border-ink absolute box-border cursor-move touch-none border"
      :style="cropStyle"
      role="group"
      tabindex="0"
      :aria-label="copy.edit.cropBox(size)"
      data-part="crop-box"
      data-focus-home
      @keydown="nudge"
    >
      <div class="crop-grid absolute inset-0 opacity-50" :style="{ '--n': lines }"></div>
    </div>
    <button
      v-for="handle in HANDLES"
      :key="handle"
      type="button"
      class="border-canvas bg-ink absolute -mt-1.5 -ml-1.5 size-3 cursor-pointer touch-none border p-0 outline-offset-2 after:absolute after:-inset-2 max-sm:after:-inset-[17px]"
      :style="{ left: percent(placeOf(handle)[0]), top: percent(placeOf(handle)[1]) }"
      :aria-label="copy.edit.handles[handle]"
      data-part="crop-handle"
      :data-handle="handle"
      @keydown="nudge($event, handle)"
    ></button>
  </div>
</template>
