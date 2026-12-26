<script setup lang="ts">
/**
 * The facts of a message (foundations.md "Lists", brand-design.md §10, call 62): two or more
 * are a real list, each item indented `space-4` with a "•" at `space-1` in `ink-secondary`
 * (`on-notice` on the card band); one fact is a line with no bullet. Then what to do as one
 * line, with a command at its end in IBM Plex Mono. The bullet is not positioned: an item
 * drawn above its neighbours would cover the press area a button reaches past its edges. The text takes the size of the block it
 * sits in: `body` in a message, `caption` under Approve roll.
 */
import type { Fact, NamedFact } from '@/lib/copy'

withDefaults(
  defineProps<{
    items: readonly (Fact | NamedFact)[]
    closing?: string
    command?: string
    /** On the card band every mark is `on-notice`. */
    tone?: 'plain' | 'notice'
    /** Where a fact's `code` is the set-aside folder, the tests and the e2e find it by this. */
    codePart?: string
  }>(),
  { closing: undefined, command: undefined, tone: 'plain', codePart: undefined },
)
</script>

<template>
  <!-- role="list": Tailwind's reset removes list-style, and WebKit then drops the list's role. -->
  <!-- eslint-disable-next-line vuejs-accessibility/no-redundant-roles -->
  <ul v-if="items.length > 1" role="list" class="grid min-w-0 gap-0.5" data-part="facts">
    <li
      v-for="(item, index) in items"
      :key="index"
      class="pl-4 before:-ml-3 before:inline-block before:w-3 before:content-['•'_/_'']"
      :class="tone === 'notice' ? 'before:text-on-notice' : 'before:text-ink-secondary'"
    >
      <template v-if="typeof item === 'string'">{{ item }}</template>
      <span v-else-if="'text' in item" :id="item.id">{{ item.text }}</span>
      <template v-else
        >{{ item.before
        }}<code class="font-mono text-xs wrap-anywhere" :data-part="codePart">{{ item.code }}</code
        >{{ item.after }}</template
      >
    </li>
  </ul>
  <p v-else-if="items.length === 1" data-part="fact">
    <template v-if="typeof items[0] === 'string'">{{ items[0] }}</template>
    <span v-else-if="'text' in items[0]!" :id="items[0].id">{{ items[0].text }}</span>
    <template v-else
      >{{ items[0]!.before
      }}<code class="font-mono text-xs wrap-anywhere" :data-part="codePart">{{
        items[0]!.code
      }}</code
      >{{ items[0]!.after }}</template
    >
  </p>
  <p v-if="closing" :class="items.length > 1 ? 'mt-0.5' : ''" data-part="closing">
    {{ closing }}
    <code v-if="command" class="font-mono text-xs wrap-anywhere">{{ command }}</code>
  </p>
</template>
