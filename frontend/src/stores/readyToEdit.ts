/**
 * How many kept photos of the open roll Edit opens at once (docs/api.md §4.23). It stands apart from
 * the sheet, whose page comes and goes with every photo that is opened: in the quiet hours the answer
 * holds until they end, whichever page is on screen.
 */
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import type { ReadyToEdit } from '@/api/types'
import { awakeFrom } from '@/lib/quietHours'

export const useReadyStore = defineStore('readyToEdit', () => {
  const count = ref<ReadyToEdit | null>(null)
  /** The roll that `count` is of, and how many shots it had kept then. */
  const of = ref<{ roll: string; kept: number } | null>(null)

  /** A shot was kept or cleared since the last answer. */
  const stale = ref(false)
  /** Until when the answer holds, for the disks sleep. Null when they don't. */
  const holdsUntil = ref<number | null>(null)
  /**
   * What the header says. In the quiet hours the next answer waits for the last of a run of keeps,
   * which can be half an hour away, so an answer from before a save is left out until then. By day
   * it comes within seconds, and the old one stands meanwhile, so that the header keeps still.
   */
  const shown = computed(() => (stale.value && holdsUntil.value !== null ? null : count.value))

  function take(roll: string, kept: number, now: ReadyToEdit | null): void {
    of.value = { roll, kept }
    count.value = now
    stale.value = false
    holdsUntil.value = awakeFrom(now?.waits_until ?? null, Date.now())
  }
  /** Nothing is known of any roll. */
  function forget(): void {
    of.value = null
    count.value = null
    stale.value = false
    holdsUntil.value = null
  }
  return { count, shown, of, stale, holdsUntil, take, forget }
})
