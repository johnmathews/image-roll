<script setup lang="ts">
/**
 * The grease-pencil mark over a photo: a loop round a kept shot, a cross through a rejected
 * one (components/PencilMark/README.md). Two strokes on one path: a canvas halo underneath, the
 * rough wax on top. The caption says the state, so the mark is hidden from screen readers.
 */
import { computed } from 'vue'

import { PENCIL_BOX, WAX_FILTER, pencilCross, pencilLoop, pencilSeed } from '@/lib/pencil'

const props = defineProps<{
  state: 'keep' | 'reject'
  /** The number under the photo. The same number always draws the same mark. */
  number: number
}>()

const paths = computed(() => {
  const seed = pencilSeed(props.number)
  return props.state === 'keep' ? pencilLoop(seed) : pencilCross(seed)
})
</script>

<template>
  <svg
    class="pencil"
    :data-state="state"
    :viewBox="`0 0 ${PENCIL_BOX.width} ${PENCIL_BOX.height}`"
    preserveAspectRatio="none"
    aria-hidden="true"
    focusable="false"
  >
    <path v-for="d in paths" :key="`halo-${d}`" class="halo" :d="d" />
    <g :filter="`url(#${WAX_FILTER})`">
      <path v-for="d in paths" :key="`wax-${d}`" class="wax" :d="d" />
    </g>
  </svg>
</template>
