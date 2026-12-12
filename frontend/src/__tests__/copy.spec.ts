// @vitest-environment node
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import * as copy from '@/lib/copy'
import {
  clock,
  count,
  fileLabel,
  fileSize,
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
    [{ total: 48, sending: 39, rejected: 9, undecided: 22 }],
    [{ total: 3, sending: 0, rejected: 3, undecided: 0 }],
    [['DSCF4129'], null],
    [['DSCF4129', 'DSCF4130'], 'The server said so.'],
    ['2026-12-11_x100vi_01', 39, 'Its last upload failed.'],
    ['Group 8', 'Similar', 1, 4],
    ['light'],
    [rollHead()],
    [rollHead({ state: 'approved', upload: { status: 'failed', reason: 'x' } })],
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
  const figures = { total: 48, sending: 39, rejected: 9, undecided: 22 }

  it('states what approving does, with figures', () => {
    expect(copy.approve.note(figures)).toBe(
      'Approving sends 39 shots to Immich, undecided shots included. 9 rejected shots stay in the inbox.',
    )
    expect(copy.approve.approved(figures)).toBe(
      'Approved. 39 shots are queued for upload to Immich. 9 rejected shots stay in the inbox. Decisions on this roll can no longer change.',
    )
    expect(copy.approve.uploaded(figures)).toBe(
      'Uploaded 39 shots to Immich. 9 rejected shots stay in the inbox.',
    )
    expect(copy.approve.approved({ total: 48, sending: 0, rejected: 48, undecided: 0 })).toBe(
      'Approved. Nothing was uploaded. All 48 shots are rejected and stay in the inbox.',
    )
  })

  it('does not call shots queued once their upload has failed', () => {
    expect(copy.approve.approved(figures, 'failed')).toBe(
      'Approved. 39 shots are in the outbox. 9 rejected shots stay in the inbox. Decisions on this roll can no longer change.',
    )
  })

  it('names the confirm step by what it sends', () => {
    expect(copy.approve.confirm(figures)).toBe('Approve 39 shots')
    expect(copy.approve.confirmNote(figures)).toBe(
      'This can’t be undone. 39 shots go to Immich, undecided shots included. 9 rejected shots stay in the inbox.',
    )
  })

  it('leaves out what does not apply', () => {
    expect(copy.approve.note({ total: 1, sending: 1, rejected: 0, undecided: 0 })).toBe(
      'Approving sends 1 shot to Immich.',
    )
    expect(copy.approve.note({ total: 2, sending: 1, rejected: 1, undecided: 0 })).toBe(
      'Approving sends 1 shot to Immich. 1 rejected shot stays in the inbox.',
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
