<script setup lang="ts" generic="T extends ToneSlider | ShapeSlider">
/**
 * A set of the Edit view's sliders with 0 in the middle: the four tones of the Light part, or crop
 * mode's three (components/WeightSlider/README.md, "One photo's sliders").
 */
import type { EditDocument } from '@/api/types'
import * as copy from '@/lib/copy'
import {
  type EditSlider,
  type ShapeSlider,
  type ToneSlider,
  degrees,
  rangeOf,
  stops,
} from '@/lib/edit'
import { signed } from '@/lib/tone'

import WeightSlider from './WeightSlider.vue'

defineProps<{
  names: readonly T[]
  document: EditDocument
  chosen: EditSlider | null
  off?: boolean
  /** The keys after the names, in crop mode. */
  keycaps?: Partial<Record<T, string>>
  quietHints?: boolean
}>()
const emit = defineEmits<{ change: [name: T, value: number]; choose: [name: T] }>()

const wordsOf = (name: EditSlider): ((value: number) => string) =>
  name === 'exposure' ? stops : name === 'straighten' ? degrees : signed
</script>

<template>
  <div class="slider-set">
    <WeightSlider
      v-for="name in names"
      :id="`slider-${name}`"
      :key="name"
      :label="copy.edit.names[name]"
      :hint="copy.edit.hints[name]"
      :value="document[name]"
      :saved="document[name]"
      :default-value="0"
      :range="rangeOf(name)"
      :words="wordsOf(name)"
      :photo="{}"
      :keycap="keycaps?.[name]"
      :chosen="chosen === name"
      :off="off"
      :quiet-hint="quietHints"
      centred
      @change="emit('change', name, $event)"
      @focusin="emit('choose', name)"
    />
  </div>
</template>
