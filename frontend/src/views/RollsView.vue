<script setup lang="ts">
/**
 * The roll list as a screen of its own: where "Rolls" in the top bar leads below 1000px
 * (components/AppShell/README.md).
 */
import { computed } from 'vue'

import AppButton from '@/components/AppButton.vue'
import EmptyState from '@/components/EmptyState.vue'
import InlineError from '@/components/InlineError.vue'
import RollList from '@/components/RollList.vue'
import * as copy from '@/lib/copy'
import { rollsFailure } from '@/lib/failures'
import { useProgressStore } from '@/stores/progress'
import { useRollsStore } from '@/stores/rolls'

const rolls = useRollsStore()
const progress = useProgressStore()
const failure = computed(() => (rolls.error ? rollsFailure(rolls.error) : null))
</script>

<template>
  <div class="grid min-h-0 flex-1 content-start gap-3 overflow-y-auto p-3">
    <h1 class="sr-only">{{ copy.app.rolls }}</h1>
    <InlineError v-if="rolls.status === 'failed' && failure" :copy="failure">
      <AppButton @click="rolls.load()">{{ copy.errors.retryRolls }}</AppButton>
    </InlineError>
    <EmptyState v-else-if="rolls.status === 'ready' && rolls.rolls.length === 0">
      {{ copy.empty.noRolls }}
    </EmptyState>
    <RollList
      v-else
      :rolls="rolls.rolls"
      :current="null"
      :status="rolls.status"
      :analysing="progress.analysing"
    />
  </div>
</template>
