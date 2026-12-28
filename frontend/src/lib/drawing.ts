/**
 * What an edit asks of the pixels, for the Edit view's drawing (`lib/drawingEngine.ts`). The server
 * gives the numbers that only it can know (docs/api.md §4.21, `drawing`), the document has the
 * person's, and here the two become one set. `src/image_roll/edit/` does the same for the finished
 * picture, and one file of cases holds the two together (`e2e/drawing.spec.ts`).
 */
import type { EditDocument, PresetLook } from '@/api/types'

import { type Ends, NO_LOOK, WHITE, lay, readAt, stretch, table } from './tone'

/** One preset that the photo can have, or, with `preset` null, the RAW without a preset. */
export interface DrawingLook {
  preset: string | null
  /** The address of its LUT. Null for the plain render, where no LUT fits. */
  lut: string | null
  /** The photo's own change by that LUT's rule: exposure in stops, and contrast as a factor. */
  stops: number
  contrast: number
  look: PresetLook
}

/** What `GET /api/shots/{id}/raw` says about drawing the photo, once its RAW is ready. */
export interface Drawing {
  /** How light the full render is and how far its tones spread, in stops. */
  tones: { light: number; spread: number }
  looks: DrawingLook[]
  /** Which LUTs of this camera are damaged, in sentences to show. Null when none is. */
  looks_problem: string | null
  /** Where the RAW lies in the shot's frame, or null with the reason when that can't be told. */
  place: { left: number; top: number; width: number; height: number } | null
  place_reason: { code: string; message: string } | null
}

/** Every number that the pixels need but the LUT's, for one photo with one edit. */
export interface PhotoTones {
  /** The one change before the LUT: exposure in stops, and contrast as a factor. */
  stops: number
  contrast: number
  /** The black and white points. They act on the ends of the picture after the LUT. */
  black_point: number
  white_point: number
  /** The sliders, the preset's curve and the photo's on top, at 257 evenly spaced tones. */
  table: number[]
}

type Toned = Omit<
  EditDocument,
  | 'preset'
  | 'turn'
  | 'straighten'
  | 'vertical'
  | 'horizontal'
  | 'crop'
  | 'ratio'
  | 'ratio_turned'
  | 'beyond_camera'
>

const within = (value: number): number => Math.min(100, Math.max(-100, value))

/** `from` is the preset's entry in `looks`, or null for a JPG or HEIC, which has no change and no LUT. */
export function photoTones(edit: Toned, from: Omit<DrawingLook, 'preset'> | null): PhotoTones {
  const base = from?.look ?? NO_LOOK
  const look: PresetLook = {
    ...base,
    shadows: within(base.shadows + edit.shadows),
    highlights: within(base.highlights + edit.highlights),
  }
  return {
    stops: (from?.stops ?? 0) + edit.exposure / 10,
    contrast: (from?.contrast ?? 1) * 2 ** (edit.contrast / 100),
    black_point: edit.black_point ?? base.black_point,
    white_point: edit.white_point ?? base.white_point,
    table: lay(table(look), edit),
  }
}

/** The entry of the edit's preset. Undefined when the photo can't have that preset any more. */
export const lookOf = (drawing: Drawing, preset: string | null): DrawingLook | undefined =>
  drawing.looks.find((look) => look.preset === preset)

/**
 * What each of the 256 tones after the LUT becomes, in whole tones: for the curve's histogram
 * (`countPainted` in `lib/histogram.ts`) and the count of clipped pixels (`lib/clipping.ts`).
 */
export function paintedTones(tones: PhotoTones, ends: Ends): number[] {
  const first = stretch(tones, ends)
  return Array.from({ length: WHITE + 1 }, (_, tone) =>
    Math.round(readAt(tones.table, first(tone / WHITE)) * WHITE),
  )
}
