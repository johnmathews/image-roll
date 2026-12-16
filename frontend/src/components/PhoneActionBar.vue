<script setup lang="ts">
/**
 * Keep, open and edit (shown as coming) as buttons, where a phone has no keyboard
 * (components/PhoneActionBar/README.md). The buttons act on the focused shot. A tap on a shot
 * moves focus to it.
 *
 * The first button says what its press does: "Keep shot" on an undecided shot, "Clear keep" on
 * a kept one. Under the contact sheet the bar also holds "Open shot" (`canOpen`). On a roll
 * that takes no decision it holds that button alone.
 *
 * Under the shot detail view (`stars`) a row of five stars sits above the buttons (mockup
 * 261216-star-ratings, P2): a tap rates the shot, keeps it and loads the next one. The contact
 * sheet's bar has none.
 */
import * as copy from '@/lib/copy'

import { sayEditComing } from '@/composables/editComing'

import AppButton from './AppButton.vue'
import ComingButton from './ComingButton.vue'
import RatingControl from './RatingControl.vue'

defineProps<{
  /** True while the roll takes decisions: Keep shot (or Clear keep) and Edit shot show. */
  deciding: boolean
  /** True when the focused shot is kept: the first button clears the keep. */
  kept?: boolean
  /** True under the contact sheet: Open shot shows. */
  canOpen?: boolean
  /** Under the shot detail view: the focused shot's name, and the star row shows while deciding. */
  stars?: string
  /** The focused shot's stars, or null. */
  rating?: number | null
}>()
const emit = defineEmits<{ keep: []; clear: []; open: []; rate: [stars: number] }>()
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
    <div class="flex gap-2 px-3 py-2">
      <template v-if="deciding">
        <AppButton v-if="kept" size="phone" @click="emit('clear')">
          {{ copy.actions.clearKeep }}
        </AppButton>
        <AppButton v-else size="phone" @click="emit('keep')">
          {{ copy.actions.keepShot }}
        </AppButton>
      </template>
      <AppButton v-if="canOpen" size="phone" @click="emit('open')">
        {{ copy.actions.openShot }}
      </AppButton>
      <ComingButton v-if="deciding" size="phone" @press="sayEditComing">
        {{ copy.edit.shot }}
      </ComingButton>
    </div>
  </div>
</template>
