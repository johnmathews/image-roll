<script setup lang="ts">
/**
 * Keep, reject and edit (shown as coming) as buttons, where a phone has no keyboard (components/PhoneActionBar/README.md).
 * The buttons act on the focused shot. A tap on a shot moves focus to it.
 */
import * as copy from '@/lib/copy'

import { sayEditComing } from '@/composables/editComing'

import AppButton from './AppButton.vue'
import ComingButton from './ComingButton.vue'

const emit = defineEmits<{ keep: []; reject: [] }>()
</script>

<template>
  <div class="bg-canvas border-line flex flex-none gap-2 border-t px-3 py-2">
    <AppButton size="phone" @click="emit('keep')">{{ copy.actions.keepShot }}</AppButton>
    <AppButton size="phone" @click="emit('reject')">{{ copy.actions.rejectShot }}</AppButton>
    <ComingButton size="phone" @press="sayEditComing">{{ copy.edit.shot }}</ComingButton>
  </div>
</template>
