<script setup lang="ts">
/**
 * The shape of a crop (components/RatioChoice/README.md): six choices, three in a row, and one row
 * on a phone. A radio group: Tab reaches the chosen one, and the arrows choose at once.
 */
import { nextTick, useTemplateRef } from 'vue'

import * as copy from '@/lib/copy'
import { ratioWord } from '@/lib/edit'
import { radioStep } from '@/lib/radio'
import { RATIOS, type Ratio } from '@/lib/shape'

const props = defineProps<{
  ratio: Ratio
  /** Whether its sides are swapped, and whether the photo is upright: "3:2" reads "2:3" then. */
  turned: boolean
  upright: boolean
}>()
const emit = defineEmits<{ choose: [ratio: Ratio] }>()

const group = useTemplateRef<HTMLElement>('group')

function onKeydown(event: KeyboardEvent): void {
  const to = radioStep(event, RATIOS.indexOf(props.ratio), RATIOS.length)
  if (to === null) return
  event.preventDefault()
  emit('choose', RATIOS[to]!)
  void nextTick(() =>
    group.value
      ?.querySelector<HTMLElement>('[aria-checked="true"]')
      ?.focus({ preventScroll: true }),
  )
}
</script>

<template>
  <!-- eslint-disable-next-line vuejs-accessibility/interactive-supports-focus -->
  <div
    ref="group"
    class="grid grid-cols-3 gap-1 max-sm:grid-cols-[minmax(44px,auto)_auto_repeat(4,minmax(0,1fr))]"
    role="radiogroup"
    :aria-label="copy.edit.ratio"
    data-part="ratios"
    @keydown="onKeydown"
  >
    <button
      v-for="each in RATIOS"
      :key="each"
      type="button"
      role="radio"
      class="border-control-border hover:bg-tile aria-checked:border-ink aria-checked:bg-tile text-ink relative h-7 cursor-pointer rounded-sm border bg-transparent p-0 max-sm:h-9 max-sm:px-1 max-sm:after:absolute max-sm:after:inset-x-0 max-sm:after:-inset-y-[5px]"
      :class="each === 'free' || each === 'original' ? 'label' : 'code'"
      :aria-checked="each === ratio ? 'true' : 'false'"
      :tabindex="each === ratio ? 0 : -1"
      :data-ratio="each"
      @click="emit('choose', each)"
    >
      {{ ratioWord(each, turned, upright) }}
    </button>
  </div>
</template>
