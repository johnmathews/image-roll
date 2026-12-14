// @vitest-environment node
// W29: the card copy's band. The states the server's runs make, and the words for each.
import { describe, expect, it } from 'vitest'

import type { ProgressRun } from '@/api/types'
import { analysingRolls, cardView, isActive } from '@/lib/card'
import * as copy from '@/lib/copy'

import { analysisRun, ingestRun } from './fixtures'

describe('the state of a card copy', () => {
  it('is nothing with no run, and nothing for an analysis with no ingest', () => {
    expect(cardView([])).toBeNull()
    expect(cardView([analysisRun({ roll: '2026-12-11_demo_01' })])).toBeNull()
  })

  it('lists the card with an empty bar and no time left yet', () => {
    const scanning = ingestRun({
      phase: 'scanning',
      files_done: null,
      files_total: null,
      bytes_done: null,
      bytes_total: null,
      bytes_per_second: null,
      eta_seconds: null,
    })
    expect(cardView([scanning])).toMatchObject({
      state: 'step',
      step: 'scanning',
      bar: 0,
      eta: null,
      files: null,
      bytes: null,
    })
  })

  it('reads checksumming and checking as the one check, with an empty bar', () => {
    for (const phase of ['checksumming', 'checking']) {
      const run = ingestRun({
        phase,
        files_done: 46,
        files_total: 120,
        bytes_done: 2_800_000_000,
        bytes_total: 7_400_000_000,
        eta_seconds: 1320,
      })
      expect(cardView([run])).toMatchObject({
        state: 'step',
        step: 'checking',
        bar: 0,
        files: { done: 46, total: 120 },
        bytes: null,
        speed: null,
        eta: 1320,
      })
    }
  })

  it('fills the bar with the bytes copied, and gives the figures and the speed', () => {
    const view = cardView([ingestRun()])
    expect(view).toMatchObject({
      state: 'step',
      step: 'copying',
      files: { done: 81, total: 1844 },
      bytes: { done: 4_800_000_000, total: 109_000_000_000 },
      speed: 85_000_000,
      eta: 1318,
      stalled: false,
    })
    expect(view?.state === 'step' && view.bar).toBeCloseTo(4.4, 1)
  })

  it('has a full bar while the files are grouped and the roll saved', () => {
    const grouping = ingestRun({
      phase: 'reading_metadata',
      files_done: 1120,
      files_total: 1844,
      bytes_done: null,
      bytes_total: null,
    })
    expect(cardView([grouping])).toMatchObject({
      step: 'reading_metadata',
      bar: 100,
      files: { done: 1120, total: 1844 },
      bytes: null,
    })
    const saving = ingestRun({ phase: 'saving', files_done: null, files_total: null })
    expect(cardView([saving])).toMatchObject({ step: 'saving', bar: 100, files: null })
  })

  it('makes no band for a phase it does not know', () => {
    expect(cardView([ingestRun({ phase: 'polishing' })])).toBeNull()
  })

  it('keeps the step of a stalled copy, with the time it last changed', () => {
    const run = ingestRun({ stalled: true, eta_seconds: null })
    expect(cardView([run])).toMatchObject({
      state: 'step',
      step: 'copying',
      stalled: true,
      updatedAt: run.updated_at,
    })
  })

  it('says a failed ingest failed, with the server’s error and its word on the card', () => {
    const error = { message: 'Couldn’t read the card.', hint: 'Run it again.', phase: 'copying' }
    const run = ingestRun({ phase: 'failed', ended_at: NOW, error, card_removable: false })
    expect(cardView([run])).toEqual({
      state: 'failed',
      runId: run.run_id,
      kind: 'ingest',
      roll: null,
      removable: false,
      error,
    })
  })

  it('says the roll is saved once the ingest ends and before its analysis starts', () => {
    expect(cardView([finished()])).toEqual({
      state: 'saved',
      runId: 'ingest-1',
      roll: '2026-12-13_x100vi_01',
    })
  })

  it('follows the analysis of the ingest’s roll, and frees the card when the server says so', () => {
    const analysis = analysisRun({
      roll: '2026-12-13_x100vi_01',
      files_done: 412,
      files_total: 936,
      eta_seconds: 336,
    })
    const view = cardView([finished({ card_removable: true }), analysis])
    expect(view).toMatchObject({
      state: 'analysing',
      runId: 'ingest-1',
      roll: '2026-12-13_x100vi_01',
      removable: true,
      shots: { done: 412, total: 936 },
      eta: 336,
      stalled: false,
    })
    expect(view?.state === 'analysing' && view.bar).toBeCloseTo(44, 0)
  })

  it('joins an analysis that started after the ingest ended, as the server does', () => {
    const late = analysisRun({ roll: 'another', started_at: LATER })
    expect(cardView([finished({ card_removable: true }), late])?.state).toBe('analysing')
    const early = analysisRun({ roll: 'another', started_at: EARLIER })
    expect(cardView([finished(), early])?.state).toBe('saved')
  })

  it('says the roll is ready once its analysis finishes', () => {
    const done = analysisRun({ roll: '2026-12-13_x100vi_01', phase: 'finished', ended_at: LATER })
    expect(cardView([finished({ card_removable: true }), done])).toEqual({
      state: 'ready',
      runId: 'ingest-1',
      roll: '2026-12-13_x100vi_01',
      removable: true,
    })
  })

  it('says a card with no new file made no roll', () => {
    const run = finished({ roll: null, card_removable: true })
    expect(cardView([run])).toEqual({ state: 'nothing_new', runId: 'ingest-1', removable: true })
  })

  it('says a failed analysis failed, with the roll and the card free', () => {
    const error = { message: 'No space left.', hint: null, phase: 'analysing' }
    const failed = analysisRun({
      roll: '2026-12-13_x100vi_01',
      phase: 'failed',
      ended_at: LATER,
      error,
    })
    expect(cardView([finished({ card_removable: true }), failed])).toEqual({
      state: 'failed',
      runId: 'ingest-1',
      kind: 'analysis',
      roll: '2026-12-13_x100vi_01',
      removable: true,
      error,
    })
  })

  it('shows the newest card copy', () => {
    const old = ingestRun({ run_id: 'old', phase: 'failed', started_at: EARLIER, ended_at: NOW })
    const now = ingestRun({ run_id: 'new', started_at: LATER })
    expect(cardView([old, now])).toMatchObject({ state: 'step', runId: 'new' })
  })
})

describe('the polls’ pace and the roll list', () => {
  it('is active while a run has not ended or an ingest waits for its analysis', () => {
    expect(isActive([])).toBe(false)
    expect(isActive([ingestRun()])).toBe(true)
    expect(isActive([finished()])).toBe(true)
    expect(isActive([finished({ card_removable: true })])).toBe(false)
    expect(isActive([finished({ roll: null })])).toBe(false)
    expect(isActive([ingestRun({ phase: 'failed', ended_at: NOW })])).toBe(false)
  })

  it('gives the roll list the figures of each roll being analysed', () => {
    const running = analysisRun({ roll: 'a', files_done: 412, files_total: 936 })
    const done = analysisRun({ roll: 'b', phase: 'finished', files_done: 9, files_total: 9 })
    const counting = analysisRun({ roll: 'c', files_done: null, files_total: null })
    expect(analysingRolls([running, done, counting, ingestRun()])).toEqual({
      a: { done: 412, total: 936 },
    })
  })
})

describe('the words of the band', () => {
  it('says the time left as people say it, never as a clock', () => {
    const cases: [number, string][] = [
      [1318, 'about 22 minutes'],
      [125, 'about 2 minutes'],
      [90, 'about 2 minutes'],
      [89, 'about 1 minute'],
      [60, 'about 1 minute'],
      [59, 'under a minute'],
      [0, 'under a minute'],
      [3600, 'about 1 hour'],
      [3900, 'about 1 hour 5 minutes'],
      [7190, 'about 2 hours'],
      [9000, 'about 2 hours 30 minutes'],
    ]
    for (const [seconds, words] of cases) expect(copy.timeLeft(seconds)).toBe(words)
  })

  it('says when the card can be removed, and the analysis’s own time left', () => {
    expect(copy.card.removeIn(1318)).toBe('The card can be removed in about 22 minutes')
    expect(copy.card.removeIn(null)).toBe('Measuring the speed')
    expect(copy.card.left(336)).toBe('About 6 minutes left')
    expect(copy.card.left(null)).toBe('Measuring the speed')
  })

  it('writes the figures as the mockup does', () => {
    expect(copy.card.files(81, 1844)).toBe('81 of 1,844 files')
    expect(copy.card.bytes(4_800_000_000, 109_000_000_000)).toBe('4.8 of 109 GB')
    expect(copy.card.bytes(109_000_000_000, 109_000_000_000)).toBe('109 of 109 GB')
    expect(copy.card.bytes(12_300_000, 48_000_000)).toBe('12.3 of 48.0 MB')
    expect(copy.card.speed(85_000_000)).toBe('85 MB/s')
    expect(copy.card.analysing(412, 936)).toBe('Analysing 412 of 936 shots')
    expect(copy.card.noProgress(1)).toBe('No progress for 1 minute')
    expect(copy.card.noProgress(3)).toBe('No progress for 3 minutes')
  })

  it('says the card can be removed after a failure only when the server says so', () => {
    const said = (removable: boolean) =>
      copy.errors.cardCopy({ removable, message: 'Couldn’t read it.', hint: 'Run it again.' })
    expect(said(true)).toEqual({
      failed: 'The card wasn’t copied.',
      items: ['Nothing on the card changed.', 'The card can be removed.'],
      closing: 'Put it back in to copy it again.',
      reason: 'Couldn’t read it.',
      hint: 'Run it again.',
    })
    expect(said(false).items).toEqual(['Nothing on the card changed.'])
    const analysis = copy.errors.cardAnalysis({
      roll: '2026-12-13_x100vi_01',
      removable: true,
      message: 'No space left.',
      hint: null,
    })
    expect(analysis.failed).toBe('The analysis of 2026-12-13_x100vi_01 didn’t finish.')
    expect(analysis.items).toEqual(['The roll is saved.', 'The card can be removed.'])
    expect(analysis.hint).toBeUndefined()
  })
})

const EARLIER = '2026-12-13T09:00:00+00:00'
const NOW = '2026-12-13T10:00:00+00:00'
const LATER = '2026-12-13T10:05:00+00:00'

/** The ingest of the card, finished with its roll saved. */
function finished(overrides: Partial<ProgressRun> = {}): ProgressRun {
  return ingestRun({
    run_id: 'ingest-1',
    phase: 'finished',
    roll: '2026-12-13_x100vi_01',
    ended_at: NOW,
    updated_at: NOW,
    files_done: 1844,
    files_total: 1844,
    bytes_done: 109_000_000_000,
    bytes_total: 109_000_000_000,
    bytes_per_second: null,
    eta_seconds: null,
    card_removable: false,
    ...overrides,
  })
}
