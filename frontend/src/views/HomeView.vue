<script setup lang="ts">
/**
 * The address "/". With rolls, the app opens on the newest roll in review. Before the first
 * roll, the main column holds the empty state (components/AppShell/README.md).
 */
import { computed, watchEffect } from 'vue'
import { useRouter } from 'vue-router'

import AppButton from '@/components/AppButton.vue'
import EmptyState from '@/components/EmptyState.vue'
import InlineError from '@/components/InlineError.vue'
import * as copy from '@/lib/copy'
import { rollsFailure } from '@/lib/failures'
import { useRollsStore } from '@/stores/rolls'

const rolls = useRollsStore()
const router = useRouter()

watchEffect(() => {
  if (rolls.status === 'ready' && rolls.opening) {
    void router.replace({ name: 'sheet', params: { name: rolls.opening.name } })
  }
})

const failure = computed(() => (rolls.error ? rollsFailure(rolls.error) : null))
</script>

<template>
  <div class="min-h-0 flex-1 overflow-y-auto p-3">
    <h1 class="sr-only">{{ copy.app.rolls }}</h1>
    <InlineError v-if="rolls.status === 'failed' && failure" :copy="failure">
      <AppButton @click="rolls.load()">{{ copy.errors.retryRolls }}</AppButton>
    </InlineError>
    <EmptyState v-else-if="rolls.status === 'ready' && !rolls.opening">
      {{ copy.empty.noRolls }}
    </EmptyState>
    <p v-else class="caption text-ink-secondary" role="status">{{ copy.app.loadingRolls }}</p>
  </div>
</template>
