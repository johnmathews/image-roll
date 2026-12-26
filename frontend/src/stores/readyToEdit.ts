/**
 * How many kept photos of the open roll Edit opens at once (docs/api.md §4.23). It stands apart from
 * the sheet, whose page comes and goes with every photo that is opened: in the quiet hours the answer
 * holds until they end, whichever page is on screen.
 */
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import type { ReadyToEdit } from '@/api/types'
import { awakeFrom } from '@/lib/quietHours'
import { useSheetStore } from '@/stores/sheet'

export const useReadyStore = defineStore('readyToEdit', () => {
  const sheet = useSheetStore()
  const count = ref<ReadyToEdit | null>(null)
  /** The roll that `count` is of, and which shots it had kept as the question was asked. */
  const of = ref<{ roll: string; kept: string } | null>(null)

  /** The server holds other shots as kept than when it was asked, whichever page or tab did it. */
  const stale = computed(() => of.value !== null && of.value.kept !== sheet.keptShots)
  /** Until when the answer holds, for the disks sleep. Null when they don't, once `sleeps` saw it. */
  const holdsUntil = ref<number | null>(null)
  /**
   * What the header says. In the quiet hours the next answer waits for the last of a run of keeps,
   * which can be half an hour away, so an answer from before a save is left out until then. By day
   * it comes within seconds, and the old one stands meanwhile, so that the header keeps still.
   * Nothing works this out again because time passes: `sleeps` ends the quiet hours.
   */
  const shown = computed(() => (stale.value && holdsUntil.value !== null ? null : count.value))

  /** Whether the disks still sleep, as far as the last answer said. Ends the quiet hours in time. */
  function sleeps(): boolean {
    if (holdsUntil.value !== null && holdsUntil.value <= Date.now()) holdsUntil.value = null
    return holdsUntil.value !== null
  }
  /** Takes an answer. Null, also for a question that failed, says nothing about the quiet hours. */
  function take(roll: string, kept: string, now: ReadyToEdit | null): void {
    of.value = { roll, kept }
    count.value = now
    if (now !== null) holdsUntil.value = awakeFrom(now.waits_until, Date.now())
  }
  /** Nothing is known of any roll. */
  function forget(): void {
    of.value = null
    count.value = null
    holdsUntil.value = null
  }
  return { count, shown, of, stale, holdsUntil, sleeps, take, forget }
})
