/** What the Presets page works out from a preset check (docs/api.md §4.19), with no words in it. */
import type { Preset, PresetCheck, PresetPhoto, PresetPicture, PresetResult } from '@/api/types'

/** The step of the scale a score is on: under 1, up to 2, up to 5, over 5. */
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
  const pass = named.filter((preset) => preset.state === 'passes').length
  const fail = named.filter((preset) => preset.state === 'fails').length
  return { presets: named.length, pass, fail, unfinished: named.length - pass - fail }
}

export const passing = (preset: Preset): number =>
  preset.photos.filter((photo) => photo.state === 'passes').length

/** The preset and the photo on screen. */
export interface Place {
  preset: number
  photo: number
}

/** Where the page opens: at the first failure, as that is what a check is read for. */
export function firstPlace(check: PresetCheck): Place {
  const named = check.presets.findIndex((preset) => preset.name !== null)
  const failing = check.presets.findIndex(
    (preset) => preset.name !== null && preset.state === 'fails',
  )
  const preset = failing !== -1 ? failing : Math.max(0, named)
  return { preset, photo: failingPhoto(check.presets[preset]) }
}

const failingPhoto = (preset: Preset | undefined): number =>
  Math.max(0, preset?.photos.findIndex((photo) => photo.state === 'fails') ?? 0)

/** The same photo in another preset, or that preset's first. */
export function photoIn(preset: Preset | undefined, name: string | undefined): number {
  return Math.max(0, preset?.photos.findIndex((photo) => photo.name === name) ?? 0)
}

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

export const passes = (result: PresetResult, limits: PresetCheck['limits']): boolean =>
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
