// W31: the note that names the files immich-go left out of an uploaded or closed roll's upload,
// built from option B of brand/design-system/mockups/261213-not-in-immich/, in its words.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'

import type { NotInImmichFile } from '@/api/types'
import NotInImmich from '@/components/NotInImmich.vue'
import * as copy from '@/lib/copy'

const UNKNOWN = 'discovered unknown file: useless file'
const BANNED = 'discovered banned file: banned name'
const UNSUPPORTED = 'discovered unsupported file: unsupported file type'
const LONG_REASON =
  'discarded unsupported file: the server does not accept the media type application/mxf, so immich-go did not send the file and logged it as left out'

const file = (path: string, reason = UNKNOWN, day = '2026/12/11'): NotInImmichFile => ({
  path,
  library_path: `library/${day}/${path.split('/').pop()}`,
  reason,
})

// The real example of 2026-12-13.
const ONE = [file('DCIM/100_FUJI/NOTES.TXT')]
// The mockup's 14: a card copied whole, in the order catalogued.
const MANY = (
  [
    ['._DSCF4127.JPG', BANNED],
    ['ACTIVITY/20261201.LOG', UNKNOWN],
    ['ACTIVITY/20261202.LOG', UNKNOWN],
    ['ACTIVITY/20261203.LOG', UNKNOWN],
    ['ACTIVITY/20261204.LOG', UNKNOWN],
    ['ACTIVITY/20261205.LOG', UNKNOWN],
    ['FFDB/FFDB0001.DB', UNKNOWN],
    ['FFDB/FFDB0002.DB', UNKNOWN],
    ['FFDB/FFXFER.DAT', UNKNOWN],
    ['MOVIES/CLIP0007.BRAW', UNSUPPORTED],
    ['MOVIES/CLIP0008.BRAW', UNSUPPORTED],
    ['MOVIES/CLIP0009.BRAW', UNSUPPORTED],
    ['NOTES.TXT', UNKNOWN],
    ['Thumbs.db', BANNED],
  ] as const
).map(([path, reason]) => file(path, reason, '2026/12/05'))

// The facts as a list, then what to do (W1, the mockup 261213-lists-not-prose).
const ONE_SAYS = [
  'immich-go left it out of the upload.',
  'It’s in the library with the other kept files.',
  'To put it in Immich, upload it from there by hand.',
]
const MANY_SAY = [
  'immich-go left them out of the upload.',
  'They’re in the library with the other kept files.',
  'To put one in Immich, upload it from there by hand.',
]
const PENDING_SAYS = [
  'immich-go left it out of the upload.',
  'It goes into the library with the other kept files when the roll is closed.',
  'The list gives its path in the roll.',
  'Once it’s there, upload it by hand to put it in Immich.',
]
const PENDING_MANY_SAY = [
  'immich-go left them out of the upload.',
  'They go into the library with the other kept files when the roll is closed.',
  'The list gives their paths in the roll.',
  'Once they’re there, upload one by hand to put it in Immich.',
]
/** What the words of the copy module say, in the order the note shows them. */
const flat = (facts: { items: readonly unknown[]; closing?: string }): unknown[] => [
  ...facts.items,
  ...(facts.closing ? [facts.closing] : []),
]

type Note = VueWrapper<InstanceType<typeof NotInImmich>>

let mounted: Note | null = null
afterEach(() => {
  mounted?.unmount()
  mounted = null
})

function note(files: readonly NotInImmichFile[]): Note {
  mounted = mount(NotInImmich, { props: { files }, attachTo: document.body })
  return mounted
}

/** The note's first line, then its facts and what to do. */
const heading = (wrapper: Note): string => wrapper.get('[data-part="heading"]').text()
const says = (wrapper: Note): string[] =>
  wrapper.findAll('[data-part="facts"] > li, [data-part="closing"]').map((each) => each.text())

const rows = (wrapper: Note) =>
  wrapper.findAll('[data-part="not-in-immich-file"]').map((row) => ({
    path: row.get('code').text(),
    reason: row.get('[data-part="not-in-immich-reason"]').text(),
  }))

describe('the words', () => {
  it('are the mockup README’s, for one file and for several', () => {
    expect(copy.notInImmich.label).toBe('Files not in Immich')
    expect(copy.notInImmich.title(1)).toBe('1 file isn’t in Immich')
    expect(copy.notInImmich.title(14)).toBe('14 files aren’t in Immich')
    expect(flat(copy.notInImmich.detail(1, true))).toEqual(ONE_SAYS)
    expect(flat(copy.notInImmich.detail(14, true))).toEqual(MANY_SAY)
    expect(flat(copy.notInImmich.detail(1, false))).toEqual(PENDING_SAYS)
    expect(flat(copy.notInImmich.detail(2, false))).toEqual(PENDING_MANY_SAY)
    expect(copy.notInImmich.more(4)).toBe('and 4 more')
    expect(copy.notInImmich.showAll(14)).toBe('Show all 14 files')
    expect(copy.notInImmich.shown).toBe(10)
  })
})

describe('the note', () => {
  it('is absent when no file was left out', () => {
    const wrapper = note([])
    expect(wrapper.find('#not-in-immich').exists()).toBe(false)
    expect(wrapper.html()).not.toContain('Immich')
  })

  it('names one file: how many, what happened, the library path and the log’s words', () => {
    const wrapper = note(ONE)
    const section = wrapper.get('#not-in-immich')
    expect(section.element.tagName).toBe('SECTION')
    expect(section.attributes('aria-label')).toBe('Files not in Immich')
    expect(section.attributes('data-part')).toBe('not-in-immich')
    // Plain information: a panel like an InlineError, with no error colour and nothing announced.
    expect(section.classes()).toEqual(
      expect.arrayContaining(['bg-panel', 'border-line', 'rounded-lg', 'border']),
    )
    expect(section.attributes('role')).toBeUndefined()
    expect(section.attributes('aria-live')).toBeUndefined()
    expect(section.html()).not.toMatch(/error|notice|accent|keep|alert|svg/)
    expect(heading(wrapper)).toBe('1 file isn’t in Immich')
    expect(section.get('[data-part="heading"]').classes()).toContain('label')
    expect(section.get('ul[data-part="facts"]').findAll('li')).toHaveLength(2)
    expect(says(wrapper)).toEqual(ONE_SAYS)
    expect(rows(wrapper)).toEqual([{ path: 'library/2026/12/11/NOTES.TXT', reason: UNKNOWN }])
    expect(section.get('code').classes()).toContain('font-mono')
    expect(section.get('[data-part="not-in-immich-reason"]').classes()).toEqual(
      expect.arrayContaining(['caption', 'text-ink-secondary']),
    )
    // No Dismiss, and with one file no button at all: the fact does not change.
    expect(section.findAll('button')).toHaveLength(0)
    expect(section.find('[data-part="not-in-immich-more"]').exists()).toBe(false)
  })

  it('shows the first 10 of 14, then “and 4 more” with “Show all 14 files”', () => {
    const wrapper = note(MANY)
    expect(heading(wrapper)).toBe('14 files aren’t in Immich')
    expect(says(wrapper)).toEqual(MANY_SAY)
    expect(rows(wrapper)).toEqual(
      MANY.slice(0, 10).map((each) => ({ path: each.library_path, reason: each.reason })),
    )
    const more = wrapper.get('[data-part="not-in-immich-more"]')
    expect(more.get('span').text()).toBe('and 4 more')
    expect(more.classes()).toEqual(expect.arrayContaining(['caption', 'text-ink-secondary']))
    const button = more.get('button')
    expect(button.text()).toBe('Show all 14 files')
    // A quiet button, 26px, that takes a 44px press on a phone.
    expect(button.classes()).toEqual(expect.arrayContaining(['h-6.5', 'border-transparent']))
    expect(button.classes().join(' ')).toContain('max-sm:after:-inset-y-[10px]')
  })

  it('shows every file at the press, and puts focus on the first one it brought in', async () => {
    const wrapper = note(MANY)
    await wrapper.get('[data-part="not-in-immich-more"] button').trigger('click')
    expect(rows(wrapper)).toEqual(
      MANY.map((each) => ({ path: each.library_path, reason: each.reason })),
    )
    expect(wrapper.find('[data-part="not-in-immich-more"]').exists()).toBe(false)
    const eleventh = wrapper.findAll('[data-part="not-in-immich-file"]')[10]!
    expect(document.activeElement).toBe(eleventh.element)
    expect(eleventh.text()).toContain('library/2026/12/05/CLIP0008.BRAW')
  })

  it('gives a long reason whole, and lets a long name break', () => {
    const wrapper = note([
      file('DCIM/100_FUJI/A001C007_261211_SIDECAM_PROXY_0001.MXF', LONG_REASON),
    ])
    expect(rows(wrapper)).toEqual([
      {
        path: 'library/2026/12/11/A001C007_261211_SIDECAM_PROXY_0001.MXF',
        reason: LONG_REASON,
      },
    ])
    expect(wrapper.get('code').classes()).toContain('wrap-anywhere')
  })

  it('on a roll uploaded and not yet in the library, says where the file goes and gives its path in the roll', () => {
    const wrapper = note(ONE.map((each) => ({ ...each, library_path: null })))
    expect(says(wrapper)).toEqual(PENDING_SAYS)
    expect(rows(wrapper)).toEqual([{ path: 'DCIM/100_FUJI/NOTES.TXT', reason: UNKNOWN }])
  })

  it('with several files not in the library yet, says so for all of them', () => {
    const wrapper = note(MANY.slice(0, 2).map((each) => ({ ...each, library_path: null })))
    expect(says(wrapper)).toEqual(PENDING_MANY_SAY)
    expect(rows(wrapper).map((row) => row.path)).toEqual([
      '._DSCF4127.JPG',
      'ACTIVITY/20261201.LOG',
    ])
  })
})
