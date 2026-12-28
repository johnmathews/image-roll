/**
 * What `drawing.spec.ts` runs inside a page: the app's own code for drawing an edit, and a few
 * steps on top of it. `bundle.ts` makes one script of this file, for no screen of the app has the
 * drawing yet. Only this file runs in the browser, so it alone imports values from `src/`.
 */
import { effectScope, nextTick, shallowRef, watch } from 'vue'

import type { EditDocument } from '@/api/types'
import { type DrawingState, type Material, useDrawing } from '@/composables/drawing'
import { type DrawingLook, photoTones } from '@/lib/drawing'
import { type Engine, type Laid, createEngine } from '@/lib/drawingEngine'
import { DrawingError } from '@/lib/drawingError'
import { type RawPicture, readLut } from '@/lib/drawingFiles'
import { type Frame, NO_SHAPE, type Rect, type Shape, cut, frameOf, put } from '@/lib/shape'
import type { Ends } from '@/lib/tone'

export interface Numbers {
  width: number
  height: number
  /** Red, green and blue of each pixel, 16 bits each. */
  values: number[]
}

export interface Case {
  name: string
  picture: string
  drawn_with: DrawingLook | null
  document: EditDocument
  ends: Ends
  out: number[]
}

export interface Cases {
  pictures: Record<string, Numbers>
  luts: Record<string, { size: number; packed: string }>
  cases: Case[]
}

export const PLAIN: EditDocument = {
  preset: null,
  exposure: 0,
  contrast: 0,
  shadows: 0,
  highlights: 0,
  darkest: null,
  lightest: null,
  points: [],
  black_point: null,
  white_point: null,
  turn: 0,
  straighten: 0,
  vertical: 0,
  horizontal: 0,
  crop: null,
  ratio: 'original',
  ratio_turned: false,
  beyond_camera: false,
}

const whole = ({ width, height }: { width: number; height: number }): Laid => ({
  width,
  height,
  matrix: [1, 0, 0, 0, 1, 0, 0, 0, 1],
})

const rawOf = ({ width, height, values }: Numbers): RawPicture => ({
  width,
  height,
  pixels: Uint16Array.from(values),
})

const lutOf = (packed: string) =>
  readLut(Uint8Array.from(atob(packed), (each) => each.charCodeAt(0)).buffer)

const photoOf = ({ width, height, values }: Numbers): Promise<ImageBitmap> => {
  const pixels = new Uint8ClampedArray(width * height * 4).fill(255)
  values.forEach((value, i) => (pixels[Math.floor(i / 3) * 4 + (i % 3)] = value / 257))
  return createImageBitmap(new ImageData(pixels, width, height))
}

/** What stands on the canvas, from the top left. Only in the task that drew it. */
function onScreen(canvas: HTMLCanvasElement): number[] {
  const gl = canvas.getContext('webgl2')!
  const { width, height } = canvas
  const pixels = new Uint8Array(width * height * 4)
  gl.bindFramebuffer(gl.FRAMEBUFFER, null)
  gl.readPixels(0, 0, width, height, gl.RGBA, gl.UNSIGNED_BYTE, pixels)
  const rows = Array.from({ length: height }, (_, y) =>
    Array.from(pixels.subarray((height - 1 - y) * width * 4, (height - y) * width * 4)),
  )
  return rows.flat()
}

function opened<T>(work: (engine: Engine, canvas: HTMLCanvasElement) => T): T {
  const canvas = document.createElement('canvas')
  const engine = createEngine(canvas)
  const done = work(engine, canvas)
  void Promise.resolve(done).finally(() => engine.dispose())
  return done
}

/** Draws each case at its own size. */
const drawCases = ({ pictures, luts, cases }: Cases) =>
  opened(async (engine, canvas) => {
    for (const [name, { packed }] of Object.entries(luts)) {
      engine.addLut(name, lutOf(packed))
    }
    const drawn: { name: string; ends: Ends; pixels: number[]; small: number[] }[] = []
    for (const { name, picture, drawn_with, document } of cases) {
      const numbers = pictures[picture]!
      engine.setPicture(drawn_with === null ? await photoOf(numbers) : rawOf(numbers))
      const asked = {
        tones: photoTones(document, drawn_with),
        lut: drawn_with?.lut ?? null,
        laid: whole(numbers),
        width: numbers.width,
        height: numbers.height,
      }
      engine.draw(asked)
      const pixels = onScreen(canvas)
      const { ends } = engine.measure(asked.tones, asked.lut)
      drawn.push({ name, ends, pixels, small: [...engine.small(asked).data] })
    }
    return drawn
  })

/** Draws one picture with one edit, laid as asked. */
const drawOne = (
  numbers: Numbers,
  more: Partial<EditDocument>,
  laid: Laid = whole(numbers),
  size: { width: number; height: number } = laid,
  clipping = false,
) =>
  opened((engine, canvas) => {
    engine.setPicture(rawOf(numbers))
    const { width, height } = size
    const tones = photoTones({ ...PLAIN, ...more }, null)
    engine.draw({ tones, lut: null, laid, width, height }, clipping)
    return onScreen(canvas)
  })

/** Draws a file with a shape by the app's own `cut`, and says where each pixel lies in the file. */
const drawShape = (numbers: Numbers, more: Partial<Shape>, frame: Frame, place: Rect) => {
  const laid = cut({ ...NO_SHAPE, ...more }, numbers, frame, place)
  const { width, height, matrix } = laid
  const at = Array.from({ length: width * height }, (_, i) =>
    put(matrix, [(i % width) + 0.5, Math.floor(i / width) + 0.5]),
  )
  return { width, height, at, pixels: drawOne(numbers, {}, laid) }
}

/** Draws the same photo and edit twice in one engine, first without and then with clipping. */
const drawTwice = (numbers: Numbers) =>
  opened((engine, canvas) => {
    engine.setPicture(rawOf(numbers))
    const { width, height } = numbers
    const drawn = { tones: photoTones(PLAIN, null), lut: null, laid: whole(numbers), width, height }
    return [false, true, false].map((clipping) => {
      engine.draw(drawn, clipping)
      return onScreen(canvas)
    })
  })

/** How many textures are left after each of `times` photos, with all that is made of one. */
const textures = (numbers: Numbers, times: number) => {
  const { createTexture, deleteTexture } = WebGL2RenderingContext.prototype
  let live = 0
  WebGL2RenderingContext.prototype.createTexture = function () {
    live += 1
    return createTexture.call(this)
  }
  WebGL2RenderingContext.prototype.deleteTexture = function (made) {
    if (made !== null) live -= 1
    deleteTexture.call(this, made)
  }
  return opened((engine) =>
    Array.from({ length: times }, () => {
      engine.setPicture(rawOf(numbers))
      const tones = photoTones({ ...PLAIN, black_point: 50 }, null)
      const { width, height } = numbers
      const drawn = { tones, lut: null, laid: whole(numbers), width, height }
      engine.draw(drawn)
      engine.small(drawn)
      engine.measure(tones, null)
      return live
    }),
  )
}

/** Adds `count` LUTs, uses the first, adds one more, and says which are left. */
const lutsLeft = (numbers: Numbers, packed: string, count: number) =>
  opened((engine) => {
    engine.setPicture(rawOf(numbers))
    const keys = Array.from({ length: count + 1 }, (_, at) => `lut ${at}`)
    keys.slice(0, -1).forEach((key) => engine.addLut(key, lutOf(packed)))
    engine.measure(photoTones(PLAIN, null), keys[0]!)
    engine.addLut(keys.at(-1)!, lutOf(packed))
    return keys.filter((key) => !engine.hasLut(key))
  })

/**
 * The kinds of error that a drawing of this size and a small picture fail with. With `full` the
 * graphics card has no memory left for either.
 */
const errors = (numbers: Numbers, width: number, height: number, full = false) =>
  opened((engine, canvas) => {
    engine.setPicture(rawOf(numbers))
    const drawn = { tones: photoTones(PLAIN, null), lut: null, laid: whole(numbers), width, height }
    const gl = canvas.getContext('webgl2')!
    if (full) gl.getError = () => gl.OUT_OF_MEMORY
    const kindOf = (work: () => unknown): string => {
      try {
        work()
        return 'none'
      } catch (error) {
        return error instanceof DrawingError ? error.kind : String(error)
      }
    }
    return [kindOf(() => engine.draw(drawn)), kindOf(() => engine.small(drawn))]
  })

/** How often each upload happens while an exposure, a curve and a shape move `times` steps. */
const uploads = (numbers: Numbers, lut: string, times: number) =>
  opened((engine, canvas) => {
    const gl = canvas.getContext('webgl2')!
    const sizes: number[] = []
    engine.setPicture(rawOf(numbers))
    engine.addLut('a', lutOf(lut))
    const { width, height } = numbers
    const draw = (at: number): void =>
      engine.draw({
        tones: photoTones({ ...PLAIN, exposure: at, points: [[100, 100 + at]] }, null),
        lut: 'a',
        laid: { ...whole(numbers), matrix: [1, 0, at / 10, 0, 1, 0, 0, 0, 1] },
        width,
        height,
      })
    draw(0)
    for (const name of ['texImage2D', 'texImage3D', 'texSubImage2D', 'texSubImage3D'] as const) {
      const real = gl[name].bind(gl) as (...all: unknown[]) => void
      Object.assign(gl, {
        [name]: (...all: unknown[]) => {
          const data = all.at(-1)
          sizes.push(ArrayBuffer.isView(data) ? data.byteLength : 0)
          real(...all)
        },
      })
    }
    for (let at = 1; at <= times; at += 1) draw(at)
    return sizes
  })

/** What the engine says it holds: empty, with a picture and a LUT, and after it is given back. */
const holding = (numbers: Numbers, lut: string) => {
  const canvas = document.createElement('canvas')
  const engine = createEngine(canvas)
  const empty = engine.held()
  engine.setPicture(rawOf(numbers))
  engine.addLut('a', lutOf(lut))
  const full = engine.held()
  const gl = canvas.getContext('webgl2')!
  engine.dispose()
  return { empty, full, after: engine.held(), gone: gl.isContextLost(), width: canvas.width }
}

/** A photo on a canvas in the page, as a view has it. The test moves it and reads its states. */
function view(first: Material) {
  const canvas = shallowRef<HTMLCanvasElement | null>(null)
  const material = shallowRef<Material | null>(first)
  const edit = shallowRef<EditDocument>(PLAIN)
  const states: string[] = []
  const scope = effectScope()
  const drawing = scope.run(() =>
    useDrawing(
      () => canvas.value,
      () => material.value,
      (size) => ({ document: edit.value, laid: whole(size), ...size }),
      () => true,
    ),
  )!
  const said = (state: DrawingState): string =>
    state.name === 'failed'
      ? `failed: ${state.error.kind}`
      : state.name === 'partial'
        ? `partial: without the ${state.without} ${state.preset}`
        : state.name === 'loading'
          ? `loading ${state.what}`
          : state.name
  watch(drawing.state, (state) => states.push(said(state)), { immediate: true, flush: 'sync' })
  const renew = (): void => {
    canvas.value?.remove()
    canvas.value = document.body.appendChild(document.createElement('canvas'))
  }
  watch(drawing.canvasKey, renew, { immediate: true })
  return {
    states,
    now: () => said(drawing.state.value),
    edit: (more: Partial<EditDocument>) => (edit.value = { ...PLAIN, ...more }),
    material: (next: Material | null) => (material.value = next),
    retry: () => drawing.retry(),
    tones: () => drawing.tones.value,
    /** Reads the canvas right after the next drawing. */
    pixel: async (x = 0, y = 0): Promise<number[]> => {
      const copy = new OffscreenCanvas(1, 1).getContext('2d')!
      edit.value = { ...edit.value }
      await nextTick()
      await new Promise((next) => requestAnimationFrame(next))
      copy.drawImage(canvas.value!, -x, -y)
      return [...copy.getImageData(0, 0, 1, 1).data]
    },
    /** The one pixel of a small picture, or the kind of error. */
    small: (more: Partial<EditDocument>): Promise<number[] | string> =>
      drawing
        .small({
          document: { ...PLAIN, ...more },
          laid: { width: 2, height: 2, matrix: [1, 0, 0, 0, 1, 0, 0, 0, 1] },
          width: 1,
          height: 1,
        })
        .then(
          ({ data }) => [...data],
          (error: unknown) => (error instanceof DrawingError ? error.kind : String(error)),
        ),
    lose: () => canvas.value!.getContext('webgl2')!.getExtension('WEBGL_lose_context')!,
    canvas: () => canvas.value!,
    leave: () => scope.stop(),
  }
}

const kit = {
  drawCases,
  drawOne,
  drawShape,
  drawTwice,
  frameOf,
  uploads,
  holding,
  textures,
  lutsLeft,
  errors,
  view,
  createEngine,
  photoTones,
  readLut,
  rawOf,
}
export type Kit = typeof kit

declare global {
  interface Window {
    kit: Kit
    photo: ReturnType<typeof view>
  }
}
window.kit = kit
