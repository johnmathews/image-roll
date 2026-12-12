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

/** The one place the word may show: the folder's path, which the API sends (`set_aside.path`). */
const SET_ASIDE_PATH = '_rejected/2026-12-11_x100vi_01'

/** Every string the copy module can say, with each function called on sample figures. */
function everySentence(): string[] {
  const said: string[] = []
  const samples: unknown[][] = [
    [0],
    [1],
    [3],
    ['DSCF4129', 'keep'],
    ['keep', 1],
    ['undecided', 3],
    ['burst', 5, '14:02'],
    [{ total: 48, kept: 17, notKept: 31, days: 14 }],
    [{ total: 48, kept: 47, notKept: 1, days: 1 }],
    [{ total: 3, kept: 3, notKept: 0, days: 14 }],
    [{ total: 3, kept: 0, notKept: 3, days: 14 }],
    [{ total: 1, kept: 0, notKept: 1, days: 14 }],
    [{ shots: 48, kept: 17, not_kept: 31, deleted: 0, videos: 2 }],
    ['keep', ['DSCF4129'], 'undecided', 'The server said so.'],
    ['undecided', ['DSCF4129'], 'keep', 'The server said so.'],
    ['undecided', ['DSCF4129', 'DSCF4130'], null, null],
    ['keep', ['DSCF4129']],
    ['undecided', ['DSCF4129', 'DSCF4130']],
    ['keep'],
    ['undecided'],
    ['DSCF4129', 'undecided'],
    [3, 'keep'],
    [3, 'undecided'],
    [3, null],
    ['Burst', 3, 6, '14:02'],
    [SET_ASIDE_PATH, '2026-12-26T09:30:00.123456+00:00'],
    [['DSCF4129'], null],
    [['DSCF4129', 'DSCF4130'], 'The server said so.'],
    ['2026-12-11_x100vi_01', 39, 'Its last upload failed.'],
    ['Group 8', 'Similar', 1, 4],
    ['light'],
    [rollHead()],
    [rollHead({ state: 'approved', upload: { status: 'failed', reason: 'x' } })],
    // Every state past review, with some kept, none kept and all kept, and for a closed roll
    // with its files set aside and with them deleted.
    ...ROLL_STATES.flatMap((state) =>
      [
        { shots: 48, kept: 17, not_kept: 31, deleted: 0, videos: 2 },
        { shots: 48, kept: 0, not_kept: 48, deleted: 0, videos: 2 },
        { shots: 1, kept: 0, not_kept: 1, deleted: 0, videos: 0 },
        { shots: 48, kept: 48, not_kept: 0, deleted: 0, videos: 2 },
      ].flatMap((counts) => [
        [
          rollHead({
            state,
            reviewable: false,
            counts,
            closed: state === 'closed',
            set_aside:
              state === 'closed' && counts.not_kept > 0
                ? {
                    path: SET_ASIDE_PATH,
                    files: 52,
                    shots: counts.not_kept,
                    set_aside_at: '2026-12-12T09:30:00.123456+00:00',
                    delete_after: '2026-12-26T09:30:00.123456+00:00',
                  }
                : null,
          }),
        ],
        [
          rollHead({
            state,
            reviewable: false,
            counts: { ...counts, deleted: counts.not_kept },
            closed: state === 'closed',
          }),
        ],
      ]),
    ),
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

  // W22 (ADR-0013): a shot is undecided or kept, and the reader never meets a rejected state.
  // The folder's name is the server's, and reaches a sentence only inside the API's path.
  it('never says reject, in any form, outside the path of the set-aside folder', () => {
    const withPath = sentences.filter((sentence) => sentence.includes(SET_ASIDE_PATH))
    expect(withPath.length).toBeGreaterThan(0)
    for (const sentence of sentences) {
      expect(sentence.replaceAll(SET_ASIDE_PATH, ''), sentence).not.toMatch(/reject/i)
    }
  })

  it('has no key in the copy module that names a reject', () => {
    const names: string[] = []
    const walk = (value: unknown): void => {
      if (typeof value !== 'object' || value === null) return
      for (const [name, inner] of Object.entries(value)) {
        names.push(name)
        walk(inner)
      }
    }
    walk(copy)
    expect(names.length).toBeGreaterThan(100)
    expect(names.filter((name) => /reject/i.test(name))).toEqual([])
  })

  it('names two states, and no more', () => {
    expect(copy.STATE_WORDS).toEqual({ keep: 'Kept', undecided: 'Undecided' })
  })

  // W13 criterion 4 (finding F18): a kept original moves to the library and every other one is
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
  const counts = { shots: 48, kept: 17, not_kept: 31, deleted: 0, videos: 2 }
  const figures = copy.approveFigures(counts, 14)
  const roll = (overrides: Partial<RollHead> = {}): RollHead => rollHead({ counts, ...overrides })
  const setAside = {
    path: SET_ASIDE_PATH,
    files: 52,
    shots: 31,
    set_aside_at: '2026-12-12T09:30:00.123456+00:00',
    delete_after: '2026-12-26T09:30:00.123456+00:00',
  }
  /** The figures of a roll with this many shots kept and this many not. */
  const of = (kept: number, notKept: number, days = 14): copy.ApproveFigures =>
    copy.approveFigures(
      { shots: kept + notKept, kept, not_kept: notKept, deleted: 0, videos: 0 },
      days,
    )

  // The one place that knows what Approve does with each decision. A change to that rule
  // changes this test and the next four, and no other.
  it('counts what approving does from the API’s counts and its days', () => {
    expect(figures).toEqual({ total: 48, kept: 17, notKept: 31, days: 14 })
  })

  it('states what approving does, with the count that is kept and the count that is deleted', () => {
    expect(copy.approve.note(figures)).toBe(
      'Approving sends 17 kept shots to Immich and the library. 31 shots are not kept: they are set aside and deleted 14 days after the upload finishes.',
    )
    expect(copy.approve.note(of(1, 1))).toBe(
      'Approving sends 1 kept shot to Immich and the library. 1 shot is not kept: it is set aside and deleted 14 days after the upload finishes.',
    )
    expect(copy.approve.note(of(1, 47))).toBe(
      'Approving sends 1 kept shot to Immich and the library. 47 shots are not kept: they are set aside and deleted 14 days after the upload finishes.',
    )
  })

  it('leaves out what does not apply: nothing is deleted when every shot is kept', () => {
    expect(copy.approve.note(of(3, 0))).toBe(
      'Approving sends 3 kept shots to Immich and the library.',
    )
    expect(copy.approve.note(of(1, 0))).toBe(
      'Approving sends 1 kept shot to Immich and the library.',
    )
    expect(copy.approve.confirmNote(of(3, 0))).toBe(
      'This can’t be undone. 3 kept shots go to Immich and the library.',
    )
  })

  // The count that is deleted is every shot not marked keep, and no state hides part of it.
  it('always states the count that is deleted, whenever a shot is not kept', () => {
    for (const [kept, notKept] of [
      [17, 31],
      [47, 1],
      [1, 47],
      [0, 48],
      [0, 1],
    ] as const) {
      const each = of(kept, notKept)
      const total = kept + notKept
      const figure =
        kept === 0 ? (total === 1 ? 'The 1 shot' : `all ${total} shots`) : `${notKept} shot`
      for (const sentence of [copy.approve.note(each), copy.approve.confirmNote(each)]) {
        expect(sentence, sentence).toContain(figure)
        expect(sentence, sentence).toMatch(/set aside and deleted \d+ days? /)
      }
    }
  })

  it('says outright, at the confirm step, what is kept and what is deleted', () => {
    expect(copy.approve.confirm(figures)).toBe('Approve 17 shots')
    expect(copy.approve.confirm(of(1, 5))).toBe('Approve 1 shot')
    expect(copy.approve.confirmNote(figures)).toBe(
      'This can’t be undone. 17 kept shots go to Immich and the library. 31 shots are not kept: they are set aside and deleted 14 days after the upload finishes.',
    )
    expect(copy.approve.confirmNote(of(1, 1))).toBe(
      'This can’t be undone. 1 kept shot goes to Immich and the library. 1 shot is not kept: it is set aside and deleted 14 days after the upload finishes.',
    )
  })

  it('takes the number of days from the API, never from itself', () => {
    expect(copy.approve.note(copy.approveFigures(counts, 30))).toContain(
      'deleted 30 days after the upload finishes.',
    )
    expect(copy.approve.note(copy.approveFigures(counts, 1))).toContain(
      'deleted 1 day after the upload finishes.',
    )
    expect(copy.approve.note(of(0, 3, 1))).toContain('deleted 1 day later.')
    expect(copy.approve.confirmNothingNote(of(0, 3, 30))).toContain('deleted 30 days later.')
  })

  it('asks a second time for a roll with no shot kept', () => {
    const none = of(0, 48)
    expect(copy.approve.note(none)).toBe(
      'Approving sends nothing to Immich. No shot is kept: all 48 shots are set aside and deleted 14 days later.',
    )
    expect(copy.approve.confirm(none)).toBe('Approve and upload nothing')
    expect(copy.approve.confirmNote(none)).toBe(
      'This can’t be undone. Nothing goes to Immich. No shot is kept: all 48 shots are set aside and deleted 14 days later.',
    )
    expect(copy.approve.confirmNothing).toBe('Approve and keep nothing')
    expect(copy.approve.confirmNothingNote(none)).toBe(
      'No shot on this roll is kept. Nothing goes to Immich, and all 48 shots are set aside and deleted 14 days later. Press again to approve.',
    )
    const one = of(0, 1)
    expect(copy.approve.note(one)).toBe(
      'Approving sends nothing to Immich. The 1 shot is not kept: it is set aside and deleted 14 days later.',
    )
    expect(copy.approve.confirmNote(one)).toBe(
      'This can’t be undone. Nothing goes to Immich. The 1 shot is not kept: it is set aside and deleted 14 days later.',
    )
    expect(copy.approve.confirmNothingNote(one)).toBe(
      'The 1 shot on this roll is not kept. Nothing goes to Immich, and it is set aside and deleted 14 days later. Press again to approve.',
    )
  })

  it('says what the sheet shows while only the shots not kept are on it', () => {
    expect(copy.header.showNotKept).toBe('Show not kept')
    expect(copy.header.showAll).toBe('Show all shots')
    expect(copy.approve.showing(figures)).toBe(
      'Showing the 31 shots not kept. To change a decision, cancel first.',
    )
    expect(copy.approve.showing(of(5, 1))).toBe(
      'Showing the 1 shot not kept. To change a decision, cancel first.',
    )
    expect(copy.group.metaShowing('Burst', 3, 6, '14:02')).toBe('Burst · 3 of 6 shots · 14:02')
    expect(copy.group.metaShowing('Single', 1, 1, '14:30')).toBe('Single · 14:30')
    expect(copy.group.metaShowing(null, 1, 2, null)).toBe('1 of 2 shots')
  })

  it('labels the header’s counts: undecided in review, not kept past it', () => {
    expect(copy.header.counts.kept).toBe('kept')
    expect(copy.header.counts.undecided).toBe('undecided')
    expect(copy.header.counts.notKept).toBe('not kept')
    expect(Object.keys(copy.header.counts)).toEqual([
      'shots',
      'kept',
      'undecided',
      'notKept',
      'videos',
    ])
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

  it('says what an approved roll waits for, and when the shots not kept go', () => {
    const approved = roll({ state: 'approved', reviewable: false })
    expect(copy.approve.result(approved)).toEqual({
      text: 'Approved. 17 shots are queued for upload to Immich. 31 shots not kept are set aside when the upload finishes, and deleted 14 days later. Decisions on this roll can no longer change.',
    })
    // Not "queued" once the upload has failed.
    expect(
      copy.approve.result({ ...approved, upload: { status: 'failed', reason: 'x' } })?.text,
    ).toBe(
      'Approved. 17 shots are in the outbox. 31 shots not kept are set aside when the upload finishes, and deleted 14 days later. Decisions on this roll can no longer change.',
    )
    const withCounts = (kept: number, notKept: number) =>
      copy.approve.result({
        ...approved,
        counts: { shots: kept + notKept, kept, not_kept: notKept, deleted: 0, videos: 0 },
      })?.text
    expect(withCounts(1, 1)).toBe(
      'Approved. 1 shot is queued for upload to Immich. 1 shot not kept is set aside when the upload finishes, and deleted 14 days later. Decisions on this roll can no longer change.',
    )
    expect(withCounts(3, 0)).toBe(
      'Approved. 3 shots are queued for upload to Immich. Decisions on this roll can no longer change.',
    )
  })

  it('says an uploaded roll is not closed yet', () => {
    expect(copy.approve.result(roll({ state: 'uploaded', reviewable: false }))).toEqual({
      text: 'Uploaded 17 shots to Immich. The roll isn’t closed yet: 31 shots not kept are set aside when it is, and deleted 14 days later.',
    })
    const withCounts = (kept: number, notKept: number) =>
      copy.approve.result(
        roll({
          state: 'uploaded',
          reviewable: false,
          counts: { shots: kept + notKept, kept, not_kept: notKept, deleted: 0, videos: 0 },
        }),
      )
    expect(withCounts(1, 1)).toEqual({
      text: 'Uploaded 1 shot to Immich. The roll isn’t closed yet: 1 shot not kept is set aside when it is, and deleted 14 days later.',
    })
    expect(withCounts(3, 0)).toEqual({
      text: 'Uploaded 3 shots to Immich. The roll isn’t closed yet.',
    })
  })

  it('says a roll with nothing kept waits to be closed', () => {
    const nothing = (shots: number) =>
      copy.approve.result(
        roll({
          state: 'nothing_kept',
          reviewable: false,
          counts: { shots, kept: 0, not_kept: shots, deleted: 0, videos: 0 },
        }),
      )
    expect(nothing(48)).toEqual({
      text: 'Approved. Nothing goes to Immich. No shot is kept: all 48 shots are set aside when the roll is closed, and deleted 14 days later.',
    })
    expect(nothing(1)).toEqual({
      text: 'Approved. Nothing goes to Immich. The 1 shot is not kept: it is set aside when the roll is closed, and deleted 14 days later.',
    })
  })

  it('names the folder, the files and the day for a closed roll, and how to rescue a file', () => {
    const closed = roll({ state: 'closed', reviewable: false, closed: true, set_aside: setAside })
    const result = copy.approve.result(closed)
    expect(result).toEqual({
      text: 'Uploaded 17 shots to Immich. 31 shots not kept (52 files) are in',
      path: '_rejected/2026-12-11_x100vi_01/',
      rest: `on the server until ${localDay(setAside.delete_after)}, then deleted. To rescue one, copy it out of that folder before then.`,
    })
    // The day is the API's delete_after, in the reader's zone, as the pipeline writes a day.
    expect(localDay(setAside.delete_after)).toMatch(/^2026-12-2[67]$/)
    // What was set aside comes from the files' stages (`set_aside`), not from the decisions.
    expect(
      copy.approve.result({
        ...closed,
        counts: { shots: 48, kept: 47, not_kept: 1, deleted: 0, videos: 2 },
        set_aside: { ...setAside, shots: 1, files: 1 },
      })?.text,
    ).toBe('Uploaded 47 shots to Immich. 1 shot not kept (1 file) is in')
    expect(
      copy.approve.result({
        ...closed,
        counts: { shots: 48, kept: 0, not_kept: 48, deleted: 0, videos: 2 },
        set_aside: { ...setAside, shots: 48, files: 80 },
      })?.text,
    ).toBe('Nothing was uploaded. All 48 shots (80 files) are in')
    expect(
      copy.approve.result({
        ...closed,
        counts: { shots: 1, kept: 0, not_kept: 1, deleted: 0, videos: 0 },
        set_aside: { ...setAside, shots: 1, files: 2 },
      })?.text,
    ).toBe('Nothing was uploaded. The 1 shot (2 files) is in')
  })

  it('tells a closed roll that kept everything from one whose other files are deleted', () => {
    const closed = roll({ state: 'closed', reviewable: false, closed: true, set_aside: null })
    const withCounts = (kept: number, notKept: number, deleted: number) =>
      copy.approve.result({
        ...closed,
        counts: { shots: kept + notKept, kept, not_kept: notKept, deleted, videos: 0 },
      })
    // Every shot was kept: nothing was ever set aside.
    expect(withCounts(48, 0, 0)).toEqual({
      text: 'Uploaded 48 shots to Immich. Nothing is set aside.',
    })
    // The retention sweep has run: `counts.deleted` says so.
    expect(withCounts(17, 31, 31)).toEqual({
      text: 'Uploaded 17 shots to Immich. The 31 shots not kept were deleted.',
    })
    expect(withCounts(47, 1, 1)).toEqual({
      text: 'Uploaded 47 shots to Immich. The 1 shot not kept was deleted.',
    })
    expect(withCounts(0, 48, 48)).toEqual({
      text: 'Nothing was uploaded. The 48 shots not kept were deleted.',
    })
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

  it('names a refused decision, its shot and what the shot is now', () => {
    expect(
      copy.errors.refusedDecision('keep', ['DSCF4129'], 'undecided', 'The catalogue is locked.'),
    ).toEqual({
      failed: 'The keep for DSCF4129 wasn’t saved.',
      detail: 'DSCF4129 is still undecided.',
      reason: 'The catalogue is locked.',
    })
    expect(copy.errors.refusedDecision('undecided', ['DSCF4129'], 'keep', null)).toMatchObject({
      failed: 'The change to DSCF4129 wasn’t saved.',
    })
    expect(copy.errors.refusedDecision('undecided', ['DSCF4129'], 'keep', null).detail).toMatch(
      /^DSCF4129 is still kept\./,
    )
    expect(copy.errors.refusedDecision('undecided', ['A', 'B', 'C'], null, null)).toEqual({
      failed: 'The change to 3 shots wasn’t saved.',
      detail:
        'The 3 shots are as the server has them. The server didn’t answer. Check that it is running, then retry.',
    })
    expect(copy.errors.refusedDecision('keep', ['A', 'B', 'C'], null, null).failed).toBe(
      'The keep for 3 shots wasn’t saved.',
    )
    expect(copy.errors.refusedUnknown('keep', ['A', 'B']).failed).toBe(
      'It isn’t known whether the keep for 2 shots was saved.',
    )
    expect(copy.errors.refusedUnknown('undecided', ['DSCF4129']).failed).toBe(
      'It isn’t known whether the change to DSCF4129 was saved.',
    )
    expect(copy.errors.retryRefused('keep')).toBe('Retry keep')
    expect(copy.errors.retryRefused('undecided')).toBe('Retry change')
    expect(copy.tile.refused('keep')).toBe('Keep wasn’t saved')
    expect(copy.tile.refused('undecided')).toBe('Change wasn’t saved')
  })

  it('says a confirmation that nothing is kept went stale, with the server’s count', () => {
    const says = (kept: number) =>
      copy.errors.approvalShotsKept({ shots: 48, kept, not_kept: 48 - kept, deleted: 0, videos: 0 })
    expect(says(2)).toEqual({
      failed: 'The roll wasn’t approved.',
      detail:
        'A shot is kept now: the server holds 2 kept shots. The counts show the server’s. Check them, then approve again.',
    })
    expect(says(1).detail).toContain('the server holds 1 kept shot.')
  })

  it('says where a set-aside shot’s files are, and that a deleted shot’s are gone', () => {
    expect(copy.tile.setAside).toBe('Set aside')
    expect(copy.tile.deleted).toBe('Deleted')
    expect(copy.tile.notKept).toBe('Not kept')
    expect(copy.detail.setAside).toBe('Set aside')
    expect(copy.detail.deleted).toBe('Deleted')
    expect(copy.detail.deletedWhy).toBe(
      'This shot was not kept. Its files were deleted after the roll was closed.',
    )
    expect(copy.detail.setAsideWhere(setAside.path, setAside.delete_after)).toBe(
      `The files are in _rejected/2026-12-11_x100vi_01/ on the server until ${localDay(setAside.delete_after)}, then deleted.`,
    )
  })

  it('names the hint for a clear failure a suggested skip', () => {
    expect(copy.tile.suggestedSkip).toBe('Suggested skip')
    expect(copy.tile.pick).toBe('Pick')
  })

  it('names the two decisions’ actions and their keys’ hints', () => {
    expect(copy.actions.keepShot).toBe('Keep shot')
    expect(copy.actions.clearKeep).toBe('Clear keep')
    expect(copy.actions.keepPicks).toBe('Keep picks')
    expect(copy.keys.keep).toBe('Keep')
    expect(copy.keys.clear).toBe('Clear')
  })

  it('says what a decision did in the past tense', () => {
    expect(copy.toast.decided('keep', 1)).toBe('Kept 1 shot.')
    expect(copy.toast.decided('keep', 3)).toBe('Kept 3 shots.')
    expect(copy.toast.decided('undecided', 1)).toBe('Cleared the keep on 1 shot.')
    expect(copy.toast.decided('undecided', 3)).toBe('Cleared the keep on 3 shots.')
    expect(copy.toast.undoneOne('DSCF4129', 'undecided')).toBe(
      'Undone. DSCF4129 is undecided again.',
    )
    expect(copy.toast.undoneOne('DSCF4129', 'keep')).toBe('Undone. DSCF4129 is kept again.')
    expect(copy.toast.undoneMany(3, 'keep')).toBe('Undone. 3 shots are kept again.')
    expect(copy.toast.undoneMany(3, null)).toBe('Undone. 3 shots are back as they were.')
  })

  it("heads a group as the sheet's mockup does", () => {
    expect(copy.group.name(6)).toBe('Group 7')
    expect(copy.group.meta('burst', 5, '14:02')).toBe('Burst · 5 shots · 14:02')
    expect(copy.group.meta('single', 1, '14:30')).toBe('Single · 14:30')
    expect(copy.group.meta('single', 1, null)).toBe('Single')
    expect(copy.group.videosMeta(2)).toBe('2 videos · not scored')
  })

  it("says a roll's state after its count", () => {
    const roll = rollHead({
      counts: { shots: 48, kept: 0, not_kept: 48, deleted: 0, videos: 2 },
    })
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
        state: 'Undecided',
        score: 41,
        rank: '4 of 5',
        suggestion: null,
        video: false,
        notes: ['Keep wasn’t saved'],
      }),
    ).toBe('Shot 24, DSCF4129, undecided, score 41, 4 of 5 in its group, keep wasn’t saved')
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
    const silent = copy.errors.upload('2026-12-11_x100vi_01', 17, null)
    expect(`${silent.detail} ${silent.command}`).toBe(
      'The 17 shots are safe in the outbox. On the server, run image-roll upload 2026-12-11_x100vi_01 --retry',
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
