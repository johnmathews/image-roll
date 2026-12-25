/**
 * The histograms behind a preset's curve: before its look and after it, of all its photos or of
 * the one that is open. The pictures are the reduced ones of the view of all photos, so the
 * server makes nothing for this. They are read only while the graph is on screen.
 */
import { type ComputedRef, computed, shallowReactive, watch } from 'vue'

import type { PresetLook } from '@/api/types'
import { type Histogram, type Pixels, count } from '@/lib/histogram'
import { pictureUrl } from '@/lib/presets'

/** The width a picture is read at. */
const WIDE = 96

/** Reads one picture's pixels, small. Null when it does not load, or a browser gives no pixels. */
async function read(url: string): Promise<Pixels | null> {
  try {
    const picture = new Image()
    picture.src = url
    await picture.decode()
    const canvas = document.createElement('canvas')
    canvas.width = WIDE
    canvas.height = Math.max(
      1,
      Math.round((WIDE * picture.naturalHeight) / Math.max(1, picture.naturalWidth)),
    )
    const context = canvas.getContext('2d', { willReadFrequently: true })
    if (context === null) return null
    // Every pixel is one of the picture's own. A mean of several would hide a clipped one.
    context.imageSmoothingEnabled = false
    context.drawImage(picture, 0, 0, canvas.width, canvas.height)
    return context.getImageData(0, 0, canvas.width, canvas.height).data
  } catch {
    return null
  }
}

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
  const pictures = shallowReactive(new Map<string, Pixels | null>())
  const asked = new Set<string>()
  watch(
    keys,
    (wanted) => {
      for (const key of wanted) {
        if (asked.has(key)) continue
        asked.add(key)
        void read(pictureUrl(key, 'ours-reduced')).then((pixels) => pictures.set(key, pixels))
      }
    },
    { immediate: true },
  )
  const ready = computed(() =>
    keys().flatMap((key) => {
      const pixels = pictures.get(key)
      return pixels ? [pixels] : []
    }),
  )
  const none = computed(() => ready.value.length === 0)
  return {
    before: computed(() => (none.value ? null : count(ready.value, null))),
    after: computed(() => (none.value ? null : count(ready.value, look()))),
    missing: computed(() => keys().filter((key) => pictures.get(key) === null).length),
  }
}
