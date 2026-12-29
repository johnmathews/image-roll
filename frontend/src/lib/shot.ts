/** What a shot's tile and its detail view both say about it, worked out from the API's fields. */
import type { FoundState, Shot } from '@/api/types'

import * as copy from './copy'
import { videoLength, wholeScore } from './format'
import { isVideo } from './navigation'

/**
 * The tag at the top left of the photo: the analysis's suggestion, or none. A photo `alone` in its
 * group is not "Suggested", for there was nothing to choose it from. It can be a "Suggested skip".
 */
export function suggestionOf(
  shot: Pick<Shot, 'analysis'>,
  alone = false,
): { text: string; pick: boolean } | null {
  if (shot.analysis?.suggestion === 'pick') {
    return alone ? null : { text: copy.tile.suggested, pick: true }
  }
  if (shot.analysis?.suggestion === 'skip') {
    return { text: copy.tile.suggestedSkip, pick: false }
  }
  return null
}

/**
 * The reasons, as the API returns them: each signal's reason, then why the analysis suggests a
 * skip when that says something more ("Exact duplicate").
 */
export function reasonsOf(shot: Pick<Shot, 'analysis'>): string[] {
  const analysis = shot.analysis
  if (!analysis) return []
  const reasons = [...analysis.reasons]
  const why = analysis.suggestion === 'skip' ? analysis.suggestion_reason : null
  if (why && !reasons.includes(why)) reasons.push(why)
  return reasons
}

/** The score as the caption shows it, or null for a shot with none. */
export const scoreOf = (shot: Pick<Shot, 'analysis'>): number | null =>
  shot.analysis?.score == null ? null : wholeScore(shot.analysis.score)

/** "2 of 5", or null for a shot with no rank. */
export function rankOf(shot: Pick<Shot, 'analysis'>, ranked: number): string | null {
  const rank = shot.analysis?.rank
  return rank == null ? null : copy.tile.rank(rank, ranked)
}

/**
 * A video's resolution class: the long edge in thousands with a K from 3840 pixels up (4K, 6K,
 * 8K), else the short edge with a p (1080p). Null without a resolution.
 */
export function resolutionClass(size: { width: number; height: number } | null): string | null {
  if (size === null) return null
  const long = Math.max(size.width, size.height)
  return long >= 3840 ? `${Math.round(long / 1000)}K` : `${Math.min(size.width, size.height)}p`
}

/** The tag at the bottom left of the photo: "RAW+JPG", or a video's "MOV 4K" (VideoTile). */
export function formatTagOf(shot: Pick<Shot, 'shape' | 'format_label' | 'resolution'>): string {
  const size = isVideo(shot) ? resolutionClass(shot.resolution) : null
  return size === null ? shot.format_label : `${shot.format_label} ${size}`
}

/**
 * What the photo says of its edit, or null without one: "Edited", or "Edit not shown" when the
 * plain photo is there for a reason (docs/api.md §4.5.1 item 4). One that is on its way is "Edited",
 * and so is a shot with no photo on show, `missing`: the tag then says only that it has edits.
 * While the RAW file is not ready the picture is a quick version, and `small` is its tag on a tile.
 */
export function editTagOf(
  shot: Pick<Shot, 'edited' | 'edited_pictures'>,
  { missing = false, small = false } = {},
): string | null {
  if (!shot.edited) return null
  if (missing) return copy.edit.tag
  if (shot.edited_pictures?.problem) return copy.edit.notShown
  if (shot.edited_pictures?.quick) return small ? copy.edit.quickTile : copy.edit.quick
  return copy.edit.tag
}

/** "0:42" for a video, or null. A Live Photo's clip is part of a photo and shows no length. */
export const lengthOf = (shot: Pick<Shot, 'shape' | 'duration_seconds'>): string | null =>
  isVideo(shot) && shot.duration_seconds !== null ? videoLength(shot.duration_seconds) : null

/**
 * Why a shot has no score, in the caption's words: a video is never scored, a roll waiting for
 * analysis is "Not scored yet", and a shot the analysis could not read is "Not scored".
 */
export function unscoredOf(shot: Pick<Shot, 'analysis' | 'shape'>): string | null {
  if (isVideo(shot)) return copy.tile.notScored
  if (shot.analysis === null) return copy.tile.notScoredYet
  return shot.analysis.score === null ? copy.tile.notScored : null
}

/**
 * True when the shot is kept. In review that is its decision. Past review it is what the
 * approval did (`outcome`): a roll approved with keep everything, or by a release before
 * ADR-0013, kept shots that were never marked keep.
 */
export const isKept = (shot: Pick<Shot, 'decision' | 'outcome'>): boolean =>
  shot.outcome === null ? shot.decision === 'keep' : shot.outcome === 'kept'

/**
 * The state a shot shows (ADR-0056): Kept, else Rejected once it was viewed and Not viewed until then.
 * Past review the approval kept it or did not, so no shot is Not viewed any more.
 */
export const stateIs = (shot: Pick<Shot, 'decision' | 'outcome' | 'viewed'>): FoundState =>
  isKept(shot) ? 'kept' : shot.outcome !== null || shot.viewed ? 'rejected' : 'not_viewed'

/** How a state is written wherever it stands: its word, its glyph, and the type and colour of both. */
export interface StateLook {
  word: string
  glyph: 'kept' | 'rejected' | 'not-viewed'
  tone: string
}
export const STATE_LOOKS: Readonly<Record<FoundState, StateLook>> = {
  kept: { word: copy.STATE_WORDS.kept, glyph: 'kept', tone: 'caption-strong text-keep' },
  rejected: {
    word: copy.STATE_WORDS.rejected,
    glyph: 'rejected',
    tone: 'caption-strong text-reject',
  },
  not_viewed: {
    word: copy.STATE_WORDS.not_viewed,
    glyph: 'not-viewed',
    tone: 'caption text-ink-secondary',
  },
}
export const stateOf = (shot: Pick<Shot, 'decision' | 'outcome' | 'viewed'>): StateLook =>
  STATE_LOOKS[stateIs(shot)]

/**
 * The stars a shot shows after "Kept", or null for none (mockup 261216-star-ratings). Only a kept
 * shot has stars, on a roll past review too; a rating outside 1 to 5 is shown as none.
 */
export function starsOf(shot: Pick<Shot, 'decision' | 'outcome' | 'rating'>): number | null {
  const rating = shot.rating ?? null
  if (!isKept(shot) || rating === null) return null
  return Number.isInteger(rating) && rating >= 1 && rating <= 5 ? rating : null
}
