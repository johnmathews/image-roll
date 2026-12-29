<script setup lang="ts">
/**
 * Keep, open and edit as buttons, where a phone has no keyboard
 * (components/PhoneActionBar/README.md). The buttons act on the focused shot. A tap on a shot
 * moves focus to it.
 *
 * The first button says what its press does: "Keep shot" on a shot that is not kept, "Clear keep" on
 * a kept one. Under the contact sheet the bar also holds "Open shot" (`canOpen`). On a roll
 * that takes no decision it holds that button alone.
 *
 * Under the shot detail view (`stars`) a row of five stars sits above the buttons (mockup
 * 261216-star-ratings, P2): a tap rates the shot, keeps it and loads the next one. The contact
 * sheet's bar has none.
 *
 * A second row has "Turn photo" and "Auto exposure" (mockup 261228-turn-and-auto), where the shot can
 * be edited. The rows are 8px apart, so a button takes presses 4px towards the other row and 8px
 * towards the bar's edge: 48px in all, and no two targets meet.
 */
import { computed } from 'vue'

import * as copy from '@/lib/copy'

import AppButton from './AppButton.vue'
import RatingControl from './RatingControl.vue'

const props = defineProps<{
  /** True while the roll takes decisions: Keep shot (or Clear keep) shows. */
  deciding: boolean
  /** True when the focused shot can be edited: it is no video. */
  canEdit?: boolean
  /** True when the focused shot is kept: the first button clears the keep. */
  kept?: boolean
  /** True under the contact sheet: Open shot shows. */
  canOpen?: boolean
  /** Under the shot detail view: the focused shot's name, and the star row shows while deciding. */
  stars?: string
  /** The focused shot's stars, or null. */
  rating?: number | null
}>()
const emit = defineEmits<{
  keep: []
  clear: []
  open: []
  edit: []
  turn: []
  auto: []
  rate: [stars: number]
}>()

// Placed from inside the button's 1px border.
const ABOVE = 'after:-bottom-[5px]'
const BELOW = 'after:-top-[5px]'
const two = computed(() => props.deciding && props.canEdit)
const first = computed(() => (two.value ? ABOVE : ''))
</script>

<template>
  <div class="bg-canvas border-line flex-none border-t" data-part="phone-bar">
    <div v-if="deciding && stars !== undefined" class="px-3 pt-1">
      <RatingControl
        id="phone-stars"
        :name="stars"
        :rating="rating ?? null"
        size="phone"
        @rate="emit('rate', $event)"
      />
    </div>
    <div class="flex gap-2 px-3 py-2" :class="{ 'pb-1': two }">
      <template v-if="deciding">
        <AppButton v-if="kept" size="phone" :class="first" @click="emit('clear')">
          {{ copy.actions.clearKeep }}
        </AppButton>
        <AppButton v-else size="phone" :class="first" @click="emit('keep')">
          {{ copy.actions.keepShot }}
        </AppButton>
      </template>
      <AppButton v-if="canOpen" size="phone" :class="first" @click="emit('open')">
        {{ copy.actions.openShot }}
      </AppButton>
      <AppButton v-if="two" size="phone" :class="first" @click="emit('edit')">
        {{ copy.edit.shot }}
      </AppButton>
    </div>
    <div v-if="two" class="flex gap-2 px-3 pt-1 pb-2" data-part="phone-edits">
      <AppButton size="phone" :class="BELOW" @click="emit('turn')">
        {{ copy.actions.turnPhoto }}
      </AppButton>
      <AppButton size="phone" :class="BELOW" @click="emit('auto')">
        {{ copy.actions.autoExposure }}
      </AppButton>
    </div>
  </div>
</template>
