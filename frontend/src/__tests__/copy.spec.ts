// @vitest-environment node
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import { ROLL_STATES, type RollHead } from '@/api/types'
import * as copy from '@/lib/copy'
import {
  clock,
  count,
  fileLabel,
  fileSize,
  localDay,
  sentenceCase,
  signalScore,
  videoLength,
  wholeScore,
} from '@/lib/format'

import { rollHead } from './fixtures'

/** Every string the copy module can say, with each function called on sample figures. */
function everySentence(): string[] {
  const said: string[] = []
  const samples: unknown[][] = [
    [0],
    [1],
    [3],
    ['DSCF4129', 'keep'],
    ['keep', 1],
    ['reject', 3],
    ['burst', 5, '14:02'],
    [{ total: 48, kept: 17, undecided: 22, rejected: 9, sending: 39, days: 14 }],
    [{ total: 3, kept: 0, undecided: 0, rejected: 3, sending: 0, days: 14 }],
    [{ shots: 48, kept: 17, rejected: 9, undecided: 22, videos: 2 }],
    ['keep', ['DSCF4129'], 'reject', 'The server said so.'],
    ['reject', ['DSCF4129', 'DSCF4130'], null, null],
    ['keep', ['DSCF4129']],
    ['keep'],
    ['Burst', 3, 6, '14:02'],
    ['_rejected/2026-12-11_x100vi_01', '2026-12-26T09:30:00.123456+00:00'],
    [['DSCF4129'], null],
    [['DSCF4129', 'DSCF4130'], 'The server said so.'],
    ['2026-12-11_x100vi_01', 39, 'Its last upload failed.'],
    ['Group 8', 'Similar', 1, 4],
    ['light'],
    [rollHead()],
    [rollHead({ state: 'approved', upload: { status: 'failed', reason: 'x' } })],
    ...ROLL_STATES.map((state) => [
      rollHead({
        state,
        reviewable: false,
        counts: { shots: 48, kept: 17, rejected: 9, undecided: 22, videos: 2 },
        closed: state === 'closed',
        set_aside:
          state === 'closed'
            ? {
                path: '_rejected/2026-12-11_x100vi_01',
                files: 14,
                shots: 9,
                set_aside_at: '2026-12-12T09:30:00.123456+00:00',
                delete_after: '2026-12-26T09:30:00.123456+00:00',
              }
            : null,
      }),
    ]),
  ]
  const walk = (value: unknown): void => {
    if (typeof value === 'string') said.push(value)
    else if (typeof value === 'function') {
      for (const sample of samples) {
        try {
          walk((value as (...args: unknown[]) => unknown)(...sample))
        } catch {
          // A sample of the wrong shape for this function.
        }
      }
    } else if (typeof value === 'object' && value !== null) Object.values(value).forEach(walk)
  }
  walk(copy)
  return said
}

describe('the voice', () => {
  const checks = JSON.parse(
    readFileSync(
      fileURLToPath(new URL('../../../brand/design-system/checks.json', import.meta.url)),
      'utf8',
    ),
  ) as { forbidden_words: string[] }
  const sentences = everySentence()

  it('finds the sentences to check', () => {
    expect(sentences.length).toBeGreaterThan(100)
  })

  it("never says one of the design system's banned words", () => {
    for (const sentence of sentences) {
      for (const word of checks.forbidden_words) {
        expect(sentence.toLowerCase(), sentence).not.toContain(word)
      }
    }
  })

  // W13 criterion 4 (finding F18): a kept original moves to the library and a rejected one is
  // set aside and deleted, so no sentence may say that either stays in the inbox.
  it('never says that a file is, or stays, in the inbox', () => {
    expect(sentences.some((sentence) => sentence.includes('set aside'))).toBe(true)
    for (const sentence of sentences)
      expect(sentence.toLowerCase(), sentence).not.toContain('inbox')
  })

  it('has no exclamation mark and no first person', () => {
    for (const sentence of sentences) {
      expect(sentence, sentence).not.toMatch(/!/)
      expect(sentence, sentence).not.toMatch(/\b(we|our|I|my)\b/)
    }
  })

  it('writes every apostrophe as the design system does', () => {
    for (const sentence of sentences) expect(sentence, sentence).not.toContain("'")
  })
})

describe('the sentences the design system gives', () => {
  const counts = { shots: 48, kept: 17, rejected: 9, undecided: 22, videos: 2 }
  const figures = copy.approveFigures(counts, 14)
  const roll = (overrides: Partial<RollHead> = {}): RollHead => rollHead({ counts, ...overrides })
  const setAside = {
    path: '_rejected/2026-12-11_x100vi_01',
    files: 14,
    shots: 9,
    set_aside_at: '2026-12-12T09:30:00.123456+00:00',
    delete_after: '2026-12-26T09:30:00.123456+00:00',
  }

  // The one place that knows what Approve does with each decision. A change to that rule
  // changes this test and the next three, and no other.
  it('counts what approving does from the API’s counts and its days', () => {
    expect(figures).toEqual({
      total: 48,
      kept: 17,
      undecided: 22,
      rejected: 9,
      sending: 39,
      days: 14,
    })
  })

  it('states what approving does, with figures', () => {
    expect(copy.approve.note(figures)).toBe(
      'Approving sends 39 shots to Immich, undecided shots included. 9 rejected shots are set aside and deleted 14 days after the upload finishes.',
    )
  })

  it('says outright, at the confirm step, what is kept and what is deleted', () => {
    expect(copy.approve.confirm(figures)).toBe('Approve 39 shots')
    expect(copy.approve.confirmNote(figures)).toBe(
      'This can’t be undone. 17 kept shots go to Immich, and 22 undecided shots are kept with them. 9 rejected shots are set aside and deleted 14 days after the upload finishes.',
    )
    const of = (kept: number, undecided: number, rejected: number): string =>
      copy.approve.confirmNote(
        copy.approveFigures(
          { shots: kept + undecided + rejected, kept, undecided, rejected, videos: 0 },
          14,
        ),
      )
    // Undecided shots are named only when there are any.
    expect(of(17, 0, 9)).toBe(
      'This can’t be undone. 17 kept shots go to Immich. 9 rejected shots are set aside and deleted 14 days after the upload finishes.',
    )
    expect(of(1, 1, 1)).toBe(
      'This can’t be undone. 1 kept shot goes to Immich, and 1 undecided shot is kept with it. 1 rejected shot is set aside and deleted 14 days after the upload finishes.',
    )
    expect(of(0, 43, 0)).toBe('This can’t be undone. 43 undecided shots are kept and go to Immich.')
    expect(of(0, 1, 2)).toBe(
      'This can’t be undone. 1 undecided shot is kept and goes to Immich. 2 rejected shots are set aside and deleted 14 days after the upload finishes.',
    )
  })

  it('takes the number of days from the API, never from itself', () => {
    expect(copy.approve.note(copy.approveFigures(counts, 30))).toContain(
      'deleted 30 days after the upload finishes.',
    )
    expect(copy.approve.note(copy.approveFigures(counts, 1))).toContain(
      'deleted 1 day after the upload finishes.',
    )
  })

  it('asks a second time for a roll with every shot rejected', () => {
    const all = copy.approveFigures(
      { shots: 48, kept: 0, rejected: 48, undecided: 0, videos: 2 },
      14,
    )
    expect(copy.approve.note(all)).toBe(
      'Approving sends nothing to Immich. All 48 shots are rejected: they are set aside and deleted 14 days later.',
    )
    expect(copy.approve.confirm(all)).toBe('Approve and upload nothing')
    expect(copy.approve.confirmNote(all)).toBe(
      'This can’t be undone. Nothing goes to Immich. All 48 shots are rejected: they are set aside and deleted 14 days later.',
    )
    expect(copy.approve.confirmNothing).toBe('Approve and keep nothing')
    expect(copy.approve.confirmNothingNote(all)).toBe(
      'Every shot on this roll is rejected. Nothing goes to Immich, and all 48 shots are set aside and deleted 14 days later. Press again to approve.',
    )
    const one = copy.approveFigures({ shots: 1, kept: 0, rejected: 1, undecided: 0, videos: 0 }, 14)
    expect(copy.approve.note(one)).toBe(
      'Approving sends nothing to Immich. The 1 shot is rejected: it is set aside and deleted 14 days later.',
    )
    expect(copy.approve.confirmNothingNote(one)).toBe(
      'The 1 shot on this roll is rejected. Nothing goes to Immich, and it is set aside and deleted 14 days later. Press again to approve.',
    )
  })

  it('says what the sheet shows while only the rejected shots are on it', () => {
    expect(copy.header.showRejected).toBe('Show rejected')
    expect(copy.header.showAll).toBe('Show all shots')
    expect(copy.approve.showing(figures)).toBe(
      'Showing the 9 rejected shots. To change a decision, cancel first.',
    )
    expect(copy.group.metaShowing('Burst', 3, 6, '14:02')).toBe('Burst · 3 of 6 shots · 14:02')
    expect(copy.group.metaShowing('Single', 1, 1, '14:30')).toBe('Single · 14:30')
    expect(copy.group.metaShowing(null, 1, 2, null)).toBe('1 of 2 shots')
  })

  it('says why Approve roll is off while a change isn’t saved', () => {
    expect(copy.approve.blocked(1)).toBe(
      'Approve roll is off: 1 change wasn’t saved. Retry it, or dismiss its message, first.',
    )
    expect(copy.approve.blocked(3)).toBe(
      'Approve roll is off: 3 changes weren’t saved. Retry each, or dismiss its message, first.',
    )
  })

  it('has no result for a roll in review', () => {
    expect(copy.approve.result(roll())).toBeNull()
    expect(copy.approve.result(roll({ state: 'ingested' }))).toBeNull()
  })

  it('says what an approved roll waits for, and when its rejected shots go', () => {
    const approved = roll({ state: 'approved', reviewable: false })
    expect(copy.approve.result(approved)).toEqual({
      text: 'Approved. 39 shots are queued for upload to Immich. 9 rejected shots are set aside when the upload finishes, and deleted 14 days later. Decisions on this roll can no longer change.',
    })
    // Not "queued" once the upload has failed.
    expect(
      copy.approve.result({ ...approved, upload: { status: 'failed', reason: 'x' } })?.text,
    ).toBe(
      'Approved. 39 shots are in the outbox. 9 rejected shots are set aside when the upload finishes, and deleted 14 days later. Decisions on this roll can no longer change.',
    )
  })

  it('says an uploaded roll is not closed yet', () => {
    expect(copy.approve.result(roll({ state: 'uploaded', reviewable: false }))).toEqual({
      text: 'Uploaded 39 shots to Immich. The roll isn’t closed yet: 9 rejected shots are set aside when it is, and deleted 14 days later.',
    })
    expect(
      copy.approve.result(
        roll({
          state: 'uploaded',
          reviewable: false,
          counts: { shots: 3, kept: 3, rejected: 0, undecided: 0, videos: 0 },
        }),
      ),
    ).toEqual({ text: 'Uploaded 3 shots to Immich. The roll isn’t closed yet.' })
  })

  it('says a roll with nothing kept waits to be closed', () => {
    expect(
      copy.approve.result(
        roll({
          state: 'nothing_kept',
          reviewable: false,
          counts: { shots: 48, kept: 0, rejected: 48, undecided: 0, videos: 2 },
        }),
      ),
    ).toEqual({
      text: 'Approved. Nothing goes to Immich. All 48 shots are rejected: they are set aside when the roll is closed, and deleted 14 days later.',
    })
  })

  it('names the folder, the files and the day for a closed roll, and how to rescue a file', () => {
    const closed = roll({ state: 'closed', reviewable: false, closed: true, set_aside: setAside })
    const result = copy.approve.result(closed)
    expect(result).toEqual({
      text: 'Uploaded 39 shots to Immich. 9 rejected shots (14 files) are in',
      path: '_rejected/2026-12-11_x100vi_01/',
      rest: `on the server until ${localDay(setAside.delete_after)}, then deleted. To rescue one, copy it out of that folder before then.`,
    })
    // The day is the API's delete_after, in the reader's zone, as the pipeline writes a day.
    expect(localDay(setAside.delete_after)).toMatch(/^2026-12-2[67]$/)
    // What was set aside comes from the files' stages, not from the decisions.
    expect(
      copy.approve.result({ ...closed, set_aside: { ...setAside, shots: 1, files: 1 } })?.text,
    ).toBe('Uploaded 47 shots to Immich. 1 rejected shot (1 file) is in')
    expect(
      copy.approve.result({
        ...closed,
        counts: { shots: 48, kept: 0, rejected: 48, undecided: 0, videos: 2 },
        set_aside: { ...setAside, shots: 48, files: 80 },
      })?.text,
    ).toBe('Nothing was uploaded. All 48 shots (80 files) are in')
    // Promoted with keep_all, or its set-aside files are deleted already: the API does not say
    // which, so no figure is given.
    expect(copy.approve.result({ ...closed, set_aside: null })).toEqual({
      text: 'The roll is closed. None of its files is set aside on the server.',
    })
    // No rejected shot: every shot went up.
    expect(
      copy.approve.result({
        ...closed,
        set_aside: null,
        counts: { shots: 48, kept: 48, rejected: 0, undecided: 0, videos: 2 },
      }),
    ).toEqual({ text: 'Uploaded 48 shots to Immich. Nothing is set aside.' })
  })

  it('has a sentence for every roll state, and none says a file stays in the inbox', () => {
    for (const state of ROLL_STATES) {
      const reviewable = state === 'ingested' || state === 'analysed'
      const each = roll({ state, reviewable, closed: state === 'closed' })
      expect(copy.rollStatus(each).text, state).toMatch(/^48 shots · /)
      const result = copy.approve.result(each)
      expect(result === null, state).toBe(reviewable)
      expect(JSON.stringify(result), state).not.toContain('inbox')
    }
  })

  it('leaves out what does not apply', () => {
    const of = (kept: number, rejected: number): string =>
      copy.approve.note(
        copy.approveFigures(
          { shots: kept + rejected, kept, rejected, undecided: 0, videos: 0 },
          14,
        ),
      )
    expect(of(1, 0)).toBe('Approving sends 1 shot to Immich.')
    expect(of(1, 1)).toBe(
      'Approving sends 1 shot to Immich. 1 rejected shot is set aside and deleted 14 days after the upload finishes.',
    )
  })

  it('names a refused decision, its shot and what the shot is now', () => {
    expect(
      copy.errors.refusedDecision('keep', ['DSCF4129'], 'reject', 'The catalogue is locked.'),
    ).toEqual({
      failed: 'The keep for DSCF4129 wasn’t saved.',
      detail: 'DSCF4129 is still rejected.',
      reason: 'The catalogue is locked.',
    })
    expect(copy.errors.refusedDecision('reject', ['A', 'B', 'C'], null, null)).toEqual({
      failed: 'The reject for 3 shots wasn’t saved.',
      detail:
        'The 3 shots are as the server has them. The server didn’t answer. Check that it is running, then retry.',
    })
    expect(copy.errors.refusedDecision('undecided', ['DSCF4129'], 'keep', null).failed).toBe(
      'The change to DSCF4129 wasn’t saved.',
    )
    expect(copy.errors.refusedUnknown('keep', ['A', 'B']).failed).toBe(
      'It isn’t known whether the keep for 2 shots was saved.',
    )
    expect(copy.errors.retryRefused('keep')).toBe('Retry keep')
    expect(copy.errors.retryRefused('reject')).toBe('Retry reject')
    expect(copy.tile.refused('keep')).toBe('Keep wasn’t saved')
    expect(copy.tile.refused('reject')).toBe('Reject wasn’t saved')
  })

  it('says where a set-aside shot’s files are', () => {
    expect(copy.tile.setAside).toBe('Set aside')
    expect(copy.detail.setAsideWhere(setAside.path, setAside.delete_after)).toBe(
      `The files are in _rejected/2026-12-11_x100vi_01/ on the server until ${localDay(setAside.delete_after)}, then deleted.`,
    )
  })

  it('says what a decision did in the past tense', () => {
    expect(copy.toast.decided('reject', 3)).toBe('Rejected 3 shots.')
    expect(copy.toast.decided('keep', 1)).toBe('Kept 1 shot.')
    expect(copy.toast.undoneOne('DSCF4129', 'undecided')).toBe(
      'Undone. DSCF4129 is undecided again.',
    )
  })

  it("heads a group as the sheet's mockup does", () => {
    expect(copy.group.name(6)).toBe('Group 7')
    expect(copy.group.meta('burst', 5, '14:02')).toBe('Burst · 5 shots · 14:02')
    expect(copy.group.meta('single', 1, '14:30')).toBe('Single · 14:30')
    expect(copy.group.meta('single', 1, null)).toBe('Single')
    expect(copy.group.videosMeta(2)).toBe('2 videos · not scored')
  })

  it("says a roll's state after its count", () => {
    const roll = rollHead({ counts: { shots: 48, kept: 0, rejected: 0, undecided: 48, videos: 2 } })
    expect(copy.rollStatus(roll)).toEqual({ text: '48 shots · in review', error: false })
    expect(copy.rollStatus({ ...roll, state: 'ingested' }).text).toBe(
      '48 shots · waiting for analysis',
    )
    expect(copy.rollStatus({ ...roll, state: 'approved' }).text).toBe(
      '48 shots · waiting for upload',
    )
    expect(copy.rollStatus({ ...roll, state: 'uploaded' }).text).toBe('48 shots · uploaded')
    expect(copy.rollStatus({ ...roll, state: 'nothing_kept' }).text).toBe('48 shots · nothing kept')
    expect(copy.rollStatus({ ...roll, state: 'closed' }).text).toBe('48 shots · closed')
    expect(
      copy.rollStatus({ ...roll, state: 'approved', upload: { status: 'failed', reason: 'x' } }),
    ).toEqual({ text: 'Upload failed', error: true })
  })

  it('reads a shot aloud as the eye reads its tile', () => {
    expect(
      copy.shotLabel({
        number: 22,
        name: 'DSCF4127',
        state: 'Kept',
        score: 91,
        rank: '1 of 5',
        suggestion: 'Pick',
        video: false,
      }),
    ).toBe('Shot 22, DSCF4127, kept, score 91, 1 of 5 in its group, pick')
    expect(
      copy.shotLabel({
        number: 24,
        name: 'DSCF4129',
        state: 'Rejected',
        score: 41,
        rank: '4 of 5',
        suggestion: null,
        video: false,
        notes: ['Keep wasn’t saved'],
      }),
    ).toBe('Shot 24, DSCF4129, rejected, score 41, 4 of 5 in its group, keep wasn’t saved')
  })
})

describe('figures', () => {
  it('counts in figures, singular and plural', () => {
    expect(count(1, 'shot')).toBe('1 shot')
    expect(count(0, 'shot')).toBe('0 shots')
  })

  it('shows a score and a signal as whole numbers from 0 to 100', () => {
    expect(wholeScore(98.34)).toBe(98)
    expect(signalScore(0.9819)).toBe(98)
  })

  it('reads the time of day off a capture time', () => {
    expect(clock('2026-12-11T13:35:00.600000')).toBe('13:35')
    expect(clock(null)).toBeNull()
  })

  it("writes a video's length as the pipeline does", () => {
    expect(videoLength(42)).toBe('0:42')
    expect(videoLength(75)).toBe('1:15')
    expect(videoLength(3723)).toBe('1:02:03')
  })

  it('writes a file size as a file manager does', () => {
    expect(fileSize(37_200_000)).toBe('37.2 MB')
    expect(fileSize(239_771)).toBe('240 kB')
    expect(fileSize(512)).toBe('512 B')
  })

  it('gives the retry command for a failed upload, once', () => {
    const silent = copy.errors.upload('2026-12-11_x100vi_01', 39, null)
    expect(`${silent.detail} ${silent.command}`).toBe(
      'The 39 shots are safe in the outbox. On the server, run image-roll upload 2026-12-11_x100vi_01 --retry',
    )
    // The server's reason carries its own command, so the screen does not add a second one.
    const said = copy.errors.upload(
      '2026-12-11_x100vi_01',
      1,
      'Immich refused the key. Run: image-roll upload x --retry',
    )
    expect(said.detail).toBe('The 1 shot is safe in the outbox.')
    expect(said.command).toBeUndefined()
    expect(said.reason).toBe('Immich refused the key. Run: image-roll upload x --retry')
  })

  it('names a file’s format the way the tag on the photo does', () => {
    expect(fileLabel({ kind: 'raw', format: 'raf' })).toBe('RAW')
    expect(fileLabel({ kind: 'rendered', format: 'jpeg' })).toBe('JPG')
    expect(fileLabel({ kind: 'rendered', format: 'heic' })).toBe('HEIC')
    expect(fileLabel({ kind: 'video', format: 'mov' })).toBe('MOV')
  })

  it('writes a signal name in sentence case', () => {
    expect(sentenceCase('sharpness')).toBe('Sharpness')
  })
})
