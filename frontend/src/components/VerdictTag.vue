<script setup lang="ts">
/**
 * The word a photo ends its check with (components/VerdictTag/README.md): Passes and Fails as
 * a solid tag, anything else as plain words. No state colour: `keep` is a kept shot's, and red
 * means that something broke.
 */
import { computed } from 'vue'

import type { PresetState } from '@/api/types'
import * as copy from '@/lib/copy'

const props = defineProps<{
  state: PresetState
  /** True while a check runs: what it has not come to is on its way. */
  running: boolean
}>()

const LOOK: Partial<Record<PresetState, string>> = {
  passes: 'label-small bg-ink text-on-ink',
  fails: 'label-small bg-canvas text-ink border-control-border border',
}
const word = computed(() => copy.presets.state(props.state, props.running))
</script>

<template>
  <span
    v-if="LOOK[state]"
    class="inline-flex h-4.5 items-center rounded-sm px-1.5 whitespace-nowrap"
    :class="LOOK[state]"
    data-part="verdict"
    >{{ word }}</span
  >
  <span v-else class="caption text-ink-secondary whitespace-nowrap" data-part="verdict">{{
    word
  }}</span>
</template>
