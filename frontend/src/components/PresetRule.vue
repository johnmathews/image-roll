<script setup lang="ts">
/**
 * When a preset passes and when a photo does (components/PresetsScreen/README.md). Every number
 * is the check's.
 */
import { computed } from 'vue'

import type { Preset, PresetLimits } from '@/api/types'
import * as copy from '@/lib/copy'

import FactList from './FactList.vue'

const props = defineProps<{
  limits: PresetLimits
  /** The preset on screen, for how many of its photos the rule comes to. */
  preset?: Preset | null
}>()

const { rule } = copy.presets
const share = computed(() =>
  props.preset && props.preset.count > 0
    ? { n: props.preset.may_fail, of: props.preset.count }
    : null,
)
</script>

<template>
  <section class="grid max-w-[60ch] content-start gap-1" data-part="rule">
    <h3 class="label">{{ rule.preset }}</h3>
    <FactList :items="rule.presetItems(limits.one_in, share)" />
    <h3 class="label mt-2">{{ rule.photo }}</h3>
    <FactList :items="rule.photoItems(limits)" />
  </section>
</template>
