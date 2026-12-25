<script setup lang="ts">
/**
 * One score on a track from 0 to 10, with a tick at its limit, and a line on what it means
 * (components/ScoreMeter/README.md). The line alone says how far a score lies past the track. The track is a picture of the figure beside it, so a
 * screen reader skips it.
 */
import { computed } from 'vue'

import * as copy from '@/lib/copy'
import { stepOf } from '@/lib/presets'

const props = defineProps<{
  name: string
  score: number
  limit: number
  /** Over this the photo fails badly. */
  badly: number
  /** What share of the photo the score speaks for. */
  covers: string
}>()

const S = copy.presets.score
const line = computed(
  () =>
    `${S.step[stepOf(props.score)]} · ${S.limit(props.score, props.limit, props.badly)}. ${props.covers}`,
)
</script>

<template>
  <div class="grid gap-1" data-part="meter">
    <p class="flex justify-between">
      <span>{{ name }}</span><span class="code" data-part="score">{{ score.toFixed(1) }}</span>
    </p>
    <div class="bg-control-border relative h-1 rounded-sm" aria-hidden="true">
      <span
        class="bg-ink absolute inset-y-0 left-0 rounded-sm"
        :style="{ width: `${Math.min(100, score * 10)}%` }"
      ></span>
      <i
        class="bg-ink absolute -inset-y-1 w-0.5 shadow-[0_0_0_2px_var(--canvas)]"
        :style="{ left: `${Math.min(100, limit * 10)}%` }"
      ></i>
    </div>
    <p class="caption text-ink-secondary">{{ line }}</p>
  </div>
</template>
