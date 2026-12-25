<script setup lang="ts">
/**
 * The filter that draws a preset's sliders on a picture (ADR-0039). A page has one, for the
 * preset on screen, and each picture points at it with `toneStyle` (lib/tone.ts). It is moved out
 * of sight and never `display: none`, with which some browsers leave the picture out too.
 */
import type { PresetSliders } from '@/api/types'
import { filterId, isZero, tableOf } from '@/lib/tone'

defineProps<{ sliders: PresetSliders | null }>()
</script>

<template>
  <svg width="0" height="0" class="absolute" aria-hidden="true" focusable="false">
    <defs>
      <filter
        v-if="sliders && !isZero(sliders)"
        :id="filterId(sliders)"
        x="0"
        y="0"
        width="100%"
        height="100%"
        color-interpolation-filters="sRGB"
      >
        <feComponentTransfer>
          <feFuncR type="table" :tableValues="tableOf(sliders)" />
          <feFuncG type="table" :tableValues="tableOf(sliders)" />
          <feFuncB type="table" :tableValues="tableOf(sliders)" />
        </feComponentTransfer>
      </filter>
    </defs>
  </svg>
</template>
