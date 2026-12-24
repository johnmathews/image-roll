<script setup lang="ts">
/**
 * The presets and the photos of the one on screen, two rows of quiet buttons, each with its
 * verdict word (components/PresetsScreen/README.md). Names come from folders and files on the
 * server: they are drawn as text, and a long one wraps.
 */
import { computed } from 'vue'

import type { Preset } from '@/api/types'
import * as copy from '@/lib/copy'
import { passing, type Place } from '@/lib/presets'

import AppButton from './AppButton.vue'

const props = defineProps<{ presets: Preset[]; place: Place; running: boolean }>()
const emit = defineEmits<{ preset: [at: number]; photo: [at: number] }>()

const photos = computed(() => props.presets[props.place.preset]?.photos ?? [])

const word = (preset: Preset): string =>
  preset.name === null && preset.photos.length > 0
    ? copy.presets.passing(passing(preset), preset.photos.length)
    : copy.presets.state(preset.state, props.running)

const ROW = 'grid grid-cols-2 items-center gap-x-1 gap-y-2 sm:flex sm:flex-wrap sm:gap-1'
const HEAD = 'caption text-ink-secondary col-span-2 sm:w-13'
/** A name as long as its folder's wraps inside its button, which then grows. */
const BUTTON =
  'max-w-full justify-between! gap-1.5! sm:justify-center! h-auto! min-h-7 max-sm:min-h-9 max-sm:px-2!'
</script>

<template>
  <div class="grid gap-1.5 max-sm:gap-3" data-part="picker">
    <div :class="ROW" role="group" :aria-label="copy.presets.title">
      <span :class="HEAD" aria-hidden="true">{{ copy.presets.title }}</span>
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
        }}</span><span class="caption text-ink-secondary">{{ word(preset) }}</span>
      </AppButton>
    </div>
    <div v-if="photos.length > 0" :class="ROW" role="group" :aria-label="copy.presets.photos">
      <span :class="HEAD" aria-hidden="true">{{ copy.presets.photos }}</span>
      <AppButton
        v-for="(photo, at) in photos"
        :key="at"
        kind="quiet"
        size="tool"
        :class="BUTTON"
        :aria-pressed="at === place.photo ? 'true' : 'false'"
        data-part="photo"
        @click="emit('photo', at)"
      >
        <span class="code min-w-0 text-left whitespace-normal wrap-anywhere">{{
          photo.name
        }}</span><span class="caption text-ink-secondary">{{
          copy.presets.state(photo.state, running)
        }}</span>
      </AppButton>
    </div>
  </div>
</template>
