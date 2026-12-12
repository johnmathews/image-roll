<script setup lang="ts">
/**
 * A key to press, drawn as a key (components/Keycap/README.md). It is a picture, never a button.
 * A symbol key carries its name for screen readers: ⏎ reads "Enter".
 */
defineProps<{
  /** What the keyboard prints: "J", "Esc", "⏎", "⌘K". */
  k: string
  /** The key's name, for a symbol a screen reader cannot say. */
  name?: string
}>()
</script>

<template>
  <kbd
    class="keycap border-control-border bg-tile text-ink inline-grid h-5 min-w-5 flex-none place-items-center rounded-md border px-1"
  >
    <template v-if="name">
      <span aria-hidden="true">{{ k }}</span>
      <span class="sr-only">{{ name }}</span>
    </template>
    <template v-else>{{ k }}</template>
  </kbd>
</template>
