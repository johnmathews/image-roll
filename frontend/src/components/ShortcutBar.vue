<script setup lang="ts">
/**
 * The keys that work on this screen, along its foot (components/ShortcutBar/README.md). It is a
 * reminder, never a control. Below 640px the PhoneActionBar takes its place.
 */
import KeyCap from './KeyCap.vue'

export interface KeyHint {
  /** One keycap, or two for a pair such as J and K. */
  keys: { k: string; name?: string }[]
  does: string
}

defineProps<{ hints: KeyHint[] }>()
</script>

<template>
  <footer class="border-line flex flex-none flex-wrap gap-x-4 gap-y-1.5 border-t px-5 py-2">
    <span
      v-for="hint in hints"
      :key="hint.does"
      class="caption text-ink-secondary inline-flex items-center gap-1.5 leading-5! whitespace-nowrap"
    >
      <KeyCap
        v-for="(key, index) in hint.keys"
        :key="key.k"
        :k="key.k"
        :name="key.name"
        :class="{ '-ml-0.5': index > 0 }"
      />{{ hint.does }}
    </span>
  </footer>
</template>
