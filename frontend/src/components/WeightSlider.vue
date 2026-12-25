<script setup lang="ts">
/**
 * One weight on a slider (components/WeightSlider/README.md): its name and value over a range
 * input, the default's tick under the track, and a hint that says what the signal measures. A
 * moved slider shows the saved value after its own: "0.45 · was 0.20".
 *
 * A plain `<label>` and `<input type="range">`, so the arrows, Page Up and Down, Home and End,
 * a touch and a screen reader all work with no primitive. The track and the thumb are drawn in
 * styles/main.css (`.wslider`).
 */
import { computed } from 'vue'

import * as copy from '@/lib/copy'
import { signed } from '@/lib/tone'
import { type Range, fraction, onStep } from '@/lib/tuning'

const props = defineProps<{
  /** The input's id: the label and the hint hang off it. */
  id: string
  label: string
  hint: string
  value: number
  /** The value in the tuning file. */
  saved: number
  /** A new dataset's value: the tick under the track. */
  defaultValue: number
  range: Range
  /**
   * With its 0 in the middle, for a value that goes both ways: the fill runs from there to the
   * thumb, and the value has a sign. The screen's keys work while it has the focus.
   */
  centred?: boolean
}>()

const emit = defineEmits<{ change: [value: number] }>()

const moved = computed(() => Math.abs(props.value - props.saved) > 1e-9)
const fill = computed(() => fraction(props.value, props.range))
/** The two ends of a centred slider's fill. */
const ends = computed(() => {
  const zero = fraction(0, props.range)
  return { '--lo': Math.min(zero, fill.value), '--hi': Math.max(zero, fill.value) }
})
const W = copy.weights
const says = computed(() => (props.centred ? signed(props.value) : W.value(props.value)))
const was = computed(() => (props.centred ? W.wasText(signed(props.saved)) : W.was(props.saved)))
const heard = computed(() => {
  const saved = moved.value ? props.saved : null
  if (!props.centred) return W.valueText(props.value, saved)
  return saved === null ? says.value : `${says.value}, ${W.wasHeard(signed(saved))}`
})
const tick = computed(() => fraction(props.defaultValue, props.range))

function input(event: Event): void {
  const value = Number((event.target as HTMLInputElement).value)
  emit('change', onStep(value, props.range))
}
</script>

<template>
  <div class="wslider" :class="{ 'is-centred': centred }" data-part="weight" :data-weight="id">
    <div class="wslider-top">
      <label class="body wslider-name" :for="id">{{ label }}</label>
      <span class="wslider-value" data-part="weight-value"
        >{{ says }}<span v-if="moved" class="wslider-was ml-1">{{ was }}</span></span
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
        :style="centred ? ends : { '--f': fill }"
        :aria-describedby="`${id}-hint`"
        :aria-valuetext="heard"
        :data-keys="centred ? 'screen' : undefined"
        @input="input"
      />
      <i class="wslider-default" aria-hidden="true"></i>
    </span>
    <p :id="`${id}-hint`" class="caption wslider-hint">{{ hint }}</p>
  </div>
</template>
