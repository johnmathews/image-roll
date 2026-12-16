<script setup lang="ts">
/**
 * The design system's star (assets/Icons/star.svg, star-empty.svg): filled, or its outline for a
 * star a rating control does not light. It takes its colour from its parent, `keep` for the stars
 * of a kept shot. It always sits in something that is named, so it is hidden from screen readers.
 */
withDefaults(defineProps<{ empty?: boolean }>(), { empty: false })
</script>

<template>
  <svg viewBox="0 0 12 12" aria-hidden="true" focusable="false" class="flex-none">
    <path
      d="M6 0.8L7.4 4.5 11.4 4.7 8.3 7.2 9.4 11.1 6 8.9 2.6 11.1 3.7 7.2 0.6 4.7 4.6 4.5Z"
      :fill="empty ? 'none' : 'currentColor'"
      stroke="currentColor"
      :stroke-width="empty ? 1.1 : 0.6"
      stroke-linejoin="round"
    />
  </svg>
</template>
