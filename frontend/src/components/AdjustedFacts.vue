<script setup lang="ts">
/**
 * The saved look of an adjusted preset, first in its facts (components/PresetsScreen/README.md):
 * the three sliders, what the curve has, and that the check compared the preset without them
 * (ADR-0039, ADR-0041).
 */
import { computed } from 'vue'

import type { PresetLook } from '@/api/types'
import * as copy from '@/lib/copy'
import { SLIDER_NAMES, signed } from '@/lib/tone'

import FactList from './FactList.vue'

const props = defineProps<{ preset: string; look: PresetLook }>()
const { adjustedFacts, panel: S, curve: C } = copy.presets

const items = computed(() => {
  const { darkest, lightest, points } = props.look
  return [
    ...SLIDER_NAMES.map((name) => adjustedFacts.item(S.names[name], signed(props.look[name]))),
    ...(darkest === null ? [] : [adjustedFacts.item(C.ends.darkest, darkest)]),
    ...points.map(([x, y], at) => adjustedFacts.point(C.point(at + 1, points.length), x, y)),
    ...(lightest === null ? [] : [adjustedFacts.item(C.ends.lightest, lightest)]),
  ]
})
</script>

<template>
  <section class="grid max-w-[60ch] content-start gap-1" data-part="adjusted">
    <h3 class="label">{{ adjustedFacts.heading(preset) }}</h3>
    <FactList :items="items" :closing="adjustedFacts.closing" />
  </section>
</template>
