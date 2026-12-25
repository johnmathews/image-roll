/** Has the tones of these photos read, by the keys of their results, whenever others come. */
import { watch } from 'vue'

import type { PresetPhoto } from '@/api/types'
import { usePictureTonesStore } from '@/stores/pictureTones'

/** The keys of the photos that have a picture. */
export const keysOf = (photos: readonly PresetPhoto[]): string[] =>
  photos.flatMap((photo) => (photo.result === null ? [] : [photo.result.key]))

export function usePictureTones(keys: () => readonly string[]): void {
  const store = usePictureTonesStore()
  // By what they are and not by the list: a running check brings a new one every 5 seconds.
  watch(
    () => keys().join(' '),
    () => store.ask(keys()),
    { immediate: true },
  )
}
