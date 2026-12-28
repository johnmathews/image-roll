<script lang="ts">
import { shallowRef } from 'vue'

/**
 * Where the toast shows while the large view is open: a box above the view's bar, which the view
 * sets when it opens and clears when it closes. Null while no view is open, and the toast stays
 * in its place on the screen.
 */
export const toastHome = shallowRef<HTMLElement | null>(null)
</script>

<script setup lang="ts">
/**
 * One sentence about what just changed, with Undo beside it, or Redo when an undo changed it
 * (components/Toast/README.md).
 * One toast at a time, for 8 seconds. It sits at the bottom right of the sheet, above the bar
 * at its foot, and spans the width below 640px. A screen with a panel there moves it clear of the
 * panel with `--toast-up` and `--toast-in`. An error is a toast in one case: a save of a photo's
 * edits that failed after the reader left them. Its button has words of its own and no key.
 *
 * Reka UI's toast gives the sentence `role="status"`, pauses the 8 seconds while the pointer or
 * focus is on it, and reads it to a screen reader. `type="background"` makes that reading
 * polite: a toast repeats what the caption under the photo already says.
 *
 * The screen's one toast also shows in the large view, which covers the screen: a Teleport moves
 * it into `toastHome` and back. Moved, not drawn again, it keeps its 8 seconds and is not read a
 * second time.
 */
import { ToastAction, ToastDescription, ToastProvider, ToastRoot, ToastViewport } from 'reka-ui'

import * as copy from '@/lib/copy'
import { redoCap, undoCap } from '@/lib/keymap'
import type { Toast } from '@/stores/sheet'

import AppButton from './AppButton.vue'
import KeyCap from './KeyCap.vue'

withDefaults(
  defineProps<{
    toast: Toast | null
    /** Whether the key does what the button does. It does not where it is the photo's own step back. */
    byKey?: boolean
  }>(),
  { byKey: true },
)
const emit = defineEmits<{ undo: []; redo: []; dismiss: [id: number] }>()

const SECONDS = 8
const undoKey = undoCap()
const redoKey = redoCap()
</script>

<template>
  <!-- A new `to` each time the view opens, so the Teleport looks the box up again. -->
  <Teleport :to="toastHome ?? 'body'" :disabled="toastHome === null">
    <ToastProvider :duration="SECONDS * 1000" :label="copy.toast.label" disable-swipe>
      <ToastRoot
        v-if="toast"
        :key="toast.id"
        type="background"
        class="bg-panel text-ink border-control-border flex items-center gap-3 rounded-md border py-2 pr-2 pl-3 shadow-(--shadow-overlay)"
        data-part="toast"
        @update:open="(open) => !open && emit('dismiss', toast!.id)"
      >
        <ToastDescription as="span" class="min-w-0 flex-1">{{ toast.text }}</ToastDescription>
        <ToastAction v-if="toast.undo" as-child :alt-text="toast.label ?? copy.toast.undoAlt">
          <AppButton size="small" @click="emit('undo')">
            {{ toast.label ?? copy.keys.undo
            }}<KeyCap
              v-if="byKey && !toast.label"
              class="max-sm:hidden"
              :k="undoKey.k"
              :name="undoKey.name"
            />
          </AppButton>
        </ToastAction>
        <ToastAction v-else-if="toast.redo" as-child :alt-text="copy.toast.redoAlt">
          <AppButton size="small" @click="emit('redo')">
            {{ copy.keys.redo }}<KeyCap class="max-sm:hidden" :k="redoKey.k" :name="redoKey.name" />
          </AppButton>
        </ToastAction>
      </ToastRoot>
      <!-- A box of no height just above the bar: the toast hangs from its bottom edge. -->
      <div class="relative h-0 flex-none">
        <ToastViewport
          class="absolute right-3 bottom-[calc(var(--spacing)*3+var(--toast-up,0px))] left-3 m-0 flex list-none flex-col p-0 sm:right-[calc(var(--spacing)*5+var(--toast-in,0px))] sm:left-auto"
        />
      </div>
    </ToastProvider>
  </Teleport>
</template>
