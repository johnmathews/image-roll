<script setup lang="ts">
/**
 * A kept shot's stars after "Kept" (components/ShotTile/README.md, mockup 261216-star-ratings, Q1
 * A and Q2 option 1): as many filled stars as the rating, and none for a keeper without one. One
 * image named "3 stars", in the colour of the word it follows.
 */
import * as copy from '@/lib/copy'

import StarGlyph from './StarGlyph.vue'

defineProps<{ stars: number }>()
</script>

<template>
  <span
    class="inline-flex items-center gap-px self-center"
    role="img"
    :aria-label="copy.stars.count(stars)"
    data-part="stars"
  >
    <StarGlyph v-for="n in stars" :key="n" class="size-[11px]" />
  </span>
</template>
