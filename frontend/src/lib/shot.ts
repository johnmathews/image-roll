/** What a shot's tile and its detail view both say about it, worked out from the API's fields. */
import type { Shot } from '@/api/types'

import * as copy from './copy'
import { videoLength, wholeScore } from './format'
import { isVideo } from './navigation'

/** The tag at the top left of the photo: the analysis's suggestion, or none. */
export function suggestionOf(shot: Pick<Shot, 'analysis'>): { text: string; pick: boolean } | null {
  if (shot.analysis?.suggestion === 'pick') return { text: copy.tile.pick, pick: true }
  if (shot.analysis?.suggestion === 'reject') {
    return { text: copy.tile.suggestedReject, pick: false }
  }
  return null
}

/**
 * The reasons, as the API returns them: each signal's reason, then why the analysis suggests a
 * reject when that says something more ("Exact duplicate").
 */
export function reasonsOf(shot: Pick<Shot, 'analysis'>): string[] {
  const analysis = shot.analysis
  if (!analysis) return []
  const reasons = [...analysis.reasons]
  const why = analysis.suggestion === 'reject' ? analysis.suggestion_reason : null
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

/** The word and the glyph for a shot's state. An undecided video says "Video". */
export function stateOf(shot: Pick<Shot, 'decision' | 'shape'>): {
  word: string
  glyph: 'kept' | 'rejected' | 'undecided' | null
} {
  if (shot.decision === 'keep') return { word: copy.STATE_WORDS.keep, glyph: 'kept' }
  if (shot.decision === 'reject') return { word: copy.STATE_WORDS.reject, glyph: 'rejected' }
  if (isVideo(shot)) return { word: copy.tile.video, glyph: null }
  return { word: copy.STATE_WORDS.undecided, glyph: 'undecided' }
}
