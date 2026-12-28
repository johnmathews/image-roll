/** What a photo's edit sets, in the shot detail's words (components/ShotDetail/README.md, item 7). */
import type { ShotEdit } from '@/api/types'

import * as copy from './copy'
import {
  type EditFiles,
  NO_EDIT,
  TONE_SLIDERS,
  quarters,
  sameCurveOf,
  savedShapeWords,
  stops,
  tidy,
} from './edit'
import { END_POINTS, signed } from './tone'

export interface EditRow {
  name: string
  value: string
  /** A preset's name is words. Everything else is a figure. */
  words?: boolean
}

/** No rows for a photo that does not count as edited: a stored crop of all of it is not listed. */
export function editRows(edit: ShotEdit, files: EditFiles): EditRow[] {
  const document = tidy(edit.document, files.raw === null || files.camera === null)
  const E = copy.edit
  const shape = savedShapeWords({ ...edit, document }, files)
  return [
    ...(document.turn === 0 ? [] : [{ name: E.turned, value: quarters(document.turn) }]),
    ...(document.preset === null ? [] : [{ name: E.preset, value: document.preset, words: true }]),
    ...TONE_SLIDERS.filter((name) => document[name] !== 0).map((name) => ({
      name: E.names[name],
      value: name === 'exposure' ? stops(document[name]) : signed(document[name]),
    })),
    ...(sameCurveOf(document, NO_EDIT)
      ? []
      : [{ name: E.tabs.curve, value: E.curve.points(document.points.length) }]),
    ...END_POINTS.flatMap((name) => {
      const point = document[name]
      const { names, value } = copy.presets.clipping
      return point === null ? [] : [{ name: names[name], value: value(point) }]
    }),
    ...(shape.length === 0 ? [] : [{ name: E.crop, value: shape.join(' · ') }]),
  ]
}
