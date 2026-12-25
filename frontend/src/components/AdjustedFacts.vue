<script setup lang="ts">
/**
 * The saved sliders of an adjusted preset, first in its facts (components/PresetsScreen/README.md):
 * the three values, and that the check compared the preset without them (ADR-0039).
 */
import type { PresetSliders } from '@/api/types'
import * as copy from '@/lib/copy'
import { SLIDER_NAMES, signed } from '@/lib/tone'

import FactList from './FactList.vue'

defineProps<{ preset: string; sliders: PresetSliders }>()
const { adjustedFacts, sliders: S } = copy.presets
</script>

<template>
  <section class="grid max-w-[60ch] content-start gap-1" data-part="adjusted">
    <h3 class="label">{{ adjustedFacts.heading(preset) }}</h3>
    <FactList
      :items="SLIDER_NAMES.map((name) => adjustedFacts.item(S.names[name], signed(sliders[name])))"
      :closing="adjustedFacts.closing"
    />
  </section>
</template>
