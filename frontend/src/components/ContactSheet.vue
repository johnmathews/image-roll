<script setup lang="ts">
/**
 * The review screen's grid (components/ContactSheet/README.md): every group of a roll on one
 * sheet, with exactly one shot focused.
 *
 * The sheet is one tab stop. The focused shot is the only one that takes Tab, and one watcher
 * here moves the browser's focus when the store's focus moves, so no tile watches anything.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, useTemplateRef, watch } from 'vue'

import { isLow } from '@/composables/sheetLayout'
import { type Box, rowStep } from '@/lib/navigation'
import type { Section } from '@/lib/sections'
import type { ShotNote } from '@/stores/sheet'

import ShotGroup from './ShotGroup.vue'

const props = withDefaults(
  defineProps<{
    sections: Section[]
    focusedId: number | null
    /** What a shot's tile says beyond its decision: a refused decision, or that it is set aside. */
    notes?: ReadonlyMap<number, ShotNote>
    /** The least width of a photo, in pixels. */
    photo?: number
    /** True with a row for each group. Off, groups share a row, each in a box. */
    rows?: boolean
    /** True while the kept photos show alone. */
    keptOnly?: boolean
  }>(),
  { notes: undefined, photo: 220, rows: true, keptOnly: false },
)
const emit = defineEmits<{
  /** A shot without focus was clicked or tapped. */
  pick: [id: number]
  /** The focused shot was clicked or tapped. */
  open: [id: number]
  /** An arrow key moved focus by a row, pressed or held down. */
  focus: [id: number, held: boolean]
}>()

const grid = useTemplateRef<HTMLElement>('grid')
/** What styles/main.css lays the grid out by. The tiles are the same in all three. */
const layout = computed(() => (props.keptOnly ? 'kept' : props.rows ? 'rows' : 'boxes'))

const tile = (id: number | null): HTMLElement | null =>
  id === null ? null : (grid.value?.querySelector<HTMLElement>(`[data-shot-id="${id}"]`) ?? null)

/** True when moving the browser's focus would pull it out of a field or an open dialog. */
function focusIsBusy(): boolean {
  const active = document.activeElement
  if (!(active instanceof HTMLElement)) return false
  return (
    active.closest('[role="dialog"]') !== null ||
    active.matches('input, textarea, select, [contenteditable="true"]')
  )
}

/**
 * Puts the browser's focus on the focused shot and brings it into view. `stay` focuses it and
 * scrolls nothing.
 */
function focusCurrent(block: ScrollLogicalPosition | 'stay' = 'nearest'): void {
  const element = tile(props.focusedId)
  if (!element || focusIsBusy()) return
  element.focus({ preventScroll: true })
  if (block !== 'stay') element.scrollIntoView({ block, inline: 'nearest' })
}

/** The up and down arrows: the shot above or below, by where the tiles are on the page. */
function moveRow(direction: 1 | -1, held = false): void {
  if (!grid.value) return
  // The tiles that Kept only hides are on the page all the same.
  const shown = props.keptOnly ? '[data-mark="keep"][data-shot-id]' : '[data-shot-id]'
  const boxes: Box[] = [...grid.value.querySelectorAll<HTMLElement>(shown)].map((element) => {
    const { left, right, top, bottom } = element.getBoundingClientRect()
    return { id: Number(element.dataset.shotId), left, right, top, bottom }
  })
  const next = rowStep(boxes, props.focusedId, direction)
  if (next !== null) emit('focus', next, held)
}

watch(
  () => props.focusedId,
  () => void nextTick(focusCurrent),
  { flush: 'post' },
)
/**
 * The focused shot stays in view when the layout changes. The browser's focus stays on a button
 * that made the change, so that a second press takes it back. Runs after the watcher above, which
 * has moved it when Kept only gave another shot focus.
 */
watch(
  [() => props.photo, layout],
  () => {
    const pressed = document.activeElement
    void nextTick(() => {
      focusCurrent()
      if (pressed instanceof HTMLElement && pressed.matches('button')) {
        pressed.focus({ preventScroll: true })
      }
    })
  },
  { flush: 'pre' },
)
// Coming back from a shot's detail view, the same shot has focus and is in view. The sheet's
// first shot needs no scroll: the top of the sheet shows it, or shows what sits above the grid,
// such as the note of files not in Immich, which the reader is meant to see first.
onMounted(
  () =>
    void nextTick(() => {
      const first = grid.value?.querySelector<HTMLElement>('[data-shot-id]')
      focusCurrent(first && Number(first.dataset.shotId) === props.focusedId ? 'stay' : 'center')
    }),
)

/**
 * The focused shot also stays in view when the window changes, as at each step of the browser's zoom:
 * the photos take other rows then, and in a low window another box scrolls. Not for a reader who had
 * scrolled away from it, nor for a height alone, which a touch screen changes during a scroll. The
 * browser's focus stays where it is.
 */
let inView = false
let shape = ''
const shapeNow = (): string => `${window.innerWidth} ${isLow()}`
// It reports after a resize has been handled, so `inView` still says how it was before. jsdom has none.
const eye =
  typeof IntersectionObserver === 'function'
    ? new IntersectionObserver((seen) => (inView = seen.at(-1)?.isIntersecting ?? false))
    : null
function onResize(): void {
  const before = shape
  shape = shapeNow()
  if (shape !== before && inView) {
    tile(props.focusedId)?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }
}
function watchCurrent(): void {
  eye?.disconnect()
  const current = tile(props.focusedId)
  if (current) eye?.observe(current)
}
watch([() => props.focusedId, () => props.sections], watchCurrent, { flush: 'post' })
onMounted(() => {
  shape = shapeNow()
  watchCurrent()
  window.addEventListener('resize', onResize)
})
onBeforeUnmount(() => {
  eye?.disconnect()
  window.removeEventListener('resize', onResize)
})

defineExpose({ focusCurrent, moveRow })
</script>

<template>
  <div ref="grid" class="sheet-grid" :data-layout="layout" :style="{ '--photo': `${photo}px` }">
    <ShotGroup
      v-for="section in sections"
      :key="section.key"
      :section="section"
      :focused-id="focusedId"
      :notes="notes"
      :loose="keptOnly"
      @pick="emit('pick', $event)"
      @open="emit('open', $event)"
      @retry="() => focusCurrent()"
    />
  </div>
</template>
