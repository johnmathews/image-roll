<script setup lang="ts">
/**
 * What a preset's title says after its name (components/PresetsScreen/README.md): its verdict,
 * the count behind it, and "adjusted" once sliders are saved. "No preset" has a count alone.
 */
import { computed } from 'vue'

import type { Preset } from '@/api/types'
import * as copy from '@/lib/copy'
import { isZero } from '@/lib/tone'

import VerdictTag from './VerdictTag.vue'

const props = defineProps<{ preset: Preset; running: boolean }>()
const P = copy.presets

const word = computed(() => P.presetWord(props.preset, props.running))
/** "No preset" says only that it is on its way, whatever its verdict will be. */
const state = computed(() =>
  props.preset.name === null && props.preset.verdict !== null ? 'waiting' : props.preset.state,
)
const count = computed(() => {
  const counted = P.countWord(props.preset)
  if (!isZero(props.preset.sliders)) return P.adjusted(counted)
  return word.value === '' && counted !== '' ? `${counted} ${P.pass}` : counted
})
</script>

<template>
  <span class="flex items-center gap-2">
    <VerdictTag v-if="word" :state="state" :word="word" />{{ ' '
    }}<span v-if="count" class="caption text-ink-secondary" data-part="count">{{ count }}</span>
  </span>
</template>
