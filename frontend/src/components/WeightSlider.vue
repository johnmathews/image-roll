<script setup lang="ts">
/**
 * One weight on a slider (components/WeightSlider/README.md): its name and value over a range
 * input, the default's tick under the track, and a hint that says what the signal measures. A
 * moved slider shows the saved value after its own: "0.45 · was 0.20". A slider with words of its
 * own, such as "Off", takes them as `words`.
 *
 * A plain `<label>` and `<input type="range">`, so the arrows, Page Up and Down, Home and End,
 * a touch and a screen reader all work with no primitive. The track and the thumb are drawn in
 * styles/main.css (`.wslider`).
 */
import { computed } from 'vue'

import * as copy from '@/lib/copy'
import { signed } from '@/lib/tone'
import { type Range, fraction, onStep } from '@/lib/tuning'

import KeyCap from './KeyCap.vue'

const props = defineProps<{
  /** The input's id: the label and the hint hang off it. */
  id: string
  label: string
  hint: string
  value: number
  /** The value in the tuning file. */
  saved: number
  /** A new dataset's value: the tick under the track. Without one there is no tick. */
  defaultValue?: number
  range: Range
  /**
   * With its 0 in the middle, for a value that goes both ways: the fill runs from there to the
   * thumb, and the value has a sign. The screen's keys work while it has the focus.
   */
  centred?: boolean
  /** How a value reads, in place of a weight's two decimals. The screen's keys work here too. */
  words?: (value: number) => string
  /**
   * One of the Edit view's sliders. It has no "was", for the head of that view counts what is not
   * saved. `beside` stands after the value: "· from Warm evening", "· Warm evening 20", of which the
   * name alone is cut when it is too long.
   */
  photo?: { beside?: readonly [before: string, name: string, after: string] | null }
  /** The key that chooses it, after its name. */
  keycap?: string
  /** The one of a set that the arrows move. */
  chosen?: boolean
  /** Off, with a reason above it. The name and the value stay at full colour. */
  off?: boolean
  /** True where the names say enough: the hint is for screen readers then. */
  quietHint?: boolean
}>()

const emit = defineEmits<{ change: [value: number] }>()

const moved = computed(
  () => props.photo === undefined && Math.abs(props.value - props.saved) > 1e-9,
)
const beside = computed(() => props.photo?.beside ?? null)
const fill = computed(() => fraction(props.value, props.range))
/** The two ends of a centred slider's fill. */
const ends = computed(() => {
  const zero = fraction(0, props.range)
  return { '--lo': Math.min(zero, fill.value), '--hi': Math.max(zero, fill.value) }
})
const W = copy.weights
const words = computed(() => props.words ?? (props.centred ? signed : null))
const says = computed(() => words.value?.(props.value) ?? W.value(props.value))
const before = computed(() => words.value?.(props.saved).toLowerCase() ?? null)
const was = computed(() => (before.value === null ? W.was(props.saved) : W.wasText(before.value)))
const heard = computed(() => {
  if (beside.value !== null) return `${says.value}, ${beside.value.filter(Boolean).join(' ')}`
  if (before.value === null) return W.valueText(props.value, moved.value ? props.saved : null)
  return moved.value ? `${says.value}, ${W.wasHeard(before.value)}` : says.value
})
const tick = computed(() => fraction(props.defaultValue ?? 0, props.range))

function input(event: Event): void {
  const value = Number((event.target as HTMLInputElement).value)
  emit('change', onStep(value, props.range))
}
</script>

<template>
  <div
    class="wslider"
    :class="{ 'is-centred': centred, 'is-chosen': chosen, 'is-off': off }"
    data-part="weight"
    :data-weight="id"
  >
    <div class="wslider-top">
      <!-- The key stands beside the label, so the slider's name is the word alone. -->
      <span class="wslider-name"
        ><label class="body" :for="id">{{ label }}</label
        ><KeyCap v-if="keycap" class="ml-1.5 max-sm:hidden" :k="keycap"
      /></span>
      <!-- What moves the slider by itself. Outside the label, so it is no part of the name. -->
      <slot name="beside-name"></slot>
      <span class="wslider-value" data-part="weight-value"
        >{{ says }}<span v-if="moved" class="wslider-was ml-1">{{ was }}</span
        ><span v-if="beside" class="wslider-was"
          >· {{ beside[0] }} <span class="wslider-of">{{ beside[1] }}</span> {{ beside[2] }}</span
        ></span
      >
    </div>
    <span class="wslider-track" :style="{ '--d': tick }">
      <input
        :id="id"
        type="range"
        :min="range.min"
        :max="range.max"
        :step="range.step"
        :value="value"
        :disabled="off"
        :style="centred ? ends : { '--f': fill }"
        :aria-describedby="`${id}-hint`"
        :aria-valuetext="heard"
        :data-keys="words ? 'screen' : undefined"
        @input="input"
      />
      <i v-if="defaultValue !== undefined" class="wslider-default" aria-hidden="true"></i>
    </span>
    <p :id="`${id}-hint`" class="caption wslider-hint" :class="{ 'sr-only': quietHint }">
      {{ hint }}
    </p>
  </div>
</template>
