/**
 * The histograms behind a preset's curve: before its look and after it, of all its photos or of
 * the one that is open. The pictures are read only while the graph is on screen.
 */
import { type ComputedRef, computed } from 'vue'

import type { PresetLook } from '@/api/types'
import { usePictureTones } from '@/composables/pictureTones'
import { type Histogram, count } from '@/lib/histogram'
import { usePictureTonesStore } from '@/stores/pictureTones'

export function useHistogram(
  /** The keys of the results whose pictures count, and none while no graph is on screen. */
  keys: () => readonly string[],
  look: () => PresetLook,
): {
  before: ComputedRef<Histogram | null>
  after: ComputedRef<Histogram | null>
  /** How many of the pictures could not be read. */
  missing: ComputedRef<number>
} {
  const store = usePictureTonesStore()
  usePictureTones(keys)
  const ready = computed(() => keys().flatMap((key) => store.of(key) ?? []))
  const none = computed(() => ready.value.length === 0)
  return {
    before: computed(() => (none.value ? null : count(ready.value))),
    after: computed(() => (none.value ? null : count(ready.value, look()))),
    missing: computed(() => keys().filter((key) => store.of(key) === null).length),
  }
}
