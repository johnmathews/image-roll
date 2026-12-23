<script setup lang="ts">
/**
 * The overlay's row below the photo and the legend under it (components/CompositionOverlay/
 * README.md): "Overlay", then Objects O, Subject mask S and Depth D, the layer shown pressed;
 * then what its lines or its bands' colours mean, its facts, and that the overlay keeps and
 * skips nothing. The depth legend's chips take the colours chosen for the account.
 *
 * Below 640px the row is a grid of three 36px buttons that take presses over 52px, with no
 * keycaps, under next and previous. A shot with no overlay has no row: the screen leaves this
 * out.
 */
import { computed } from 'vue'

import type { Overlay } from '@/api/types'
import * as copy from '@/lib/copy'
import { LAYERS, LAYER_KEYS, type LayerId, legendOf } from '@/lib/overlay'
import { usePreferencesStore } from '@/stores/preferences'

import AppButton from './AppButton.vue'
import KeyCap from './KeyCap.vue'

const props = defineProps<{
  overlay: Overlay
  layer: LayerId | null
  reasons: readonly string[]
}>()

const emit = defineEmits<{
  /** A button was pressed: show this layer, or hide it when it is shown. */
  toggle: [layer: LayerId]
}>()

const preferences = usePreferencesStore()

const legend = computed(() =>
  props.layer === null
    ? null
    : legendOf(props.overlay, props.layer, props.reasons, preferences.depthColours),
)

/** The phone's buttons are 36px and reach 52px; from 640px up they are the row's 28px. */
const BUTTON =
  'aria-pressed:bg-tile aria-pressed:border-control-border max-sm:h-9 max-sm:min-w-0 max-sm:px-1.5 max-sm:after:absolute max-sm:after:inset-x-0 max-sm:after:-inset-y-[9px]'
</script>

<template>
  <div class="mt-3" data-part="overlay-bar">
    <div
      class="grid grid-cols-3 items-center gap-2 sm:flex sm:flex-wrap"
      role="group"
      :aria-label="copy.overlay.heading"
      data-part="overlay-row"
    >
      <span class="caption text-ink-secondary col-span-3 sm:mr-1">{{ copy.overlay.heading }}</span>
      <AppButton
        v-for="each in LAYERS"
        :key="each"
        kind="quiet"
        :class="BUTTON"
        :aria-pressed="layer === each ? 'true' : 'false'"
        :data-layer="each"
        @click="emit('toggle', each)"
      >
        {{ copy.overlay.layers[each]
        }}<KeyCap class="max-sm:hidden" :k="LAYER_KEYS[each].toUpperCase()" />
      </AppButton>
    </div>
    <div
      v-if="legend"
      class="border-line mt-3 grid gap-1 border-t pt-3"
      data-part="overlay-legend"
      :data-depth-colours="preferences.depthColours"
    >
      <div class="caption grid gap-1">
        <p class="caption-strong text-ink">{{ legend.title }}</p>
        <ul class="grid gap-0.5">
          <li v-for="line in legend.lines" :key="line.text" class="flex items-center gap-2">
            <svg class="overlay-sample" viewBox="0 0 28 10" aria-hidden="true" focusable="false">
              <path class="halo" :class="line.kind" d="M2 5 H26" />
              <path class="ink" :class="line.kind" d="M2 5 H26" />
            </svg>
            <span>{{ line.text }}</span>
          </li>
          <li
            v-for="band in legend.bands"
            :key="band.band"
            class="flex items-center gap-2"
            data-part="overlay-band"
          >
            <span class="band-chip band-chip-legend" :data-band="band.band"></span>
            <span
              >{{ band.name }} <span class="code">{{ band.share }}</span>{{ band.after }}</span
            >
          </li>
        </ul>
        <p
          v-for="fact in legend.facts"
          :key="fact"
          class="text-ink-secondary"
          data-part="overlay-fact"
        >
          {{ fact }}
        </p>
      </div>
      <p class="caption text-ink-secondary">{{ copy.overlay.why }}</p>
    </div>
  </div>
</template>
