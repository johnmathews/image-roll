<script setup lang="ts">
/**
 * The button, in three kinds (components/Button/README.md): primary for the one main action,
 * secondary for the rest, quiet for getting about. With `to` it is a link that looks the same.
 *
 * On a phone a button takes presses over more height than it shows (`reach`, and the 36px
 * size always): 44px for a 28px button, 52px for a 36px one. Only the target grows.
 *
 * One press is one action. A browser clicks a focused button again for every repeat of a held
 * ⏎, which on Retry undo would undo every action, so the repeats are stopped here.
 */
import { computed } from 'vue'
import { RouterLink, type RouteLocationRaw } from 'vue-router'

import { dropHeldEnter } from '@/composables/shortcuts'

const props = withDefaults(
  defineProps<{
    kind?: 'primary' | 'secondary' | 'quiet'
    /**
     * 28px by default. 26px inside a toast and on a shot. 36px in the phone bar. `tool` is one
     * of a set in rows: 28px, and 36px under 640px, where it takes presses over 44px.
     */
    size?: 'default' | 'small' | 'phone' | 'tool'
    /** Below 640px the button takes presses 8px above and below itself: 44px in all. */
    reach?: boolean
    /** True while the action runs. The label says what is happening, at full colour. */
    busy?: boolean
    disabled?: boolean
    /** `submit` for the one button that sends a form. */
    type?: 'button' | 'submit'
    to?: RouteLocationRaw
    /**
     * `notice` for a button on the card copy's band: `on-notice` text and border, and an
     * `on-notice` fill with `notice` text on hover, since `tile` would not show on `notice`.
     */
    tone?: 'default' | 'notice'
  }>(),
  {
    kind: 'secondary',
    size: 'default',
    reach: false,
    busy: false,
    disabled: false,
    type: 'button',
    to: undefined,
    tone: 'default',
  },
)

const KINDS = {
  primary: 'border-transparent bg-accent text-on-accent hover:opacity-88',
  secondary: 'border-control-border bg-transparent text-ink hover:bg-tile',
  quiet: 'border-transparent bg-transparent text-ink hover:bg-tile',
} as const
/** The secondary and the quiet on the `notice` band (components/Button/README.md). */
const ON_NOTICE = {
  primary: KINDS.primary,
  secondary: 'border-on-notice bg-transparent text-on-notice hover:bg-on-notice hover:text-notice',
  quiet: 'border-transparent bg-transparent text-on-notice hover:bg-on-notice hover:text-notice',
} as const
const SIZES = {
  default: 'h-7 px-3',
  small: 'h-6.5 px-2',
  // The press target runs the 52px of the row: the bar's 8px above and below the button.
  phone: 'h-9 min-w-0 flex-1 px-1.5 after:absolute after:inset-x-0 after:-inset-y-[9px]',
  // 4px above and below on a phone: the rows are 8px apart, so no two targets meet.
  tool: 'h-7 px-2 aria-pressed:border-control-border aria-pressed:bg-tile max-sm:h-9 max-sm:min-w-0 max-sm:px-1 max-sm:after:absolute max-sm:after:inset-x-0 max-sm:after:-inset-y-[5px]',
} as const
/**
 * The same 8px for a 28px button, where a thumb is what presses it. The target is placed from
 * inside the button's 1px border, so it reaches 9px.
 */
const REACH = 'max-sm:after:absolute max-sm:after:inset-x-0 max-sm:after:-inset-y-[9px]'
/** A 26px button needs 10px more above and below for its 44px: the card copy's band. */
const REACH_SMALL = 'max-sm:after:absolute max-sm:after:inset-x-0 max-sm:after:-inset-y-[10px]'

const classes = computed(() => [
  'label relative inline-flex cursor-pointer items-center justify-center gap-2 rounded-sm border whitespace-nowrap no-underline',
  'disabled:cursor-not-allowed disabled:opacity-40',
  (props.tone === 'notice' ? ON_NOTICE : KINDS)[props.kind],
  SIZES[props.size],
  props.reach ? (props.size === 'small' ? REACH_SMALL : REACH) : '',
])
</script>

<template>
  <RouterLink v-if="to" :to="to" :class="classes"><slot /></RouterLink>
  <button
    v-else
    :type="type"
    :class="classes"
    :disabled="disabled"
    :aria-busy="busy ? 'true' : undefined"
    @keydown="dropHeldEnter"
  >
    <slot />
  </button>
</template>
