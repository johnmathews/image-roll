<script setup lang="ts">
/**
 * What failed, what is safe, and the one thing to do about it, shown where the failure is
 * (components/InlineError/README.md). It stays until the failure is dealt with.
 */
import type { ErrorCopy } from '@/lib/copy'

import StateGlyph from './StateGlyph.vue'

defineProps<{ copy: ErrorCopy }>()
</script>

<template>
  <div
    class="bg-panel border-line grid content-start justify-items-start gap-2 rounded-lg border px-4 pt-3 pb-4"
    role="alert"
    data-part="error"
  >
    <p class="label text-error-ink flex items-start gap-1.5">
      <StateGlyph name="error" class="mt-0.5" />
      <span>{{ copy.failed }}</span>
    </p>
    <p class="max-w-[60ch]">
      {{ copy.detail }}
      <code v-if="copy.command" class="font-mono text-xs wrap-anywhere">{{ copy.command }}</code>
    </p>
    <p v-if="copy.reason" class="caption text-ink-secondary max-w-[60ch] wrap-anywhere">
      {{ copy.reason }}
    </p>
    <slot />
  </div>
</template>
