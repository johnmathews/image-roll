<script setup lang="ts">
/**
 * One fact of the Profile and Settings pages' facts list (components/ProfileScreen/README.md):
 * its name, its value in the default slot, and where it is changed in `caption` and
 * `ink-secondary`, a setting's name in IBM Plex Mono. It sits in a `<dl>`. Under 640px the
 * name sits above its value. Every value is text: nothing here is drawn as HTML.
 */
import type { Fact } from '@/lib/copy'

defineProps<{
  name: string
  /** Where the value is changed: words, words with one setting, or words with several. */
  where?: string | Fact | { before: string; codes: readonly string[] }
}>()
</script>

<template>
  <div
    class="border-line grid grid-cols-1 gap-x-4 gap-y-1 border-b py-2 sm:grid-cols-[168px_minmax(0,1fr)]"
  >
    <dt class="body text-ink">{{ name }}</dt>
    <dd class="m-0 grid min-w-0 justify-items-start gap-1">
      <slot />
      <span v-if="where !== undefined" class="caption text-ink-secondary" data-part="where">
        <template v-if="typeof where === 'string'">{{ where }}</template>
        <template v-else-if="'codes' in where"
          >{{ where.before
          }}<template v-for="(code, index) in where.codes" :key="code"
            ><template v-if="index > 0">, </template
            ><code class="font-mono text-[11px] wrap-anywhere">{{ code }}</code></template
          ></template
        >
        <template v-else
          >{{ where.before
          }}<code class="font-mono text-[11px] wrap-anywhere">{{ where.code }}</code
          >{{ where.after }}</template
        >
      </span>
    </dd>
  </div>
</template>
