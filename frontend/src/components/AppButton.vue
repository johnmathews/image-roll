<script setup lang="ts">
/**
 * The button, in three kinds (components/Button/README.md): primary for the one main action,
 * secondary for the rest, quiet for getting about. With `to` it is a link that looks the same.
 *
 * One press is one action. A browser clicks a focused button again for every repeat of a held
 * ⏎, which on Retry undo would undo every action, so the repeats are stopped here.
 */
import { computed } from 'vue'
import { RouterLink, type RouteLocationRaw } from 'vue-router'

const props = withDefaults(
  defineProps<{
    kind?: 'primary' | 'secondary' | 'quiet'
    /** 28px by default. 26px inside a toast and on a shot. 36px in the phone bar. */
    size?: 'default' | 'small' | 'phone'
    /** True while the action runs. The label says what is happening, at full colour. */
    busy?: boolean
    disabled?: boolean
    /** `submit` for the one button that sends a form. */
    type?: 'button' | 'submit'
    to?: RouteLocationRaw
  }>(),
  {
    kind: 'secondary',
    size: 'default',
    busy: false,
    disabled: false,
    type: 'button',
    to: undefined,
  },
)

const KINDS = {
  primary: 'border-transparent bg-accent text-on-accent hover:opacity-88',
  secondary: 'border-control-border bg-transparent text-ink hover:bg-tile',
  quiet: 'border-transparent bg-transparent text-ink hover:bg-tile',
} as const
const SIZES = {
  default: 'h-7 px-3',
  small: 'h-6.5 px-2',
  phone: 'h-9 flex-1 px-1.5',
} as const

function onKeydown(event: KeyboardEvent): void {
  if (event.repeat && event.key === 'Enter') event.preventDefault()
}

const classes = computed(() => [
  'label inline-flex cursor-pointer items-center justify-center gap-2 rounded-sm border whitespace-nowrap no-underline',
  'disabled:cursor-not-allowed disabled:opacity-40',
  KINDS[props.kind],
  SIZES[props.size],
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
    @keydown="onKeydown"
  >
    <slot />
  </button>
</template>
