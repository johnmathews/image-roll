<script setup lang="ts">
/**
 * What one photo clips (components/ClippingControls/README.md, "For one photo"): its black and its
 * white point, which start at its preset's, and the button that shows the clipped tones.
 */
import type { PresetEndPoints } from '@/api/types'
import * as copy from '@/lib/copy'
import { CAPS } from '@/lib/keymap'
import { END_POINTS, END_POINT_RANGE, type EndPointName } from '@/lib/tone'

import AppButton from './AppButton.vue'
import KeyCap from './KeyCap.vue'
import WeightSlider from './WeightSlider.vue'

const props = defineProps<{
  /** The photo's own points. Null is the preset's. */
  own: Record<EndPointName, number | null>
  preset: { name: string; points: PresetEndPoints } | null
  /** The tone that a point takes the darkest and the lightest tones to. */
  ends: Record<EndPointName, number>
  chosen: string | null
  phone: boolean
  off: boolean
}>()
const shows = defineModel<boolean>('shows', { required: true })
const emit = defineEmits<{ change: [name: EndPointName, value: number]; choose: [EndPointName] }>()

const C = copy.presets.clipping
const itsPoint = (name: EndPointName): number => props.preset?.points[name] ?? 0
const valueOf = (name: EndPointName): number => props.own[name] ?? itsPoint(name)
</script>

<template>
  <section class="slider-set content-start" aria-labelledby="clipping-title" data-part="clipping">
    <h2 id="clipping-title" class="title-3 max-sm:sr-only">{{ C.heading }}</h2>
    <WeightSlider
      v-for="each in END_POINTS"
      :id="`slider-${each}`"
      :key="each"
      :label="C.names[each]"
      :hint="C.says[each](valueOf(each), ends[each], 'This photo')"
      :value="valueOf(each)"
      :saved="valueOf(each)"
      :default-value="preset && preset.points[each] > 0 ? preset.points[each] : undefined"
      :range="END_POINT_RANGE"
      :words="C.value"
      :photo="{
        beside: preset ? copy.edit.point.beside(preset.name, itsPoint(each), own[each]) : null,
      }"
      :chosen="chosen === each"
      :off="off"
      @change="emit('change', each, $event)"
      @focusin="emit('choose', each)"
    />
    <AppButton
      class="aria-pressed:border-ink! mt-1"
      size="tool"
      :aria-pressed="shows ? 'true' : 'false'"
      data-act="clipping"
      @click="shows = !shows"
    >
      {{ C.show }}<KeyCap v-if="!phone" :k="CAPS.c.k" />
    </AppButton>
  </section>
</template>
