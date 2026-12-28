/**
 * The edit of a photo that is not saved yet, kept for a reload of the page and for a login in
 * between (docs/frontend.md §18.1). It is in the tab's own storage, one entry per photo, as
 * `lib/keptSliders.ts` keeps a preset's look. A browser that keeps nothing loses it in a reload.
 */
import type { EditDocument } from '@/api/types'

import { NO_EDIT } from './edit'
import { RATIOS } from './shape'

/** The edit as it stands, the saved one that it started from, and that one's version. */
export interface KeptEdit {
  document: EditDocument
  from: EditDocument
  version: string | null
}

const KEY = 'image-roll-edit:'

const isWhole = (value: unknown, most: number, least = -most): boolean =>
  Number.isInteger(value) && (value as number) >= least && (value as number) <= most

const orNull = (value: unknown, most: number): boolean => value === null || isWhole(value, most, 0)

const isShare = (value: unknown): boolean =>
  typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 1

const isCrop = (value: unknown): boolean => {
  if (value === null) return true
  if (typeof value !== 'object') return false
  const crop = value as Record<string, unknown>
  return ['left', 'top', 'width', 'height'].every((side) => isShare(crop[side]))
}

const isPoint = (value: unknown): boolean =>
  Array.isArray(value) && value.length === 2 && value.every((tone) => isWhole(tone, 255, 0))

/** A document of an older version of the app, which had no turn: nobody had turned that photo. */
const withTurn = (value: unknown): unknown =>
  typeof value === 'object' && value !== null ? { turn: 0, ...value } : value

/** Whether this is a whole document as this release writes one. The server has the finer rules. */
function isDocument(value: unknown): value is EditDocument {
  if (typeof value !== 'object' || value === null) return false
  const found = value as Record<string, unknown>
  return (
    Object.keys(NO_EDIT).every((name) => name in found) &&
    (found.preset === null || typeof found.preset === 'string') &&
    isWhole(found.exposure, 50) &&
    ['contrast', 'shadows', 'highlights', 'vertical', 'horizontal'].every((name) =>
      isWhole(found[name], 100),
    ) &&
    isWhole(found.turn, 3, 0) &&
    isWhole(found.straighten, 150) &&
    orNull(found.darkest, 255) &&
    orNull(found.lightest, 255) &&
    orNull(found.black_point, 100) &&
    orNull(found.white_point, 100) &&
    Array.isArray(found.points) &&
    found.points.length <= 5 &&
    found.points.every(isPoint) &&
    isCrop(found.crop) &&
    (RATIOS as readonly unknown[]).includes(found.ratio) &&
    typeof found.ratio_turned === 'boolean' &&
    typeof found.beyond_camera === 'boolean'
  )
}

export function keepEdit(shot: number, kept: KeptEdit): void {
  try {
    sessionStorage.setItem(KEY + shot, JSON.stringify(kept))
  } catch {
    // Full, or turned off. An older one must not come back in place of this one.
    dropEdit(shot)
  }
}

/** What was kept for a photo, or null: also when it is nothing this app wrote. */
export function keptEdit(shot: number): KeptEdit | null {
  try {
    const found = JSON.parse(
      sessionStorage.getItem(KEY + shot) ?? 'null',
    ) as Partial<KeptEdit> | null
    const [document, from] = [withTurn(found?.document), withTurn(found?.from)]
    if (!isDocument(document) || !isDocument(from)) return null
    const version = found?.version
    return version === null || typeof version === 'string' ? { document, from, version } : null
  } catch {
    return null
  }
}

export function dropEdit(shot: number): void {
  try {
    sessionStorage.removeItem(KEY + shot)
  } catch {
    // Nothing was kept either.
  }
}

export function dropAllEdits(): void {
  try {
    for (const key of Object.keys(sessionStorage)) {
      if (key.startsWith(KEY)) sessionStorage.removeItem(key)
    }
  } catch {
    // Nothing was kept either.
  }
}
