<script setup lang="ts">
/**
 * What the composition analysis saw, over a shot's large photo, one layer at a time
 * (components/CompositionOverlay/README.md, mockups 261218-composition-overlay, A, and
 * 261218-overlay-depth-fill): the objects round the subject, the subject's outline, or the depth
 * bands as shaded areas.
 *
 * It lies on the photo's own box, not on the letterbox round it. Every line is a canvas halo
 * under an ink line, in screen pixels (styles/main.css). Only the depth layer shades the photo,
 * in the colours the reviewer chose for the account (stores/preferences.ts). The lines, fills
 * and tags are hidden from screen readers; a list read by them alone says the same facts.
 *
 * A tag never covers another tag or the formats tag, so the tags are placed once they are laid
 * out, in pixels (`placeTags`), and again when the photo's size changes. Until then they are
 * hidden.
 */
import { computed, onBeforeUnmount, onMounted, ref, useTemplateRef, watch } from 'vue'

import type { Overlay } from '@/api/types'
import { type LayerId, type Rect, type Spot, drawingOf, photoBox, placeTags } from '@/lib/overlay'
import { usePreferencesStore } from '@/stores/preferences'

import PhotoTag from './PhotoTag.vue'

const props = defineProps<{
  overlay: Overlay
  layer: LayerId
  /** The shot's reasons: "Subject cut off" names a cut edge as cut off. */
  reasons: readonly string[]
  /** The photo's width over its height, once it has loaded, else the overlay's own. */
  aspect: number | null
}>()

const preferences = usePreferencesStore()
const colours = computed(() => preferences.depthColours)

const drawing = computed(() => drawingOf(props.overlay, props.layer, props.reasons, colours.value))
const box = computed(() => photoBox(props.aspect ?? props.overlay.aspect))

const root = useTemplateRef<HTMLElement>('root')
/** Each tag's place in pixels, in the drawing's order, once measured. */
const spots = ref<Spot[] | null>(null)

/** A tag the photo's figure holds itself, the formats tag, in the overlay's pixels. */
function takenOnFigure(element: HTMLElement): Rect[] {
  const figure = element.closest('figure')
  if (!figure) return []
  const origin = element.getBoundingClientRect()
  return [...figure.querySelectorAll<HTMLElement>(':scope > [data-part="tag"]')].map((tag) => {
    const at = tag.getBoundingClientRect()
    return { x: at.left - origin.left, y: at.top - origin.top, w: at.width, h: at.height }
  })
}

/** Measures the tags and finds each one's place. */
function place(): void {
  const element = root.value
  if (!element) return
  const tags = [...element.querySelectorAll<HTMLElement>('[data-part="overlay-tag"]')]
  const width = element.clientWidth
  const height = element.clientHeight
  const measured = drawing.value.tags.map((tag, index) => ({
    place: tag.place,
    w: tags[index]?.offsetWidth ?? 0,
    h: tags[index]?.offsetHeight ?? 0,
  }))
  spots.value = placeTags(width, height, measured, takenOnFigure(element))
}

/** A tag's style: at its place, or hidden until it has one. */
function tagStyle(index: number): Record<string, string> {
  const spot = spots.value?.[index]
  return spot
    ? { transform: `translate(${Math.round(spot.x)}px, ${Math.round(spot.y)}px)` }
    : { visibility: 'hidden' }
}

// After the DOM has the new tags: a transform does not change a tag's measured size.
watch(drawing, place, { flush: 'post' })

let watcher: ResizeObserver | null = null
onMounted(() => {
  place()
  // jsdom has no ResizeObserver: a test's photo never changes size.
  if (typeof ResizeObserver === 'function' && root.value) {
    watcher = new ResizeObserver(() => place())
    watcher.observe(root.value)
  }
  // A tag's width changes when the fonts arrive.
  void document.fonts?.ready.then(() => place())
})
onBeforeUnmount(() => watcher?.disconnect())
</script>

<template>
  <div
    ref="root"
    class="pointer-events-none absolute"
    :style="box"
    data-part="overlay"
    :data-layer="layer"
    :data-depth-colours="colours"
  >
    <svg
      class="overlay-lines"
      viewBox="0 0 1000 1000"
      preserveAspectRatio="none"
      aria-hidden="true"
      focusable="false"
    >
      <g v-if="drawing.fills.length > 0" class="bands" data-part="overlay-fills">
        <path
          v-for="fill in drawing.fills"
          :key="fill.band"
          class="band-fill"
          :data-band="fill.band"
          fill-rule="evenodd"
          :d="fill.d"
        />
      </g>
      <g v-for="(stroke, index) in drawing.strokes" :key="`${layer}-${index}`">
        <path class="halo" :class="stroke.kind" :d="stroke.d" />
        <path class="ink" :class="stroke.kind" :d="stroke.d" />
      </g>
    </svg>
    <PhotoTag
      v-for="(tag, index) in drawing.tags"
      :key="`${layer}-${index}-${tag.text}`"
      wrap
      class="absolute top-0 left-0 max-w-[calc(100%-8px)]"
      :style="tagStyle(index)"
      aria-hidden="true"
      data-part="overlay-tag"
    >
      <span v-if="tag.chip" class="band-chip" :data-band="tag.chip"></span>{{ tag.text }}
    </PhotoTag>
    <ul class="sr-only" data-part="overlay-said">
      <li v-for="(line, index) in drawing.said" :key="`${index}-${line}`">{{ line }}</li>
    </ul>
  </div>
</template>
