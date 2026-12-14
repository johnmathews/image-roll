<script setup lang="ts">
/**
 * The roll list as a screen of its own: where "Rolls" in the top bar leads below 1000px
 * (components/AppShell/README.md). Below 1000px the account's three rows sit at its foot,
 * 44px tall under 640px; from 1000px up the side column holds them.
 */
import { computed } from 'vue'

import AccountRows from '@/components/AccountRows.vue'
import AppButton from '@/components/AppButton.vue'
import EmptyState from '@/components/EmptyState.vue'
import InlineError from '@/components/InlineError.vue'
import RollList from '@/components/RollList.vue'
import * as copy from '@/lib/copy'
import { rollsFailure } from '@/lib/failures'
import { useProgressStore } from '@/stores/progress'
import { useRollsStore } from '@/stores/rolls'
import { useSessionStore } from '@/stores/session'

const rolls = useRollsStore()
const progress = useProgressStore()
const session = useSessionStore()
const failure = computed(() => (rolls.error ? rollsFailure(rolls.error) : null))
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3">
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
      roomy
      :status="rolls.status"
      :analysing="progress.analysing"
    />
    <AccountRows
      class="mt-auto flex-none lg:hidden"
      :page="null"
      :can-log-out="session.canLogOut"
      place="screen"
    />
  </div>
</template>
