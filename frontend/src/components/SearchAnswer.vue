<script setup lang="ts">
/**
 * The documentation server's answer, set as text (components/SearchPanel/README.md, "Never").
 * `lib/markdown.ts` reads the markdown into a few parts; each is drawn here with Vue's text
 * nodes and elements, so nothing the server wrote is ever HTML. A link is there only when its
 * address is `http` or `https`, and it opens in a new tab with no opener.
 */
import { type FunctionalComponent, computed, h } from 'vue'

import { type Inline, parseMarkdown } from '@/lib/markdown'

const props = defineProps<{ markdown: string }>()

const blocks = computed(() => parseMarkdown(props.markdown))

/** A line's parts: text as text, the rest as elements whose only child is text. */
const Line: FunctionalComponent<{ parts: Inline[] }> = ({ parts }) =>
  parts.map((part) => {
    switch (part.kind) {
      case 'text':
        return part.text
      case 'code':
        return h('code', { class: 'code' }, part.text)
      case 'strong':
        return h('strong', { class: 'font-semibold' }, part.text)
      case 'em':
        return h('em', part.text)
      case 'link':
        return h(
          'a',
          {
            href: part.href,
            target: '_blank',
            rel: 'noopener noreferrer',
            class: 'text-ink underline underline-offset-2',
          },
          part.text,
        )
    }
  })
Line.props = ['parts']
</script>

<template>
  <div class="grid max-w-[62ch] gap-2" data-part="answer-text">
    <template v-for="(block, index) in blocks" :key="index">
      <p v-if="block.kind === 'p'" class="body"><Line :parts="block.inlines" /></p>
      <p v-else-if="block.kind === 'h'" class="label"><Line :parts="block.inlines" /></p>
      <ul v-else-if="block.kind === 'ul'" class="body grid list-disc gap-0.5 pl-5">
        <li v-for="(item, at) in block.items" :key="at"><Line :parts="item" /></li>
      </ul>
      <ol v-else-if="block.kind === 'ol'" class="body grid list-decimal gap-0.5 pl-5">
        <li v-for="(item, at) in block.items" :key="at"><Line :parts="item" /></li>
      </ol>
      <pre
        v-else-if="block.kind === 'pre'"
        class="code bg-canvas border-line overflow-x-auto rounded-sm border p-2 whitespace-pre"
        >{{ block.text }}</pre>
    </template>
  </div>
</template>
