/**
 * The scoring weights' rules (mockup 261217-weight-sliders, A; docs/api.md §4.8), pure and unit
 * tested: the sliders' ranges, the values the panel sends, which groups' suggestions a preview moves,
 * the preview laid over the sheet's sections, and the panel's message.
 *
 * A weight counts against the others: a shot's score is a weighted average, so only the ratios
 * between the weights matter (D16). Every weight slider runs 0 to 3, the blur floor 0 to 0.5.
 */
import type { Group, RollDetail, Shot, ShotAnalysis, Tuning, WeightValues } from '@/api/types'

import * as copy from './copy'
import type { ListCopy } from './copy'
import type { Section } from './sections'

/** How long a slider rests before the preview is asked for, in milliseconds. */
export const PREVIEW_PAUSE_MS = 250

export interface Range {
  min: number
  max: number
  step: number
}

export const WEIGHT_RANGE: Range = { min: 0, max: 3, step: 0.05 }
export const FLOOR_RANGE: Range = { min: 0, max: 0.5, step: 0.01 }

/** The reason a photo under the blur floor shows, as the API writes it (analysis.md §5). */
export const BLURRY = 'Blurry'

/** The weights of `signals`, in their order, and the blur floor: what the panel sends. */
export function valuesOf(
  tuning: Pick<Tuning, 'weights' | 'blur_floor'>,
  signals: readonly string[],
): WeightValues {
  return {
    weights: Object.fromEntries(signals.map((name) => [name, tuning.weights[name] ?? 0])),
    blur_floor: tuning.blur_floor,
  }
}

export const copyOf = (values: WeightValues): WeightValues => ({
  weights: { ...values.weights },
  blur_floor: values.blur_floor,
})

const close = (one: number, other: number): boolean => Math.abs(one - other) < 1e-9

/** True when both hold the same weights and floor. */
export function sameValues(one: WeightValues, other: WeightValues): boolean {
  const names = new Set([...Object.keys(one.weights), ...Object.keys(other.weights)])
  return (
    close(one.blur_floor, other.blur_floor) &&
    [...names].every((name) => close(one.weights[name] ?? 0, other.weights[name] ?? 0))
  )
}

/**
 * A slider's value on its step, with no float noise: 0.35, never 0.35000000000000003. A value
 * past the range's end stays where it is (the API takes any weight of 0 or more).
 */
export function onStep(value: number, range: Range): number {
  if (!Number.isFinite(value)) return range.min
  const stepped = Math.round(value / range.step) * range.step
  return Number(Math.max(range.min, stepped).toFixed(2))
}

/** Where a value sits on its slider, from 0 to 1, for the track's fill and the default's tick. */
export const fraction = (value: number, range: Range): number =>
  Math.min(1, Math.max(0, (value - range.min) / (range.max - range.min)))

/** A group whose suggestion the preview moves. The shots are named by their number on the roll. */
export interface PickChange {
  groupId: number
  /** "Group 8" */
  name: string
  /** The shot that is suggested now, by `frame`, or null when the group has none. */
  from: number | null
  /** The shot the preview suggests, or null when it leaves the group with none. */
  to: number | null
}

/** How many groups hold two photos or more: a photo alone shows no suggestion (call 195). */
export const groupsWithAChoice = (groups: readonly Group[]): number =>
  groups.filter(hasChoice).length

const hasChoice = (group: Group): boolean => group.shots.length > 1

/**
 * The groups whose suggestion differs between the sheet and the preview, in the sheet's order. A
 * photo alone in its group is left out.
 */
export function pickChanges(current: readonly Group[], previewed: readonly Group[]): PickChange[] {
  const after = new Map(previewed.map((group) => [group.id, group]))
  const changes: PickChange[] = []
  for (const group of current) {
    const next = after.get(group.id)
    if (next === undefined || !hasChoice(group)) continue
    if (next.pick_shot_id === group.pick_shot_id) continue
    const frame = (id: number | null): number | null =>
      id === null ? null : (group.shots.find((shot) => shot.id === id)?.frame ?? null)
    changes.push({
      groupId: group.id,
      name: copy.group.name(group.position),
      from: frame(group.pick_shot_id),
      to: frame(next.pick_shot_id),
    })
  }
  return changes
}

const shotsOf = (detail: Pick<RollDetail, 'groups' | 'not_scored'>): Shot[] => [
  ...detail.groups.flatMap((group) => group.shots),
  ...detail.not_scored,
]

/** How many photos read Blurry. */
export const blurryCount = (detail: Pick<RollDetail, 'groups' | 'not_scored'>): number =>
  shotsOf(detail).filter((shot) => shot.analysis?.reasons.includes(BLURRY)).length

/** How many shots the analysis ranked: the "936" in "Blurry photos: 12 of 936". */
export const rankedCount = (groups: readonly Group[]): number =>
  groups.reduce((sum, group) => sum + group.shots.length, 0)

/** Each shot's analysis in the preview, by shot id. */
export const analysisById = (
  detail: Pick<RollDetail, 'groups' | 'not_scored'>,
): Map<number, ShotAnalysis> =>
  new Map(
    shotsOf(detail).flatMap((shot) =>
      shot.analysis ? [[shot.id, shot.analysis] as [number, ShotAnalysis]] : [],
    ),
  )

/**
 * The photos "Keep suggested photos" keeps: those suggested on screen that are not kept yet, a photo
 * alone in its group included. While sliders are tried that is the preview's word, as the blue
 * borders are.
 */
export function suggestedToKeep(
  shots: readonly Shot[],
  previewed: Pick<RollDetail, 'groups' | 'not_scored'> | null,
): number[] {
  const now = previewed ? analysisById(previewed) : null
  return shots
    .filter((shot) => (now?.get(shot.id) ?? shot.analysis)?.suggestion === 'pick')
    .filter((shot) => shot.decision !== 'keep')
    .map((shot) => shot.id)
}

/**
 * The sheet's sections with the preview's rank, score, reasons and suggestion on each shot, and
 * a group's moved suggestion in its header. The shots keep their places, so the tags move and no
 * tile jumps while a slider moves. The shots are copies: a decision drawn on the sheet's own
 * shot shows here too, since the sections are built again when it changes.
 */
export function overlaySections(
  sections: readonly Section[],
  analysis: ReadonlyMap<number, ShotAnalysis>,
  changes: readonly PickChange[],
): Section[] {
  const moved = new Map(changes.map((change) => [`group-${change.groupId}`, change]))
  return sections.map((section) => {
    const change = moved.get(section.key)
    return {
      ...section,
      shots: section.shots.map((shot) => {
        const previewed = analysis.get(shot.id)
        return previewed ? { ...shot, analysis: previewed } : shot
      }),
      ...(change ? { move: copy.weights.move(change.from, change.to) } : {}),
    }
  })
}

/** What the panel's message says, and whether a request is on its way for it. */
export interface Summary {
  copy: ListCopy
  busy: boolean
}

export interface SummaryState {
  saving: boolean
  /** The roll and its group count once a save has re-ranked it, until a slider moves. */
  saved: { roll: string; groups: number | null } | null
  /** True when the sliders differ from the saved values. */
  changed: boolean
  /** True while a preview is asked for or on its way. */
  previewing: boolean
  /** The preview of the values on screen, or of the last values asked for. */
  preview: {
    changes: number
    total: number
    blurry: { now: number; was: number; shots: number } | null
  } | null
}

/** The panel's message: a heading and a list (foundations.md "Lists"). */
export function summary(state: SummaryState): Summary {
  if (state.saving) return { copy: copy.weights.savingNote, busy: true }
  if (state.saved)
    return { copy: copy.weights.saved(state.saved.roll, state.saved.groups), busy: false }
  if (!state.changed) return { copy: copy.weights.unchanged, busy: false }
  if (state.preview === null) return { copy: copy.weights.checking, busy: true }
  const { changes, total, blurry } = state.preview
  return { copy: copy.weights.preview(changes, total, blurry), busy: state.previewing }
}
