/**
 * The tones of the presets' photos, read in the browser from the reduced pictures that the view of
 * all photos shows anyway: the server makes nothing for this. Each is read once and kept while the
 * app is open, for the key of a result stands for one picture for good.
 */
import { defineStore } from 'pinia'
import { shallowReactive } from 'vue'

import { type PictureTones, read } from '@/lib/pictureTones'
import { pictureUrl } from '@/lib/presets'
import type { Ends } from '@/lib/tone'

/** Reads one picture. Null when it does not load, or a browser gives no pixels. */
async function tonesOf(key: string): Promise<PictureTones | null> {
  try {
    const picture = new Image()
    picture.src = pictureUrl(key, 'ours-reduced')
    await picture.decode()
    const canvas = document.createElement('canvas')
    canvas.width = picture.naturalWidth
    canvas.height = picture.naturalHeight
    const context = canvas.getContext('2d', { willReadFrequently: true })
    if (context === null) return null
    context.drawImage(picture, 0, 0)
    const { data, width } = context.getImageData(0, 0, canvas.width, canvas.height)
    return data.length === 0 ? null : read(data, width)
  } catch {
    return null
  }
}

export const usePictureTonesStore = defineStore('pictureTones', () => {
  /** By the key of a result. Null when its picture could not be read. */
  const found = shallowReactive(new Map<string, PictureTones | null>())
  const asked = new Set<string>()

  /** Reads what is not read yet. One that failed gets another try. */
  function ask(keys: readonly string[]): void {
    for (const key of keys) {
      if (asked.has(key) || found.get(key)) continue
      asked.add(key)
      void tonesOf(key).then((tones) => {
        found.set(key, tones)
        asked.delete(key)
      })
    }
  }

  /** Undefined while a picture is not read, and null when it could not be. */
  const of = (key: string): PictureTones | null | undefined => found.get(key)
  /** Where the tones of a photo end, or null while nothing is known of them. */
  const endsOf = (key: string | undefined): Ends | null =>
    (key === undefined ? null : found.get(key)?.ends) ?? null

  return { ask, of, endsOf }
})
