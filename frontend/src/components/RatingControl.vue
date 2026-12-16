<script setup lang="ts">
/**
 * Five stars to press, 1 to 5 (components/ShotDetail/README.md, LargeView, PhoneActionBar; mockup
 * 261216-star-ratings). The shot's rating and the stars below it are lit in `keep`, the rest are
 * outlines in `ink-secondary`. A press rates the shot, which keeps it too; the star it already
 * has changes nothing, as its key does (John's rule of 2026-12-16). The screen moves on after it.
 *
 * It is a group of radio buttons named for its shot, each named "3 stars" with no keycap: the
 * keys are listed beside it. Each button carries its own id, `${id}-${n}`.
 */
import { computed } from 'vue'

import * as copy from '@/lib/copy'

import StarGlyph from './StarGlyph.vue'

const props = defineProps<{
  /** The control's id; its buttons' ids add the star: `detail-stars-3`. */
  id: string
  /** The shot's name, for the group's name: "Stars for DSCF4128". */
  name: string
  /** The shot's stars, or null. */
  rating: number | null
  /** The side panel's (28px, a 16px star), the large view's bar (22px, 14px) or a phone's (44px, 20px). */
  size: 'panel' | 'bar' | 'phone'
}>()
const emit = defineEmits<{ rate: [stars: number] }>()

const SIZES = {
  panel: { button: 'size-7', star: 'size-4' },
  bar: { button: 'size-5.5', star: 'size-3.5' },
  // Five 44px targets sharing the bar's width.
  phone: { button: 'h-11 min-w-11 flex-1', star: 'size-5' },
} as const
const scale = computed(() => SIZES[props.size])
const lit = (n: number): boolean => props.rating !== null && n <= props.rating
</script>

<template>
  <div
    :id="id"
    class="flex items-center"
    :class="{ 'w-full': size === 'phone' }"
    role="radiogroup"
    :aria-label="copy.stars.control(name)"
  >
    <button
      v-for="n in 5"
      :id="`${id}-${n}`"
      :key="n"
      type="button"
      role="radio"
      class="hover:bg-tile inline-flex cursor-pointer items-center justify-center rounded-xs"
      :class="[scale.button, lit(n) ? 'text-keep' : 'text-ink-secondary']"
      :aria-checked="rating === n ? 'true' : 'false'"
      :aria-label="copy.stars.count(n)"
      :data-lit="lit(n) ? '' : undefined"
      @click="emit('rate', n)"
    >
      <StarGlyph :empty="!lit(n)" :class="scale.star" />
    </button>
  </div>
</template>
