<script setup lang="ts">
/**
 * The review screen's grid (components/ContactSheet/README.md): every group of a roll on one
 * sheet, with exactly one shot focused.
 *
 * The sheet is one tab stop. The focused shot is the only one that takes Tab, and one watcher
 * here moves the browser's focus when the store's focus moves, so no tile watches anything.
 */
import { nextTick, onMounted, useTemplateRef, watch } from 'vue'

import { type Box, rowStep } from '@/lib/navigation'
import type { Section } from '@/lib/sections'
import type { ShotNote } from '@/stores/sheet'

import ShotGroup from './ShotGroup.vue'

const props = defineProps<{
  sections: Section[]
  focusedId: number | null
  /** What a shot's tile says beyond its decision: a refused decision, or that it is set aside. */
  notes?: ReadonlyMap<number, ShotNote>
}>()
const emit = defineEmits<{
  /** A shot without focus was clicked or tapped. */
  pick: [id: number]
  /** The focused shot was clicked or tapped. */
  open: [id: number]
  /** An arrow key moved focus by a row. */
  focus: [id: number]
}>()

const grid = useTemplateRef<HTMLElement>('grid')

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
function moveRow(direction: 1 | -1): void {
  if (!grid.value) return
  const boxes: Box[] = [...grid.value.querySelectorAll<HTMLElement>('[data-shot-id]')].map(
    (element) => {
      const { left, right, top, bottom } = element.getBoundingClientRect()
      return { id: Number(element.dataset.shotId), left, right, top, bottom }
    },
  )
  const next = rowStep(boxes, props.focusedId, direction)
  if (next !== null) emit('focus', next)
}

watch(
  () => props.focusedId,
  () => void nextTick(focusCurrent),
  { flush: 'post' },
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

defineExpose({ focusCurrent, moveRow })
</script>

<template>
  <div ref="grid" class="sheet-grid">
    <ShotGroup
      v-for="section in sections"
      :key="section.key"
      :section="section"
      :focused-id="focusedId"
      :notes="notes"
      @pick="emit('pick', $event)"
      @open="emit('open', $event)"
      @retry="() => focusCurrent()"
    />
  </div>
</template>
