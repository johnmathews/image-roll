<script setup lang="ts">
/**
 * The toast about a preset's look that was left unsaved (components/Toast/README.md), on
 * whichever screen the reader went to: each places this above its ShortcutBar. Undo and ⌘Z go back
 * to the look. On the Presets page Z does so after the toast has gone too, for nothing else there
 * takes Z.
 *
 * An edit that Cancel left unsaved is the sheet's toast (`stores/edit.ts`). Its own two screens show
 * that, and this one does on every other.
 *
 * A save of an edit that failed after its view was left comes first, on every screen. The reader may
 * be anywhere by then, so no key opens the edits: Z stays what it is on that screen.
 *
 * In the view that defines a preset the toast also says what a press took away. Z does what the
 * toast on screen offers, and with none it takes back the last change, one at a time. ⇧Z brings that
 * back, and either says so when nothing is left.
 */
import { computed, onBeforeUnmount, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { goPending, resolve } from '@/composables/shortcuts'
import { useEditStore } from '@/stores/edit'
import { useSheetStore } from '@/stores/sheet'
import { useSlidersStore } from '@/stores/sliders'

import UndoToast from './UndoToast.vue'

const props = withDefaults(defineProps<{ always?: boolean }>(), { always: false })
/** A step back took the toast away that had the focus. The screen knows where it goes. */
const emit = defineEmits<{ stepped: [] }>()

const sliders = useSlidersStore()
const sheet = useSheetStore()
const edit = useEditStore()
const router = useRouter()
const route = useRoute()

/** What was left unsaved in the Edit view, on a screen without the sheet's own toast. */
const editLeft = computed(() =>
  route.name !== 'sheet' && route.name !== 'shot' && sheet.toast?.act !== undefined
    ? sheet.toast
    : null,
)

function goBack(): void {
  const back = sliders.undo()
  if (back !== null) void router.push(back)
}
/** What Undo and Z do now, or null when there is nothing to take back. */
const undo = computed(() => {
  if (editLeft.value !== null) return () => void sheet.undo()
  // The words of a step can stand over that toast: ⌘Z then stays with the preset on screen.
  if (sliders.stepToast !== null) return sliders.stepBack
  if (sliders.toast !== null || (props.always && sliders.canUndo)) return goBack
  return sliders.canStepBack || defining.value ? sliders.stepBack : null
})
/** There alone is there a look on screen that a redo can change. */
const defining = computed(() => route.name === 'define')
const redo = computed(() => (defining.value ? sliders.stepForward : null))

function run(pressed: boolean): void {
  const steps = undo.value === sliders.stepBack
  const focused = document.activeElement?.closest('[data-part="toast"]') != null
  undo.value?.()
  if (steps && (pressed || focused)) emit('stepped')
}

// One toast at a time: a decision on the sheet is the newer one, and Z is its again.
watch([() => sheet.toast, () => sheet.quietPresses], ([newer, presses], [, before]) => {
  if ((newer !== null || presses !== before) && sliders.toast !== null) sliders.giveWay()
})

/** Heard before the screen's own keys: on the sheet Z undoes a decision. */
function onKeydown(event: KeyboardEvent): void {
  if (goPending.value) return
  const act = resolve(
    {
      ...(undo.value === null ? {} : { z: () => run(false) }),
      ...(redo.value === null ? {} : { 'shift+z': redo.value }),
    },
    event,
  )
  if (act === null) return
  event.preventDefault()
  act(event)
}
onMounted(() => window.addEventListener('keydown', onKeydown, true))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown, true))
</script>

<template>
  <UndoToast
    v-if="edit.notSaved"
    :toast="edit.notSaved"
    @undo="edit.notSaved.act?.()"
    @dismiss="edit.dismissNotSaved($event)"
  />
  <UndoToast
    v-else-if="editLeft"
    :toast="editLeft"
    @undo="run(true)"
    @dismiss="sheet.dismissToast($event)"
  />
  <UndoToast
    v-else-if="sliders.toast"
    :toast="sliders.toast"
    @undo="run(true)"
    @dismiss="sliders.dismiss($event)"
  />
</template>
