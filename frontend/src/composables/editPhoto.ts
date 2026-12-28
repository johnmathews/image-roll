/**
 * The photo of the Edit view (docs/frontend.md §18.3): which file it is drawn from, how it lies on
 * the stage in and out of crop mode, its tones for the histogram, and it under each preset. The
 * drawing is `composables/drawing.ts`, and the edit is the store's.
 */
import { type ComputedRef, computed, onScopeDispose, ref, shallowRef, watch } from 'vue'

import type { EditDocument } from '@/api/types'
import { lookOf, paintedTones, photoTones } from '@/lib/drawing'
import { type Lying, NO_EDIT, fullSize, hasTones, lying, shapeOf, turnedLying } from '@/lib/edit'
import type { Laid } from '@/lib/drawingEngine'
import { type Histogram, countPainted } from '@/lib/histogram'
import {
  type Rect,
  type Size,
  NO_SHAPE,
  cssMatrix,
  cut,
  isUpright,
  outlineOf,
  shown,
} from '@/lib/shape'
import { WHITE } from '@/lib/tone'
import { useEditStore } from '@/stores/edit'

import { type Material, useDrawing } from './drawing'

/** Where the canvas stands on the stage, in px of the page. */
export interface Placing extends Size {
  /** The box in the middle of the stage: the photo, or in crop mode the whole of what is drawn. */
  box: Size
  /** The canvas's top left in the box, before `transform`. */
  left: number
  top: number
  transform: string | undefined
}

/** Crop mode's overlay: where the crop is in the box, and the size of the frame in px. */
export interface CropPlacing {
  /** The frame's size on the stage, which a drag is a share of. */
  frame: Size
  crop: Rect
}

/** A picture of 256 tones that leaves each where it is. */
const AS_THEY_ARE = Array.from({ length: WHITE + 1 }, (_, tone) => tone)
/** A preset's small picture, in px of the page: the wider of the two panels. */
const SMALL = { width: 118, height: 79 } as const

const fit = (into: Size, aspect: number): Size => {
  const width = Math.max(1, Math.min(into.width, into.height * aspect))
  return { width, height: width / aspect }
}

export function useEditPhoto(
  canvas: () => HTMLCanvasElement | null,
  /** The room for the photo on the stage, in px of the page. */
  room: () => Size,
  shows: {
    original: () => boolean
    clipping: () => boolean
    /** Whether the histogram is on screen. */
    counting: () => boolean
    /** Whether the presets' pictures are on screen. They are drawn then, and only then. */
    presets: () => boolean
  },
) {
  const edit = useEditStore()

  const preview = computed(() => edit.shot?.preview_url ?? null)
  const readyRaw = computed<Material | null>(() => {
    const { raw } = edit
    if (raw?.state !== 'ready' || raw.picture === null || raw.drawing === null) return null
    return { kind: 'raw', url: raw.picture.url, drawing: raw.drawing }
  })
  /** The RAW when the edit asks for it and it is there, else the picture that the camera made. */
  const material = computed<Material | null>(() => {
    if (edit.source === 'raw' && readyRaw.value !== null) return readyRaw.value
    return preview.value === null ? null : { kind: 'photo', url: preview.value }
  })
  const onRaw = computed(() => material.value?.kind === 'raw')

  /**
   * The size of the RAW's picture as it is seen. The server's `frame` and the reduced picture have
   * its proportions, and stand in for a file whose size nobody could read.
   */
  const rawSize = computed<Size | null>(() => {
    const seen = edit.raw?.picture ?? edit.shot?.edit?.frame ?? null
    return fullSize(edit.files.raw, seen) ?? seen
  })

  /** A preview that did not load as a picture either, and the size of one that did. */
  const broken = ref<string | null>(null)
  const loaded = shallowRef<{ url: string; size: Size } | null>(null)

  /** Where the file on show lies in the shot's frame, before the edit's turns. `drawn` is the picture that it is drawn from. */
  function liesWith(drawn: Size | null): Lying | null {
    const { raw, camera } = edit.files
    const placed = edit.raw?.drawing?.place ?? null
    const seen = rawSize.value ?? drawn
    if (edit.source === 'raw') return lying('raw', seen, fullSize(camera, seen), placed)
    return lying(
      'camera',
      raw === null ? null : rawSize.value,
      fullSize(camera, seen) ?? drawn,
      placed,
    )
  }

  /** The edit as the file on show can have it: a saved look waits for the RAW. */
  const drawable = computed<EditDocument>(() => {
    if (shows.original()) return NO_EDIT
    const waits = edit.rawState !== 'none' && !onRaw.value
    return waits ? { ...NO_EDIT, ...shapeOf(edit.document) } : edit.document
  })

  const ratio = ref(1)
  const readRatio = (): void => {
    ratio.value = window.devicePixelRatio || 1
  }
  readRatio()
  window.addEventListener('resize', readRatio)
  onScopeDispose(() => window.removeEventListener('resize', readRatio))

  /**
   * The room that the drawing is made for. It stands still while a drawing has failed: the notice
   * about that takes a part of the stage, a new size draws again, and that would go on for ever.
   */
  const drawingRoom = computed<Size>((before) => {
    if (before !== undefined && drawing.state.value.name === 'failed') return before
    const now = room()
    return before?.width === now.width && before.height === now.height ? before : now
  })

  const whole = computed(() => edit.cropping && !shows.original())

  function place(size: Size): (Placing & { laid: Laid }) | null {
    const lies = liesWith(size)
    const into = drawingRoom.value
    if (lies === null || into.width <= 0 || into.height <= 0) return null
    const shape = shapeOf(drawable.value)
    if (!whole.value) {
      const laid = cut(shape, size, lies.frame, lies.place)
      const box = fit(into, laid.width / laid.height)
      return { ...box, box, left: 0, top: 0, transform: undefined, laid }
    }
    // The canvas has the file after its quarter turns, and CSS does the rest of the shape.
    const seen = turnedLying(lies, shape.turn)
    const { frame, place: file } = seen
    const edges = edgesOf(seen)
    const [across, down] = [edges.right - edges.left, edges.bottom - edges.top]
    const box = fit(into, (across * frame.width) / (down * frame.height))
    const on = { width: box.width / across, height: box.height / down }
    return {
      box,
      width: file.width * on.width,
      height: file.height * on.height,
      left: -edges.left * on.width,
      top: -edges.top * on.height,
      transform: cssMatrix(shape, frame, file, on),
      laid: cut({ ...NO_SHAPE, turn: shape.turn }, size),
    }
  }

  /** What crop mode shows of the frame, as it is seen after the quarter turns: all of the photo. */
  function edgesOf({ frame, place: file }: Lying) {
    const corners = outlineOf(shapeOf(edit.document), frame, file)
    const xs = corners.map(([x]) => x)
    const ys = corners.map(([, y]) => y)
    return {
      left: Math.min(...xs),
      right: Math.max(...xs),
      top: Math.min(...ys),
      bottom: Math.max(...ys),
    }
  }

  const drawing = useDrawing(
    canvas,
    () => material.value,
    (size) => {
      const placed = place(size)
      if (placed === null) return null
      return {
        document: drawable.value,
        laid: placed.laid,
        width: Math.max(1, Math.round(placed.width * ratio.value)),
        height: Math.max(1, Math.round(placed.height * ratio.value)),
        clipping: shows.clipping(),
      }
    },
    shows.counting,
  )

  /** The camera's own picture is on the stage, for the browser can't draw the photo. */
  const standsIn = computed(
    () =>
      drawing.state.value.name === 'failed' &&
      preview.value !== null &&
      preview.value !== broken.value,
  )
  /**
   * The camera's own picture in place of the drawing: while the original is on show and the drawing
   * is of the RAW, and when there is no drawing. It has its own proportions, which the RAW's need
   * not be, and its whole scene, so nothing of the drawing is under it.
   */
  const camera = computed<{ url: string; box: Size } | null>(() => {
    const url = preview.value
    const original = shows.original() && onRaw.value && edit.files.camera !== null
    if (url === null || !(standsIn.value || original)) return null
    const into = room()
    const seen = loaded.value?.url === url ? loaded.value.size : null
    const size = seen ?? fullSize(edit.files.camera, rawSize.value) ?? rawSize.value
    return { url, box: size === null ? into : fit(into, size.width / size.height) }
  })
  const cameraLoaded = (url: string, size: Size): void => void (loaded.value = { url, size })
  const cameraFailed = (url: string): void => void (broken.value = url)

  const placing: ComputedRef<Placing | null> = computed(() =>
    drawing.size.value === null ? null : place(drawing.size.value),
  )
  const lies = computed(() => liesWith(drawing.size.value))
  const cropPlacing = computed<CropPlacing | null>(() => {
    if (!whole.value || placing.value === null || lies.value === null) return null
    const seen = turnedLying(lies.value, edit.document.turn)
    const { frame, place: file } = seen
    const { left, right, top, bottom } = edgesOf(seen)
    const [across, down] = [right - left, bottom - top]
    const kept = shown(shapeOf(edit.document), frame, file)
    return {
      frame: { width: placing.value.box.width / across, height: placing.value.box.height / down },
      crop: {
        left: (kept.left - left) / across,
        top: (kept.top - top) / down,
        width: kept.width / across,
        height: kept.height / down,
      },
    }
  })

  /** The file's own pixels, for the size in words. Null when nobody knows them. */
  const full = computed(() => {
    const seen = drawing.size.value ?? rawSize.value
    if (edit.source === 'camera') return fullSize(edit.files.camera, seen)
    return fullSize(edit.files.raw, seen)
  })

  // ---- The histogram --------------------------------------------------------------------------

  const before = computed<Histogram | null>(() =>
    drawing.tones.value === null ? null : countPainted([drawing.tones.value], () => AS_THEY_ARE),
  )
  const after = computed<Histogram | null>(() => {
    const counted = drawing.tones.value
    const from = material.value
    if (counted === null || from === null) return null
    const look = from.kind === 'raw' ? lookOf(from.drawing, drawable.value.preset) : null
    if (look === undefined) return null
    const tones = photoTones(drawable.value, look)
    return countPainted([counted], (ends) => paintedTones(tones, ends))
  })

  // ---- The photo under each preset ------------------------------------------------------------

  /** A canvas that is on no page: the pictures are drawn on it beside the photo's own. */
  const aside = shallowRef<HTMLCanvasElement | null>(null)
  const small = useDrawing(
    () => aside.value,
    () => readyRaw.value,
    () => null,
  )
  watch(
    () => shows.presets() && readyRaw.value !== null,
    (needed) => {
      if (needed) aside.value ??= document.createElement('canvas')
    },
    { immediate: true },
  )

  /** "No preset" on the camera's own picture has nothing to draw: it is that picture. */
  const plain = computed(() =>
    edit.files.camera !== null && !hasTones(edit.document)
      ? (edit.shot?.thumb_url ?? preview.value)
      : null,
  )
  const drawnSmall = shallowRef<ReadonlyMap<string | null, ImageData>>(new Map())
  const pictures = computed<ReadonlyMap<string | null, ImageData | string>>(() => {
    if (!edit.tonesWork) return new Map()
    const all = new Map<string | null, ImageData | string>(drawnSmall.value)
    if (plain.value !== null) all.set(null, plain.value)
    return all
  })
  const presets = computed<(string | null)[]>(() => [null, ...(edit.shot?.edit?.presets ?? [])])

  let round = 0
  /** What the pictures were last drawn with, so that a look at another tab draws none again. */
  let drawnWith = ''
  /** Draws them one after another, and stops when the photo or its light is another one. */
  async function drawSmall(exposure: number, contrast: number, turn: number): Promise<void> {
    round += 1
    const mine = round
    const size = small.size.value
    const lies =
      size === null
        ? null
        : lying('raw', size, fullSize(edit.files.camera, size), edit.raw?.drawing?.place ?? null)
    if (size === null || lies === null) return
    const upright = isUpright(turnedLying(lies, turn).frame, turn)
    const shape = { ...NO_SHAPE, turn, ratio: '3:2', ratio_turned: upright } as const
    const laid = cut(shape, size, lies.frame, lies.place)
    for (const preset of presets.value) {
      if (preset === null && plain.value !== null) continue
      try {
        const picture = await small.small({
          document: { ...NO_EDIT, preset, exposure, contrast },
          laid,
          width: Math.round(SMALL.width * ratio.value),
          height: Math.round(SMALL.height * ratio.value),
        })
        if (mine !== round) return
        drawnSmall.value = new Map(drawnSmall.value).set(preset, picture)
      } catch {
        // Its place stays empty, and the name still chooses it.
        if (mine !== round) return
      }
    }
  }
  watch(
    [
      () => small.size.value,
      () => (shows.presets() ? edit.document.exposure : null),
      () => (shows.presets() ? edit.document.contrast : null),
      () => plain.value === null,
      () => edit.document.turn,
    ],
    ([size, exposure, contrast, withPlain, turn]) => {
      if (size === null || exposure === null || contrast === null) return
      const now = [exposure, contrast, withPlain, turn].join()
      if (now === drawnWith) return
      drawnWith = now
      void drawSmall(exposure, contrast, turn)
    },
  )
  watch(
    () => edit.id,
    () => {
      round += 1
      drawnWith = ''
      drawnSmall.value = new Map()
    },
  )

  /**
   * Once more, for a drawing that failed. A LUT that was replaced has another address, and a preset
   * may be gone: the server's answer about the RAW has what holds now.
   */
  function retry(): void {
    const now = drawing.state.value
    const file = now.name === 'failed' && ['not_loaded', 'preset_gone'].includes(now.error.kind)
    broken.value = null
    if (file && onRaw.value) void edit.askForRaw().then(drawing.retry)
    else drawing.retry()
  }

  return {
    preview,
    onRaw,
    state: drawing.state,
    canvasKey: drawing.canvasKey,
    retry,
    standsIn,
    camera,
    cameraLoaded,
    cameraFailed,
    placing,
    lies,
    cropPlacing,
    full,
    before,
    after,
    pictures,
    presets,
  }
}
