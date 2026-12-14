<script setup lang="ts">
/**
 * What failed, what is safe, and the one thing to do about it, shown where the failure is
 * (components/InlineError/README.md). It stays until the failure is dealt with.
 *
 * Two or more facts are a list under the first line, the three `space-1` apart, then what to
 * do (foundations.md "Lists"). One fact keeps the panel's lines `space-2` apart, as before.
 * The server's reason and hint keep their own lines, in the server's words.
 */
import { computed } from 'vue'

import type { ErrorCopy } from '@/lib/copy'

import FactList from './FactList.vue'
import StateGlyph from './StateGlyph.vue'

const props = withDefaults(
  defineProps<{
    copy: ErrorCopy
    /** Inside the card copy's band, which is its panel: no border, corners or padding. */
    flush?: boolean
  }>(),
  { flush: false },
)

const listed = computed(() => props.copy.items.length > 1)
</script>

<template>
  <div
    class="grid content-start justify-items-start gap-2"
    :class="flush ? '' : 'bg-panel border-line rounded-lg border px-4 pt-3 pb-4'"
    role="alert"
    data-part="error"
  >
    <div class="grid max-w-[60ch] justify-items-start" :class="listed ? 'gap-1' : 'gap-2'">
      <p class="label text-error-ink flex items-start gap-1.5" data-part="heading">
        <StateGlyph name="error" class="mt-0.5" />
        <span>{{ copy.failed }}</span>
      </p>
      <FactList :items="copy.items" :closing="copy.closing" :command="copy.command" />
    </div>
    <p
      v-if="copy.reason"
      class="caption text-ink-secondary max-w-[60ch] wrap-anywhere"
      data-part="reason"
    >
      {{ copy.reason }}
    </p>
    <p v-if="copy.hint" class="max-w-[60ch] wrap-anywhere" data-part="hint">{{ copy.hint }}</p>
    <slot />
  </div>
</template>
