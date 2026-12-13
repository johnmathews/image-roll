<script setup lang="ts">
/**
 * One thin bar that fills as work is done, on the card copy's `notice` band and nowhere else
 * (components/ProgressBar/README.md). The fill is `on-notice`. The track is `control-border`
 * in light and `canvas` in dark, so the empty part shows and the fill holds 3:1 on it.
 */
import { computed } from 'vue'

const props = defineProps<{
  /** The share done, from 0 to 100. */
  value: number
  /** The name of the work: "Card copy", "Analysis". */
  label: string
}>()

const share = computed(() => Math.min(100, Math.max(0, props.value)))
</script>

<template>
  <div
    role="progressbar"
    :aria-label="label"
    aria-valuemin="0"
    aria-valuemax="100"
    :aria-valuenow="Math.round(share)"
    class="bg-control-border dark:bg-canvas relative h-1 overflow-hidden rounded-xs"
  >
    <span class="bg-on-notice absolute inset-y-0 left-0" :style="{ width: `${share}%` }" />
  </div>
</template>
