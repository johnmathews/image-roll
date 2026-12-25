<script setup lang="ts">
/**
 * The saved look of an adjusted preset, first in its facts (components/PresetsScreen/README.md):
 * the three sliders, what the curve has, a black or white point that is not off, and that the
 * check compared the preset without them (ADR-0039, ADR-0041, ADR-0042). Photos that a point can't
 * act on are counted here too.
 */
import { computed } from 'vue'

import type { PresetLook } from '@/api/types'
import * as copy from '@/lib/copy'
import { END_POINTS, SLIDER_NAMES, signed } from '@/lib/tone'

import FactList from './FactList.vue'

const props = defineProps<{
  preset: string
  look: PresetLook
  /** How many of its photos could not be read: a black or white point does nothing to them. */
  unread: number
}>()
const { adjustedFacts, panel: S, curve: C, clipping } = copy.presets

const items = computed(() => {
  const { darkest, lightest, points } = props.look
  return [
    ...SLIDER_NAMES.map((name) => adjustedFacts.item(S.names[name], signed(props.look[name]))),
    ...(darkest === null ? [] : [adjustedFacts.item(C.ends.darkest, darkest)]),
    ...points.map(([x, y], at) => adjustedFacts.point(C.point(at + 1, points.length), x, y)),
    ...(lightest === null ? [] : [adjustedFacts.item(C.ends.lightest, lightest)]),
    ...END_POINTS.filter((name) => props.look[name] > 0).map((name) =>
      adjustedFacts.item(clipping.names[name], props.look[name]),
    ),
  ]
})
</script>

<template>
  <section class="grid max-w-[60ch] content-start gap-1" data-part="adjusted">
    <h3 class="label">{{ adjustedFacts.heading(preset) }}</h3>
    <FactList :items="items" :closing="adjustedFacts.closing" />
    <p v-if="unread > 0" class="caption" data-part="unread">{{ clipping.unread(unread) }}</p>
  </section>
</template>
