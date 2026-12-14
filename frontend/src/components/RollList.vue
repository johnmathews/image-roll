<script setup lang="ts">
/**
 * Every roll on the server, newest first, each with its state in words
 * (components/RollList/README.md). Each row is a link to the roll's contact sheet.
 */
import { RouterLink } from 'vue-router'

import type { RollSummary } from '@/api/types'
import type { Figures } from '@/lib/card'
import * as copy from '@/lib/copy'

import StateGlyph from './StateGlyph.vue'

const props = withDefaults(
  defineProps<{
    rolls: RollSummary[]
    /** The name of the roll on screen. */
    current: string | null
    status: 'loading' | 'ready' | 'failed'
    /** The figures of each roll whose analysis runs, from GET /api/progress. */
    analysing?: Record<string, Figures>
    /** On the Rolls screen of its own each row has `space-2` above and below (mockup 1A). */
    roomy?: boolean
  }>(),
  { analysing: () => ({}), roomy: false },
)

const statusOf = (roll: RollSummary) => copy.rollStatus(roll, props.analysing[roll.name])
</script>

<template>
  <nav :aria-label="copy.app.rolls">
    <p class="caption text-ink-secondary px-2 pb-1">{{ copy.app.rolls }}</p>
    <ul v-if="rolls.length > 0" class="grid gap-0.5">
      <li v-for="roll in rolls" :key="roll.name">
        <RouterLink
          :to="{ name: 'sheet', params: { name: roll.name } }"
          class="text-ink hover:bg-tile grid rounded-sm px-2 no-underline"
          :class="[
            roomy ? 'py-2' : 'py-1.5',
            { 'bg-tile shadow-[inset_2px_0_0_var(--accent)]': roll.name === current },
          ]"
          :aria-current="roll.name === current ? 'page' : undefined"
        >
          <span class="code truncate">{{ roll.name }}</span>
          <span v-if="statusOf(roll).error" class="caption text-error-ink flex items-center gap-1">
            <StateGlyph name="error" class="size-3!" />{{ statusOf(roll).text }}
          </span>
          <span v-else class="caption text-ink-secondary">{{ statusOf(roll).text }}</span>
        </RouterLink>
      </li>
    </ul>
    <p v-else-if="status === 'loading'" class="caption text-ink-secondary px-2 py-1.5">
      {{ copy.app.loadingRolls }}
    </p>
    <p v-else-if="status === 'ready'" class="caption text-ink-secondary px-2 py-1.5">
      {{ copy.app.noRolls }}
    </p>
  </nav>
</template>
