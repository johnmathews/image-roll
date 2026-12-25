<script setup lang="ts">
/**
 * The toast about sliders left unsaved (components/Toast/README.md), on whichever screen the
 * reader went to: each places this above its ShortcutBar. Undo and Z go back to the sliders. On
 * the Presets page Z does so after the toast has gone too, for nothing else there takes Z.
 */
import { onBeforeUnmount, onMounted, watch } from 'vue'
import { useRouter } from 'vue-router'

import { goPending, resolve } from '@/composables/shortcuts'
import { useSheetStore } from '@/stores/sheet'
import { useSlidersStore } from '@/stores/sliders'

import UndoToast from './UndoToast.vue'

const props = withDefaults(defineProps<{ always?: boolean }>(), { always: false })

const sliders = useSlidersStore()
const sheet = useSheetStore()
const router = useRouter()

function undo(): void {
  const back = sliders.undo()
  if (back !== null) void router.push(back)
}

// One toast at a time: a decision on the sheet is the newer one, and Z is its again.
watch(
  () => sheet.toast,
  (newer) => {
    if (newer !== null && sliders.toast !== null) sliders.dismiss(sliders.toast.id)
  },
)

/** Heard before the screen's own keys: on the sheet Z undoes a decision. */
function onKeydown(event: KeyboardEvent): void {
  if (goPending.value || !(sliders.toast !== null || (props.always && sliders.canUndo))) return
  if (resolve({ z: undo }, event) === null) return
  event.preventDefault()
  undo()
}
onMounted(() => window.addEventListener('keydown', onKeydown, true))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown, true))
</script>

<template>
  <UndoToast
    v-if="sliders.toast"
    :toast="sliders.toast"
    @undo="undo"
    @dismiss="sliders.dismiss($event)"
  />
</template>
