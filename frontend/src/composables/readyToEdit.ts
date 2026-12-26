/**
 * Follows how many kept photos of the roll on screen are ready to edit (docs/frontend.md §12.2,
 * docs/api.md §4.23).
 *
 * It asks as the roll opens, after a save that changed which shots are kept, and when the reader
 * comes back to the page or the tab. Between those it asks only while the count goes up by itself: a
 * photo is left to prepare, and nothing holds it up. In the quiet hours the answer holds until they
 * end. Only such a save asks for another one then, once nobody has made one for a while.
 *
 * The count is a help. A question that fails leaves it out, says nothing, and is not asked again by
 * itself: nobody knows then whether the disks sleep.
 */
import { computed, onBeforeUnmount, onMounted, watch } from 'vue'

import { api } from '@/api/client'
import type { ReadyToEdit } from '@/api/types'
import { useReadyStore } from '@/stores/readyToEdit'
import { useSheetStore } from '@/stores/sheet'

/** A photo takes the server about a minute. */
export const READY_POLL_MS = 30_000
/** After the last of several saves, so that a run of keeps asks once. */
export const AFTER_SAVE_MS = { awake: 1_500, quiet: 30_000 } as const
/**
 * By day a run of saves that goes on is asked about all the same, this long after its first one
 * since the last question.
 */
export const LATEST_MS = 10_000

/** Whether the count can be another one with nobody's help. */
const goesOn = (count: ReadyToEdit | null): boolean =>
  count !== null && count.held_up_by === null && count.ready + count.given_up < count.of

export function useReadyToEdit(): void {
  const sheet = useSheetStore()
  const ready = useReadyStore()

  /** The roll to ask about. Null while it loads, and once it is past review. */
  const open = computed(() =>
    sheet.status === 'ready' && sheet.reviewable ? (sheet.roll?.name ?? null) : null,
  )

  let timer: ReturnType<typeof setTimeout> | undefined
  /** Bumped by each question, by another roll and as the page goes: an answer from before is dropped. */
  let turn = 0
  /** A question is out. No timer sends another one beside it: a slow server would never catch up. */
  let asking = false
  /** When the first and the last save were made that the last question knows nothing of. */
  let saves: { first: number; last: number } | null = null

  async function ask(): Promise<void> {
    clearTimeout(timer)
    const roll = open.value
    if (roll === null) return
    const mine = ++turn
    const keptThen = sheet.keptShots
    asking = true
    saves = null
    let count: ReadyToEdit | null = null
    try {
      count = await api.getReadyToEdit(roll)
    } catch {
      // Left out until the next keep, or until the reader comes back.
    }
    if (mine !== turn) return
    asking = false
    // In the quiet hours an answer from before a save is no answer. By day it is newer than the one
    // on screen, and the next question follows.
    if (keptThen === sheet.keptShots || !ready.sleeps()) ready.take(roll, keptThen, count)
    schedule()
  }

  /** How long until the server is asked about the saves. By night the count is hidden meanwhile. */
  function afterSave(): number {
    const now = Date.now()
    const { first, last } = saves ?? { first: now, last: now }
    const due = ready.sleeps()
      ? last + AFTER_SAVE_MS.quiet
      : Math.min(last + AFTER_SAVE_MS.awake, first + LATEST_MS)
    return Math.max(0, due - now)
  }
  /** Sets the next question. */
  function schedule(): void {
    clearTimeout(timer)
    if (asking) return
    // A keep that was undone again leaves nothing to ask about.
    if (!ready.stale) saves = null
    if (open.value === null || document.hidden) return
    if (!ready.stale && !goesOn(ready.count)) return
    const wait = ready.stale
      ? afterSave()
      : ready.sleeps()
        ? ready.holdsUntil! - Date.now()
        : READY_POLL_MS
    timer = setTimeout(() => {
      // A timer can come early after the computer slept, so the clock on the wall decides.
      if (!ready.stale && ready.sleeps()) schedule()
      else void ask()
    }, wait)
  }

  /** The page or the tab is on screen again. A photo that failed may have been opened in Edit. */
  function look(): void {
    const { count } = ready
    if (ready.sleeps()) return schedule()
    if (!ready.stale && count !== null && count.ready >= count.of) return
    void ask()
  }
  function onVisible(): void {
    if (document.hidden) clearTimeout(timer)
    else look()
  }

  watch(open, () => {
    turn += 1
    asking = false
    saves = null
    clearTimeout(timer)
    if (ready.of?.roll !== open.value) ready.forget()
    look()
  })
  // What the server has confirmed, so it changes with a save and not with a press.
  watch(
    () => sheet.keptShots,
    () => {
      if (open.value === null) return
      const now = Date.now()
      saves = { first: saves?.first ?? now, last: now }
      schedule()
    },
  )

  onMounted(() => {
    document.addEventListener('visibilitychange', onVisible)
    if (ready.of?.roll !== open.value) ready.forget()
    look()
  })
  onBeforeUnmount(() => {
    turn += 1
    clearTimeout(timer)
    document.removeEventListener('visibilitychange', onVisible)
  })
}
