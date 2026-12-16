<script setup lang="ts">
/**
 * The keys that work on this screen, along its foot (components/ShortcutBar/README.md). It is a
 * reminder, never a control. Below 640px the PhoneActionBar takes its place.
 *
 * After G, for 1.5 seconds or until the second key, it lists where G goes in place of the
 * screen's keys, in a polite live region that is empty the rest of the time. The places come
 * from the keyboard map (`goPlaces` in lib/keymap.ts).
 *
 * "/ Search" stands before "⌘K Commands" on every screen whose bar names Commands: search works
 * on each of them (mockup 261213-search), so the bar adds it and no screen lists it.
 */
import { computed } from 'vue'

import { goPending } from '@/composables/shortcuts'
import * as copy from '@/lib/copy'
import { CAPS, goPlaces, keycap } from '@/lib/keymap'

import KeyCap from './KeyCap.vue'

export interface KeyHint {
  /** One keycap, or two for a pair such as L and H. */
  keys: { k: string; name?: string }[]
  does: string
  /** True when its two keycaps are the ends of a range, read with "to" between: "1 to 5 Rate". */
  range?: boolean
  /** True for a key that is not built yet: faded and `aria-disabled`, and it says so when pressed. */
  soon?: boolean
}

const props = defineProps<{ hints: KeyHint[] }>()

const SEARCH: KeyHint = { keys: [keycap('search')], does: copy.keys.search }

/** The screen's hints, with "/ Search" before "⌘K Commands". */
const shown = computed(() => {
  const at = props.hints.findIndex((hint) => hint.does === copy.keys.commands)
  if (at === -1) return props.hints
  return [...props.hints.slice(0, at), SEARCH, ...props.hints.slice(at)]
})

const places = goPlaces()
const HINT = 'caption inline-flex items-center gap-1.5 leading-5! whitespace-nowrap'
</script>

<template>
  <footer class="border-line flex flex-none flex-wrap gap-x-4 gap-y-1.5 border-t px-5 py-2">
    <template v-if="!goPending">
      <span
        v-for="hint in shown"
        :key="hint.does"
        :class="[HINT, 'text-ink-secondary', { 'opacity-40': hint.soon }]"
        :aria-disabled="hint.soon ? 'true' : undefined"
      >
        <template v-for="(key, index) in hint.keys" :key="key.k">
          <span v-if="hint.range && index > 0">{{ copy.keys.to }}</span>
          <KeyCap :k="key.k" :name="key.name" :class="{ '-ml-0.5': index > 0 && !hint.range }" />
        </template>
        {{ hint.does }}
      </span>
    </template>
    <!-- Always on the page, so a screen reader hears what appears in it. -->
    <div class="flex flex-wrap gap-x-4 gap-y-1.5" aria-live="polite" data-part="go">
      <template v-if="goPending">
        <span :class="[HINT, 'text-ink']"><KeyCap :k="CAPS.g.k" />{{ copy.keys.then }}</span>
        <span v-for="place in places" :key="place.id" :class="[HINT, 'text-ink-secondary']">
          <KeyCap :k="place.key.k" :name="place.key.name" />{{ place.label }}
        </span>
        <span :class="[HINT, 'text-ink-secondary']"
          ><KeyCap :k="CAPS.esc.k" />{{ copy.keys.cancel }}</span
        >
      </template>
    </div>
  </footer>
</template>
