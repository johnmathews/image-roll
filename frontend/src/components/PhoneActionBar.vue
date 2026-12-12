<script setup lang="ts">
/**
 * Keep, reject and open as buttons, where a phone has no keyboard
 * (components/PhoneActionBar/README.md). The buttons act on the focused shot. A tap on a shot
 * moves focus to it.
 *
 * Under the contact sheet the bar also holds "Open shot" (`canOpen`). On a roll that takes no
 * decision it holds that button alone.
 */
import * as copy from '@/lib/copy'

import AppButton from './AppButton.vue'

defineProps<{
  /** True while the roll takes decisions: Keep shot and Reject shot show. */
  deciding: boolean
  /** True under the contact sheet: Open shot shows. */
  canOpen?: boolean
}>()
const emit = defineEmits<{ keep: []; reject: []; open: [] }>()
</script>

<template>
  <div class="bg-canvas border-line flex flex-none gap-2 border-t px-3 py-2" data-part="phone-bar">
    <AppButton v-if="deciding" size="phone" @click="emit('keep')">
      {{ copy.actions.keepShot }}
    </AppButton>
    <!-- The reject control, whole: this one element. -->
    <AppButton v-if="deciding" size="phone" @click="emit('reject')">
      {{ copy.actions.rejectShot }}
    </AppButton>
    <AppButton v-if="canOpen" size="phone" @click="emit('open')">
      {{ copy.actions.openShot }}
    </AppButton>
  </div>
</template>
