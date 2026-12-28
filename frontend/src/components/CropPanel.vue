<script setup lang="ts">
/**
 * What the panel holds in crop mode (components/EditView/README.md, "Crop mode"): the ratio, three
 * sliders, the size of what stays and the buttons. On a phone it is the Crop tab, where another tab
 * applies the crop, so there is no "Apply crop".
 */
import { computed } from 'vue'

import * as copy from '@/lib/copy'
import { swapped, withRatio } from '@/lib/crop'
import {
  type EditSlider,
  type Lying,
  SHAPE_SLIDERS,
  type ShapeSlider,
  shapeOf,
  turnedLying,
} from '@/lib/edit'
import { CAPS } from '@/lib/keymap'
import { NO_CROP, type Shape, isUpright, shown } from '@/lib/shape'
import { useEditStore } from '@/stores/edit'

import AppButton from './AppButton.vue'
import EditSliders from './EditSliders.vue'
import KeyCap from './KeyCap.vue'
import RatioChoice from './RatioChoice.vue'

const props = defineProps<{
  lies: Lying | null
  size: string | null
  chosen: EditSlider | null
  phone: boolean
}>()
const emit = defineEmits<{
  change: [shape: Partial<Shape>]
  slide: [name: ShapeSlider, value: number]
  choose: [name: ShapeSlider]
  apply: []
  turn: []
}>()

const edit = useEditStore()
const E = copy.edit
/** The frame and the place as they are seen after the photo's quarter turns. */
const seen = computed(() => props.lies && turnedLying(props.lies, edit.document.turn))
const upright = computed(
  () => seen.value !== null && isUpright(seen.value.frame, edit.document.turn),
)
/** Which way the crop lies now, so the button says where a swap leads. */
const standing = computed(() => {
  if (seen.value === null) return false
  const { frame, place } = seen.value
  const { width, height } = shown(shapeOf(edit.document), frame, place)
  return width * frame.width < height * frame.height
})
const KEYS = { straighten: CAPS.s.k, vertical: CAPS.v.k, horizontal: CAPS.h.k } as const
</script>

<template>
  <h2 class="title-3 max-sm:sr-only">{{ E.crop }}</h2>
  <RatioChoice
    :ratio="edit.document.ratio"
    :turned="edit.document.ratio_turned"
    :upright="upright"
    @choose="seen && emit('change', withRatio(shapeOf(edit.document), seen.frame, $event))"
  />
  <EditSliders
    :names="SHAPE_SLIDERS"
    :document="edit.document"
    :chosen="chosen"
    :keycaps="KEYS"
    :quiet-hints="phone"
    @change="(name, value) => emit('slide', name, value)"
    @choose="emit('choose', $event)"
  />
  <!-- Nobody knows the size of a RAW file until the server has read it. -->
  <p v-if="size" class="flex items-baseline justify-between gap-3" data-part="crop-size">
    <span class="caption text-ink-secondary">{{ E.size }}</span>
    <span class="code">{{ size }}</span>
  </p>
  <div class="grid gap-2 max-sm:grid-cols-2">
    <AppButton size="tool" data-act="turn" @click="emit('turn')">
      {{ copy.actions.turnPhoto }}<KeyCap v-if="!phone" :k="CAPS.r.k" />
    </AppButton>
    <AppButton
      v-if="edit.document.ratio !== '1:1'"
      size="tool"
      data-act="swap"
      @click="emit('change', swapped(shapeOf(edit.document)))"
    >
      {{ standing ? E.swap.landscape : E.swap.portrait }}<KeyCap v-if="!phone" :k="CAPS.o.k" />
    </AppButton>
    <AppButton size="tool" data-act="reset-crop" @click="emit('change', NO_CROP)">
      {{ E.resetCrop }}<KeyCap v-if="!phone" :k="CAPS.backspace.k" :name="CAPS.backspace.name" />
    </AppButton>
    <AppButton v-if="!phone" size="tool" data-act="apply-crop" @click="emit('apply')">
      {{ E.applyCrop }}<KeyCap :k="CAPS.enter.k" :name="CAPS.enter.name" />
    </AppButton>
  </div>
</template>
