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
import { CAPS } from '@/lib/keymap'
import { signed } from '@/lib/tone'

import AppButton from './AppButton.vue'
import KeyCap from './KeyCap.vue'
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
const emit = defineEmits<{ change: [name: T, value: number]; choose: [name: T]; auto: [] }>()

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
    >
      <template v-if="name === 'exposure'" #beside-name>
        <AppButton
          size="small"
          class="mr-auto -ml-1 max-sm:h-9 max-sm:px-3 max-sm:after:absolute max-sm:after:inset-x-0 max-sm:after:-inset-y-[5px]"
          :disabled="off"
          data-act="auto-exposure"
          @click="emit('auto')"
        >
          <span
            >{{ copy.edit.auto }} <span class="sr-only">{{ copy.edit.autoOf }}</span></span
          >
          <KeyCap class="max-sm:hidden" :k="CAPS.a.k" />
        </AppButton>
      </template>
    </WeightSlider>
  </div>
</template>
