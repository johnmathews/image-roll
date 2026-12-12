import { describe, expect, it } from 'vitest'

import type { Suggestion } from '@/api/types'
import { isKept, reasonsOf, stateOf, suggestionOf } from '@/lib/shot'

import { shot, video } from './fixtures'

const withAnalysis = (
  reasons: string[],
  suggestion_reason: string | null,
  suggestion: Suggestion = 'none',
) => {
  const base = shot(1)
  return {
    analysis: {
      ...base.analysis!,
      reasons,
      suggestion,
      suggestion_reason,
    },
  }
}

describe('reasonsOf', () => {
  it('reads Blurry alone for a blurry shot, as the API sends it', () => {
    expect(reasonsOf(withAnalysis([], 'Blurry', 'skip'))).toEqual(['Blurry'])
  })

  it('reads Soft alone for a soft shot', () => {
    expect(reasonsOf(withAnalysis(['Soft'], null))).toEqual(['Soft'])
  })

  it('reads nothing for a sharp shot', () => {
    expect(reasonsOf(withAnalysis([], null))).toEqual([])
  })

  it('adds why a skip is suggested after the signals’ reasons, once', () => {
    expect(reasonsOf(withAnalysis(['Soft'], 'Exact duplicate', 'skip'))).toEqual([
      'Soft',
      'Exact duplicate',
    ])
    expect(reasonsOf(withAnalysis(['Blurry'], 'Blurry', 'skip'))).toEqual(['Blurry'])
  })

  it('leaves out the suggestion’s reason for a pick and for no suggestion', () => {
    expect(reasonsOf(withAnalysis([], 'Best of 3', 'pick'))).toEqual([])
    expect(reasonsOf(withAnalysis([], 'Blurry', 'none'))).toEqual([])
  })
})

describe('suggestionOf', () => {
  it('tags a pick and a suggested skip, and nothing else', () => {
    expect(suggestionOf(withAnalysis([], null, 'pick'))).toEqual({ text: 'Pick', pick: true })
    expect(suggestionOf(withAnalysis([], 'Blurry', 'skip'))).toEqual({
      text: 'Suggested skip',
      pick: false,
    })
    expect(suggestionOf(withAnalysis([], null, 'none'))).toBeNull()
    expect(suggestionOf({ analysis: null })).toBeNull()
  })
})

describe('stateOf', () => {
  it('knows two states: kept and undecided', () => {
    expect(stateOf(shot(1, { decision: 'keep' }))).toEqual({ word: 'Kept', glyph: 'kept' })
    expect(stateOf(shot(1))).toEqual({ word: 'Undecided', glyph: 'undecided' })
  })

  it('says Video for an undecided video, and Kept for a kept one', () => {
    expect(stateOf(video(2))).toEqual({ word: 'Video', glyph: null })
    expect(stateOf(video(2, { decision: 'keep' }))).toEqual({ word: 'Kept', glyph: 'kept' })
  })

  it('follows what the approval did past review, never the decision', () => {
    // Kept by keep everything, or by a release before ADR-0013: never marked keep.
    expect(stateOf(shot(1, { outcome: 'kept' }))).toEqual({ word: 'Kept', glyph: 'kept' })
    expect(stateOf(video(2, { outcome: 'kept' }))).toEqual({ word: 'Kept', glyph: 'kept' })
    for (const outcome of ['not_kept', 'set_aside', 'deleted'] as const) {
      expect(stateOf(shot(1, { outcome })), outcome).toEqual({ word: 'Not kept', glyph: null })
      expect(stateOf(video(2, { outcome })), outcome).toEqual({ word: 'Not kept', glyph: null })
      // A keep the approval did not honour does not show as kept.
      expect(stateOf(shot(1, { decision: 'keep', outcome })), outcome).toEqual({
        word: 'Not kept',
        glyph: null,
      })
    }
  })

  it('knows a kept shot by its decision in review and by its outcome past it', () => {
    expect(isKept(shot(1))).toBe(false)
    expect(isKept(shot(1, { decision: 'keep' }))).toBe(true)
    expect(isKept(shot(1, { outcome: 'kept' }))).toBe(true)
    expect(isKept(shot(1, { decision: 'keep', outcome: 'set_aside' }))).toBe(false)
    expect(isKept(shot(1, { decision: 'keep', outcome: 'kept' }))).toBe(true)
  })

  it('leaves a suggested skip undecided: a hint is never a state', () => {
    const hinted = { ...shot(1), ...withAnalysis([], 'Blurry', 'skip') }
    expect(stateOf(hinted)).toEqual({ word: 'Undecided', glyph: 'undecided' })
  })
})
