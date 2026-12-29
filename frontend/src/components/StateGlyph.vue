<script setup lang="ts">
/**
 * The design system's glyphs but the star, which StarGlyph.vue draws (assets/Icons/README.md),
 * drawn inline so each takes its word's colour, or for `out` (↗, a link that opens in a new tab) the colour it is given. A
 * glyph always sits beside its word, so it is hidden from screen readers.
 */
defineProps<{ name: 'kept' | 'rejected' | 'not-viewed' | 'video' | 'error' | 'out' }>()
</script>

<template>
  <svg
    v-if="name === 'error'"
    class="size-3.5 flex-none"
    viewBox="0 0 14 14"
    aria-hidden="true"
    focusable="false"
  >
    <circle cx="7" cy="7" r="6" fill="none" stroke="currentColor" stroke-width="1.6" />
    <path d="M7 3.8v3.9" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" />
    <circle cx="7" cy="10" r="1" fill="currentColor" />
  </svg>
  <svg
    v-else
    class="size-3 flex-none"
    viewBox="0 0 12 12"
    aria-hidden="true"
    focusable="false"
    :data-glyph="name"
  >
    <path
      v-if="name === 'kept'"
      d="M2.4 6.4l2.5 2.5 4.7-5.6"
      fill="none"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linecap="round"
      stroke-linejoin="round"
    />
    <path
      v-else-if="name === 'rejected'"
      d="M3 3l6 6M9 3l-6 6"
      fill="none"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linecap="round"
    />
    <circle
      v-else-if="name === 'not-viewed'"
      cx="6"
      cy="6"
      r="3.6"
      fill="none"
      stroke="currentColor"
      stroke-width="1.5"
    />
    <path
      v-else-if="name === 'out'"
      d="M4 8 8.5 3.5M5 3.5h3.5V7"
      fill="none"
      stroke="currentColor"
      stroke-width="1.5"
      stroke-linecap="round"
      stroke-linejoin="round"
    />
    <path v-else d="M3.5 2.4v7.2L9.6 6z" fill="currentColor" />
  </svg>
</template>
