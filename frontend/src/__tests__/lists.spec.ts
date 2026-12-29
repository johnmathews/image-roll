// W1 (brand/design-system/mockups/261213-lists-not-prose, option A): a message with two or more
// facts is a heading and a real list, one fact per item, then what to do. One fact stays a line
// with no bullet. The header's result keeps role="status" on the whole block, an InlineError
// keeps role="alert".
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import type { Counts, RollHead } from '@/api/types'
import ApproveRoll from '@/components/ApproveRoll.vue'
import InlineError from '@/components/InlineError.vue'
import * as copy from '@/lib/copy'

import { rollHead } from './fixtures'

type Found = { findAll: (selector: string) => { text: () => string }[] }

/** A message's lines as the eye reads them: its heading, each fact, then what to do. */
const lines = (element: Found): string[] =>
  element
    .findAll(
      '[data-part="heading"], [data-part="facts"] > li, [data-part="fact"], [data-part="closing"]',
    )
    .map((each) => each.text())

describe('an InlineError', () => {
  it('lists two or more facts in a real list, under its first line, then what to do', () => {
    const wrapper = mount(InlineError, { props: { copy: copy.errors.approvalUnknown } })
    const panel = wrapper.get('[data-part="error"]')
    expect(panel.attributes('role')).toBe('alert')
    const list = panel.get('ul[data-part="facts"]')
    expect(list.findAll('li').map((item) => item.text())).toEqual([
      'The server didn’t answer in time.',
      'It may still be copying the files.',
      'Every decision is as it was.',
    ])
    expect(lines(panel)).toEqual([
      'It isn’t known whether the roll was approved.',
      'The server didn’t answer in time.',
      'It may still be copying the files.',
      'Every decision is as it was.',
      'Wait a minute, then approve again.',
    ])
    // The first line keeps its glyph and error-ink; the facts are body text in ink.
    expect(panel.get('[data-part="heading"]').classes()).toEqual(
      expect.arrayContaining(['label', 'text-error-ink']),
    )
    expect(panel.find('[data-part="heading"] svg').exists()).toBe(true)
  })

  it('keeps one fact as a line with no bullet, and the command at the end of what to do', () => {
    const wrapper = mount(InlineError, {
      props: { copy: copy.errors.upload('2026-12-13_x100vi_01', 10, null) },
    })
    expect(wrapper.find('ul[data-part="facts"]').exists()).toBe(false)
    expect(wrapper.get('[data-part="fact"]').text()).toBe('The 10 shots are safe in the outbox.')
    const closing = wrapper.get('[data-part="closing"]')
    expect(closing.text()).toBe('On the server, run image-roll upload 2026-12-13_x100vi_01 --retry')
    expect(closing.get('code').text()).toBe('image-roll upload 2026-12-13_x100vi_01 --retry')
  })

  it('keeps the server’s reason on its own caption line, as the server wrote it', () => {
    const wrapper = mount(InlineError, {
      props: {
        copy: copy.errors.cardCopy({
          removable: true,
          message: 'Couldn’t read DSCF4127.RAF: Input/output error.',
          hint: 'Run the ingest again.',
        }),
      },
    })
    expect(wrapper.findAll('[data-part="facts"] > li')).toHaveLength(2)
    const reason = wrapper.get('[data-part="reason"]')
    expect(reason.text()).toBe('Couldn’t read DSCF4127.RAF: Input/output error.')
    expect(reason.classes()).toEqual(expect.arrayContaining(['caption', 'text-ink-secondary']))
    expect(wrapper.get('[data-part="hint"]').text()).toBe('Run the ingest again.')
  })
})

describe('the header’s result and the line under Approve roll', () => {
  const counts: Counts = {
    shots: 936,
    kept: 10,
    not_kept: 926,
    not_viewed: 926,
    deleted: 0,
    videos: 4,
  }
  const mountWith = (roll: RollHead, justApproved = true) =>
    mount(ApproveRoll, {
      props: {
        roll,
        step: 'idle' as const,
        figures: copy.approveFigures(roll.counts, roll.retention_days),
        showing: 'all' as const,
        blocked: 0,
        justApproved,
      },
    })

  it('reads an approved roll as a heading and four facts, the whole block a status', () => {
    const wrapper = mountWith(rollHead({ state: 'approved', reviewable: false, counts }))
    const result = wrapper.get('[data-part="approve-result"]')
    expect(result.attributes('role')).toBe('status')
    expect(result.get('[data-part="heading"]').classes()).toContain('label')
    expect(result.get('ul[data-part="facts"]').findAll('li')).toHaveLength(4)
    expect(lines(result)).toEqual([
      'Approved.',
      '10 shots are queued for upload to Immich.',
      '926 shots are rejected.',
      'Rejected shots are deleted 14 days after the upload finishes.',
      'Decisions on this roll can no longer change.',
    ])
  })

  it('pin: announces nothing for a roll that was approved before the screen opened', () => {
    const wrapper = mountWith(rollHead({ state: 'approved', reviewable: false, counts }), false)
    expect(wrapper.get('[data-part="approve-result"]').attributes('role')).toBeUndefined()
  })

  it('sets the folder of a closed roll in the mono face, and the rescue after the list', () => {
    const wrapper = mountWith(
      rollHead({
        state: 'closed',
        reviewable: false,
        closed: true,
        counts,
        set_aside: {
          path: '_rejected/2026-12-13_x100vi_01',
          files: 1838,
          shots: 926,
          set_aside_at: '2026-12-13T09:30:00.123456+00:00',
          delete_after: '2026-12-27T12:00:00.123456+00:00',
        },
      }),
    )
    const result = wrapper.get('[data-part="approve-result"]')
    const items = result.findAll('[data-part="facts"] > li')
    expect(items[2]!.text()).toBe(
      'Their 1,838 files are in _rejected/2026-12-13_x100vi_01/ on the server.',
    )
    expect(items[2]!.get('code').text()).toBe('_rejected/2026-12-13_x100vi_01/')
    expect(items[2]!.get('code').attributes('data-part')).toBe('set-aside-path')
    expect(result.get('[data-part="closing"]').text()).toBe(
      'To rescue one, copy it out of that folder before then.',
    )
  })

  it('heads the line under Approve roll in caption-strong, and lists what the press does', () => {
    const wrapper = mountWith(rollHead({ counts }))
    const note = wrapper.get('[data-part="approve-note"]')
    expect(note.attributes('id')).toBe('approve-note')
    expect(note.classes()).toContain('caption')
    expect(note.get('[data-part="heading"]').classes()).toContain('caption-strong')
    expect(lines(note)).toEqual([
      'Approving this roll',
      '10 kept photos go to Immich and the library.',
      '926 other photos are deleted 14 days after the upload finishes.',
      '926 of those you haven’t viewed.',
    ])
  })

  it('pin: keeps the line one sentence when it holds one fact', () => {
    const all: Counts = { shots: 48, kept: 48, not_kept: 0, not_viewed: 0, deleted: 0, videos: 0 }
    const note = mountWith(rollHead({ counts: all })).get('[data-part="approve-note"]')
    expect(note.find('ul').exists()).toBe(false)
    expect(note.text()).toBe('Approving sends 48 kept photos to Immich and the library.')
  })
})
