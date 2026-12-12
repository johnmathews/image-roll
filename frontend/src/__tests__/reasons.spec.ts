import { describe, expect, it } from 'vitest'

import { reasonsOf } from '@/lib/shot'
import { shot } from './fixtures'

const withAnalysis = (reasons: string[], suggestion_reason: string | null, suggestion = 'none') => {
  const base = shot(1)
  return {
    analysis: {
      ...base.analysis!,
      reasons,
      suggestion: suggestion as 'none' | 'pick' | 'reject',
      suggestion_reason,
    },
  }
}

describe('reasonsOf', () => {
  it('reads Blurry alone for a blurry shot, as the API sends it', () => {
    expect(reasonsOf(withAnalysis([], 'Blurry', 'reject'))).toEqual(['Blurry'])
  })

  it('reads Soft alone for a soft shot', () => {
    expect(reasonsOf(withAnalysis(['Soft'], null))).toEqual(['Soft'])
  })

  it('reads nothing for a sharp shot', () => {
    expect(reasonsOf(withAnalysis([], null))).toEqual([])
  })
})
