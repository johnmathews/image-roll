<script setup lang="ts">
/**
 * The decisions the server refused, one InlineError each, the newest first
 * (components/InlineError/README.md, "A refused decision"). Each stays until its retry is saved
 * or it is dismissed. The screen pins this block above the sheet, so it cannot scroll away.
 */
import * as copy from '@/lib/copy'
import type { Refusal } from '@/stores/sheet'

import AppButton from './AppButton.vue'
import InlineError from './InlineError.vue'

defineProps<{ refusals: readonly Refusal[] }>()
const emit = defineEmits<{ retry: [id: number]; show: [id: number]; dismiss: [id: number] }>()
</script>

<template>
  <section
    v-if="refusals.length > 0"
    id="refused-decisions"
    class="grid gap-3"
    :aria-label="copy.errors.refusedLabel"
  >
    <InlineError
      v-for="refusal in refusals"
      :key="refusal.id"
      :copy="refusal.copy"
      :data-refusal="refusal.id"
    >
      <div class="flex flex-wrap gap-2">
        <AppButton v-if="refusal.retryLabel" data-action="retry" @click="emit('retry', refusal.id)">
          {{ refusal.retryLabel }}
        </AppButton>
        <AppButton data-action="show" @click="emit('show', refusal.id)">
          {{ copy.errors.showShot }}
        </AppButton>
        <AppButton data-action="dismiss" @click="emit('dismiss', refusal.id)">
          {{ copy.errors.dismiss }}
        </AppButton>
      </div>
    </InlineError>
  </section>
</template>
