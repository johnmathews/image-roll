import { describe, expect, it } from 'vitest'

import type { Shot, Suggestion } from '@/api/types'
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
    expect(suggestionOf(withAnalysis([], null, 'pick'))).toEqual({ text: 'Suggested', pick: true })
    expect(suggestionOf(withAnalysis([], 'Blurry', 'skip'))).toEqual({
      text: 'Suggested skip',
      pick: false,
    })
    expect(suggestionOf(withAnalysis([], null, 'none'))).toBeNull()
    expect(suggestionOf({ analysis: null })).toBeNull()
  })
})

describe('stateOf', () => {
  const says = (each: Shot): [string, string] => [stateOf(each).word, stateOf(each).glyph]

  it('knows three states: kept, else rejected once it was viewed and not viewed until then', () => {
    expect(says(shot(1, { decision: 'keep' }))).toEqual(['Kept', 'kept'])
    expect(says(shot(1, { viewed: true }))).toEqual(['Rejected', 'rejected'])
    expect(says(shot(1))).toEqual(['Not viewed', 'not-viewed'])
    expect(stateOf(shot(1, { viewed: true })).tone).toContain('text-reject')
  })

  it('reads a video as it reads a photo (call 187)', () => {
    expect(says(video(2))).toEqual(['Not viewed', 'not-viewed'])
    expect(says(video(2, { viewed: true }))).toEqual(['Rejected', 'rejected'])
    expect(says(video(2, { decision: 'keep' }))).toEqual(['Kept', 'kept'])
  })

  it('follows what the approval did past review, never the decision, and never says Not viewed', () => {
    // Kept by keep everything, or by a release before ADR-0013: never marked keep.
    expect(says(shot(1, { outcome: 'kept' }))).toEqual(['Kept', 'kept'])
    for (const outcome of ['not_kept', 'set_aside', 'deleted'] as const) {
      expect(says(shot(1, { outcome }))).toEqual(['Rejected', 'rejected'])
      expect(says(video(2, { outcome }))).toEqual(['Rejected', 'rejected'])
    }
  })

  it('knows a kept shot by its decision in review and by its outcome past it', () => {
    expect(isKept(shot(1))).toBe(false)
    expect(isKept(shot(1, { decision: 'keep' }))).toBe(true)
    expect(isKept(shot(1, { outcome: 'kept' }))).toBe(true)
    expect(isKept(shot(1, { decision: 'keep', outcome: 'set_aside' }))).toBe(false)
    expect(isKept(shot(1, { decision: 'keep', outcome: 'kept' }))).toBe(true)
  })

  it('gives a suggested skip no state: a hint is never one', () => {
    expect(says({ ...shot(1), ...withAnalysis([], 'Blurry', 'skip') })).toEqual([
      'Not viewed',
      'not-viewed',
    ])
  })
})
