import { defineStore } from 'pinia'
import { reactive, ref } from 'vue'

import { api } from '@/api/client'
import type { Overlay } from '@/api/types'
import type { LayerId } from '@/lib/overlay'

/**
 * The composition overlay (components/CompositionOverlay/README.md): the layer shown and each
 * shot's overlay from `GET /api/shots/{id}/overlay` (docs/api.md §4.17).
 *
 * One layer shows at a time, or none. It belongs to the reviewer, not to a shot: it stays on
 * through L and H and into the large view and back, so a group can be checked for one thing. The
 * shot detail view turns it off when it closes, and so does the large view closed over the sheet.
 *
 * A shot with no overlay is a normal state, never an error: a failed request leaves the shot with
 * none, says nothing, and is asked again the next time the shot shows.
 */
export const useOverlayStore = defineStore('overlay', () => {
  const layer = ref<LayerId | null>(null)
  /** Each shot's overlay once the server has answered: null for a shot that has none. */
  const byShot = reactive(new Map<number, Overlay | null>())
  const asking = new Set<number>()

  async function load(id: number): Promise<void> {
    if (byShot.has(id) || asking.has(id)) return
    asking.add(id)
    try {
      byShot.set(id, (await api.getOverlay(id)) ?? null)
    } catch {
      // Nothing to show and nothing to say: the photo shows clean, as it does with no overlay.
    } finally {
      asking.delete(id)
    }
  }

  /** The shot's overlay, or null while it loads and when it has none. */
  function of(id: number | null | undefined): Overlay | null {
    return id === null || id === undefined ? null : (byShot.get(id) ?? null)
  }

  /** O, M or D: shows the layer in place of the one shown, or hides it when it is shown. */
  function toggle(next: LayerId): void {
    layer.value = layer.value === next ? null : next
  }

  function hide(): void {
    layer.value = null
  }

  return { layer, load, of, toggle, hide }
})
