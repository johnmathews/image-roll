/**
 * The drawing of one photo on one canvas, for a view: it brings the files, draws when the edit
 * changes, and says in `state` what is going on (docs/frontend.md §17). The view shows the canvas
 * in the states `ready` and `partial`, and also in `loading` when it says that a preset is on its
 * way: until then the canvas still has the picture from before.
 */
import { type Ref, type ShallowRef, onScopeDispose, ref, shallowRef, watch } from 'vue'

import type { EditDocument } from '@/api/types'
import { type Drawing, type DrawingLook, lookOf, photoTones } from '@/lib/drawing'
import { type Drawn, type Engine, type Laid, createEngine } from '@/lib/drawingEngine'
import { DrawingError } from '@/lib/drawingError'
import { fetchBytes, readLut, readPicture } from '@/lib/drawingFiles'
import type { PictureTones } from '@/lib/pictureTones'

/** What an edit is drawn from: the RAW's reduced picture, or the preview of a JPG or HEIC. */
export type Material =
  { kind: 'raw'; url: string; drawing: Drawing } | { kind: 'photo'; url: string }

export interface Wanted {
  document: EditDocument
  laid: Laid
  /** The size on screen in pixels of the device. */
  width: number
  height: number
  clipping?: boolean
}

export interface Size {
  width: number
  height: number
}

export type DrawingState =
  /** There is no photo or no canvas yet. */
  | { name: 'empty' }
  | { name: 'loading'; what: 'photo' | 'preset' }
  | { name: 'ready' }
  /** The canvas shows the JPG with all of the edit but its preset, which only a RAW can have. */
  | { name: 'partial'; without: 'preset'; preset: string }
  /** The graphics card was taken away, and the browser is getting it back. */
  | { name: 'restoring' }
  | { name: 'failed'; error: DrawingError }

/** How long the browser gets to give a lost context back. */
const RESTORE_MS = 5_000
/** How long an edit stands still before its tones are counted for the histogram. */
const SETTLED_MS = 120

const stoppedError = (): DrawingError =>
  new DrawingError('stopped', 'The photo went before its small picture was made.')

/**
 * The pixels of a JPG in sRGB, as the page shows them. A 2D canvas minds the colour profile in every
 * browser. An upload straight from the file does not in WebKit.
 */
async function decoded(file: ArrayBuffer): Promise<ImageBitmap> {
  const photo = await createImageBitmap(new Blob([file])).catch(() => {
    throw new DrawingError('damaged', 'The browser can not read the photo.')
  })
  const canvas = document.createElement('canvas')
  canvas.width = photo.width
  canvas.height = photo.height
  try {
    const on = canvas.getContext('2d')
    if (!on) throw new DrawingError('no_memory', 'The browser has no room to read the photo.')
    on.drawImage(photo, 0, 0)
    return await createImageBitmap(canvas)
  } finally {
    photo.close()
    // Safari on a phone counts the pixels of every canvas, also of one that nobody has any more.
    canvas.width = canvas.height = 0
  }
}

const presetGone = (preset: string | null): DrawingError =>
  new DrawingError('preset_gone', `The photo can't have the preset "${preset}".`)

const asDrawingError = (error: unknown): DrawingError => {
  if (error instanceof DrawingError) return error
  const message = error instanceof Error ? error.message : String(error)
  return new DrawingError('unexpected', message, { cause: error })
}

export function useDrawing(
  canvas: () => HTMLCanvasElement | null,
  material: () => Material | null,
  /** What to show, for a picture of this size. */
  wanted: (size: Size) => Wanted | null,
  /** Whether a histogram is on screen, so that `tones` is worth its time. */
  counting: () => boolean = () => false,
): {
  state: ShallowRef<DrawingState>
  /** The size of the picture that is drawn from. Null until it is there. */
  size: ShallowRef<Size | null>
  /** The tones after the LUT, before the look (`paintedTones` in `lib/drawing.ts` has the rest). */
  tones: ShallowRef<PictureTones | null>
  /** The canvas's `key`. It changes when only a new canvas can help. */
  canvasKey: Ref<number>
  retry: () => void
  /**
   * The photo of this moment with another edit, small, once that photo is there. One is made at a
   * time, between two frames. It fails with `stopped` when the photo or the graphics card goes first.
   */
  small: (asked: Omit<Wanted, 'clipping'>) => Promise<ImageData>
} {
  const state = shallowRef<DrawingState>({ name: 'empty' })
  const size = shallowRef<Size | null>(null)
  const tones = shallowRef<PictureTones | null>(null)
  const canvasKey = ref(0)

  let engine: Engine | null = null
  let latest: Wanted | null = null
  let frame = 0
  /** False while the browser has taken the graphics card away, or why there is none. */
  let card: boolean | DrawingError = true
  let restoring: ReturnType<typeof setTimeout> | undefined
  let settling: ReturnType<typeof setTimeout> | undefined
  /** The photo that is on the graphics card or on its way there. */
  let photo = newPhoto(null)
  let queue: Promise<unknown> = Promise.resolve()

  interface Loading {
    url: string | null
    /** Ends what is on its way when the photo, the canvas or the page goes. */
    going: AbortController
    /** Fulfilled once the photo is on the graphics card. */
    there: Promise<void>
    /** The LUTs that are on their way. */
    coming: Map<string, Promise<void>>
  }
  function newPhoto(url: string | null): Loading {
    const there = Promise.reject<void>(stoppedError())
    there.catch(() => {})
    return { url, going: new AbortController(), there, coming: new Map() }
  }

  const fail = (error: unknown): void => {
    state.value = { name: 'failed', error: asDrawingError(error) }
  }

  function stop(): void {
    photo.going.abort()
    photo = newPhoto(null)
    cancelAnimationFrame(frame)
    frame = 0
    clearTimeout(settling)
    size.value = null
    tones.value = null
  }

  function load(): void {
    stop()
    const from = material()
    if (from === null) {
      state.value = { name: 'empty' }
      return
    }
    photo = newPhoto(from.url)
    if (card !== true) {
      // The files come once the graphics card is back.
      if (card === false) state.value = { name: 'restoring' }
      else fail(card)
      return
    }
    if (engine === null) {
      state.value = { name: 'empty' }
      return
    }
    state.value = { name: 'loading', what: 'photo' }
    const { signal } = photo.going
    photo.there = bringPhoto(from, engine, signal)
    photo.there.catch((error: unknown) => {
      if (!signal.aborted) stopped(error)
    })
  }

  async function bringPhoto(from: Material, on: Engine, signal: AbortSignal): Promise<void> {
    const file = await fetchBytes(from.url, signal)
    if (signal.aborted) throw stoppedError()
    if (from.kind === 'raw') {
      const picture = readPicture(file)
      on.setPicture(picture)
      size.value = { width: picture.width, height: picture.height }
      return
    }
    const bitmap = await decoded(file)
    try {
      if (signal.aborted) throw stoppedError()
      on.setPicture(bitmap)
      size.value = { width: bitmap.width, height: bitmap.height }
    } finally {
      bitmap.close()
    }
  }

  /** The numbers and the LUT of an edit of a photo. A preset that a RAW can't have is an error. */
  function made(document: EditDocument, from: Material | null): Pick<Drawn, 'tones' | 'lut'> {
    let look: DrawingLook | null = null
    if (from?.kind === 'raw') {
      const found = lookOf(from.drawing, document.preset)
      if (found === undefined) throw presetGone(document.preset)
      look = found
    }
    return { tones: photoTones(document, look), lut: look?.lut ?? null }
  }

  /** Brings a LUT once, however many wait for it. One that failed is asked for again next time. */
  function bring(url: string): Promise<void> {
    if (engine?.hasLut(url)) return Promise.resolve()
    const { coming, going } = photo
    const known = coming.get(url)
    if (known !== undefined) return known
    const loaded = fetchBytes(url, going.signal).then((file) => {
      const lut = readLut(file)
      if (!going.signal.aborted) engine?.addLut(url, lut)
    })
    coming.set(url, loaded)
    const done = (): boolean => coming.delete(url)
    loaded.then(done, done)
    return loaded
  }

  function schedule(): void {
    if (frame === 0) frame = requestAnimationFrame(draw)
  }

  function draw(): void {
    frame = 0
    if (engine === null || latest === null || size.value === null) return
    const { document, clipping, ...where } = latest
    const from = material()
    try {
      const { tones: numbers, lut } = made(document, from)
      if (lut !== null && !engine.hasLut(lut)) {
        const { signal } = photo.going
        state.value = { name: 'loading', what: 'preset' }
        bring(lut).then(schedule, (error: unknown) => {
          // Another preset may have been picked meanwhile, and that one is fine.
          if (!signal.aborted && isWanted(lut)) stopped(error)
        })
        return
      }
      engine.draw({ ...where, tones: numbers, lut }, clipping)
      drew(from?.kind === 'photo' ? document.preset : null)
      clearTimeout(settling)
      if (counting()) settling = setTimeout(() => count(numbers, lut), SETTLED_MS)
    } catch (error) {
      stopped(error)
    }
  }

  /** Says what the canvas shows, and only when that is something new. */
  function drew(missing: string | null): void {
    const now = state.value
    if (missing === null) {
      if (now.name !== 'ready') state.value = { name: 'ready' }
    } else if (now.name !== 'partial' || now.preset !== missing) {
      state.value = { name: 'partial', without: 'preset', preset: missing }
    }
  }

  const isWanted = (lut: string): boolean => {
    try {
      return latest !== null && made(latest.document, material()).lut === lut
    } catch {
      return false
    }
  }

  /** The context can go in the middle of a drawing, before its event comes. */
  function stopped(error: unknown): void {
    if (asDrawingError(error).kind === 'lost') lost()
    else fail(error)
  }

  function count(numbers: Drawn['tones'], lut: string | null): void {
    try {
      if (engine !== null) tones.value = engine.measure(numbers, lut)
    } catch (error) {
      stopped(error)
    }
  }

  function lost(): void {
    if (card !== true) return
    stop()
    card = false
    state.value = { name: 'restoring' }
    restoring = setTimeout(() => {
      card = new DrawingError('lost', 'The browser did not give the graphics card back.')
      load()
    }, RESTORE_MS)
  }

  function open(on: HTMLCanvasElement | null): void {
    stop()
    clearTimeout(restoring)
    card = true
    engine?.dispose()
    engine = null
    if (on === null) {
      state.value = { name: 'empty' }
      return
    }
    try {
      engine = createEngine(on, {
        onLost: lost,
        onRestored: (error) => {
          clearTimeout(restoring)
          card = error ?? true
          load()
        },
      })
    } catch (error) {
      card = asDrawingError(error)
      fail(card)
      return
    }
    load()
  }

  function retry(): void {
    if (state.value.name !== 'failed') return
    const { kind } = state.value.error
    if (kind === 'lost' || kind === 'no_webgl') canvasKey.value += 1
    else if (size.value === null || kind === 'no_memory') load()
    else schedule()
  }

  /** What is asked for is of `from`, whatever photo is there by the time it is its turn. */
  async function one(
    { document, ...where }: Omit<Wanted, 'clipping'>,
    from: Material | null,
    { going: { signal }, there }: Loading,
  ): Promise<ImageData> {
    const check = (): void => {
      if (signal.aborted) throw stoppedError()
    }
    try {
      await there
      check()
      // A picture without its preset would pass for one with it.
      if (from?.kind === 'photo' && document.preset !== null) throw presetGone(document.preset)
      const { tones: numbers, lut } = made(document, from)
      if (lut !== null) await bring(lut)
      check()
      await new Promise((next) => requestAnimationFrame(next))
      check()
      return engine!.small({ ...where, tones: numbers, lut })
    } catch (error) {
      check()
      throw error
    }
  }
  function small(asked: Omit<Wanted, 'clipping'>): Promise<ImageData> {
    const from = material()
    // The watcher below comes only after the task that changed the photo and asks for this.
    if (from !== null && from.url !== photo.url) load()
    const of = photo
    const next = queue.then(() => one(asked, from, of))
    queue = next.catch(() => {})
    return next
  }

  watch(canvas, open, { immediate: true, flush: 'post' })
  // By its address and not by the object: an answer to a poll brings a new one.
  watch(
    () => material()?.url ?? null,
    (url) => {
      if (url !== photo.url) load()
    },
  )
  watch(
    () => (size.value === null ? null : wanted(size.value)),
    (now) => {
      latest = now
      schedule()
    },
    { deep: true },
  )
  watch([material, counting], schedule)
  onScopeDispose(() => {
    stop()
    clearTimeout(restoring)
    engine?.dispose()
    engine = null
  })

  return { state, size, tones, canvasKey, retry, small }
}
