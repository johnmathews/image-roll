/** What the Presets page works out from a preset check (docs/api.md §4.19), with no words in it. */
import type {
  Preset,
  PresetCheck,
  PresetLimits,
  PresetPhoto,
  PresetPicture,
  PresetResult,
} from '@/api/types'

/** The step of the scale a score is on: under 1, up to 2, up to 5, over 5. It is no limit. */
export type Step = 'none' | 'just' | 'glance' | 'another'

/** The scores come with one decimal, so 2 is "just visible" and 2.1 is not. */
export function stepOf(score: number): Step {
  if (score < 1) return 'none'
  if (score <= 2) return 'just'
  return score <= 5 ? 'glance' : 'another'
}

/** Where a picture of a result is. The key and the kind are the API's own, never a name. */
export const pictureUrl = (key: string, kind: PresetPicture): string =>
  `/api/presets/pictures/${encodeURIComponent(key)}/${kind}`

export interface PresetCounts {
  presets: number
  pass: number
  fail: number
  /** Every preset without a verdict, whatever the reason. */
  unfinished: number
}

/** The counts in the page's head. The photos with no preset are no preset. */
export function presetCounts(check: PresetCheck): PresetCounts {
  const named = check.presets.filter((preset) => preset.name !== null)
  const pass = named.filter((preset) => preset.verdict === 'passes').length
  const fail = named.filter((preset) => preset.verdict === 'fails').length
  return { presets: named.length, pass, fail, unfinished: named.length - pass - fail }
}

/** A preset's photos by how they did. Every photo is in one of the first five. */
export interface Tally {
  passing: number
  /** Over a limit, the bad ones among them. */
  failing: number
  /** Its two versions could not be compared, or nothing says why it has no figures. */
  uncompared: number
  /** Without an export from the editor. */
  missing: number
  waiting: number
  badly: PresetPhoto[]
}

export function tallyOf(preset: Preset): Tally {
  const { photos } = preset
  const n = (state: PresetPhoto['state']): number =>
    photos.filter((photo) => photo.state === state).length
  return {
    passing: n('passes'),
    failing: n('fails'),
    uncompared: n('not_judged') + n('chart_missing'),
    missing: n('photo_missing'),
    waiting: n('waiting'),
    badly: photos.filter((photo) => photo.badly),
  }
}

/**
 * The count beside a preset's word, which counts that word: how many pass, how many fail, or how
 * many are done. A preset that only its bad photos fail counts those. Null when there is nothing
 * to count.
 */
export function countOf(preset: Preset): { n: number; of: number } | { badly: number } | null {
  const { passing, waiting, badly } = tallyOf(preset)
  const of = preset.count
  if (preset.verdict === null || (preset.name === null && waiting > 0)) {
    return waiting > 0 ? { n: of - waiting, of } : null
  }
  if (preset.name === null || preset.verdict === 'passes') return { n: passing, of }
  return preset.not_passing > preset.may_fail
    ? { n: preset.not_passing, of }
    : { badly: badly.length }
}

/** The preset and the photo on screen. */
export interface Place {
  preset: number
  photo: number
}

export const hasResult = (preset: Preset | undefined): boolean =>
  preset?.photos.some((photo) => photo.result !== null) ?? false

/**
 * Where the page opens: at the first failure, as that is what a check is read for. While a check
 * runs and nothing fails yet, it opens where there is something to see: the check begins with
 * "No preset", and a named one can stay empty for many minutes.
 */
export function firstPlace(check: PresetCheck): Place {
  const named = check.presets.findIndex((preset) => preset.name !== null)
  const failing = check.presets.findIndex(
    (preset) => preset.name !== null && preset.verdict === 'fails',
  )
  if (failing === -1 && check.running !== null) {
    const seen = check.presets.findIndex((preset) => preset.name !== null && hasResult(preset))
    const preset = seen !== -1 ? seen : check.presets.findIndex(hasResult)
    const photos = check.presets[preset]?.photos ?? []
    if (preset !== -1) {
      return { preset, photo: photos.findIndex((photo) => photo.result !== null) }
    }
  }
  const preset = failing !== -1 ? failing : Math.max(0, named)
  return { preset, photo: failingPhoto(check.presets[preset]) }
}

/** A bad one before the rest, then one over a limit, then one that only counts as failing. */
function failingPhoto(preset: Preset | undefined): number {
  const photos = preset?.photos ?? []
  for (const fails of [
    (photo: PresetPhoto) => photo.badly,
    (photo: PresetPhoto) => photo.state === 'fails',
    (photo: PresetPhoto) => photo.state === 'photo_missing' || photo.state === 'not_judged',
  ]) {
    const at = photos.findIndex(fails)
    if (at !== -1) return at
  }
  return 0
}

/** The same photo in another preset, or that preset's first. */
export function photoIn(preset: Preset | undefined, name: string | undefined): number {
  return Math.max(0, preset?.photos.findIndex((photo) => photo.name === name) ?? 0)
}

/** A photo by its name, with the place it had. */
export interface PhotoPlace {
  at: number
  name: string
}

/** Where a photo is now, or -1. Two can carry one name, so its old place goes first. */
export const photoPlace = (photos: readonly PresetPhoto[], { at, name }: PhotoPlace): number =>
  photos[at]?.name === name ? at : photos.findIndex((photo) => photo.name === name)

/** The same place in a newer check, where presets and photos may have come or gone. */
export function samePlace(before: PresetCheck | null, place: Place, now: PresetCheck): Place {
  const preset = before?.presets[place.preset]
  const at = now.presets.findIndex((each) => each.id === preset?.id)
  if (preset === undefined || at === -1) return firstPlace(now)
  const photo = preset.photos[place.photo]?.name
  // Two photos can carry one name when their files differ in a character no page can show.
  if (now.presets[at]?.photos[place.photo]?.name === photo)
    return { preset: at, photo: place.photo }
  return { preset: at, photo: photoIn(now.presets[at], photo) }
}

/** The result of the same photo with no preset, to tell a preset's fault from the engine's. */
export function plainResult(check: PresetCheck, photo: PresetPhoto): PresetResult | null {
  const plain = check.presets.find((preset) => preset.name === null)
  return plain?.photos.find((each) => each.name === photo.name)?.result ?? null
}

/**
 * A photo's proportions, from whichever preset has a picture of it. So the box, and what
 * stands under it, keeps its place in a preset where the photo was not judged.
 */
export function proportions(check: PresetCheck, name: string | undefined): number | null {
  for (const { photos } of check.presets) {
    const result = photos.find((photo) => photo.name === name)?.result
    if (result) return result.width / result.height
  }
  return null
}

export const passes = (result: PresetResult, limits: PresetLimits): boolean =>
  result.typical <= limits.typical && result.worst <= limits.worst

/**
 * The shares of the map's three steps in whole percent, which add up to 100. A share that is
 * not nothing is never shown as 0: the map draws it.
 */
export function wholeShares(
  result: PresetResult,
): Record<'within' | 'seen' | 'over', number | 'less'> {
  const whole = (share: number): number | 'less' =>
    share > 0 && share < 0.005 ? 'less' : Math.round(share * 100)
  const seen = whole(result.seen)
  const over = whole(result.over)
  const rest = 100 - (seen === 'less' ? 0 : seen) - (over === 'less' ? 0 : over)
  return { within: result.within > 0 ? (rest > 0 ? rest : 'less') : 0, seen, over }
}
