/**
 * Edit, shown as coming (mockup 261212-edit-coming, option 5a). Editing is not built: issue #14.
 * Pressing ⇧E or any control for it says so in the toast and changes nothing else. E alone opens
 * the large view (mockup 261213-keyboard-review-flow). Nothing here
 * adds a store action: the toast is the sheet's own, set from outside with ids of its own.
 */
import { computed } from 'vue'

import * as copy from '@/lib/copy'
import { useSheetStore } from '@/stores/sheet'

import { useShortcuts } from './shortcuts'

// The store counts toast ids up from 1. These count down from -1, so the two never meet, and
// each press still gives the toast a new id that restarts its 8 seconds.
let editToastId = 0

/** Says that Edit is coming. Nothing else changes, and the toast has no Undo. */
export function sayEditComing(): void {
  editToastId -= 1
  useSheetStore().toast = { id: editToastId, text: copy.edit.message, undo: false }
}

/** ⇧E on a screen where Keep shot works, the large view included. Elsewhere the key does nothing. */
export function useEditShortcut(): void {
  const sheet = useSheetStore()
  const deciding = computed(() => sheet.reviewable && sheet.approval.step === 'idle')
  useShortcuts({
    'shift+e': (event) => {
      if (!deciding.value) return
      event.preventDefault()
      sayEditComing()
    },
  })
}
