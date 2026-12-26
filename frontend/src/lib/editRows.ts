/** What a photo's edit sets, in the shot detail's words (components/ShotDetail/README.md, item 7). */
import type { ShotEdit } from '@/api/types'

import * as copy from './copy'
import { type EditFiles, TONE_SLIDERS, sameCurveOf, NO_EDIT, savedShapeWords, stops } from './edit'
import { END_POINTS, signed } from './tone'

export interface EditRow {
  name: string
  value: string
  /** A preset's name is words. Everything else is a figure. */
  words?: boolean
}

export function editRows(edit: ShotEdit, files: EditFiles): EditRow[] {
  const { document } = edit
  const E = copy.edit
  const shape = savedShapeWords(edit, files)
  return [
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
