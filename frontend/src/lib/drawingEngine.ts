/**
 * Draws one photo with its edit, on WebGL2: the change, the LUT, the look and the shape, in that
 * order (docs/frontend.md §17). One canvas and one context do all of it, the small pictures of the
 * presets included, for a browser allows few contexts.
 *
 * It draws in two steps. The first makes the toned picture, at the picture's own size with more
 * than 8 bits a channel. The second lays that on the canvas, by the shape. So a slider of the shape
 * works out no tone again, and nothing is uploaded again for either.
 */
import { DrawingError, type DrawingFailure } from './drawingError'
import type { LutTable, RawPicture } from './drawingFiles'
import { EVERYWHERE, LAYING, lighting, measuring, toning } from './drawingShaders'
import type { PhotoTones } from './drawing'
import { type PictureTones, endsOf, toneCounter } from './pictureTones'
import { type Ends, WHITE } from './tone'

/** Which part of the picture is shown and how it lies: what `cut` in `lib/shape.ts` gives. */
export interface Laid {
  width: number
  height: number
  /** Three rows of three: from pixels of the result, `width` by `height`, to those of the picture. */
  matrix: readonly number[]
}

export interface Drawn {
  tones: PhotoTones
  /** The key of a LUT that `addLut` was given, or null for none. */
  lut: string | null
  laid: Laid
  /** The size of the result in pixels of the device. It is rounded to whole ones. */
  width: number
  height: number
}

/** The preview of a JPG or HEIC, in sRGB: WebKit uploads an image without its colour profile. */
export type Photo = ImageBitmap

export interface Engine {
  /** Uploads the photo. The one before it goes, and what was measured of it. */
  setPicture(picture: RawPicture | Photo): void
  addLut(key: string, lut: LutTable): void
  hasLut(key: string): boolean
  /** Draws on the canvas. `clipping` shows the clipped tones in the photo's place. */
  draw(drawn: Drawn, clipping?: boolean): void
  /** The same photo with other tones, as a small picture of its own. The canvas stays as it is. */
  small(drawn: Drawn): ImageData
  /** The tones after the LUT, before the look, of the whole picture. Counted once for each change. */
  measure(tones: PhotoTones, lut: string | null): PictureTones
  /** What it holds on the graphics card, in bytes. The canvas itself is not in it. */
  held(): number
  /** Gives everything back, the context too. The canvas can't be drawn on again. */
  dispose(): void
}

export interface EngineEvents {
  /** The context went. Nothing can be drawn until `onRestored`, which may never come. */
  onLost?: () => void
  /**
   * A new context is there, and it is empty: the picture and the LUTs have to be set again. With an
   * error it can't be used.
   */
  onRestored?: (error: DrawingError | null) => void
}

/** How many LUTs stay. One of 65 steps takes 1.6 MB. */
const LUTS = 24
/** How many counts stay: one for each preset, and the last ones of a slider that moves. */
const COUNTS = 32
/** The pixels measured at once: 1 MB on each side. */
const STRIP = 1 << 18

const UNITS = { picture: 0, lut: 1, table: 2, toned: 3 } as const
type Unit = keyof typeof UNITS

interface Texture {
  texture: WebGLTexture
  bytes: number
}
interface Target extends Texture {
  frame: WebGLFramebuffer
  width: number
  height: number
}
interface Program {
  program: WebGLProgram
  at: (name: string) => WebGLUniformLocation | null
}
interface Programs {
  lighting: Program
  measuring: Program
  toning: Program
}
/** Everything that goes with the context. */
interface Card {
  raw: Programs
  photo: Programs
  laying: Program
  table: Texture
  noLut: Texture
  /** 16 bits a channel where the card can draw on them, else 10. */
  deep: boolean
  picture: (Texture & { width: number; height: number; raw: boolean }) | null
  luts: Map<string, Texture & { size: number }>
  toned: Target | null
  /** What the toned picture shows. */
  shows: string | null
  counts: Map<string, PictureTones>
  ends: Map<string, Ends>
}

/** What the tones after the LUT depend on. */
const keyOf = ({ stops, contrast }: PhotoTones, lut: string | null): string =>
  JSON.stringify([stops, contrast, lut])

function keep<T>(counts: Map<string, T>, key: string, count: T): void {
  if (counts.size >= COUNTS) counts.delete(counts.keys().next().value!)
  counts.set(key, count)
}

/** A size on screen can have a fraction, and a canvas can't. */
const wholeSize = ({ width, height }: Drawn): { width: number; height: number } => ({
  width: Math.max(1, Math.round(width)),
  height: Math.max(1, Math.round(height)),
})

const isRaw = (picture: RawPicture | Photo): picture is RawPicture => 'pixels' in picture

export function createEngine(canvas: HTMLCanvasElement, events: EngineEvents = {}): Engine {
  const context = canvas.getContext('webgl2', {
    alpha: true,
    antialias: false,
    depth: false,
    stencil: false,
  })
  if (!context) {
    throw new DrawingError('no_webgl', 'This browser gives no WebGL2 context.')
  }
  const gl = context
  let card: Card | null = start()

  /** The state of the card, or the reason why there is none. */
  function ready(): Card {
    if (card === null || gl.isContextLost()) {
      throw new DrawingError('lost', 'The graphics card was taken from this page.')
    }
    return card
  }

  /** Fails when something since the last check did not go well. */
  function check(what: string): void {
    const error = gl.getError()
    if (error === gl.NO_ERROR) return
    const [kind, why]: [DrawingFailure, string] =
      error === gl.CONTEXT_LOST_WEBGL
        ? ['lost', 'the graphics card was taken from this page']
        : error === gl.OUT_OF_MEMORY
          ? ['no_memory', 'the graphics card has no memory left']
          : ['no_webgl', `WebGL2 gave the error ${error}`]
    throw new DrawingError(kind, `The ${what} can't be drawn: ${why}.`)
  }

  function compile(fragment: string): Program {
    const program = gl.createProgram()
    const shaders = [
      [gl.VERTEX_SHADER, EVERYWHERE],
      [gl.FRAGMENT_SHADER, fragment],
    ] as const
    const made = shaders.map(([type, source]) => {
      const shader = gl.createShader(type)!
      gl.shaderSource(shader, source)
      gl.compileShader(shader)
      gl.attachShader(program, shader)
      return shader
    })
    gl.linkProgram(program)
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      if (gl.isContextLost()) {
        throw new DrawingError('lost', 'The graphics card was taken from this page.')
      }
      const said = [gl.getProgramInfoLog(program), ...made.map((each) => gl.getShaderInfoLog(each))]
      throw new DrawingError('no_webgl', `The program does not compile: ${said.join(' ').trim()}`)
    }
    for (const shader of made) gl.deleteShader(shader)
    const places = new Map<string, WebGLUniformLocation | null>()
    const at = (name: string): WebGLUniformLocation | null => {
      if (!places.has(name)) places.set(name, gl.getUniformLocation(program, name))
      return places.get(name)!
    }
    gl.useProgram(program)
    for (const unit of Object.keys(UNITS) as Unit[]) gl.uniform1i(at(`u_${unit}`), UNITS[unit])
    return { program, at }
  }

  /** A new texture on its unit, with the filter that a picture of whole numbers needs. */
  function texture(
    unit: Unit,
    target: number,
    filter: number,
    bytes: number,
    fill: () => void,
  ): Texture {
    const made = gl.createTexture()
    gl.activeTexture(gl.TEXTURE0 + UNITS[unit])
    gl.bindTexture(target, made)
    gl.texParameteri(target, gl.TEXTURE_MIN_FILTER, filter)
    gl.texParameteri(target, gl.TEXTURE_MAG_FILTER, filter)
    gl.texParameteri(target, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE)
    gl.texParameteri(target, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE)
    fill()
    return { texture: made, bytes }
  }

  function lutTexture({ size, halves }: LutTable): Texture & { size: number } {
    const made = texture('lut', gl.TEXTURE_3D, gl.NEAREST, size ** 3 * 6, () => {
      const [inside, format, type] = [gl.RGB16F, gl.RGB, gl.HALF_FLOAT]
      gl.texImage3D(gl.TEXTURE_3D, 0, inside, size, size, size, 0, format, type, halves)
    })
    return { ...made, size }
  }

  /** What to draw on, in the size of a picture. */
  function target(width: number, height: number, deep: boolean | null): Target {
    const [inside, type, bytes] =
      deep === null
        ? [gl.RGBA8, gl.UNSIGNED_BYTE, 4]
        : deep
          ? [gl.RGBA16F, gl.HALF_FLOAT, 8]
          : [gl.RGB10_A2, gl.UNSIGNED_INT_2_10_10_10_REV, 4]
    const made = texture('toned', gl.TEXTURE_2D, gl.LINEAR, width * height * bytes, () =>
      gl.texImage2D(gl.TEXTURE_2D, 0, inside, width, height, 0, gl.RGBA, type, null),
    )
    const frame = gl.createFramebuffer()
    gl.bindFramebuffer(gl.FRAMEBUFFER, frame)
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, made.texture, 0)
    return { ...made, frame, width, height }
  }

  function drop(made: Texture | Target | null | undefined): void {
    if (!made) return
    gl.deleteTexture(made.texture)
    if ('frame' in made) gl.deleteFramebuffer(made.frame)
  }

  function start(): Card {
    // No row of three numbers of 16 bits is padded to four bytes.
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 2)
    const programs = (raw: boolean): Programs => ({
      lighting: compile(lighting(raw)),
      measuring: compile(measuring(raw)),
      toning: compile(toning(raw)),
    })
    const drawable =
      gl.getExtension('EXT_color_buffer_float') ?? gl.getExtension('EXT_color_buffer_half_float')
    let deep = false
    if (drawable !== null) {
      const probe = target(4, 4, true)
      deep = gl.checkFramebufferStatus(gl.FRAMEBUFFER) === gl.FRAMEBUFFER_COMPLETE
      drop(probe)
    }
    const made: Card = {
      raw: programs(true),
      photo: programs(false),
      laying: compile(LAYING),
      table: texture('table', gl.TEXTURE_2D, gl.NEAREST, 0, () => {}),
      noLut: lutTexture({ size: 1, halves: new Uint16Array(3) }),
      deep,
      picture: null,
      luts: new Map(),
      toned: null,
      shows: null,
      counts: new Map(),
      ends: new Map(),
    }
    check('photo')
    return made
  }

  function setPicture(picture: RawPicture | Photo): void {
    const on = ready()
    const raw = isRaw(picture)
    const { width, height } = picture
    if (width === 0 || height === 0) {
      throw new DrawingError('damaged', 'The photo has no pixels.')
    }
    checkSize(width, height, 'photo')
    // The old one goes first, so that the two never lie side by side in a phone's memory.
    drop(on.picture)
    drop(on.toned)
    on.picture = null
    on.toned = null
    on.shows = null
    on.counts.clear()
    on.ends.clear()
    const bytes = width * height * (raw ? 6 : 4)
    const made = texture('picture', gl.TEXTURE_2D, gl.NEAREST, bytes, () => {
      if (raw) {
        const [inside, format, type] = [gl.RGB16UI, gl.RGB_INTEGER, gl.UNSIGNED_SHORT]
        gl.texImage2D(gl.TEXTURE_2D, 0, inside, width, height, 0, format, type, picture.pixels)
      } else {
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, picture)
      }
    })
    const toned = target(width, height, on.deep)
    try {
      check('photo')
    } catch (error) {
      drop(made)
      drop(toned)
      throw error
    }
    on.picture = { ...made, width, height, raw }
    on.toned = toned
  }

  function checkSize(width: number, height: number, what: string): void {
    const most = Math.min(gl.getParameter(gl.MAX_TEXTURE_SIZE), ...viewport())
    if (Math.max(width, height) <= most) return
    const why = `it is ${width} by ${height} pixels, and the graphics card takes ${most}`
    throw new DrawingError('too_large', `The ${what} can't be drawn: ${why}.`)
  }

  const viewport = (): readonly number[] => [
    ...(gl.getParameter(gl.MAX_VIEWPORT_DIMS) as Int32Array),
  ]

  function addLut(key: string, lut: LutTable): void {
    const on = ready()
    drop(on.luts.get(key))
    on.luts.delete(key)
    for (const [old, made] of on.luts) {
      if (on.luts.size < LUTS) break
      drop(made)
      on.luts.delete(old)
    }
    const made = lutTexture(lut)
    try {
      check("preset's colour table")
    } catch (error) {
      drop(made)
      throw error
    }
    on.luts.set(key, made)
  }

  /** Runs a program that reads the photo. `more` sets the uniforms that only it has. */
  function run(on: Card, which: keyof Programs, drawn: Pick<Drawn, 'tones' | 'lut'>): Program {
    const { picture } = on
    if (picture === null) throw new Error('There is no photo to draw yet.')
    const lut = drawn.lut === null ? null : on.luts.get(drawn.lut)
    // Drawing without it would show another picture than the one that was asked for.
    if (lut === undefined) throw new Error(`The LUT ${drawn.lut} has not been added.`)
    if (lut !== null) {
      // The one used last is dropped last.
      on.luts.delete(drawn.lut!)
      on.luts.set(drawn.lut!, lut)
    }
    const program = (picture.raw ? on.raw : on.photo)[which]
    gl.useProgram(program.program)
    gl.activeTexture(gl.TEXTURE0 + UNITS.lut)
    gl.bindTexture(gl.TEXTURE_3D, (lut ?? on.noLut).texture)
    gl.uniform1i(program.at('u_size'), lut?.size ?? 0)
    const { stops, contrast } = drawn.tones
    gl.uniform1i(program.at('u_changes'), stops === 0 && contrast === 1 ? 0 : 1)
    gl.uniform1f(program.at('u_light'), 2 ** stops)
    gl.uniform1f(program.at('u_contrast'), contrast)
    return program
  }

  function measure(tones: PhotoTones, lut: string | null): PictureTones {
    const on = ready()
    const key = keyOf(tones, lut)
    const known = on.counts.get(key)
    if (known !== undefined) return known
    const program = run(on, 'measuring', { tones, lut })
    const { width, height } = on.picture!
    const rows = Math.max(1, Math.floor(STRIP / width))
    const pixels = new Uint8Array(width * Math.min(rows, height) * 4)
    const counter = toneCounter(width)
    const strip = target(width, Math.min(rows, height), null)
    try {
      gl.viewport(0, 0, width, strip.height)
      for (let top = 0; top < height; top += rows) {
        const some = Math.min(rows, height - top)
        gl.uniform1i(program.at('u_top'), top)
        gl.drawArrays(gl.TRIANGLES, 0, 3)
        gl.readPixels(0, 0, width, some, gl.RGBA, gl.UNSIGNED_BYTE, pixels)
        counter.add(pixels.subarray(0, width * some * 4), true)
      }
      check('photo')
    } finally {
      drop(strip)
    }
    const counted = counter.done()
    keep(on.counts, key, counted)
    keep(on.ends, key, counted.ends)
    return counted
  }

  /**
   * Where the tones end after the LUT, which a black or a white point starts from. `measure` has
   * them too, but takes 30 ms, and an exposure that moves under such a point needs them each time.
   */
  function endsAfter(on: Card, tones: PhotoTones, lut: string | null): Ends {
    const key = keyOf(tones, lut)
    const known = on.ends.get(key)
    if (known !== undefined) return known
    run(on, 'lighting', { tones, lut })
    const { width, height } = on.picture!
    const wide = Math.ceil(width / 4)
    const lights = new Uint8Array(wide * 4 * height)
    const onto = target(wide, height, null)
    try {
      gl.viewport(0, 0, wide, height)
      gl.drawArrays(gl.TRIANGLES, 0, 3)
      gl.readPixels(0, 0, wide, height, gl.RGBA, gl.UNSIGNED_BYTE, lights)
      check('photo')
    } finally {
      drop(onto)
    }
    const count = new Uint32Array(WHITE + 1)
    for (let row = 0; row < lights.length; row += wide * 4) {
      for (let i = row; i < row + width; i += 1) count[lights[i]!] = count[lights[i]!]! + 1
    }
    const ends = endsOf(count, width * height)
    keep(on.ends, key, ends)
    return ends
  }

  /** The first step: the toned picture, unless it is there already. */
  function tone(on: Card, drawn: Drawn, clipping: boolean): void {
    const { tones, lut } = drawn
    const pointed = tones.black_point > 0 || tones.white_point > 0
    const ends = pointed ? endsAfter(on, tones, lut) : { dark: 0, light: WHITE }
    const wanted = JSON.stringify([tones, lut, clipping])
    if (on.shows === wanted) return
    on.shows = null
    const program = run(on, 'toning', drawn)
    const [scale, shift] = stretching(tones, ends)
    gl.uniform2f(program.at('u_stretch'), scale, shift)
    gl.uniform1i(program.at('u_clipping'), clipping ? 1 : 0)
    gl.activeTexture(gl.TEXTURE0 + UNITS.table)
    gl.bindTexture(gl.TEXTURE_2D, on.table.texture)
    const values = Float32Array.from(tones.table)
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.R32F, values.length, 1, 0, gl.RED, gl.FLOAT, values)
    const { frame, width, height } = on.toned!
    gl.bindFramebuffer(gl.FRAMEBUFFER, frame)
    gl.viewport(0, 0, width, height)
    gl.drawArrays(gl.TRIANGLES, 0, 3)
    on.shows = wanted
  }

  /** The second step: the toned picture on the canvas, or on the target of a small one. */
  function lay(
    on: Card,
    laid: Laid,
    { width, height }: { width: number; height: number },
    onto: Target | null,
  ): void {
    const { program, at } = on.laying
    gl.useProgram(program)
    gl.activeTexture(gl.TEXTURE0 + UNITS.toned)
    gl.bindTexture(gl.TEXTURE_2D, on.toned!.texture)
    const [across, down] = [laid.width / width, laid.height / height]
    const matrix = laid.matrix.map((value, i) => value * [across, down, 1][i % 3]!)
    gl.uniformMatrix3fv(at('u_matrix'), true, matrix)
    gl.uniform1f(at('u_height'), onto === null ? height : 0)
    gl.bindFramebuffer(gl.FRAMEBUFFER, onto?.frame ?? null)
    gl.viewport(0, 0, width, height)
    gl.drawArrays(gl.TRIANGLES, 0, 3)
  }

  function draw(drawn: Drawn, clipping = false): void {
    const on = ready()
    const { width, height } = wholeSize(drawn)
    checkSize(width, height, 'canvas')
    if (canvas.width !== width) canvas.width = width
    if (canvas.height !== height) canvas.height = height
    // A browser that has no room for a canvas gives a smaller one, and says nothing.
    const [across, down] = [gl.drawingBufferWidth, gl.drawingBufferHeight]
    if (!gl.isContextLost() && (across !== width || down !== height)) {
      const why = `it is ${width} by ${height} pixels, and the browser gives ${across} by ${down}`
      throw new DrawingError('too_large', `The canvas can't be drawn: ${why}.`)
    }
    tone(on, drawn, clipping)
    lay(on, drawn.laid, { width, height }, null)
    finish(on, 'photo')
  }

  /** A phone can run out of memory in a drawing too, and what is there then is not to be trusted. */
  function finish(on: Card, what: string): void {
    try {
      check(what)
    } catch (error) {
      on.shows = null
      throw error
    }
  }

  function small(drawn: Drawn): ImageData {
    const on = ready()
    const { width, height } = wholeSize(drawn)
    checkSize(width, height, 'small picture')
    tone(on, drawn, false)
    const pixels = new Uint8ClampedArray(width * height * 4)
    const onto = target(width, height, null)
    try {
      lay(on, drawn.laid, { width, height }, onto)
      gl.readPixels(0, 0, width, height, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(pixels.buffer))
      finish(on, 'small picture')
    } finally {
      drop(onto)
    }
    return new ImageData(pixels, width, height)
  }

  function held(): number {
    if (card === null) return 0
    const { picture, toned, luts } = card
    return [picture, toned, ...luts.values()].reduce((sum, each) => sum + (each?.bytes ?? 0), 0)
  }

  function lost(event: Event): void {
    // Without this the browser never gives another context.
    event.preventDefault()
    card = null
    events.onLost?.()
  }
  function restored(): void {
    try {
      card = start()
      events.onRestored?.(null)
    } catch (error) {
      if (!(error instanceof DrawingError)) throw error
      events.onRestored?.(error)
    }
  }
  canvas.addEventListener('webglcontextlost', lost)
  canvas.addEventListener('webglcontextrestored', restored)

  function dispose(): void {
    canvas.removeEventListener('webglcontextlost', lost)
    canvas.removeEventListener('webglcontextrestored', restored)
    if (card !== null) {
      for (const each of [card.picture, card.toned, ...card.luts.values()]) drop(each)
    }
    card = null
    gl.getExtension('WEBGL_lose_context')?.loseContext()
    canvas.width = 0
    canvas.height = 0
  }

  return {
    setPicture,
    addLut,
    hasLut: (key) => card?.luts.has(key) ?? false,
    draw,
    small,
    measure,
    held,
    dispose,
  }
}

/**
 * The black and the white point as one step, `value * scale - shift`: `stretch` in `lib/tone.ts`,
 * which has the reason for the hundredths. The shader clips.
 */
function stretching(
  { black_point, white_point }: PhotoTones,
  { dark, light }: Ends,
): [scale: number, shift: number] {
  const from = dark * black_point
  const to = WHITE * 100 - (WHITE - light) * white_point
  return to > from ? [(WHITE * 100) / (to - from), from / (to - from)] : [1, 0]
}
