// The numbers that an edit gives to its drawing (lib/drawing.ts), and the files that the drawing is
// made from (lib/drawingFiles.ts). The drawing itself needs a real browser: e2e/drawing.spec.ts.
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, onLoginRequired } from '@/api/client'
import type { EditDocument, PresetLook } from '@/api/types'
import { type Drawing, lookOf, paintedTones, photoTones } from '@/lib/drawing'
import { DrawingError } from '@/lib/drawingError'
import { fetchBytes, readLut, readPicture } from '@/lib/drawingFiles'
import { countPainted } from '@/lib/histogram'
import { read, toneCounter } from '@/lib/pictureTones'
import { NO_LOOK, WHITE, lay, painted, table } from '@/lib/tone'

const PLAIN: EditDocument = {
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
const edit = (more: Partial<EditDocument>): EditDocument => ({ ...PLAIN, ...more })
const LOOK: PresetLook = {
  shadows: 70,
  midtone_contrast: 35,
  highlights: -80,
  darkest: 30,
  lightest: null,
  points: [[96, 120]],
  black_point: 40,
  white_point: 15,
}
const from = { lut: null, stops: -0.2, contrast: 0.9, look: LOOK }

describe('what an edit makes of its preset', () => {
  it('changes nothing on a JPG without an edit', () => {
    const tones = photoTones(PLAIN, null)
    expect(tones).toMatchObject({ stops: 0, contrast: 1, black_point: 0, white_point: 0 })
    // The sliders' values have four places (ADR-0041), so each is within half of the last one.
    const off = tones.table.map((value, at) => Math.abs(value - at / 256))
    expect(Math.max(...off)).toBeLessThanOrEqual(0.00005 + 1e-12)
  })

  it('has one change of exposure and contrast, with the photo’s own in it', () => {
    const tones = photoTones(edit({ exposure: 13, contrast: 50 }), from)
    expect(tones.stops).toBeCloseTo(1.1)
    expect(tones.contrast).toBeCloseTo(0.9 * Math.SQRT2)
    expect(photoTones(edit({ contrast: -100 }), from).contrast).toBeCloseTo(0.45)
  })

  it('adds shadows and highlights to the preset’s, up to 100', () => {
    const { table: values } = photoTones(edit({ shadows: 60, highlights: -50 }), from)
    expect(values).toEqual(table({ ...LOOK, shadows: 100, highlights: -100 }))
  })

  it('takes the photo’s black and white points where it has them, and a 0 is one', () => {
    expect(photoTones(PLAIN, from)).toMatchObject({ black_point: 40, white_point: 15 })
    const own = photoTones(edit({ black_point: 0, white_point: 80 }), from)
    expect(own).toMatchObject({ black_point: 0, white_point: 80 })
  })

  it('lays the photo’s curve on the preset’s, so a faded black stays', () => {
    const { table: values } = photoTones(edit({ points: [[128, 160]] }), from)
    expect(values[0]! * WHITE).toBeCloseTo(30)
    expect(values).not.toEqual(table(LOOK))
  })

  it('gives one tone where the preset has only one, whatever curve comes on it', () => {
    const one = table({ ...NO_LOOK, darkest: 90, lightest: 90 })
    const values = lay(one, { darkest: null, lightest: null, points: [[96, 140]] })
    expect(new Set(values.map((value) => Math.round(value * WHITE)))).toEqual(new Set([90]))
  })

  it('paints whole tones as a preset’s own picture has them', () => {
    const ends = { dark: 20, light: 230 }
    expect(paintedTones(photoTones(PLAIN, from), ends)).toEqual(painted(LOOK, ends))
  })

  it('finds the preset’s entry, and none for one that is gone', () => {
    const looks = [{ preset: null, ...from }]
    const drawing: Drawing = {
      tones: { light: -1, spread: 2 },
      looks,
      place: null,
      looks_problem: null,
      place_reason: { code: 'no_match', message: 'x' },
    }
    expect(lookOf(drawing, null)).toBe(looks[0])
    expect(lookOf(drawing, 'Warm evening')).toBeUndefined()
  })
})

describe('the count of tones', () => {
  const pixels = Uint8ClampedArray.from({ length: 200 * 9 * 4 }, (_, i) => (i * 37) % 256)

  it('is the same in strips as in one piece', () => {
    const counter = toneCounter(200)
    counter.add(pixels.subarray(0, 200 * 4 * 4))
    counter.add(pixels.subarray(200 * 4 * 4))
    expect(counter.done()).toEqual(read(pixels, 200))
  })

  it('takes a brightness that was worked out before', () => {
    const counter = toneCounter(1)
    counter.add(Uint8Array.from([10, 10, 10, 77]), true)
    expect(counter.done().ends).toEqual({ dark: 77, light: 77 })
  })

  it('counts with any paint', () => {
    const one = read(Uint8ClampedArray.from([10, 10, 10, 255, 200, 200, 200, 255]), 2)
    const found = countPainted([one], () => Array.from({ length: 256 }, (_, t) => (t < 50 ? 0 : t)))
    expect(found).toMatchObject({ all: 2, black: 1, white: 0 })
  })
})

const bytes = (name: string, numbers: number[], length: number): ArrayBuffer => {
  const file = new ArrayBuffer(length)
  new Uint8Array(file).set([...name].map((each) => each.charCodeAt(0)))
  const view = new DataView(file)
  numbers.forEach((number, i) => view.setUint32(name.length + i * 4, number, true))
  return file
}
const kindOf = (work: () => unknown): string => {
  try {
    work()
  } catch (error) {
    return error instanceof DrawingError ? `${error.kind}: ${error.message}` : String(error)
  }
  return 'fine'
}

describe('the files', () => {
  it('reads a picture', () => {
    const file = bytes('imgroll1', [3, 2], 16 + 36)
    new DataView(file).setUint16(16 + 34, 0x1234, true)
    const { width, height, pixels } = readPicture(file)
    expect([width, height, pixels.length, pixels.at(-1)]).toEqual([3, 2, 18, 0x1234])
  })

  it('reads a LUT', () => {
    const { size, halves } = readLut(bytes('irl1', [2, 0, 0], 16 + 48))
    expect([size, halves.length]).toEqual([2, 24])
  })

  it.each([
    ['nothing', new ArrayBuffer(0)],
    ['another file', bytes('irl1', [2, 0, 0], 64)],
    ['one cut short', bytes('imgroll1', [3, 2], 16 + 35)],
    ['one too long', bytes('imgroll1', [3, 2], 16 + 37)],
    ['one of no pixels', bytes('imgroll1', [0, 2], 16)],
  ])('refuses %s as a picture', (_, file) => {
    expect(kindOf(() => readPicture(file))).toMatch(/^damaged: The picture of the RAW file is/)
  })

  it.each([
    ['a picture', bytes('imgroll1', [2, 2], 40)],
    ['one of size 1', bytes('irl1', [1, 0, 0], 22)],
    ['one of a size that no table has', bytes('irl1', [0xffffffff, 0, 0], 64)],
    ['one with more in its header', bytes('irl1', [2, 0, 1], 64)],
    ['one cut short', bytes('irl1', [2, 0, 0], 63)],
  ])('refuses %s as a LUT', (_, file) => {
    expect(kindOf(() => readLut(file))).toMatch(/^damaged: The preset's colour table is/)
  })
})

describe('fetching a file', () => {
  afterEach(() => vi.unstubAllGlobals())
  const answer = (fetcher: typeof fetch): void => void vi.stubGlobal('fetch', fetcher)
  const failure = async (signal?: AbortSignal): Promise<ApiError> => {
    const error: unknown = await fetchBytes('/x', signal).catch((each: unknown) => each)
    expect(error).toMatchObject({ kind: 'not_loaded' })
    const { cause } = error as DrawingError
    expect(cause).toBeInstanceOf(ApiError)
    return cause as ApiError
  }
  const refusal = (status: number, code: string): Response =>
    Response.json({ error: { code, message: 'Not ready.', hint: 'Wait.' } }, { status })

  it('gives the bytes', async () => {
    answer(async () => new Response(new Uint8Array([1, 2, 3])))
    expect((await fetchBytes('/x')).byteLength).toBe(3)
  })

  it('has the server’s own words for a refusal', async () => {
    answer(async () => refusal(404, 'raw_not_ready'))
    expect(await failure()).toMatchObject({
      status: 404,
      code: 'raw_not_ready',
      message: 'Not ready.',
      hint: 'Wait.',
    })
  })

  it('tells the app when the login has ended', async () => {
    const told = vi.fn()
    const stop = onLoginRequired(told)
    answer(async () => refusal(401, 'login_required'))
    await failure()
    stop()
    expect(told).toHaveBeenCalledOnce()
  })

  it('knows an answer that is not the API’s, no answer, and one given up', async () => {
    answer(async () => new Response('<html>', { status: 502 }))
    expect(await failure()).toMatchObject({ status: 502, code: 'bad_response' })
    answer(async () => Promise.reject(new TypeError('no network')))
    expect(await failure()).toMatchObject({ status: 0, code: 'unreachable' })
    expect(await failure(AbortSignal.abort())).toMatchObject({ code: 'aborted' })
  })
})
