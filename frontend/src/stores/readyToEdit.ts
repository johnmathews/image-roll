/**
 * How many kept photos of the open roll Edit opens at once (docs/api.md §4.23). It stands apart from
 * the sheet, whose page comes and goes with every photo that is opened: in the quiet hours the answer
 * holds until they end, whichever page is on screen.
 */
import { defineStore } from 'pinia'
import { ref } from 'vue'

import type { ReadyToEdit } from '@/api/types'
import { awakeFrom } from '@/lib/quietHours'

export const useReadyStore = defineStore('readyToEdit', () => {
  const count = ref<ReadyToEdit | null>(null)
  /** The roll that `count` is of, and how many shots it had kept then. */
  const of = ref<{ roll: string; kept: number } | null>(null)

  /** Until when the answer holds, for the disks sleep. Null when they don't. */
  const holdsUntil = ref<number | null>(null)

  function take(roll: string, kept: number, now: ReadyToEdit | null): void {
    of.value = { roll, kept }
    count.value = now
    holdsUntil.value = awakeFrom(now?.waits_until ?? null, Date.now())
  }
  /** Nothing is known of any roll. */
  function forget(): void {
    of.value = null
    count.value = null
    holdsUntil.value = null
  }
  /** A shot was kept or cleared since, and the page went before it could ask again. */
  function outdated(): void {
    if (of.value !== null) of.value = { ...of.value, kept: -1 }
  }
  return { count, of, holdsUntil, take, forget, outdated }
})
