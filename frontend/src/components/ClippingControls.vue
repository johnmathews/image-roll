<script setup lang="ts">
/**
 * What a preset clips (components/ClippingControls/README.md, mockup 261225-tone-curve, B): the
 * black and the white point, each with a sentence on what it does now, and the button that shows
 * the clipped tones in the photos' place. It stands under the curve, and on a phone on a tab of
 * its own.
 */
import { computed } from 'vue'

import type { PresetLook } from '@/api/types'
import * as copy from '@/lib/copy'
import { CAPS } from '@/lib/keymap'
import { END_POINTS, END_POINT_RANGE, type EndPointName, WHITE, table } from '@/lib/tone'

import AppButton from './AppButton.vue'
import KeyCap from './KeyCap.vue'
import WeightSlider from './WeightSlider.vue'

const props = defineProps<{
  look: PresetLook
  saved: PresetLook
  /** How many of the photos on screen could not be read: a point does nothing to them. */
  missing: number
  phone: boolean
}>()
/** Whether the photos show their clipped tones. */
const shows = defineModel<boolean>('shows', { required: true })
const emit = defineEmits<{ change: [name: EndPointName, value: number] }>()

const C = copy.presets.clipping

/** Where the tones land that a point takes all the way: the curve can lift black off its place. */
const ends = computed(() => {
  const tones = table(props.look)
  return {
    black_point: Math.round(tones[0]! * WHITE),
    white_point: Math.round(tones.at(-1)! * WHITE),
  } satisfies Record<EndPointName, number>
})
</script>

<template>
  <section
    class="grid min-w-0 content-start gap-1"
    aria-labelledby="clipping-title"
    data-part="clipping"
  >
    <h2 id="clipping-title" class="title-3 max-sm:sr-only">{{ C.heading }}</h2>
    <WeightSlider
      v-for="each in END_POINTS"
      :id="`slider-${each}`"
      :key="each"
      :label="C.names[each]"
      :hint="C.says[each](look[each], ends[each])"
      :value="look[each]"
      :saved="saved[each]"
      :range="END_POINT_RANGE"
      :words="C.value"
      @change="emit('change', each, $event)"
    />
    <p v-if="missing > 0" class="caption" data-part="unread">{{ C.unread(missing) }}</p>
    <AppButton
      class="mt-1"
      size="tool"
      :aria-pressed="shows ? 'true' : 'false'"
      data-act="clipping"
      @click="shows = !shows"
    >
      {{ C.show }}<KeyCap v-if="!phone" :k="CAPS.c.k" />
    </AppButton>
  </section>
</template>
