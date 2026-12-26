<script setup lang="ts">
/**
 * What a panel waits for, what failed in it, why a part of it is off, or what to check
 * (components/PanelNotice/README.md): a heading and its facts, at the top of the part it is about.
 * A wait and a thing to check are said politely, a failure at once.
 */
import type { ListCopy } from '@/lib/copy'

import FactList from './FactList.vue'
import StateGlyph from './StateGlyph.vue'

const props = defineProps<{
  kind: 'wait' | 'failure' | 'off' | 'check'
  copy: ListCopy
  /** The server's reason, in its own words. */
  reason?: string | null
}>()
const ROLES = { wait: 'status', failure: 'alert', off: undefined, check: 'status' } as const
</script>

<template>
  <section
    class="grid min-w-0 content-start gap-1 rounded-md border px-3 pt-2 pb-3"
    :class="
      kind === 'wait' ? 'bg-notice text-on-notice border-transparent' : 'bg-panel border-line'
    "
    :role="ROLES[props.kind]"
    data-part="panel-notice"
    :data-kind="kind"
  >
    <p
      class="label"
      :class="kind === 'failure' ? 'text-error-ink flex items-start gap-1.5' : ''"
      data-part="heading"
    >
      <StateGlyph v-if="kind === 'failure'" name="error" class="mt-0.5" />
      <span class="min-w-0 wrap-anywhere">{{ copy.heading }}</span>
    </p>
    <FactList
      :items="copy.items"
      :closing="copy.closing"
      :tone="kind === 'wait' ? 'notice' : 'plain'"
    />
    <p v-if="reason" class="caption text-ink-secondary wrap-anywhere" data-part="reason">
      {{ reason }}
    </p>
    <div v-if="$slots.default" class="mt-1 justify-self-start"><slot /></div>
  </section>
</template>
