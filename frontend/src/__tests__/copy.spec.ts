// @vitest-environment node
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import { type Counts, type FinishedPhotos, ROLL_STATES, type RollHead } from '@/api/types'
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

const unfinished = (n: number, kind: copy.Unfinished['kind'], preset?: string) =>
  Array.from({ length: n }, (_, at) => ({
    shotId: at,
    name: `DSCF${4127 + at}`,
    kind,
    ...(preset === undefined ? {} : { preset }),
  }))
const PHOTOS: FinishedPhotos = {
  in_immich: 0,
  making: 0,
  waiting: 0,
  failed: 0,
  waits_until: null,
  not_started: null,
  failures: [],
}
const failed = (kind: copy.Unfinished['kind'], again: boolean) => ({
  id: 1,
  shot_key: 'DCIM/100DEMO/DEMO0001',
  name: 'DSCF4127',
  kind,
  reason: 'The server said so.',
  next_try_at: again ? '2026-12-27T09:30:00+00:00' : null,
  can_retry: again,
})

/**
 * Every string the copy module can say, with each function called on sample figures. `without` leaves
 * out the samples with that word: a function that says its argument would say it back.
 */
function everySentence(without?: string): string[] {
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
    [{ shots: 48, kept: 17, not_kept: 31, not_viewed: 0, deleted: 0, videos: 2 }],
    ['keep', ['DSCF4129'], 'undecided', 'The server said so.'],
    ['undecided', ['DSCF4129'], 'keep', 'The server said so.'],
    ['undecided', ['DSCF4129', 'DSCF4130'], null, null],
    ['keep', ['DSCF4129']],
    ['undecided', ['DSCF4129', 'DSCF4130']],
    ['keep'],
    ['undecided'],
    ['DSCF4129', 'not_viewed'],
    ['DSCF4129', 'rejected'],
    [3, 'keep'],
    [3, 'not_viewed'],
    [3, 'rejected'],
    [3, null],
    ['Burst', 3, 6, '14:02'],
    // Stars (W13, mockup 261216-star-ratings).
    ['stars'],
    ['DSCF4128', false, null, 3],
    ['DSCF4128', true, 3, null],
    ['DSCF4128', true, 2, 4],
    ['undecided', ['DSCF4128'], 3],
    ['undecided', ['DSCF4128'], 1],
    ['DSCF4128', 'keep', 3],
    ['stars', ['DSCF4128'], 'keep', 'The server said so.'],
    ['stars', ['DSCF4128']],
    [SET_ASIDE_PATH, '2026-12-26T09:30:00.123456+00:00'],
    [['DSCF4129'], null],
    [['DSCF4129', 'DSCF4130'], 'The server said so.'],
    ['2026-12-11_x100vi_01', 39, 'Its last upload failed.'],
    ['Group 8', 'Similar', 1, 4],
    ['light'],
    // The edits of the kept shots, and their finished photos (W30).
    ...(['preset_gone', 'preset_damaged', 'no_picture', 'disk'] as const).flatMap((kind) =>
      [1, 2, 5].map((n) => [
        {
          total: 48,
          kept: 17,
          notKept: 31,
          days: 14,
          edits: { finishing: n, unfinished: unfinished(n, kind) },
        },
      ]),
    ),
    ...[true, false].flatMap((closed) => [
      [{ ...PHOTOS, in_immich: 3, making: 1, waiting: 2 }, closed],
      [{ ...PHOTOS, waiting: 2 }, closed, true],
      [{ ...PHOTOS, waiting: 2, waits_until: '2026-12-27T09:00:00+01:00' }, closed],
    ]),
    ...(['no_room', 'in_trash', 'refused', 'original'] as const).map((kind) => [
      { ...PHOTOS, in_immich: 2, failures: [failed(kind, true), failed(kind, false)] },
      { state: 'closed', originalsInImmich: true },
    ]),
    [{ message: 'The server said so.', hint: 'The server said so.' }, true],
    ['late'],
    ...([null, 'no_room', 'program', 'not_started'] as const).map((why) => [
      { ready: 1, of: 17, given_up: 1, waits_until: '2026-12-27T09:00:00+01:00', held_up_by: why },
    ]),
    [rollHead()],
    [rollHead({ state: 'approved', upload: { status: 'failed', reason: 'x' } })],
    // Every state past review, with some kept, none kept and all kept, and for a closed roll
    // with its files set aside and with them deleted.
    ...ROLL_STATES.flatMap((state) =>
      [
        { shots: 48, kept: 17, not_kept: 31, not_viewed: 0, deleted: 0, videos: 2 },
        { shots: 48, kept: 0, not_kept: 48, not_viewed: 0, deleted: 0, videos: 2 },
        { shots: 1, kept: 0, not_kept: 1, not_viewed: 0, deleted: 0, videos: 0 },
        { shots: 48, kept: 48, not_kept: 0, not_viewed: 0, deleted: 0, videos: 2 },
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
      for (const sample of samples.filter((each) => !each.includes(without))) {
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

  // One assertion over every pair, not one per pair: tens of thousands of `expect` calls took
  // about a second on an idle machine and ran past the 5-second test timeout under load.
  it("never says one of the design system's banned words", () => {
    const said = sentences.flatMap((sentence) =>
      checks.forbidden_words
        .filter((word) => sentence.toLowerCase().includes(word))
        .map((word) => `${word}: ${sentence}`),
    )
    expect(said).toEqual([])
  })

  // The words of 2026-12-29 (brand-design.md §10, calls 176 to 187). They took the place of "never
  // says reject" (W22, call 63): a shot that is not kept is Rejected once it was viewed.
  it('never says not kept or undecided, in any form', () => {
    const said = [
      ...everySentence('undecided'),
      // The functions that take the decision itself, which is still called undecided in the API.
      copy.toast.decided('undecided', ['DSCF4129']),
      copy.tile.refused('undecided'),
      copy.errors.retryRefused('undecided'),
      JSON.stringify(copy.errors.refusedDecision('undecided', ['DSCF4129'], 'keep', null)),
      JSON.stringify(copy.errors.refusedDecision('keep', ['DSCF4129'], 'undecided', null)),
      JSON.stringify(copy.errors.refusedUnknown('undecided', ['DSCF4129'])),
    ]
    expect(said.length).toBeGreaterThan(100)
    expect(said.filter((sentence) => /not kept|undecided/i.test(sentence))).toEqual([])
  })

  it('says rejected of a shot that is not kept, in review and past it', () => {
    expect(copy.STATE_WORDS).toEqual({
      kept: 'Kept',
      rejected: 'Rejected',
      not_viewed: 'Not viewed',
    })
    expect(copy.header.counts).toMatchObject({ rejected: 'rejected', notViewed: 'not viewed' })
    expect([copy.keys.reject, copy.actions.rejectShot]).toEqual(['Reject', 'Reject shot'])
  })

  it('counts the others before the approval, and calls them rejected after it', () => {
    const counts = { shots: 48, kept: 17, not_kept: 31, not_viewed: 9, deleted: 0, videos: 2 }
    const before = [counts, { ...counts, kept: 0, not_kept: 48 }, { ...counts, shots: 1, kept: 0 }]
      .map((each) => copy.approveFigures(each, 14))
      .flatMap((each) => [
        copy.approve.note(each),
        copy.approve.confirmNote(each),
        copy.approve.confirmNothingNote(each),
      ])
    // Not all of them have a cross yet, so the line may not say that they are rejected.
    expect(JSON.stringify(before)).not.toMatch(/reject|discard/i)
    const after = ROLL_STATES.filter((state) => state !== 'ingested' && state !== 'analysed').map(
      (state) => copy.approve.result(rollHead({ state, reviewable: false, counts })),
    )
    expect(JSON.stringify(after)).toContain('rejected')
    expect(JSON.stringify(after)).not.toMatch(/discard/i)
  })

  it('says discarded only of the filter of the confirm step, and of edits that go', () => {
    const said = sentences.filter((sentence) => /discard/i.test(sentence))
    const filter = said.filter((sentence) =>
      /^(Show discarded|Showing the .* discarded shot)/.test(sentence),
    )
    expect(filter.length).toBeGreaterThan(1)
    expect(
      said.filter((each) => !filter.includes(each)).filter((each) => /shot|photo/i.test(each)),
    ).toEqual([])
  })

  // Call 179: picking is what the reviewer does, so the app only suggests.
  it('says pick nowhere but in the words that find a command', () => {
    expect(sentences.filter((sentence) => /\bpicks?\b/i.test(sentence))).toEqual([
      copy.palette.suggestedWords,
    ])
  })

  // W13 criterion 4 (finding F18): a kept original moves to the library and every other one is
  // set aside and deleted, so no sentence may say that either stays in the inbox.
  it('never says that a file is, or stays, in the inbox', () => {
    expect(sentences.some((sentence) => sentence.includes('deleted 14 days after'))).toBe(true)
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
  const counts = { shots: 48, kept: 17, not_kept: 31, not_viewed: 0, deleted: 0, videos: 2 }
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
      { shots: kept + notKept, kept, not_kept: notKept, not_viewed: 0, deleted: 0, videos: 0 },
      days,
    )

  // The one place that knows what Approve does with each decision. A change to that rule
  // changes this test and the next four, and no other.
  it('counts what approving does from the API’s counts and its days', () => {
    expect(figures).toEqual({ total: 48, kept: 17, notKept: 31, notViewed: 0, days: 14 })
    expect(copy.approveFigures({ ...counts, not_viewed: 9 }, 14).notViewed).toBe(9)
  })

  it('states what approving does, with the count that is kept and the count that is deleted', () => {
    expect(copy.approve.note(figures)).toEqual({
      heading: 'Approving this roll',
      items: [
        '17 kept photos go to Immich and the library.',
        '31 other photos are deleted 14 days after the upload finishes.',
      ],
    })
    expect(copy.approve.note(of(1, 1))).toEqual({
      heading: 'Approving this roll',
      items: [
        '1 kept photo goes to Immich and the library.',
        '1 other photo is deleted 14 days after the upload finishes.',
      ],
    })
    expect(copy.approve.note(of(1, 47))).toEqual({
      heading: 'Approving this roll',
      items: [
        '1 kept photo goes to Immich and the library.',
        '47 other photos are deleted 14 days after the upload finishes.',
      ],
    })
  })

  it('says how many of the others were never viewed, in both steps, and nothing at 0', () => {
    const seen = (notViewed: number, kept = 1012, notKept = 832) => ({
      ...of(kept, notKept),
      notViewed,
    })
    const items = [
      '1,012 kept photos go to Immich and the library.',
      '832 other photos are deleted 14 days after the upload finishes.',
      '310 of those you haven’t viewed.',
    ]
    expect(copy.approve.note(seen(310))).toEqual({ heading: 'Approving this roll', items })
    expect(copy.approve.confirmNote(seen(310))).toEqual({ heading: 'This can’t be undone.', items })
    expect(copy.approve.note(seen(1))).toMatchObject({
      items: expect.arrayContaining(['1 of those you haven’t viewed.']) as string[],
    })
    expect(JSON.stringify(copy.approve.note(seen(0)))).not.toContain('viewed')
    const none = {
      items: [
        'Nothing goes to Immich.',
        'All 48 photos are deleted 14 days after the roll is closed.',
        '9 of those you haven’t viewed.',
      ],
    }
    for (const said of ['note', 'confirmNote', 'confirmNothingNote'] as const) {
      expect(copy.approve[said](seen(9, 0, 48))).toMatchObject(none)
    }
  })

  it('leaves out what does not apply: one fact, so one sentence, when every shot is kept', () => {
    expect(copy.approve.note(of(3, 0))).toBe(
      'Approving sends 3 kept photos to Immich and the library.',
    )
    expect(copy.approve.note(of(1, 0))).toBe(
      'Approving sends 1 kept photo to Immich and the library.',
    )
    expect(copy.approve.confirmNote(of(3, 0))).toEqual({
      heading: 'This can’t be undone.',
      items: ['3 kept photos go to Immich and the library.'],
    })
  })

  // W30, option A of brand/design-system/mockups/261226-finished-photos/.
  describe('the edits of the kept shots', () => {
    const with_ = (
      finishing: number,
      cannot: copy.Unfinished[] = [],
      kept = 17,
      notKept = 31,
    ): copy.ApproveFigures => ({
      ...of(kept, notKept),
      edits: { finishing, unfinished: cannot },
    })
    const items = (each: copy.ApproveFigures) =>
      (copy.approve.confirmNote(each) as copy.ListCopy).items.slice(1, -1)

    it('says before the press what becomes of them', () => {
      expect(copy.approve.note(with_(4))).toEqual({
        heading: 'Approving this roll',
        items: [
          '17 kept photos go to Immich and the library.',
          '4 of them are edited. Each gets a finished photo on top of its originals.',
          '31 other photos are deleted 14 days after the upload finishes.',
        ],
      })
      expect(items(with_(1))).toEqual([
        '1 of them is edited. It gets a finished photo on top of its originals.',
      ])
      expect(items(with_(1, [], 1))).toEqual([
        'It is edited. It gets a finished photo on top of its originals.',
      ])
    })

    it('is a list too when every shot is kept, for it has two facts then', () => {
      expect(copy.approve.note(with_(2, [], 17, 0))).toEqual({
        heading: 'Approving this roll',
        items: [
          '17 kept photos go to Immich and the library.',
          '2 of them are edited. Each gets a finished photo on top of its originals.',
        ],
      })
    })

    it('says in the second step which photo goes without its edits, and what to do', () => {
      expect(
        copy.approve.confirmNote(with_(3, unfinished(1, 'preset_gone', 'Warm evening'))),
      ).toEqual({
        heading: 'This can’t be undone.',
        items: [
          '17 kept photos go to Immich and the library.',
          '3 of them are edited. Each gets a finished photo on top of its originals.',
          'DSCF4127 goes without its edits: its preset, Warm evening, is gone.',
          '31 other photos are deleted 14 days after the upload finishes.',
        ],
        closing: 'To give DSCF4127 another preset, cancel and open Edit.',
      })
    })

    it('has true words for every kind, and names a few of many', () => {
      const line = (n: number, kind: copy.Unfinished['kind'], preset?: string) =>
        items(with_(0, unfinished(n, kind, preset)))
      expect(line(1, 'preset_gone')).toEqual([
        'DSCF4127 goes without its edits: its preset is gone.',
      ])
      expect(line(5, 'preset_gone')).toEqual([
        'DSCF4127, DSCF4128, DSCF4129 and 2 more go without their edits: their presets are gone.',
      ])
      expect(line(1, 'preset_damaged', 'Warm evening')).toEqual([
        'DSCF4127 goes without its edits: its preset, Warm evening, is damaged on the server.',
      ])
      expect(line(1, 'preset_damaged')).toEqual([
        'DSCF4127 goes without its edits: the LUT they need is damaged on the server.',
      ])
      expect(line(2, 'preset_damaged')).toEqual([
        'DSCF4127 and DSCF4128 go without their edits: the LUTs they need are damaged on the server.',
      ])
      expect(line(1, 'no_picture')).toEqual([
        'DSCF4127 goes without its edits: they can’t be read.',
      ])
    })

    // The approval answers 503 then: no photo goes anywhere, with or without its edits.
    it('doesn’t promise that photos go without their edits when the disk is away', () => {
      const said = copy.approve.confirmNote(with_(4, unfinished(1, 'disk'))) as copy.ListCopy
      expect(said.items[1]).toBe(
        'The server can’t approve the roll now: its disk doesn’t give what the edits of DSCF4127 need.',
      )
      expect(JSON.stringify(said)).not.toContain('without')
      expect(said.closing).toBe(
        'Check that the photos dataset is mounted on the server, then approve.',
      )
    })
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
        kept === 0
          ? total === 1
            ? 'The 1 photo'
            : `All ${total} photos`
          : `${notKept} other photo`
      for (const said of [copy.approve.note(each), copy.approve.confirmNote(each)]) {
        const sentence = JSON.stringify(said)
        expect(sentence, sentence).toContain(figure)
        expect(sentence, sentence).toMatch(
          /deleted \d+ days? after the (upload finishes|roll is closed)\./,
        )
      }
    }
  })

  it('says outright, at the confirm step, what is kept and what is deleted', () => {
    expect(copy.approve.confirm(figures)).toBe('Approve 17 shots')
    expect(copy.approve.confirm(of(1, 5))).toBe('Approve 1 shot')
    expect(copy.approve.confirmNote(figures)).toEqual({
      heading: 'This can’t be undone.',
      items: [
        '17 kept photos go to Immich and the library.',
        '31 other photos are deleted 14 days after the upload finishes.',
      ],
    })
    expect(copy.approve.confirmNote(of(1, 1))).toEqual({
      heading: 'This can’t be undone.',
      items: [
        '1 kept photo goes to Immich and the library.',
        '1 other photo is deleted 14 days after the upload finishes.',
      ],
    })
  })

  it('takes the number of days from the API, never from itself', () => {
    const said = (value: unknown): string => JSON.stringify(value)
    expect(said(copy.approve.note(copy.approveFigures(counts, 30)))).toContain(
      'deleted 30 days after the upload finishes.',
    )
    expect(said(copy.approve.note(copy.approveFigures(counts, 1)))).toContain(
      'deleted 1 day after the upload finishes.',
    )
    expect(said(copy.approve.note(of(0, 3, 1)))).toContain(
      'deleted 1 day after the roll is closed.',
    )
    expect(said(copy.approve.confirmNothingNote(of(0, 3, 30)))).toContain(
      'deleted 30 days after the roll is closed.',
    )
  })

  it('asks a second time for a roll with no shot kept', () => {
    const none = of(0, 48)
    const nothing = [
      'Nothing goes to Immich.',
      'All 48 photos are deleted 14 days after the roll is closed.',
    ]
    expect(copy.approve.note(none)).toEqual({ heading: 'Approving this roll', items: nothing })
    expect(copy.approve.confirm(none)).toBe('Approve and upload nothing')
    expect(copy.approve.confirmNote(none)).toEqual({
      heading: 'This can’t be undone.',
      items: nothing,
    })
    expect(copy.approve.confirmNothing).toBe('Approve and keep nothing')
    expect(copy.approve.confirmNothingNote(none)).toEqual({
      heading: 'No photo on this roll is kept.',
      items: [
        'Nothing goes to Immich.',
        'All 48 photos are deleted 14 days after the roll is closed.',
      ],
      closing: 'Press again to approve.',
    })
    const one = of(0, 1)
    expect(copy.approve.note(one)).toEqual({
      heading: 'Approving this roll',
      items: [
        'Nothing goes to Immich.',
        'The 1 photo is deleted 14 days after the roll is closed.',
      ],
    })
    expect(copy.approve.confirmNothingNote(one)).toEqual({
      heading: 'No photo on this roll is kept.',
      items: [
        'Nothing goes to Immich.',
        'The 1 photo is deleted 14 days after the roll is closed.',
      ],
      closing: 'Press again to approve.',
    })
  })

  it('says what the sheet shows while only the discarded shots are on it', () => {
    expect(copy.header.showDiscarded).toBe('Show discarded')
    expect(copy.header.showAll).toBe('Show all shots')
    expect(copy.approve.showing(figures)).toBe(
      'Showing the 31 discarded shots. To change a decision, cancel first.',
    )
    expect(copy.approve.showing(of(5, 1))).toBe(
      'Showing the 1 discarded shot. To change a decision, cancel first.',
    )
    expect(copy.group.metaShowing('Burst', 3, 6, '14:02')).toBe('Burst · 3 of 6 shots · 14:02')
    expect(copy.group.metaShowing('Single', 1, 1, '14:30')).toBe('Single · 14:30')
    expect(copy.group.metaShowing(null, 1, 2, null)).toBe('1 of 2 shots')
  })

  it('labels the header’s counts: rejected and not viewed, never undecided', () => {
    expect(copy.header.counts.kept).toBe('kept')
    expect(copy.header.counts.notViewed).toBe('not viewed')
    expect(copy.header.counts.rejected).toBe('rejected')
    expect(Object.keys(copy.header.counts)).toEqual([
      'shots',
      'kept',
      'rejected',
      'notViewed',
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

  it('says what an approved roll waits for, and when the rejected shots go', () => {
    const approved = roll({ state: 'approved', reviewable: false })
    expect(copy.approve.result(approved)).toEqual({
      heading: 'Approved.',
      items: [
        '17 shots are queued for upload to Immich.',
        '31 shots are rejected.',
        'Rejected shots are deleted 14 days after the upload finishes.',
        'Decisions on this roll can no longer change.',
      ],
    })
    // Not "queued" once the upload has failed.
    expect(
      copy.approve.result({ ...approved, upload: { status: 'failed', reason: 'x' } })?.items,
    ).toEqual([
      '17 shots are in the outbox.',
      '31 shots are rejected.',
      'Rejected shots are deleted 14 days after the upload finishes.',
      'Decisions on this roll can no longer change.',
    ])
    const withCounts = (kept: number, notKept: number) =>
      copy.approve.result({
        ...approved,
        counts: {
          shots: kept + notKept,
          kept,
          not_kept: notKept,
          not_viewed: 0,
          deleted: 0,
          videos: 0,
        },
      })?.items
    expect(withCounts(1, 1)).toEqual([
      '1 shot is queued for upload to Immich.',
      '1 shot is rejected.',
      'The rejected shot is deleted 14 days after the upload finishes.',
      'Decisions on this roll can no longer change.',
    ])
    expect(withCounts(3, 0)).toEqual([
      '3 shots are queued for upload to Immich.',
      'Decisions on this roll can no longer change.',
    ])
  })

  it('says an uploaded roll is not closed yet', () => {
    expect(copy.approve.result(roll({ state: 'uploaded', reviewable: false }))).toEqual({
      heading: 'Uploaded.',
      items: [
        '17 shots are in Immich.',
        'The roll isn’t closed yet.',
        '31 shots are rejected.',
        'Rejected shots are deleted 14 days after the roll is closed.',
      ],
    })
    const withCounts = (kept: number, notKept: number) =>
      copy.approve.result(
        roll({
          state: 'uploaded',
          reviewable: false,
          counts: {
            shots: kept + notKept,
            kept,
            not_kept: notKept,
            not_viewed: 0,
            deleted: 0,
            videos: 0,
          },
        }),
      )?.items
    expect(withCounts(1, 1)).toEqual([
      '1 shot is in Immich.',
      'The roll isn’t closed yet.',
      '1 shot is rejected.',
      'The rejected shot is deleted 14 days after the roll is closed.',
    ])
    expect(withCounts(3, 0)).toEqual(['3 shots are in Immich.', 'The roll isn’t closed yet.'])
  })

  it('says a roll with nothing kept waits to be closed, and that its decisions are final', () => {
    const nothing = (shots: number) =>
      copy.approve.result(
        roll({
          state: 'nothing_kept',
          reviewable: false,
          counts: { shots, kept: 0, not_kept: shots, not_viewed: 0, deleted: 0, videos: 0 },
        }),
      )
    expect(nothing(48)).toEqual({
      heading: 'Approved.',
      items: [
        'Nothing goes to Immich.',
        'All 48 shots are rejected.',
        'Rejected shots are deleted 14 days after the roll is closed.',
        'Decisions on this roll can no longer change.',
      ],
    })
    expect(nothing(1)?.items).toEqual([
      'Nothing goes to Immich.',
      'The 1 shot is rejected.',
      'It is deleted 14 days after the roll is closed.',
      'Decisions on this roll can no longer change.',
    ])
  })

  it('names the folder, the files and the day for a closed roll, and how to rescue a file', () => {
    const closed = roll({ state: 'closed', reviewable: false, closed: true, set_aside: setAside })
    const day = localDay(setAside.delete_after)
    const folder = '_rejected/2026-12-11_x100vi_01/'
    const files = (before: string) => ({ before, code: folder, after: ' on the server.' })
    expect(copy.approve.result(closed)).toEqual({
      heading: 'Closed.',
      items: [
        '17 shots are in Immich.',
        '31 shots are rejected.',
        files('Their 52 files are in '),
        `They are deleted on ${day}.`,
      ],
      closing: 'To rescue one, copy it out of that folder before then.',
    })
    // The day is the API's delete_after, in the reader's zone. The year shows once it is over.
    expect(day).toMatch(/^2[56] Dec( 2026)?$/)
    // What was set aside comes from the files' stages (`set_aside`), not from the decisions.
    const with_ = (counts: Counts, shots: number, many: number) =>
      copy.approve.result({ ...closed, counts, set_aside: { ...setAside, shots, files: many } })
        ?.items
    expect(
      with_({ shots: 48, kept: 47, not_kept: 1, not_viewed: 0, deleted: 0, videos: 2 }, 1, 1),
    ).toEqual([
      '47 shots are in Immich.',
      '1 shot is rejected.',
      files('Its 1 file is in '),
      `It is deleted on ${day}.`,
    ])
    expect(
      with_({ shots: 48, kept: 0, not_kept: 48, not_viewed: 0, deleted: 0, videos: 2 }, 48, 80),
    ).toEqual([
      'Nothing was uploaded.',
      'All 48 shots are rejected.',
      files('Their 80 files are in '),
      `They are deleted on ${day}.`,
    ])
    expect(
      with_({ shots: 1, kept: 0, not_kept: 1, not_viewed: 0, deleted: 0, videos: 0 }, 1, 2),
    ).toEqual([
      'Nothing was uploaded.',
      'The 1 shot is rejected.',
      files('Its 2 files are in '),
      `They are deleted on ${day}.`,
    ])
    // Figures of four digits take a comma, as the mockup writes them.
    expect(
      with_(
        { shots: 936, kept: 10, not_kept: 926, not_viewed: 0, deleted: 0, videos: 4 },
        926,
        1838,
      )?.[2],
    ).toEqual(files('Their 1,838 files are in '))
  })

  it('tells a closed roll that kept everything from one whose other files are deleted', () => {
    const closed = roll({ state: 'closed', reviewable: false, closed: true, set_aside: null })
    const withCounts = (kept: number, notKept: number, deleted: number) =>
      copy.approve.result({
        ...closed,
        counts: {
          shots: kept + notKept,
          kept,
          not_kept: notKept,
          not_viewed: 0,
          deleted,
          videos: 0,
        },
      })
    // Every shot was kept: nothing was ever set aside.
    expect(withCounts(48, 0, 0)).toEqual({
      heading: 'Closed.',
      items: ['48 shots are in Immich.', 'No shot is rejected.'],
    })
    // The retention sweep has run: `counts.deleted` says so.
    expect(withCounts(17, 31, 31)?.items).toEqual([
      '17 shots are in Immich.',
      'The 31 rejected shots were deleted.',
    ])
    expect(withCounts(47, 1, 1)?.items).toEqual([
      '47 shots are in Immich.',
      'The 1 rejected shot was deleted.',
    ])
    expect(withCounts(0, 48, 48)?.items).toEqual([
      'Nothing was uploaded.',
      'The 48 rejected shots were deleted.',
    ])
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
      items: ['DSCF4129 isn’t kept.'],
      reason: 'The catalogue is locked.',
    })
    expect(copy.errors.refusedDecision('undecided', ['DSCF4129'], 'keep', null)).toMatchObject({
      failed: 'The change to DSCF4129 wasn’t saved.',
    })
    expect(copy.errors.refusedDecision('undecided', ['DSCF4129'], 'keep', null).items[0]).toBe(
      'DSCF4129 is still kept.',
    )
    expect(copy.errors.refusedDecision('undecided', ['A', 'B', 'C'], null, null)).toEqual({
      failed: 'The change to 3 shots wasn’t saved.',
      items: ['The 3 shots are as the server has them.', 'The server didn’t answer.'],
      closing: 'Check that it is running, then retry.',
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
      copy.errors.approvalShotsKept({
        shots: 48,
        kept,
        not_kept: 48 - kept,
        not_viewed: 0,
        deleted: 0,
        videos: 0,
      })
    expect(says(2)).toEqual({
      failed: 'The roll wasn’t approved.',
      items: [
        'A shot is kept now: the server holds 2 kept shots.',
        'The counts show the server’s.',
      ],
      closing: 'Check them, then approve again.',
    })
    expect(says(1).items[0]).toBe('A shot is kept now: the server holds 1 kept shot.')
  })

  it('says where a set-aside shot’s files are, and that a deleted shot’s are gone', () => {
    expect(copy.tile.setAside).toBe('Set aside')
    expect(copy.tile.deleted).toBe('Deleted')
    expect(copy.detail.setAside).toBe('Set aside')
    expect(copy.detail.deleted).toBe('Deleted')
    expect(copy.detail.deletedWhy).toEqual([
      'This shot was rejected.',
      'Its files were deleted after the roll was closed.',
    ])
    expect(copy.detail.setAsideWhere(setAside.path, setAside.delete_after)).toEqual([
      {
        before: 'The files are in ',
        code: '_rejected/2026-12-11_x100vi_01/',
        after: ' on the server.',
      },
      `They are deleted on ${localDay(setAside.delete_after)}.`,
    ])
  })

  it('names the hint for a clear failure a suggested skip', () => {
    expect(copy.tile.suggestedSkip).toBe('Suggested skip')
    expect(copy.tile.suggested).toBe('Suggested')
  })

  it('names the two decisions’ actions and their keys’ hints', () => {
    expect(copy.actions.keepShot).toBe('Keep shot')
    expect(copy.actions.clearKeep).toBe('Clear keep')
    expect(copy.actions.rejectShot).toBe('Reject shot')
    expect(copy.actions.keepSuggested).toBe('Keep suggested photos')
    expect(copy.keys.keep).toBe('Keep')
    expect(copy.keys.reject).toBe('Reject')
  })

  it('says what a decision did in the past tense', () => {
    // One shot is named: focus has moved on by the time the toast shows (mockup 261213-keyboard-review-flow).
    expect(copy.toast.decided('keep', ['DSCF4135'])).toBe('Kept DSCF4135.')
    expect(copy.toast.decided('undecided', ['DSCF4135'])).toBe('Cleared the keep on DSCF4135.')
    // Many at once keep their count.
    expect(copy.toast.decided('keep', ['DSCF4135', 'DSCF4136', 'DSCF4137'])).toBe('Kept 3 shots.')
    expect(copy.toast.decided('undecided', ['DSCF4135', 'DSCF4136', 'DSCF4137'])).toBe(
      'Cleared the keep on 3 shots.',
    )
    expect(copy.toast.undoneOne('DSCF4129', 'rejected')).toBe('Undone. DSCF4129 is rejected again.')
    expect(copy.toast.undoneMany(3, 'not_viewed')).toBe('Undone. 3 shots have no mark again.')
    expect(copy.toast.undoneMany(3, 'rejected')).toBe('Undone. 3 shots are rejected again.')
    expect(copy.toast.undoneOne('DSCF4129', 'not_viewed')).toBe(
      'Undone. DSCF4129 has no mark again.',
    )
    expect(copy.toast.undoneOne('DSCF4129', 'kept')).toBe('Undone. DSCF4129 is kept again.')
    expect(copy.toast.undoneMany(3, 'kept')).toBe('Undone. 3 shots are kept again.')
    expect(copy.toast.undoneMany(3, null)).toBe('Undone. 3 shots are back as they were.')
    expect(copy.toast.undoneOne('DSCF4129', 'kept', 3, true)).toBe(
      'Redone. DSCF4129 is kept with 3 stars again.',
    )
    expect(copy.toast.undoneMany(3, 'kept', true)).toBe('Redone. 3 shots are kept again.')
    expect(copy.toast.backTo('DSCF4136', 'not_viewed', null)).toBe(
      'Back to DSCF4136. It has no mark again.',
    )
    expect(copy.toast.backTo('DSCF4136', 'rejected', null)).toBe(
      'Back to DSCF4136. It was rejected already.',
    )
    expect(copy.toast.backTo('DSCF4136', 'kept', 1)).toBe(
      'Back to DSCF4136. It was kept with 1 star already.',
    )
    expect(copy.toast.movedOn('DSCF4136')).toBe('Moved on from DSCF4136.')
  })

  it('says what a star key did, as the mockup’s words table does (W13)', () => {
    expect(copy.toast.rated('DSCF4128', false, null, 3)).toBe('Kept DSCF4128 with 3 stars.')
    expect(copy.toast.rated('DSCF4128', false, null, 1)).toBe('Kept DSCF4128 with 1 star.')
    expect(copy.toast.rated('DSCF4128', true, null, 3)).toBe('Rated DSCF4128 3 stars.')
    expect(copy.toast.rated('DSCF4128', true, 2, 1)).toBe('Rated DSCF4128 1 star.')
    expect(copy.toast.rated('DSCF4128', true, 3, null)).toBe('Cleared the stars on DSCF4128.')
    expect(copy.toast.rated('DSCF4128', true, 1, null)).toBe('Cleared the star on DSCF4128.')
    expect(copy.toast.decided('undecided', ['DSCF4128'], 3)).toBe(
      'Cleared the keep and the 3 stars on DSCF4128.',
    )
    expect(copy.toast.decided('undecided', ['DSCF4128'], 1)).toBe(
      'Cleared the keep and the star on DSCF4128.',
    )
    expect(copy.toast.decided('undecided', ['DSCF4128'], null)).toBe(
      'Cleared the keep on DSCF4128.',
    )
    expect(copy.toast.undoneOne('DSCF4128', 'kept', 3)).toBe(
      'Undone. DSCF4128 is kept with 3 stars again.',
    )
    expect(copy.toast.undoneOne('DSCF4128', 'kept', 1)).toBe(
      'Undone. DSCF4128 is kept with 1 star again.',
    )
    expect(copy.toast.undoneOne('DSCF4128', 'kept', null)).toBe('Undone. DSCF4128 is kept again.')
    expect(copy.toast.undoneOne('DSCF4128', 'not_viewed', null)).toBe(
      'Undone. DSCF4128 has no mark again.',
    )
  })

  it('names the stars in figures, the control for its shot, and the keys’ verbs', () => {
    expect([1, 2, 5].map(copy.stars.count)).toEqual(['1 star', '2 stars', '5 stars'])
    expect(copy.stars.control('DSCF4128')).toBe('Stars for DSCF4128')
    expect(copy.stars.heading).toBe('Stars')
    expect(copy.keys.rate).toBe('Rate')
    expect(copy.keys.to).toBe('to')
    expect(copy.actions.rateShot).toBe('Rate shot')
    expect(copy.actions.clearStars).toBe('Clear stars')
  })

  it('names a refused turn and exposure, and offers no second turn when no answer came', () => {
    expect(copy.tile.refused('turn')).toBe('Turn wasn’t saved')
    expect(copy.tile.refused('exposure')).toBe('Exposure wasn’t set')
    expect(copy.errors.retryRefused('turn')).toBe('Retry turn')
    expect(copy.errors.retryRefused('exposure')).toBe('Retry auto exposure')
    expect(copy.errors.refusedDecision('turn', ['DSCF4133'], 'keep', 'Busy.')).toEqual({
      failed: 'The turn of DSCF4133 wasn’t saved.',
      items: ['DSCF4133 shows only the changes that were saved.'],
      reason: 'Busy.',
    })
    expect(copy.errors.refusedDecision('turn', ['DSCF4133'], 'keep', null, 2).failed).toBe(
      '2 turns of DSCF4133 weren’t saved.',
    )
    expect(copy.errors.refusedDecision('exposure', ['DSCF4133'], 'keep', null)).toEqual({
      failed: 'The exposure of DSCF4133 wasn’t set.',
      items: ['DSCF4133 shows only the changes that were saved.', 'The server didn’t answer.'],
      closing: 'Check that it is running, then retry.',
    })
    expect(copy.errors.refusedUnknown('turn', ['DSCF4133'])).toEqual({
      failed: 'It isn’t known whether the turn of DSCF4133 was saved.',
      items: [
        'The server didn’t answer in time.',
        'DSCF4133 shows what the server last confirmed.',
      ],
      closing: 'Check it, then turn it again or dismiss this message.',
    })
    expect(copy.errors.refusedUnknown('exposure', ['DSCF4133']).failed).toBe(
      'It isn’t known whether the exposure of DSCF4133 was set.',
    )
  })

  it('names a refused rating, the shot as it stands, and its retry', () => {
    expect(copy.tile.refused('stars')).toBe('Stars weren’t saved')
    expect(copy.errors.retryRefused('stars')).toBe('Retry stars')
    expect(copy.errors.refusedDecision('stars', ['DSCF4128'], 'undecided', 'Busy.')).toEqual({
      failed: 'The stars for DSCF4128 weren’t saved.',
      items: ['DSCF4128 isn’t kept.'],
      reason: 'Busy.',
    })
    expect(copy.errors.refusedUnknown('stars', ['DSCF4128']).failed).toBe(
      'It isn’t known whether the stars for DSCF4128 were saved.',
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
    const roll = rollHead({
      counts: { shots: 48, kept: 0, not_kept: 48, not_viewed: 0, deleted: 0, videos: 2 },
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
        suggestion: 'Suggested',
        video: false,
      }),
    ).toBe('Shot 22, DSCF4127, kept, score 91, 1 of 5 in its group, suggested')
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
    expect(
      copy.shotLabel({
        number: 23,
        name: 'DSCF4128',
        state: 'Kept',
        stars: 3,
        score: 88,
        rank: '2 of 5',
        suggestion: null,
        video: false,
      }),
    ).toBe('Shot 23, DSCF4128, kept, 3 stars, score 88, 2 of 5 in its group')
    expect(
      copy.shotLabel({
        number: 23,
        name: 'DSCF4128',
        state: 'Undecided',
        edited: true,
        editProblem: 'DSCF4128 is shown without its edit: its preset is gone.',
        score: 88,
        rank: null,
        suggestion: 'Suggested',
        video: false,
      }),
    ).toBe(
      'Shot 23, DSCF4128, undecided, edit not shown, score 88, suggested. DSCF4128 is shown without its edit: its preset is gone.',
    )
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
    expect([...silent.items, `${silent.closing} ${silent.command}`]).toEqual([
      'The 17 shots are safe in the outbox.',
      'On the server, run image-roll upload 2026-12-11_x100vi_01 --retry',
    ])
    // The server's reason carries its own command, so the screen does not add a second one.
    const said = copy.errors.upload(
      '2026-12-11_x100vi_01',
      1,
      'Immich refused the key. Run: image-roll upload x --retry',
    )
    expect(said.items).toEqual(['The 1 shot is safe in the outbox.'])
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

// W1 criterion 1: every row of brand/design-system/mockups/261213-lists-not-prose's table, in
// its "As a list" words. A message with two or more facts is a heading, its items and what to
// do; one fact is one item, drawn as a line with no bullet.
describe('every message with several facts, as a heading and a list', () => {
  const SILENT = 'The server didn’t answer.'
  const LATE = 'The server didn’t answer in time.'
  const SAME = 'Nothing on it has changed.'

  it('lists why the rolls, a roll or a shot’s details didn’t load', () => {
    expect(copy.errors.rollsUnreachable).toEqual({
      failed: 'The rolls didn’t load.',
      items: [SILENT, SAME],
      closing: 'Check that image-roll is running on the server.',
    })
    expect(copy.errors.rollUnreachable('2026-12-13_x100vi_01')).toEqual({
      failed: 'The roll 2026-12-13_x100vi_01 didn’t load.',
      items: [SILENT, SAME],
    })
    expect(copy.errors.shotDetails('DSCF4129', null)).toEqual({
      failed: 'The details for DSCF4129 didn’t load.',
      items: [SILENT, SAME],
    })
    // The server's own words keep their line, and the one fact left stays a line.
    expect(copy.errors.shotDetails('DSCF4129', 'No such shot.')).toEqual({
      failed: 'The details for DSCF4129 didn’t load.',
      items: [SAME],
      reason: 'No such shot.',
    })
  })

  it('lists what is true of a dataset that isn’t set up, then the command', () => {
    expect(copy.errors.datasetNotReady).toEqual({
      failed: 'The photos dataset isn’t set up.',
      items: ['The server is running.', 'It has no catalogue yet.'],
      closing: 'Check that the dataset is mounted, then on the server run',
      command: 'image-roll init',
    })
  })

  it('lists a decision or an undo the server didn’t answer, or answered late', () => {
    expect(copy.errors.refusedDecision('keep', ['DSCF4129'], 'undecided', null)).toEqual({
      failed: 'The keep for DSCF4129 wasn’t saved.',
      items: ['DSCF4129 isn’t kept.', SILENT],
      closing: 'Check that it is running, then retry.',
    })
    expect(copy.errors.refusedUnknown('keep', ['DSCF4129'])).toEqual({
      failed: 'It isn’t known whether the keep for DSCF4129 was saved.',
      items: [LATE, 'DSCF4129 shows what the server last confirmed.'],
      closing: 'Check it, then retry or dismiss this message.',
    })
    expect(copy.errors.refusedUnknown('keep', ['A', 'B']).items).toEqual([
      LATE,
      'The 2 shots show what the server last confirmed.',
    ])
    expect(copy.errors.undo(null)).toEqual({
      failed: 'The last action wasn’t undone.',
      items: [SILENT, 'Every decision and edit is as it was.'],
      closing: 'Check that the server is running, then try again.',
    })
    expect(copy.errors.redo(null).failed).toBe('The last action wasn’t redone.')
    expect(copy.errors.undo('Locked.')).toEqual({
      failed: 'The last action wasn’t undone.',
      items: ['Every decision and edit is as it was.'],
      reason: 'Locked.',
    })
    expect(copy.errors.undoUnknown).toEqual({
      failed: 'It isn’t known whether the last action was undone.',
      items: [LATE, 'The shots show what the server last confirmed.'],
      closing: 'Check them, then undo again if the change is still there.',
    })
  })

  it('lists why a roll wasn’t approved, and says every decision is as it was', () => {
    expect(copy.errors.approvalChanged).toEqual({
      failed: 'The roll wasn’t approved.',
      items: [
        'The server holds other decisions than the ones on screen when Approve was pressed.',
        'The counts now show the server’s.',
      ],
      closing: 'Check them, then approve again.',
    })
    expect(copy.errors.approvalUnknown).toEqual({
      failed: 'It isn’t known whether the roll was approved.',
      items: [LATE, 'It may still be copying the files.', 'Every decision is as it was.'],
      closing: 'Wait a minute, then approve again.',
    })
    expect(copy.errors.approval(null)).toEqual({
      failed: 'The roll wasn’t approved.',
      items: [SILENT, 'Every decision is as it was.'],
      closing: 'Check that the server is running, then approve again.',
    })
    expect(copy.errors.approval('DSCF4127.RAF no longer matches its checksum.')).toEqual({
      failed: 'The roll wasn’t approved.',
      items: ['Every decision is as it was. Check the cause on the server, then approve again.'],
      reason: 'DSCF4127.RAF no longer matches its checksum.',
    })
  })

  it('lists a paused login and a failed logout', () => {
    expect(copy.errors.loginPaused(5, true)).toEqual({
      failed: 'The login is paused.',
      items: [
        'The user name or the password is wrong.',
        'After 5 failed logins in a row, the server makes the next one wait.',
      ],
      closing: 'Check both, then log in again when the time is up.',
    })
    expect(copy.errors.loginPaused(5, false)).toEqual({
      failed: 'The login is paused.',
      items: [
        'This login wasn’t checked.',
        'After 5 failed logins in a row, the server makes the next one wait.',
      ],
      closing: 'Log in again when the time is up.',
    })
    expect(copy.errors.logOut(null)).toEqual({
      failed: 'The logout didn’t work.',
      items: [SILENT, 'This browser is still logged in.'],
      closing: 'Check that image-roll is running on the server, then log out again.',
    })
  })

  it('lists a failed card copy and analysis, and keeps the server’s message and hint', () => {
    const failure = { message: 'Input/output error.', hint: 'Check the card.' }
    expect(copy.errors.cardCopy({ removable: true, ...failure })).toEqual({
      failed: 'The card wasn’t copied.',
      items: ['Nothing on the card changed.', 'The card can be removed.'],
      closing: 'Put it back in to copy it again.',
      reason: 'Input/output error.',
      hint: 'Check the card.',
    })
    expect(copy.errors.cardCopy({ removable: false, ...failure, hint: null })).toEqual({
      failed: 'The card wasn’t copied.',
      items: ['Nothing on the card changed.'],
      reason: 'Input/output error.',
    })
    expect(
      copy.errors.cardAnalysis({ roll: '2026-12-13_x100vi_02', removable: true, ...failure }),
    ).toEqual({
      failed: 'The analysis of 2026-12-13_x100vi_02 didn’t finish.',
      items: ['The roll is saved.', 'The card can be removed.'],
      reason: 'Input/output error.',
      hint: 'Check the card.',
    })
  })

  it('lists an upload waiting for a hand, and keeps one fact for a failed upload', () => {
    expect(copy.errors.uploadWaiting('immich-go stopped.')).toEqual({
      failed: 'The upload isn’t finished.',
      items: ['The roll is approved.', 'Every original is safe on the server.'],
      reason: 'immich-go stopped.',
    })
    expect(copy.errors.upload('2026-12-13_x100vi_01', 10, null)).toEqual({
      failed: 'The upload to Immich failed.',
      items: ['The 10 shots are safe in the outbox.'],
      closing: 'On the server, run',
      command: 'image-roll upload 2026-12-13_x100vi_01 --retry',
    })
  })

  it('keeps an error with one fact as one line', () => {
    for (const error of <copy.ErrorCopy[]>[
      copy.errors.preview('DSCF4138'),
      copy.errors.loginFailed,
      copy.errors.loginEmpty,
      copy.errors.loginBusy,
      copy.errors.loginUnreachable,
      copy.errors.loginUnknown,
      copy.errors.approvalDropped,
      copy.errors.approvalCancelled,
      copy.errors.decisionOnApprovedRoll,
      copy.errors.unknownRoll('x'),
      copy.errors.unknownShot('1', 'x'),
      copy.errors.unknownPage('/x'),
    ]) {
      expect(error.items, error.failed).toHaveLength(1)
      expect(error.closing, error.failed).toBeUndefined()
    }
    expect(copy.errors.preview('DSCF4138').items).toEqual(['The original is safe on the server.'])
  })

  it('lists what the card band says once a copy is done, stalled or found nothing new', () => {
    expect(copy.card.readyFacts(412, true)).toEqual({
      items: ['It holds 412 shots.', 'The card can be removed.'],
      closing: 'Don’t format it until the roll is in Immich.',
    })
    expect(copy.card.readyFacts(412, false)).toEqual({ items: ['It holds 412 shots.'] })
    expect(copy.card.readyFacts(null, false)).toEqual({ items: [] })
    expect(copy.card.nothingNewFacts(true)).toEqual({
      items: ['No roll was made.', 'The card can be removed.'],
    })
    expect(copy.card.nothingNewFacts(false)).toEqual({ items: ['No roll was made.'] })
    expect(copy.card.stalledCopy).toEqual({
      items: ['The card reader may have stopped answering.', 'Nothing on the card changed.'],
      closing: 'To see why, on the server run:',
    })
    expect(copy.card.stalledAnalysis).toEqual({
      items: ['The analysis may have stopped.', 'The roll’s files are safe.'],
      closing: 'To see why, on the server run:',
    })
  })

  it('lists why a file isn’t in Immich, then what to do', () => {
    expect(copy.notInImmich.detail(1, true)).toEqual({
      items: [
        'The upload didn’t put it in Immich.',
        'It’s in the library with the other kept files.',
      ],
      closing: 'To put it in Immich, upload it from there by hand.',
    })
    expect(copy.notInImmich.detail(14, true)).toEqual({
      items: [
        'The upload didn’t put them in Immich.',
        'They’re in the library with the other kept files.',
      ],
      closing: 'To put one in Immich, upload it from there by hand.',
    })
    expect(copy.notInImmich.detail(1, false)).toEqual({
      items: [
        'The upload didn’t put it in Immich.',
        'It goes into the library with the other kept files when the roll is closed.',
        'The list gives its path in the roll.',
      ],
      closing: 'Once it’s there, upload it by hand to put it in Immich.',
    })
    expect(copy.notInImmich.detail(2, false)).toEqual({
      items: [
        'The upload didn’t put them in Immich.',
        'They go into the library with the other kept files when the roll is closed.',
        'The list gives their paths in the roll.',
      ],
      closing: 'Once they’re there, upload one by hand to put it in Immich.',
    })
  })

  it('writes each fact as a whole sentence with a full stop', () => {
    const facts: string[] = []
    const take = (value: unknown): void => {
      if (typeof value !== 'object' || value === null) return
      const items = (value as { items?: unknown }).items
      if (Array.isArray(items)) {
        for (const item of items) {
          facts.push(typeof item === 'string' ? item : `${item.before}${item.code}${item.after}`)
        }
      }
    }
    const figures = copy.approveFigures(
      { shots: 48, kept: 17, not_kept: 31, not_viewed: 0, deleted: 0, videos: 2 },
      14,
    )
    take(copy.approve.note(figures))
    take(copy.approve.confirmNote(figures))
    for (const state of ROLL_STATES)
      take(copy.approve.result(rollHead({ state, reviewable: false })))
    for (const error of Object.values(copy.errors)) take(error)
    take(copy.errors.loginPaused(5, true))
    take(copy.card.readyFacts(3, true))
    take(copy.notInImmich.detail(3, false))
    expect(facts.length).toBeGreaterThan(20)
    for (const fact of facts) expect(fact, fact).toMatch(/^[A-Z0-9i].*\.$/)
  })
})
