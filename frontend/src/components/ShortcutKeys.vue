<script setup lang="ts">
/**
 * A shortcut's keys (components/Keycap/README.md): its ways joined by "or" ("L or →"), each way's
 * steps by "then" ("G then R"). A step that is words, not a key, is set as the words are:
 * "⌘K then Log out".
 */
import * as copy from '@/lib/copy'
import { type KeyWay, isFound } from '@/lib/keymap'

import KeyCap from './KeyCap.vue'

withDefaults(
  defineProps<{
    ways: readonly KeyWay[]
    /** What the shortcut sheet's filter holds: one character marks the keycap it found. */
    query?: string
  }>(),
  { query: '' },
)
</script>

<template>
  <span class="inline-flex flex-none items-center gap-1 whitespace-nowrap">
    <template v-for="(way, w) in ways" :key="w">
      <span v-if="w > 0" class="caption text-ink-secondary">{{ copy.keys.or }}</span>
      <template v-for="(step, s) in way" :key="`${w}-${s}`">
        <span v-if="s > 0" class="caption text-ink-secondary">{{ copy.keys.then }}</span>
        <span v-if="step.plain" class="caption text-ink-secondary">{{ step.k }}</span>
        <KeyCap v-else :k="step.k" :name="step.name" :found="isFound(step, query)" />
      </template>
    </template>
  </span>
</template>
