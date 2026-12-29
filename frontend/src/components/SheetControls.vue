<script setup lang="ts">
/**
 * How the contact sheet shows, in the header (components/SheetHeader/README.md "The controls", mockup
 * 261229-rows-and-picks): the photo size, the kept photos alone, a row for each group, and the panel
 * of suggestions. A phone has "Kept only" and "Suggestions": two columns are all it has room for, every
 * group has its own row there, and it has no keys.
 */
import { useSheetLayout } from '@/composables/sheetLayout'
import * as copy from '@/lib/copy'
import { CAPS } from '@/lib/keymap'

import AppButton from './AppButton.vue'
import AppTooltip from './AppTooltip.vue'
import KeyCap from './KeyCap.vue'

defineProps<{
  keptOnly: boolean
  /** True between the two presses of Approve roll, which has a filter of its own. */
  approving: boolean
  /** Whether the panel of suggestions shows, or null on a roll that has none. */
  suggestions: boolean | null
}>()
const emit = defineEmits<{ keptOnly: []; suggestions: [] }>()

const layout = useSheetLayout()
const { rows, canGrow, canShrink } = layout
/** A toggle on its own that is on (components/Button/README.md). */
const ON = 'aria-pressed:border-ink! aria-pressed:bg-tile'
</script>

<template>
  <div class="sheet-tools" data-part="sheet-tools">
    <span class="max-sm:hidden sheet-size" role="group" :aria-label="copy.header.size">
      <span class="caption text-ink-secondary mr-0.5" aria-hidden="true">{{
        copy.header.size
      }}</span>
      <AppButton
        id="photos-smaller"
        class="w-7 px-0!"
        :aria-label="copy.actions.smallerPhotos"
        :disabled="!canShrink"
        @click="layout.shrink()"
        >{{ CAPS.minus.k }}</AppButton
      >
      <AppButton
        id="photos-larger"
        class="w-7 px-0!"
        :aria-label="copy.actions.largerPhotos"
        :disabled="!canGrow"
        @click="layout.grow()"
        >{{ CAPS.plus.k }}</AppButton
      >
    </span>
    <AppButton
      id="kept-only"
      reach
      :class="ON"
      :aria-pressed="keptOnly"
      :disabled="approving"
      @click="emit('keptOnly')"
    >
      {{ copy.header.keptOnly }}<KeyCap class="max-sm:hidden" :k="CAPS.f.k" />
    </AppButton>
    <AppButton
      id="group-rows"
      class="max-sm:hidden"
      :class="ON"
      :aria-pressed="rows"
      :disabled="keptOnly"
      @click="layout.toggleRows()"
    >
      {{ copy.header.rows }}<KeyCap :k="CAPS.v.k" />
    </AppButton>
    <AppTooltip v-if="suggestions !== null" :text="copy.weights.about">
      <template #default="{ describedBy }">
        <AppButton
          id="weights-toggle"
          reach
          :aria-describedby="describedBy"
          :aria-expanded="suggestions ? 'true' : 'false'"
          aria-controls="weights-panel"
          @click="emit('suggestions')"
        >
          {{ copy.weights.toggle }}
        </AppButton>
      </template>
    </AppTooltip>
  </div>
</template>
