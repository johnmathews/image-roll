<script setup lang="ts">
/**
 * What the composition analysis saw, traced in lines over a shot's large photo, one layer at a
 * time (components/CompositionOverlay/README.md, mockup 261218-composition-overlay, A): the
 * objects round the subject, the subject's outline, or the depth bands.
 *
 * It lies on the photo's own box, not on the letterbox round it, and never tints or veils it.
 * Every line is a canvas halo under an ink line, in screen pixels (styles/main.css). The lines
 * and the tags are hidden from screen readers; a list read by them alone says the same facts.
 */
import { computed } from 'vue'

import type { Overlay } from '@/api/types'
import { type LayerId, drawingOf, photoBox } from '@/lib/overlay'

import PhotoTag from './PhotoTag.vue'

const props = defineProps<{
  overlay: Overlay
  layer: LayerId
  /** The shot's reasons: "Subject cut off" names a cut edge as cut off. */
  reasons: readonly string[]
  /** The photo's width over its height, once it has loaded, else the overlay's own. */
  aspect: number | null
}>()

const drawing = computed(() => drawingOf(props.overlay, props.layer, props.reasons))
const box = computed(() => photoBox(props.aspect ?? props.overlay.aspect))
</script>

<template>
  <div class="pointer-events-none absolute" :style="box" data-part="overlay" :data-layer="layer">
    <svg
      class="overlay-lines"
      viewBox="0 0 1000 1000"
      preserveAspectRatio="none"
      aria-hidden="true"
      focusable="false"
    >
      <g v-for="(stroke, index) in drawing.strokes" :key="`${layer}-${index}`">
        <path class="halo" :class="stroke.kind" :d="stroke.d" />
        <path class="ink" :class="stroke.kind" :d="stroke.d" />
      </g>
    </svg>
    <PhotoTag
      v-for="tag in drawing.tags"
      :key="tag.text + JSON.stringify(tag.style)"
      class="absolute"
      :style="tag.style"
      aria-hidden="true"
      data-part="overlay-tag"
    >
      {{ tag.text }}
    </PhotoTag>
    <ul class="sr-only" data-part="overlay-said">
      <li v-for="(line, index) in drawing.said" :key="`${index}-${line}`">{{ line }}</li>
    </ul>
  </div>
</template>
