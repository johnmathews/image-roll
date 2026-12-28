/**
 * The edit of one photo, as the Edit view and the shot detail read it (docs/frontend.md §18): what
 * is set, how much of it is not saved, which file shows it (ADR-0043) and where that file lies in
 * the shot's frame (ADR-0045). `lib/drawing.ts` and `lib/shape.ts` make the picture of it.
 */
import type { EditDocument, PresetEndPoints, ShotEdit, ShotFile } from '@/api/types'

import {
  type Frame,
  LEAN_RANGE,
  NO_CROP,
  NO_SHAPE,
  type Ratio,
  type Rect,
  type Shape,
  STRAIGHTEN_RANGE,
  type Size,
  WHOLE,
  cut,
  frameOf,
  isStraight,
  isUpright,
  turned,
  turnedFrame,
  turnedRect,
} from './shape'
import { END_POINTS, END_POINT_RANGE, type EndPointName, SLIDER_RANGE, signed } from './tone'
import type { Range } from './tuning'

/** The four sliders of the Light part, from top to bottom. */
export const TONE_SLIDERS = ['exposure', 'contrast', 'shadows', 'highlights'] as const
export type ToneSlider = (typeof TONE_SLIDERS)[number]
/** The three sliders of crop mode. */
export const SHAPE_SLIDERS = ['straighten', 'vertical', 'horizontal'] as const
export type ShapeSlider = (typeof SHAPE_SLIDERS)[number]
export type EditSlider = ToneSlider | ShapeSlider | EndPointName

/** Tenths of a stop: 5 stops to either side. */
export const EXPOSURE_RANGE = { min: -50, max: 50, step: 1 } as const

const RANGES: Record<EditSlider, Range> = {
  exposure: EXPOSURE_RANGE,
  contrast: SLIDER_RANGE,
  shadows: SLIDER_RANGE,
  highlights: SLIDER_RANGE,
  black_point: END_POINT_RANGE,
  white_point: END_POINT_RANGE,
  straighten: STRAIGHTEN_RANGE,
  vertical: LEAN_RANGE,
  horizontal: LEAN_RANGE,
}
export const rangeOf = (name: EditSlider): Range => RANGES[name]

const isPoint = (name: EditSlider): name is EndPointName =>
  name === 'black_point' || name === 'white_point'

/** Where a slider stands. A point that the photo has not is its preset's. */
export const sliderValue = (
  edit: EditDocument,
  points: PresetEndPoints | null,
  name: EditSlider,
): number => (isPoint(name) ? (edit[name] ?? points?.[name] ?? 0) : edit[name])

/** A slider moved, as far as it goes. A point at "Off" is no choice where no preset has one. */
export function withSlider(
  edit: EditDocument,
  name: EditSlider,
  value: number,
): Partial<EditDocument> {
  const { min, max } = RANGES[name]
  const now = Math.min(max, Math.max(min, Math.round(value)))
  return { [name]: isPoint(name) && now === 0 && edit.preset === null ? null : now }
}

/** A slider put back: to 0, or to the preset's point. */
export const putBack = (name: EditSlider): Partial<EditDocument> => ({
  [name]: isPoint(name) ? null : 0,
})

/** The document that changes nothing: what a photo without an edit has. */
export const NO_EDIT: EditDocument = Object.freeze({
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
  ...NO_SHAPE,
})

export const shapeOf = (edit: EditDocument): Shape => ({
  turn: edit.turn,
  straighten: edit.straighten,
  vertical: edit.vertical,
  horizontal: edit.horizontal,
  crop: edit.crop,
  ratio: edit.ratio,
  ratio_turned: edit.ratio_turned,
  beyond_camera: edit.beyond_camera,
})

/**
 * Whether the picture shows anything of the shape but its quarter turns, which are no part of a
 * crop. "Free" alone, with no crop drawn, is nothing.
 */
export const hasCrop = (shape: Shape): boolean =>
  !isStraight(shape) ||
  shape.crop !== null ||
  shape.ratio_turned ||
  (shape.ratio !== 'free' && shape.ratio !== 'original')

/**
 * The document with no trace of a crop that does nothing, so a photo is not "edited" by it. A crop
 * dragged out to the whole photo is nothing on a shot with one file. With two files the crop's room
 * can be larger than the camera's picture, so there it is something (`changes_the_photo` in
 * `src/image_roll/finished/freeze.py` has the same rule).
 */
export function tidy(edit: EditDocument, oneFile = false): EditDocument {
  const now =
    oneFile && sameCrop(edit.crop, WHOLE) ? { ...edit, crop: null, beyond_camera: false } : edit
  return hasCrop(shapeOf(now)) ? now : { ...now, ...NO_CROP }
}

const sameCrop = (one: Rect | null, other: Rect | null): boolean =>
  one === other ||
  (one !== null &&
    other !== null &&
    one.left === other.left &&
    one.top === other.top &&
    one.width === other.width &&
    one.height === other.height)

/** Whether two shapes keep the same part, whichever way up. */
const sameButTurned = (from: Shape, other: Shape): boolean => {
  const one = turned(from, other.turn - from.turn)
  if (!hasCrop(one) && !hasCrop(other)) return true
  return (
    one.straighten === other.straighten &&
    one.vertical === other.vertical &&
    one.horizontal === other.horizontal &&
    one.ratio === other.ratio &&
    one.ratio_turned === other.ratio_turned &&
    one.beyond_camera === other.beyond_camera &&
    sameCrop(one.crop, other.crop)
  )
}

type PhotoCurve = Pick<EditDocument, 'darkest' | 'lightest' | 'points'>

export const sameCurveOf = (one: PhotoCurve, other: PhotoCurve): boolean =>
  one.darkest === other.darkest &&
  one.lightest === other.lightest &&
  one.points.length === other.points.length &&
  one.points.every(([x, y], at) => x === other.points[at]![0] && y === other.points[at]![1])

/**
 * How many changes lie between two edits, as a person counts them: the preset is one, each slider
 * and each of the two points one, the whole curve one, the crop with its three sliders one, and
 * the quarter turns one. A crop that only turned with its photo is no change of its own.
 */
export const changesBetween = (one: EditDocument, other: EditDocument): number =>
  Number(one.preset !== other.preset) +
  TONE_SLIDERS.filter((name) => one[name] !== other[name]).length +
  END_POINTS.filter((name) => one[name] !== other[name]).length +
  Number(!sameCurveOf(one, other)) +
  Number(one.turn !== other.turn) +
  Number(!sameButTurned(shapeOf(one), shapeOf(other)))

export const sameEdit = (one: EditDocument, other: EditDocument): boolean =>
  changesBetween(one, other) === 0

export const hasTones = (edit: EditDocument): boolean =>
  changesBetween({ ...edit, preset: null, ...NO_SHAPE }, NO_EDIT) > 0

export const isEdited = (edit: EditDocument): boolean => !sameEdit(edit, NO_EDIT)

// ---- Which file, and where it lies ------------------------------------------------------------

/** The files of a shot that an edit can read. One of the two is there. */
export interface EditFiles {
  raw: ShotFile | null
  /** The camera's own picture: a JPG or a HEIC. */
  camera: ShotFile | null
}

export const editFiles = (files: readonly ShotFile[]): EditFiles => ({
  raw: files.find(({ kind }) => kind === 'raw') ?? null,
  camera: files.find(({ kind }) => kind === 'rendered') ?? null,
})

export type Source = 'raw' | 'camera'

/** The file that shows an edit (ADR-0043): the RAW for a preset or a tone, else the camera's own. */
export function sourceOf(edit: EditDocument, files: EditFiles): Source {
  if (files.raw === null) return 'camera'
  return files.camera === null || edit.preset !== null || hasTones(edit) ? 'raw' : 'camera'
}

/** The format as a person says it: "JPG" or "HEIC". */
export const formatWord = (file: ShotFile): string =>
  /^hei[cf]$/i.test(file.format) ? 'HEIC' : 'JPG'

/** The shot's frame, and where the file on show lies in it, before the edit's quarter turns. */
export interface Lying {
  frame: Frame
  place: Rect
}

/** The two as they are seen after so many quarter turns: what a hand on the crop works in. */
export const turnedLying = ({ frame, place }: Lying, turn: number): Lying => ({
  frame: turnedFrame(frame, turn),
  place: turnedRect(place, turn),
})

/**
 * Where the file on show lies in the frame that a crop is measured in.
 *
 * `raw` is the size of the RAW's picture, and null while nobody knows it: the picture on show is the
 * frame then. `placed` is what the server measured for the RAW, and null when the two files could
 * not be lined up. What a crop means then is open (docs/brand-design.md §10, call 146), and this
 * function alone decides it: the whole RAW is the frame, and the view says "Check the crop".
 */
export function lying(
  source: Source,
  raw: Size | null,
  camera: Size | null,
  placed: Rect | null,
): Lying | null {
  if (source === 'raw') {
    if (raw === null) return null
    if (camera === null || placed === null) return { frame: frameOf(raw), place: WHOLE }
    return { frame: frameOf(raw, camera), place: placed }
  }
  if (camera === null) return null
  const frame = frameOf(raw ?? camera, camera)
  return { frame, place: frame.camera }
}

/** The file's own pixels, upright by its EXIF and before any turn of the edit. exiftool gives the sides as they are stored. */
export function fullSize(file: ShotFile | null, seen: Size | null): Size | null {
  const { width, height } = file?.metadata ?? { width: null, height: null }
  if (width === null || height === null) return null
  const turned = seen !== null && width > height !== seen.width > seen.height
  return turned && seen.width !== seen.height ? { width: height, height: width } : { width, height }
}

// ---- In words ---------------------------------------------------------------------------------

/** Tenths with their sign and one place at every value: "+0.7", "−1.3", "0.0". */
export const tenths = (value: number): string => {
  const words = (Math.abs(value) / 10).toFixed(1)
  return value > 0 ? `+${words}` : value < 0 ? `−${words}` : words
}
export const stops = (value: number): string => `${tenths(value)} EV`
export const degrees = (value: number): string => `${tenths(value)}°`

const RATIO_WORDS: Partial<Record<Ratio, string>> = { free: 'Free', original: 'Original' }

/** A ratio as it lies on this photo: "4:3", and "3:4" on an upright photo or when it is turned. */
export function ratioWord(ratio: Ratio, turned: boolean, upright: boolean): string {
  const word = RATIO_WORDS[ratio]
  if (word !== undefined) return word
  return turned === upright ? ratio : ratio.split(':').reverse().join(':')
}

export const sizeWord = ({ width, height }: Size): string => `${width} × ${height}`

/** Quarter turns, clockwise: "90°". */
export const quarters = (turn: number): string => `${turn * 90}°`

/** The parts of "4:3 · 5410 × 4057 · +2.6° · vertical +46", as the turned photo is seen. Empty for a photo that is not cropped. */
export function shapeWords(shape: Shape, lies: Lying | null, full: Size | null): string[] {
  if (!hasCrop(shape)) return []
  const upright = lies !== null && isUpright(turnedFrame(lies.frame, shape.turn), shape.turn)
  return [
    ratioWord(shape.ratio, shape.ratio_turned, upright),
    ...(lies && full ? [sizeWord(cut(shape, full, lies.frame, lies.place))] : []),
    ...(shape.straighten === 0 ? [] : [degrees(shape.straighten)]),
    ...(shape.vertical === 0 ? [] : [`vertical ${signed(shape.vertical)}`]),
    ...(shape.horizontal === 0 ? [] : [`horizontal ${signed(shape.horizontal)}`]),
  ]
}

/**
 * The same for a saved edit, from what a shot says of itself: nothing is asked for its RAW. The RAW
 * is taken to fill its frame, which it does but for what the camera's lens correction moved.
 */
export function savedShapeWords(edit: ShotEdit, files: EditFiles): string[] {
  const source = sourceOf(edit.document, files)
  const camera = fullSize(files.camera, edit.frame ?? null)
  // The server's frame is the reduced picture's size once that is there, so the file's own goes first.
  const raw = fullSize(files.raw, edit.frame ?? camera)
  const lies = lying(source, raw ?? edit.frame ?? null, camera, WHOLE)
  return shapeWords(shapeOf(edit.document), lies, source === 'raw' ? raw : camera)
}
