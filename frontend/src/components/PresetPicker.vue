<script setup lang="ts">
/**
 * The presets as quiet buttons, each with its verdict and what that counts, and the photos of
 * the one on screen (components/PresetsScreen/README.md). Names come from folders and files on
 * the server: they are drawn as text, and a long one wraps.
 */
import { computed } from 'vue'

import type { Preset } from '@/api/types'
import * as copy from '@/lib/copy'
import type { Place } from '@/lib/presets'
import { isZero } from '@/lib/tone'

import AppButton from './AppButton.vue'
import PhotoRow from './PhotoRow.vue'

const props = defineProps<{ presets: Preset[]; place: Place; running: boolean }>()
const emit = defineEmits<{ preset: [at: number]; photo: [at: number] }>()

const shown = computed(() => props.presets[props.place.preset])

function says(preset: Preset): string {
  const word = [copy.presets.presetWord(preset, props.running), copy.presets.countWord(preset)]
    .filter(Boolean)
    .join(' ')
  return isZero(preset.sliders) ? word : copy.presets.adjusted(word)
}

/**
 * A name as long as its folder's wraps inside its button, which then grows. On a phone the word
 * stands under the name.
 */
const BUTTON =
  'max-w-full gap-1.5! h-auto! min-h-7 max-sm:grid! max-sm:min-h-11 max-sm:justify-start! max-sm:justify-items-start max-sm:gap-0! max-sm:px-2! max-sm:py-1'
</script>

<template>
  <div class="grid min-w-0 gap-1.5 max-sm:gap-3" data-part="picker">
    <div
      class="grid grid-cols-2 items-center gap-x-1 gap-y-2 sm:flex sm:flex-wrap sm:gap-1"
      role="group"
      :aria-label="copy.presets.title"
    >
      <span class="caption text-ink-secondary col-span-2 sm:w-13" aria-hidden="true">{{
        copy.presets.title
      }}</span>
      <AppButton
        v-for="(preset, at) in presets"
        :key="preset.id"
        kind="quiet"
        size="tool"
        :class="BUTTON"
        :aria-pressed="at === place.preset ? 'true' : 'false'"
        data-part="preset"
        @click="emit('preset', at)"
      >
        <span class="min-w-0 text-left whitespace-normal wrap-anywhere">{{
          preset.name ?? copy.presets.noPreset
        }}</span>{{ ' ' }}<span class="caption text-ink-secondary">{{ says(preset) }}</span>
      </AppButton>
    </div>
    <PhotoRow
      v-if="shown && shown.photos.length > 0"
      :preset="shown"
      :at="place.photo"
      :running="running"
      @photo="emit('photo', $event)"
    />
  </div>
</template>
