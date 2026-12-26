/**
 * The way into the Edit view: ⇧E, the buttons and the palette (docs/frontend.md §18.1). It edits the
 * focused shot. A video has no edits and says so. While the roll takes no decisions nothing happens,
 * for nothing offers it then.
 */
import { type ComputedRef, computed, shallowRef } from 'vue'
import { type Router, useRouter } from 'vue-router'

import type { EditCommands } from '@/lib/commands'
import * as copy from '@/lib/copy'
import { isVideo } from '@/lib/navigation'
import { useEditStore } from '@/stores/edit'
import { useSheetStore } from '@/stores/sheet'

import { useShortcuts } from './shortcuts'

/** What the open Edit view does, for the command palette. Null while it is not on screen. */
export const editCommands = shallowRef<EditCommands | null>(null)

export function useOpenEdit(router: Router = useRouter()): {
  /** Whether "Edit shot" shows: the roll is under review and the focused shot is no video. */
  canEdit: ComputedRef<boolean>
  openEdit: () => void
} {
  const sheet = useSheetStore()
  const edit = useEditStore()
  const deciding = computed(() => sheet.reviewable && sheet.approval.step === 'idle')
  const canEdit = computed(
    () => deciding.value && sheet.focused !== null && !isVideo(sheet.focused),
  )

  function openEdit(): void {
    const shot = sheet.focused
    if (!deciding.value || shot === null || sheet.name === null) return
    if (isVideo(shot)) return sheet.say(copy.edit.noVideos, false)
    edit.fromLarge = sheet.large
    void router.push({ name: 'edit', params: { name: sheet.name, id: shot.id } })
  }
  return { canEdit, openEdit }
}

/** ⇧E on a screen where Keep shot works, the large view included. */
export function useEditShortcut(): ReturnType<typeof useOpenEdit> {
  const way = useOpenEdit()
  useShortcuts({
    'shift+e': (event) => {
      event.preventDefault()
      way.openEdit()
    },
  })
  return way
}
