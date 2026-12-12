<script setup lang="ts">
/**
 * Keep and reject as buttons, where a phone has no keyboard (components/PhoneActionBar/README.md).
 * The buttons act on the focused shot. A tap on a shot moves focus to it.
 */
import * as copy from '@/lib/copy'

import AppButton from './AppButton.vue'

const emit = defineEmits<{ keep: []; reject: [] }>()
</script>

<template>
  <div class="bg-canvas border-line flex flex-none gap-2 border-t px-3 py-2">
    <AppButton size="phone" @click="emit('keep')">{{ copy.actions.keepShot }}</AppButton>
    <AppButton size="phone" @click="emit('reject')">{{ copy.actions.rejectShot }}</AppButton>
  </div>
</template>
