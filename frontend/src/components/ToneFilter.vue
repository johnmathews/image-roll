<script setup lang="ts">
/**
 * The filter that draws a preset's look on a picture (ADR-0039, ADR-0041). A page has one, for the
 * preset on screen, and each picture points at it with `toneStyle` (lib/tone.ts). It is moved out
 * of sight and never `display: none`, with which some browsers leave the picture out too.
 */
import { computed } from 'vue'

import type { PresetLook } from '@/api/types'
import { filterId, isPlain, tableOf } from '@/lib/tone'

const props = defineProps<{ look: PresetLook | null }>()

/** Once for the three colours: 257 values each time something moves. */
const values = computed(() => (props.look === null ? '' : tableOf(props.look)))
</script>

<template>
  <svg width="0" height="0" class="absolute" aria-hidden="true" focusable="false">
    <defs>
      <filter
        v-if="look && !isPlain(look)"
        :id="filterId(look)"
        x="0"
        y="0"
        width="100%"
        height="100%"
        color-interpolation-filters="sRGB"
      >
        <feComponentTransfer>
          <feFuncR type="table" :tableValues="values" />
          <feFuncG type="table" :tableValues="values" />
          <feFuncB type="table" :tableValues="values" />
        </feComponentTransfer>
      </filter>
    </defs>
  </svg>
</template>
