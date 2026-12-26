/**
 * The browser's own question before the tab closes or loads again, while edits of a photo are not
 * saved (docs/frontend.md §18.1). A page that listens for it all the time asks for nothing and keeps
 * the browser from holding the page ready for "back", so it listens only then.
 */
import { onScopeDispose, watch } from 'vue'

import { useEditStore } from '@/stores/edit'

const ask = (event: BeforeUnloadEvent): void => event.preventDefault()

export function useCloseQuestion(): void {
  const edit = useEditStore()
  watch(
    () => edit.unsaved,
    (unsaved) => {
      if (unsaved) window.addEventListener('beforeunload', ask)
      else window.removeEventListener('beforeunload', ask)
    },
    { immediate: true },
  )
  onScopeDispose(() => window.removeEventListener('beforeunload', ask))
}
