/**
 * The reviewer's preferences, kept for the account on the server, so they follow the reviewer to
 * every browser (`GET` and `PUT /api/preferences`; mockup 261218-overlay-depth-fill, D38). Today
 * one: the depth layer's colours, three hues or pale to deep (D36).
 *
 * The app reads them once after each login. Until the answer comes, and when it never does, the
 * defaults hold and nothing is said: the overlay draws three hues, as it would for a reviewer who
 * never chose. The Settings page changes them, and says so when the server refuses.
 */
import { defineStore } from 'pinia'
import { ref } from 'vue'

import { type ApiError, api, asApiError, isUnreachable } from '@/api/client'
import type { DepthColours, Preferences } from '@/api/types'

export const DEFAULT_DEPTH_COLOURS: DepthColours = 'hues'

const isDepthColours = (value: unknown): value is DepthColours =>
  value === 'hues' || value === 'ramp'

export const usePreferencesStore = defineStore('preferences', () => {
  const depthColours = ref<DepthColours>(DEFAULT_DEPTH_COLOURS)
  /** `ready` once the server has said; `failed` when it did not, and the defaults hold. */
  const status = ref<'idle' | 'loading' | 'ready' | 'failed'>('idle')
  /** True while a change is on its way. */
  const saving = ref(false)
  /** The last change the server refused or did not answer, until the next change. */
  const saveError = ref<ApiError | null>(null)
  /** Counts the reads, so an older read's answer never replaces a newer one or a change. */
  let reads = 0
  /** Counts the logouts, so a change sent for one reviewer never lands after they have gone. */
  let session = 0

  function take(answer: Preferences): void {
    // A value this app does not know keeps the default: the overlay still draws.
    depthColours.value = isDepthColours(answer.depth_colours)
      ? answer.depth_colours
      : DEFAULT_DEPTH_COLOURS
  }

  /** Reads the preferences. A failure keeps what is there and says nothing. */
  async function load(): Promise<void> {
    const read = (reads += 1)
    status.value = 'loading'
    try {
      const answer = await api.getPreferences()
      if (read !== reads) return
      take(answer)
      status.value = 'ready'
    } catch {
      if (read !== reads) return
      status.value = 'failed'
    }
  }

  /** Puts the defaults back: for a reviewer who logged out, before the next one logs in. */
  function reset(): void {
    reads += 1
    session += 1
    depthColours.value = DEFAULT_DEPTH_COLOURS
    status.value = 'idle'
    saving.value = false
    saveError.value = null
  }

  /**
   * Keeps the depth colours for the account. The colours change once the server has said so;
   * a refusal leaves them as they were and keeps the error for the page to show. True when saved.
   */
  async function setDepthColours(next: DepthColours): Promise<boolean> {
    if (saving.value) return false
    const mine = session
    saving.value = true
    saveError.value = null
    // A read still on its way is older than this change: its answer is dropped. If this change
    // then fails, nothing has said what the account holds, so it is read again.
    const dropped = status.value === 'loading'
    reads += 1
    try {
      const answer = await api.savePreferences({ depth_colours: next })
      // The reviewer logged out while it was on its way: the answer is theirs, not the next one's.
      if (mine !== session) return false
      take(answer)
      status.value = 'ready'
      return true
    } catch (failure) {
      if (mine !== session) return false
      saveError.value = asApiError(failure)
      // With no answer the server may have kept it all the same: a read says which, and a
      // change that was kept is no failure.
      if (isUnreachable(failure)) {
        await load()
        if (mine === session && status.value === 'ready' && depthColours.value === next) {
          saveError.value = null
          return true
        }
      } else if (dropped) await load()
      return false
    } finally {
      if (mine === session) saving.value = false
    }
  }

  return { depthColours, status, saving, saveError, load, reset, setDepthColours }
})
