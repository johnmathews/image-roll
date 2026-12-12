<script setup lang="ts">
/**
 * A button for something that is not built yet (components/Button/README.md, "Coming"). It is
 * `aria-disabled`, never `disabled`, so it keeps its place in the tab order and a screen reader
 * can say what it is. A press changes nothing: the screen shows the toast that says so. The
 * fade is the Button's 40%.
 */
import { useId } from 'vue'

import * as copy from '@/lib/copy'

import AppButton from './AppButton.vue'

defineProps<{ size?: 'default' | 'small' | 'phone' }>()
const emit = defineEmits<{ press: [] }>()
const describedBy = useId()
</script>

<template>
  <AppButton
    :size="size"
    aria-disabled="true"
    :aria-describedby="describedBy"
    class="opacity-40 hover:bg-transparent! disabled:opacity-40"
    @click="emit('press')"
  >
    <slot />
    <span :id="describedBy" class="sr-only">{{ copy.edit.description }}</span>
  </AppButton>
</template>
