<script setup lang="ts">
/**
 * A key to press, drawn as a key (components/Keycap/README.md). It is a picture, never a button.
 * A symbol key carries its name for screen readers: ⏎ reads "Enter". Off a Mac ⏎ and ⇧ are drawn as
 * the words "Enter" and "Shift" too (`printed`). In the shortcut sheet a keycap one typed character
 * found takes an `ink` border.
 */
import { computed } from 'vue'

import { printed } from '@/lib/keymap'

const props = defineProps<{
  /** What the keyboard prints: "L", "Esc", "⏎", "⌘K". */
  k: string
  /** The key's name, for a symbol a screen reader cannot say. */
  name?: string
  /** True when the shortcut sheet's one typed character found this key. */
  found?: boolean
}>()
const drawn = computed(() => printed(props.k))
</script>

<template>
  <kbd
    class="keycap bg-tile text-ink inline-grid h-5 min-w-5 flex-none place-items-center rounded-md border px-1"
    :class="found ? 'border-ink' : 'border-control-border'"
    :data-found="found ? '' : undefined"
  >
    <template v-if="name">
      <span aria-hidden="true">{{ drawn }}</span>
      <span class="sr-only">{{ name }}</span>
    </template>
    <template v-else>{{ drawn }}</template>
  </kbd>
</template>
