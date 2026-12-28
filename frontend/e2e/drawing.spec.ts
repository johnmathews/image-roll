/**
 * The drawing of an edit, in a real browser: `lib/drawingEngine.ts` on WebGL2 and
 * `composables/drawing.ts` on top of it. The server makes the finished picture with its own code,
 * and tests/fixtures/edit-drawing-cases.json holds the two together (docs/presets.md §7.6).
 *
 * It needs no server: the page is empty, and the tests answer its requests.
 */
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { type Page, expect, test } from '@playwright/test'

import type { Drawing } from '../src/lib/drawing.ts'
import { bundle } from './support/bundle.ts'
import { p3ToSrgb, taggedP3 } from './support/colour-profile.ts'
import type { Cases, Numbers } from './support/drawing-page.ts'

const FILE = fileURLToPath(new URL('../../tests/fixtures/edit-drawing-cases.json', import.meta.url))
const cases = JSON.parse(readFileSync(FILE, 'utf8')) as Cases
const HOST = 'http://drawing.test'

let script = ''
test.beforeAll(async () => {
  script = await bundle('./drawing-page.ts')
})

/** The files that the page can ask for. A test takes one away or changes it. */
let files: Record<string, { status: number; body: Buffer | string }> = {}

test.beforeEach(async ({ page }) => {
  files = {
    '/picture': { status: 200, body: packedPicture(GREY) },
    '/lut': { status: 200, body: Buffer.from(cases.luts['of two nodes']!.packed, 'base64') },
  }
  await page.route(`${HOST}/**`, (route) => {
    const { pathname } = new URL(route.request().url())
    if (pathname === '/') {
      return route.fulfill({ contentType: 'text/html', body: '<!doctype html><title>x</title>' })
    }
    const file = files[pathname]
    return file === undefined ? route.abort() : route.fulfill(file)
  })
  await page.goto(`${HOST}/`)
  await page.addScriptTag({ content: script })
})

const packedPicture = ({ width, height, values }: Numbers): Buffer => {
  const file = Buffer.alloc(16 + values.length * 2)
  file.write('imgroll1', 'latin1')
  file.writeUInt32LE(width, 8)
  file.writeUInt32LE(height, 12)
  values.forEach((value, i) => file.writeUInt16LE(value, 16 + i * 2))
  return file
}

/** Each pixel by its place, in tones of 255. */
const pictureOf = (
  width: number,
  height: number,
  tone: (x: number, y: number) => [number, number, number],
): Numbers => ({
  width,
  height,
  values: Array.from({ length: width * height }, (_, i) =>
    tone(i % width, Math.floor(i / width)),
  ).flatMap((colour) => colour.map((each) => Math.round(each * 257))),
})
const GREY = pictureOf(4, 4, () => [100, 120, 140])

const LOOK = {
  shadows: 0,
  midtone_contrast: 0,
  highlights: 0,
  darkest: null,
  lightest: null,
  points: [],
  black_point: 0,
  white_point: 0,
}
const DRAWING: Drawing = {
  tones: { light: -1, spread: 1 },
  looks: [
    { preset: null, lut: null, stops: 0, contrast: 1, look: LOOK },
    { preset: 'Warm evening', lut: `${HOST}/lut`, stops: 0, contrast: 1, look: LOOK },
    { preset: 'Lost', lut: `${HOST}/none`, stops: 0, contrast: 1, look: LOOK },
  ],
  place: { left: 0, top: 0, width: 1, height: 1 },
  place_reason: null,
  looks_problem: null,
}

const openView = (page: Page): Promise<void> =>
  page.evaluate(
    ([url, drawing]) => {
      window.photo = window.kit.view({ kind: 'raw', url, drawing })
    },
    [`${HOST}/picture`, DRAWING] as const,
  )
const state = (page: Page): Promise<string> => page.evaluate(() => window.photo.now())
const states = (page: Page): Promise<string[]> => page.evaluate(() => window.photo.states)
const comesTo = (page: Page, wanted: string): Promise<void> =>
  expect.poll(() => state(page)).toBe(wanted)

for (const [bits, forbidden] of [
  ['16 bits', []],
  // Some graphics cards can't draw on half floats. Then the toned picture has 10 bits a channel.
  ['10 bits', ['EXT_color_buffer_float', 'EXT_color_buffer_half_float']],
] as const) {
  test(`every case is the server's picture, within 1 tone, by way of ${bits}`, async ({ page }) => {
    await page.evaluate((names: readonly string[]) => {
      const real = WebGL2RenderingContext.prototype.getExtension as (name: string) => unknown
      WebGL2RenderingContext.prototype.getExtension = function (
        this: WebGL2RenderingContext,
        name: string,
      ) {
        return names.includes(name) ? null : real.call(this, name)
      } as typeof WebGL2RenderingContext.prototype.getExtension
    }, forbidden)
    const drawn = await page.evaluate((all) => window.kit.drawCases(all), cases)
    expect(drawn.map(({ name }) => name)).toEqual(cases.cases.map(({ name }) => name))
    let furthest = 0
    for (const [at, { name, ends, pixels, small }] of drawn.entries()) {
      const { out, ends: wanted } = cases.cases[at]!
      expect(ends, name).toEqual(wanted)
      expect(pixels.length, name).toBe((out.length / 3) * 4)
      for (const [i, value] of out.entries()) {
        const off = Math.abs(pixels[Math.floor(i / 3) * 4 + (i % 3)]! - value / 257)
        furthest = Math.max(furthest, off)
        expect(off, `${name}, number ${i}`).toBeLessThanOrEqual(1)
      }
      // A small picture goes another way out of the graphics card, to the same numbers.
      expect(small, name).toEqual(pixels)
    }
    test.info().annotations.push({ type: 'furthest, in tones', description: String(furthest) })
  })
}

test('a shape lays the picture as its matrix says, and is clear outside it', async ({ page }) => {
  // A slope of tones: mixing its pixels gives the tone of the place between them.
  const slope = pictureOf(40, 30, (x, y) => [20 + 4 * x, 20 + 6 * y, 128])
  const laid = { width: 40, height: 30, matrix: [0.96, -0.28, 9, 0.28, 0.96, -6, 0.001, 0, 1] }
  const pixels = await page.evaluate(([all, how]) => window.kit.drawOne(all, {}, how), [
    slope,
    laid,
  ] as const)
  const [a, b, c, d, e, f, g, h, k] = laid.matrix as [number, ...number[]]
  let inside = 0
  let outside = 0
  for (let y = 0; y < 30; y += 1) {
    for (let x = 0; x < 40; x += 1) {
      const [px, py] = [x + 0.5, y + 0.5]
      const depth = g! * px + h! * py + k!
      const [atX, atY] = [(a * px + b! * py + c!) / depth, (d! * px + e! * py + f!) / depth]
      const found = pixels.slice((y * 40 + x) * 4, (y * 40 + x) * 4 + 4)
      if (atX > 1 && atX < 39 && atY > 1 && atY < 29) {
        inside += 1
        expect(Math.abs(found[0]! - (20 + 4 * (atX - 0.5))), `${x}, ${y}`).toBeLessThanOrEqual(1)
        expect(Math.abs(found[1]! - (20 + 6 * (atY - 0.5))), `${x}, ${y}`).toBeLessThanOrEqual(1)
        expect(found.slice(2)).toEqual([128, 255])
      } else if (atX < -1 || atX > 41 || atY < -1 || atY > 31) {
        outside += 1
        expect(found, `${x}, ${y}`).toEqual([0, 0, 0, 0])
      }
    }
  }
  expect(inside).toBeGreaterThan(500)
  expect(outside).toBeGreaterThan(50)
})

test('the JPG and the RAW of a shot show the same part with one shape', async ({ page }) => {
  // The camera cut the JPG to 16:9 out of the RAW's 3:2, so 3 rows are missing at the top.
  const raw = pictureOf(60, 40, (x, y) => [10 + 4 * x, 20 + 5 * y, 128])
  const jpg = pictureOf(60, 34, (x, y) => [10 + 4 * x, 20 + 5 * (y + 3), 128])
  const shape = { straighten: 60, vertical: 40, horizontal: -20 }
  const whole = { left: 0, top: 0, width: 1, height: 1 }
  const drawn = await page.evaluate(
    ([onRaw, onJpg, turned, place]) => {
      const frame = window.kit.frameOf(onRaw, onJpg)
      return [
        window.kit.drawShape(onRaw, turned, frame, place),
        window.kit.drawShape(onJpg, turned, frame, frame.camera),
      ]
    },
    [raw, jpg, shape, whole] as const,
  )
  const [first, second] = drawn as [(typeof drawn)[0], (typeof drawn)[0]]
  expect(Math.abs(first.width - second.width)).toBeLessThanOrEqual(1)
  expect(Math.abs(first.height - second.height)).toBeLessThanOrEqual(1)
  for (const [{ width, height, at, pixels }, rows, top] of [
    [first, 40, 0],
    [second, 34, 3],
  ] as const) {
    expect(pixels.length).toBe(width * height * 4)
    at.forEach(([x, y], i) => {
      const [red, green, blue, cover] = pixels.slice(i * 4, i * 4 + 4)
      // No corner is empty.
      expect(cover, `pixel ${i}`).toBe(255)
      expect(blue).toBe(128)
      // At the photo's own edge half a pixel has no neighbour to be mixed with.
      if (x < 0.5 || x > 59.5 || y < 0.5 || y > rows - 0.5) return
      expect(Math.abs(red! - (10 + 4 * (x - 0.5))), `pixel ${i}`).toBeLessThanOrEqual(1)
      expect(Math.abs(green! - (20 + 5 * (y + top - 0.5))), `pixel ${i}`).toBeLessThanOrEqual(1)
    })
  }
  // Clockwise: what lies at the right of the photo comes lower, so a row starts further down in it.
  const turned = await page.evaluate(
    ([onRaw, place]) => {
      const frame = window.kit.frameOf(onRaw)
      return window.kit.drawShape(onRaw, { straighten: 100 }, frame, place)
    },
    [raw, whole] as const,
  )
  const row = Math.floor(turned.height / 2) * turned.width
  const greens = [row, row + turned.width - 1].map((i) => turned.pixels[i * 4 + 1]!)
  expect(greens[0]! - greens[1]!).toBeGreaterThan(20)
})

test('a quarter turn moves each pixel and changes none', async ({ page }) => {
  const [across, down] = [7, 4]
  const photo = pictureOf(across, down, (x, y) => [10 + 30 * x, 20 + 50 * y, 128])
  const drawn = await page.evaluate((all) => {
    const frame = window.kit.frameOf(all)
    return [1, 2, 3].map((turn) => window.kit.drawShape(all, { turn }, frame, frame.camera))
  }, photo)
  /** The pixel of the photo that comes to `x`, `y`, clockwise. */
  const from = [
    (x: number, y: number) => [y, down - 1 - x],
    (x: number, y: number) => [across - 1 - x, down - 1 - y],
    (x: number, y: number) => [across - 1 - y, x],
  ] as const
  for (const [i, { width, height, pixels }] of drawn.entries()) {
    expect([width, height]).toEqual(i === 1 ? [across, down] : [down, across])
    const wanted = Array.from({ length: width * height }, (_, at) => {
      const [x, y] = from[i]!(at % width, Math.floor(at / width))
      return [10 + 30 * x!, 20 + 50 * y!, 128, 255]
    }).flat()
    expect(pixels, `${i + 1} quarters`).toEqual(wanted)
  }
})

test('an edge of the photo fades out, with its colour in step', async ({ page }) => {
  const white = pictureOf(4, 1, () => [255, 255, 255])
  // Each pixel starts half a pixel earlier in the photo, so the first is half outside it.
  const laid = { width: 4, height: 1, matrix: [1, 0, -0.5, 0, 1, 0, 0, 0, 1] }
  const pixels = await page.evaluate(([all, how]) => window.kit.drawOne(all, {}, how), [
    white,
    laid,
  ] as const)
  // A canvas has its colours times their cover. A colour over it would glow on a dark page.
  for (const value of pixels.slice(0, 4)) expect(Math.abs(value - 127.5)).toBeLessThanOrEqual(1)
  expect(pixels.slice(4, 8)).toEqual([255, 255, 255, 255])
})

test('a size with a fraction is drawn at the nearest whole one', async ({ page }) => {
  const lines = pictureOf(8, 8, (x) => [x % 2 ? 200 : 100, 0, 0])
  const whole = { width: 8, height: 8, matrix: [1, 0, 0, 0, 1, 0, 0, 0, 1] }
  const drawn = await page.evaluate(
    ([all, how]) => window.kit.drawOne(all, {}, how, { width: 7.6, height: 8.4 }),
    [lines, whole] as const,
  )
  expect(drawn.length).toBe(8 * 8 * 4)
  expect([0, 1, 2, 3].map((x) => drawn[x * 4])).toEqual([100, 200, 100, 200])
})

test('a canvas that the browser can not make that large is said', async ({ page }) => {
  const kinds = (width: number): Promise<string[]> =>
    page.evaluate(([all, wide]) => window.kit.errors(all, wide, 8), [GREY, width] as const)
  expect(await kinds(8)).toEqual(['none', 'none'])
  expect(await kinds(100_000)).toEqual(['too_large', 'too_large'])
  // It can also give a smaller canvas than was asked for, without a word.
  await page.evaluate(() => {
    Object.defineProperty(WebGL2RenderingContext.prototype, 'drawingBufferWidth', { get: () => 4 })
  })
  expect((await kinds(8))[0]).toBe('too_large')
})

test('a drawing that the graphics card has no memory for is said', async ({ page }) => {
  const kinds = await page.evaluate((all) => window.kit.errors(all, 4, 4, true), GREY)
  expect(kinds).toEqual(['no_memory', 'no_memory'])
})

test('photos and LUTs that are not needed any more go', async ({ page }) => {
  const live = await page.evaluate((all) => window.kit.textures(all, 4), GREY)
  expect(new Set(live).size, String(live)).toBe(1)
  // 24 stay, and the one that was drawn with last is not the first to go.
  const left = await page.evaluate(([all, lut]) => window.kit.lutsLeft(all, lut, 24), [
    GREY,
    cases.luts['of two nodes']!.packed,
  ] as const)
  expect(left).toEqual(['lut 1'])
})

test('a crop copies its pixels, and a smaller drawing is the mean of them', async ({ page }) => {
  // Lines of one pixel. A drawing that skips pixels would show some of them and not others.
  const lines = pictureOf(64, 64, (x, y) => [x % 2 ? 200 : 100, y, x])
  const crop = { width: 8, height: 8, matrix: [1, 0, 16, 0, 1, 32, 0, 0, 1] }
  const copied = await page.evaluate(([all, how]) => window.kit.drawOne(all, {}, how), [
    lines,
    crop,
  ] as const)
  for (let i = 0; i < 64; i += 1) {
    const [x, y] = [16 + (i % 8), 32 + Math.floor(i / 8)]
    expect(copied.slice(i * 4, i * 4 + 4)).toEqual([x % 2 ? 200 : 100, y, x, 255])
  }
  const whole = { width: 64, height: 64, matrix: [1, 0, 0, 0, 1, 0, 0, 0, 1] }
  const small = await page.evaluate(
    ([all, how]) => window.kit.drawOne(all, {}, how, { width: 8, height: 8 }),
    [lines, whole] as const,
  )
  for (let i = 0; i < 64; i += 1) {
    expect(Math.abs(small[i * 4]! - 150), `pixel ${i}`).toBeLessThanOrEqual(1)
    expect(Math.abs(small[i * 4 + 1]! - (Math.floor(i / 8) * 8 + 3.5))).toBeLessThanOrEqual(1)
  }
})

test('a black and a white point start from the last pixel of a row too', async ({ page }) => {
  // The ends are read four pixels at a time, and this row is no whole number of fours.
  const row = pictureOf(7, 3, (x, y) => {
    const tone = x < 6 ? 150 : [90, 110, 190][y]!
    return [tone, tone, tone]
  })
  const drawn = await page.evaluate(
    (all) => window.kit.drawOne(all, { black_point: 100, white_point: 100 }),
    row,
  )
  const reds = [0, 6, 13, 20].map((at) => drawn[at * 4])
  // 90 goes to black and 190 to white, and 150 and 110 as far between them.
  expect(reds).toEqual([153, 0, 51, 255])
})

test('clipping shows what is black or white, by the rule of clipping.ts', async ({ page }) => {
  const some = {
    width: 5,
    height: 1,
    // Black, one colour left of three, a middle grey, one colour at the top, white.
    values: [0, 0, 0, 0, 0, 60, 128, 128, 128, 90, 255, 90, 255, 255, 255].map((t) => t * 257),
  }
  const shown = await page.evaluate(
    (all) => window.kit.drawOne(all, {}, undefined, undefined, true),
    some,
  )
  const greys = [0, 1, 2, 3, 4].map((at) => shown[at * 4]!)
  // 100 + 40 times the brightness.
  expect(greys).toEqual([0, 101, 120, 255, 255])
  // A lifted black is the darkest tone there is, so it counts as black too.
  const lifted = await page.evaluate(
    (all) => window.kit.drawOne(all, { darkest: 30 }, undefined, undefined, true),
    some,
  )
  expect(lifted[0]).toBe(0)
})

test('clipping comes and goes on the same edit', async ({ page }) => {
  const [before, shown, after] = await page.evaluate((all) => window.kit.drawTwice(all), GREY)
  expect(before!.slice(0, 4)).toEqual([100, 120, 140, 255])
  expect(shown!.slice(0, 4)).toEqual([118, 118, 118, 255])
  expect(after).toEqual(before)
})

test('a step of a slider uploads the table of tones and nothing else', async ({ page }) => {
  const sizes = await page.evaluate(([all, lut]) => window.kit.uploads(all, lut, 5), [
    pictureOf(64, 64, (x, y) => [x, y, 0]),
    cases.luts.film!.packed,
  ] as const)
  expect(sizes).toEqual([1028, 1028, 1028, 1028, 1028])
})

test('it says what it holds, and gives it back', async ({ page }) => {
  const held = await page.evaluate(([all, lut]) => window.kit.holding(all, lut), [
    pictureOf(64, 64, (x, y) => [x, y, 0]),
    cases.luts.film!.packed,
  ] as const)
  // The picture takes 6 bytes a pixel, the toned one 8, and a LUT 6 a node.
  const full = 64 * 64 * (6 + 8) + 5 ** 3 * 6
  expect(held).toEqual({ empty: 0, full, after: 0, gone: true, width: 0 })
})

test('a photo loads, takes a preset, and its tones are counted', async ({ page }) => {
  await openView(page)
  await comesTo(page, 'ready')
  expect(await page.evaluate(() => window.photo.pixel())).toEqual([100, 120, 140, 255])
  await expect
    .poll(() => page.evaluate(() => window.photo.tones()?.ends))
    .toEqual({ dark: 117, light: 117 })

  await page.evaluate(() => window.photo.edit({ preset: 'Warm evening' }))
  await expect.poll(async () => (await states(page)).at(-2)).toBe('loading preset')
  await comesTo(page, 'ready')
  // The LUT turns the tones over and moves the colours one place on.
  expect(await page.evaluate(() => window.photo.pixel())).toEqual([115, 155, 135, 255])

  // Small pictures of other presets leave the canvas and its state alone.
  const before = (await states(page)).length
  const small = await page.evaluate(() =>
    Promise.all([window.photo.small({}), window.photo.small({ preset: 'Warm evening' })]),
  )
  expect(small).toEqual([
    [100, 120, 140, 255],
    [115, 155, 135, 255],
  ])
  expect(await page.evaluate(() => window.photo.pixel())).toEqual([115, 155, 135, 255])
  expect((await states(page)).slice(before)).toEqual([])

  // Leaving the view gives the graphics card everything back.
  const left = await page.evaluate(() => {
    const canvas = window.photo.canvas()
    const gl = canvas.getContext('webgl2')!
    window.photo.leave()
    return { gone: gl.isContextLost(), width: canvas.width }
  })
  expect(left).toEqual({ gone: true, width: 0 })
})

/** A JPG of the browser's own making, with blocks of 32 pixels in these colours. */
const jpgOf = async (page: Page, colours: readonly number[][]): Promise<Buffer> => {
  const made = await page.evaluate((all) => {
    const canvas = document.createElement('canvas')
    canvas.width = 32 * all.length
    canvas.height = 32
    const on = canvas.getContext('2d')!
    all.forEach((colour, i) => {
      on.fillStyle = `rgb(${colour.join(' ')})`
      on.fillRect(i * 32, 0, 32, 32)
    })
    return canvas.toDataURL('image/jpeg', 1).split(',')[1]!
  }, colours)
  return Buffer.from(made, 'base64')
}
const openPhoto = (page: Page, url: string): Promise<void> =>
  page.evaluate((from) => {
    window.photo = window.kit.view({ kind: 'photo', url: from })
  }, `${HOST}${url}`)

test('a JPG is drawn from its preview, in the colours that its profile says', async ({ page }) => {
  const colours = [
    [100, 120, 140],
    [230, 60, 40],
    [40, 200, 70],
    [30, 60, 220],
    [250, 250, 250],
  ]
  const plain = await jpgOf(page, colours)
  files['/plain'] = { status: 200, body: plain }
  files['/p3'] = { status: 200, body: taggedP3(plain) }
  for (const [url, wanted] of [
    ['/plain', colours],
    ['/p3', colours.map(p3ToSrgb)],
  ] as const) {
    await openPhoto(page, url)
    await comesTo(page, 'ready')
    for (const [i, colour] of wanted.entries()) {
      const found = await page.evaluate((x) => window.photo.pixel(x, 16), i * 32 + 16)
      colour.forEach((tone, at) => {
        expect(Math.abs(found[at]! - tone), `${url}, ${i}: ${found}, not ${colour}`).toBeLessThan(4)
      })
    }
    await page.evaluate(() => window.photo.leave())
  }
  // Without its profile the red would be far off, so the test can tell.
  expect(Math.abs(p3ToSrgb(colours[1]!)[0]! - 230)).toBeGreaterThan(15)

  files['/none'] = { status: 200, body: 'no picture' }
  await openPhoto(page, '/none')
  await comesTo(page, 'failed: damaged')
})

test('a JPG with a preset in its edit is never called ready', async ({ page }) => {
  files['/plain'] = { status: 200, body: await jpgOf(page, [[100, 120, 140]]) }
  await openPhoto(page, '/plain')
  await comesTo(page, 'ready')
  await page.evaluate(() => window.photo.edit({ preset: 'Warm evening', darkest: 200 }))
  await comesTo(page, 'partial: without the preset Warm evening')
  // The rest of the edit is there.
  expect((await page.evaluate(() => window.photo.pixel()))[0]).toBeGreaterThan(200)
  expect(await page.evaluate(() => window.photo.small({ preset: 'Warm evening' }))).toBe(
    'preset_gone',
  )
  await page.evaluate(() => window.photo.edit({ preset: null }))
  await comesTo(page, 'ready')
})

/** Another photo, with other presets of its own. */
const OTHER = pictureOf(4, 4, () => [10, 20, 30])
const OTHER_DRAWING: Drawing = {
  ...DRAWING,
  looks: DRAWING.looks.map((look) => ({ ...look, lut: null })),
}

for (const when of ['at once', 'a frame later', 'while the first still loads'] as const) {
  test(`small pictures are of the photo they were asked for: a switch ${when}`, async ({
    page,
  }) => {
    files['/other'] = { status: 200, body: packedPicture(OTHER) }
    let release = (): void => {}
    if (when === 'while the first still loads') {
      const held = new Promise<void>((next) => (release = next))
      await page.route(`${HOST}/picture`, async (route) => {
        await held
        await route.fulfill(files['/picture']!).catch(() => {})
      })
    }
    await openView(page)
    await comesTo(page, when.startsWith('while') ? 'loading photo' : 'ready')
    const [first, second] = await page.evaluate(
      async ([url, drawing, wait]) => {
        const ask = () =>
          Array.from({ length: 6 }, (_, i) =>
            window.photo.small({ preset: i % 2 ? 'Warm evening' : null }),
          )
        const one = ask()
        if (wait) await new Promise((next) => requestAnimationFrame(next))
        window.photo.material({ kind: 'raw', url, drawing })
        const two = ask()
        return [await Promise.all(one), await Promise.all(two)] as const
      },
      [`${HOST}/other`, OTHER_DRAWING, when === 'a frame later'] as const,
    )
    release()
    first.forEach((found, i) => {
      const own = i % 2 ? [115, 155, 135, 255] : [100, 120, 140, 255]
      expect(['stopped', own], `first ${i}`).toContainEqual(found)
    })
    expect(first).toContain('stopped')
    expect(second).toEqual(Array(6).fill([10, 20, 30, 255]))
    await comesTo(page, 'ready')
  })
}

test('a small picture that is asked for while the photo loads comes with it', async ({ page }) => {
  await page.evaluate(
    ([url, drawing]) => {
      window.photo = window.kit.view({ kind: 'raw', url, drawing })
    },
    [`${HOST}/none`, DRAWING] as const,
  )
  await comesTo(page, 'failed: not_loaded')
  const found = await page.evaluate(
    async ([url, drawing]) => {
      window.photo.material({ kind: 'raw', url, drawing })
      return window.photo.small({ preset: 'Warm evening' })
    },
    [`${HOST}/picture`, DRAWING] as const,
  )
  expect(found).toEqual([115, 155, 135, 255])
})

test('a preset that fails after another was picked says nothing', async ({ page }) => {
  let fail = (): void => {}
  const held = new Promise<void>((next) => (fail = next))
  await page.route(`${HOST}/none`, async (route) => {
    await held
    await route.fulfill({ status: 500, body: '' })
  })
  await openView(page)
  await comesTo(page, 'ready')
  await page.evaluate(() => window.photo.edit({ preset: 'Lost' }))
  await comesTo(page, 'loading preset')
  await page.evaluate(() => window.photo.edit({ preset: 'Warm evening' }))
  await comesTo(page, 'ready')
  const failed = page.waitForResponse(`${HOST}/none`)
  fail()
  await failed
  // Two frames, and with them everything that the answer set off.
  await page.evaluate(() => window.photo.pixel().then(() => window.photo.pixel()))
  expect((await states(page)).filter((each) => each.startsWith('failed'))).toEqual([])
})

test('another photo while the context is coming back is no failure', async ({ page }) => {
  files['/other'] = { status: 200, body: packedPicture(OTHER) }
  await openView(page)
  await comesTo(page, 'ready')
  await page.evaluate(() => {
    const extension = window.photo.lose()
    extension.loseContext()
    Object.assign(window, { back: () => extension.restoreContext() })
  })
  await comesTo(page, 'restoring')
  await page.evaluate(([url, drawing]) => window.photo.material({ kind: 'raw', url, drawing }), [
    `${HOST}/other`,
    OTHER_DRAWING,
  ] as const)
  expect(await page.evaluate(() => window.photo.small({}))).toBe('stopped')
  await page.waitForTimeout(200)
  expect(await state(page)).toBe('restoring')
  await page.evaluate(() => (window as unknown as { back: () => void }).back())
  await comesTo(page, 'ready')
  expect(await page.evaluate(() => window.photo.pixel())).toEqual([10, 20, 30, 255])
  expect((await states(page)).filter((each) => each.startsWith('failed'))).toEqual([])
})

test('a graphics card that runs out of memory in a drawing is said', async ({ page }) => {
  await openView(page)
  await comesTo(page, 'ready')
  // The count of the tones checks for errors too, and would take this one.
  await expect.poll(() => page.evaluate(() => window.photo.tones() !== null)).toBe(true)
  await page.evaluate(() => {
    const gl = window.photo.canvas().getContext('webgl2')!
    const real = gl.getError.bind(gl)
    let times = 1
    gl.getError = () => (times-- > 0 ? gl.OUT_OF_MEMORY : real())
    window.photo.edit({ exposure: 10 })
  })
  await comesTo(page, 'failed: no_memory')
  await page.evaluate(() => window.photo.retry())
  await comesTo(page, 'ready')
})

test('a lost context comes back with the photo', async ({ page }) => {
  await openView(page)
  await page.evaluate(() => window.photo.edit({ preset: 'Warm evening' }))
  await comesTo(page, 'ready')
  await page.evaluate(() => {
    const extension = window.photo.lose()
    extension.loseContext()
    window.photo.canvas().addEventListener('webglcontextlost', () => {
      setTimeout(() => extension.restoreContext(), 50)
    })
  })
  await expect.poll(() => states(page)).toContain('restoring')
  await comesTo(page, 'ready')
  expect(await page.evaluate(() => window.photo.pixel())).toEqual([115, 155, 135, 255])
})

test('a context that stays lost is said, and a new canvas helps', async ({ page }) => {
  await openView(page)
  await comesTo(page, 'ready')
  await page.clock.install()
  await page.evaluate(() => window.photo.lose().loseContext())
  await comesTo(page, 'restoring')
  await page.clock.runFor(5_000)
  await comesTo(page, 'failed: lost')
  await page.evaluate(() => window.photo.retry())
  await expect
    .poll(async () => {
      await page.clock.runFor(100)
      return state(page)
    })
    .toBe('ready')
})

test('a file that does not come, or is damaged, is said, and can be asked for again', async ({
  page,
}) => {
  const picture = files['/picture']!
  delete files['/picture']
  await openView(page)
  await comesTo(page, 'failed: not_loaded')
  files['/picture'] = { status: 200, body: picture.body.slice(0, 50) }
  await page.evaluate(() => window.photo.retry())
  await comesTo(page, 'failed: damaged')
  files['/picture'] = picture
  await page.evaluate(() => window.photo.retry())
  await comesTo(page, 'ready')

  await page.evaluate(() => window.photo.edit({ preset: 'Lost' }))
  await comesTo(page, 'failed: not_loaded')
  files['/none'] = files['/lut']!
  await page.evaluate(() => window.photo.retry())
  await comesTo(page, 'ready')
  await page.evaluate(() => window.photo.edit({ preset: 'Not there' }))
  await comesTo(page, 'failed: preset_gone')
  await page.evaluate(() => window.photo.edit({}))
  await comesTo(page, 'ready')
})

test('a browser without WebGL2, or with a small graphics card, is said', async ({ page }) => {
  await page.evaluate(() => {
    const real = WebGL2RenderingContext.prototype.getParameter
    WebGL2RenderingContext.prototype.getParameter = function (this: WebGL2RenderingContext, name) {
      return name === this.MAX_TEXTURE_SIZE ? 3 : (real.call(this, name) as unknown)
    }
  })
  await openView(page)
  await comesTo(page, 'failed: too_large')
  await page.evaluate(() => {
    window.photo.leave()
    HTMLCanvasElement.prototype.getContext = () => null
  })
  await openView(page)
  await comesTo(page, 'failed: no_webgl')
  // A row of presets asks for its small pictures all the same.
  expect(await page.evaluate(() => window.photo.small({}))).toBe('stopped')
  await comesTo(page, 'failed: no_webgl')
})
