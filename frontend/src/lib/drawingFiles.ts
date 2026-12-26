/**
 * The two files that the server makes for drawing a RAW: the reduced picture (docs/render.md
 * §10.3) and a preset's LUT (docs/api.md §4.21). Both are plain numbers behind a header of 16
 * bytes. A file that is not whole is refused here, so the engine never draws from one.
 */
import { ABORTED, ApiError, LOGIN_REQUIRED, notifyLoginRequired } from '@/api/client'

import { DrawingError } from './drawingError'

/** 16 bits a channel, red, green and blue, row by row from the top left. */
export interface RawPicture {
  width: number
  height: number
  pixels: Uint16Array<ArrayBuffer>
}

/** `size` nodes a side, three half floats each, red fastest, then green, then blue. */
export interface LutTable {
  size: number
  halves: Uint16Array<ArrayBuffer>
}

const HEADER = 16
const PICTURE = 'imgroll1'
const LUT = 'irl1'
/** The sizes that a LUT can have on the server, and that every WebGL2 takes. */
const LUT_SIZES = { min: 2, max: 256 } as const

/** A picture is 17 MB, which takes a while on a phone at the far end of the house. */
const LIMIT_MS = 60_000

const damaged = (what: string, why: string): DrawingError =>
  new DrawingError('damaged', `The ${what} is damaged: ${why}.`)

function opened(file: ArrayBuffer, name: string, what: string): DataView {
  if (file.byteLength < HEADER) throw damaged(what, `it has only ${file.byteLength} bytes`)
  const start = String.fromCharCode(...new Uint8Array(file, 0, name.length))
  if (start !== name) throw damaged(what, `it doesn't start with "${name}"`)
  return new DataView(file)
}

function checkLength(file: ArrayBuffer, wanted: number, what: string): void {
  if (file.byteLength !== wanted) {
    throw damaged(what, `it has ${file.byteLength} bytes, and its header says ${wanted}`)
  }
}

export function readPicture(file: ArrayBuffer): RawPicture {
  const what = 'picture of the RAW file'
  const view = opened(file, PICTURE, what)
  const [width, height] = [view.getUint32(8, true), view.getUint32(12, true)]
  if (width === 0 || height === 0) throw damaged(what, 'it has no pixels')
  checkLength(file, HEADER + width * height * 6, what)
  return { width, height, pixels: new Uint16Array(file, HEADER) }
}

export function readLut(file: ArrayBuffer): LutTable {
  const what = "preset's colour table"
  const view = opened(file, LUT, what)
  const size = view.getUint32(4, true)
  if (size < LUT_SIZES.min || size > LUT_SIZES.max) {
    throw damaged(what, `it can't have ${size} steps a side`)
  }
  if (view.getUint32(8, true) !== 0 || view.getUint32(12, true) !== 0) {
    throw damaged(what, 'its header holds more than it should')
  }
  checkLength(file, HEADER + size ** 3 * 6, what)
  return { size, halves: new Uint16Array(file, HEADER) }
}

/**
 * The bytes at an address of the API. Every failure is a DrawingError `not_loaded`, with the
 * ApiError as its cause: the API's own error where it gave one.
 */
export async function fetchBytes(url: string, outer?: AbortSignal): Promise<ArrayBuffer> {
  const limit = AbortSignal.timeout(LIMIT_MS)
  const signal = outer === undefined ? limit : AbortSignal.any([outer, limit])
  const failed = (status: number, code: string, message: string, hint?: string): DrawingError =>
    new DrawingError('not_loaded', message, {
      cause: new ApiError(status, code, message, hint ?? null),
    })
  try {
    const response = await fetch(url, { signal })
    if (response.ok) return await response.arrayBuffer()
    const said = await errorOf(response)
    if (response.status === 401 && said?.code === LOGIN_REQUIRED) notifyLoginRequired()
    throw failed(
      response.status,
      said?.code ?? 'bad_response',
      said?.message ?? `GET ${url} answered ${response.status}.`,
      said?.hint,
    )
  } catch (error) {
    if (error instanceof DrawingError) throw error
    if (outer?.aborted) throw failed(0, ABORTED, `GET ${url} was given up by its caller.`)
    if (limit.aborted) {
      const seconds = LIMIT_MS / 1000
      throw failed(0, 'timeout', `The server did not send ${url} within ${seconds} seconds.`)
    }
    throw failed(0, 'unreachable', `The server did not answer GET ${url}.`)
  }
}

async function errorOf(
  response: Response,
): Promise<{ code: string; message: string; hint?: string } | null> {
  try {
    const { error } = (await response.json()) as { error?: Record<string, unknown> }
    if (typeof error?.code !== 'string' || typeof error.message !== 'string') return null
    const hint = typeof error.hint === 'string' ? error.hint : undefined
    return { code: error.code, message: error.message, hint }
  } catch {
    return null
  }
}
