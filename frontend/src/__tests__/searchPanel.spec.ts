// W7 (mockup 261213-search, A): the panel `/` opens, mounted with the API faked. Typing asks
// once per pause; Ask is sent on ⏎ only; Esc, Stop, Close and a new question end it.
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'

import { ApiError } from '@/api/client'
import type { AskAnswer, AskStep, FoundShot, ShotSearch } from '@/api/types'
import SearchPanel from '@/components/SearchPanel.vue'
import { DOCS_PAUSE_MS, PAUSE_MS } from '@/lib/search'

const fake = vi.hoisted(() => ({
  searchShots: vi.fn(),
  searchDocs: vi.fn(),
  ask: vi.fn(),
}))

vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const ROLL = '2026-12-11_demo_01'
const LINK_BASE = 'https://documentation.itsa-pizza.com'

const shot = (overrides: Partial<FoundShot> = {}): FoundShot => ({
  id: 5,
  roll: ROLL,
  key: 'DCIM/100DEMO/DEMO0005',
  name: 'DEMO0005',
  frame: 5,
  shape: 'raw+rendered',
  capture_time: '2026-12-11T13:35:01.800000',
  make: 'Demo',
  model: 'Demo Camera',
  group: { id: 2, position: 1, size: 5 },
  reasons: ['Soft', 'Blurry'],
  suggestion: 'skip',
  decision: 'undecided',
  outcome: null,
  viewed: false,
  state: 'not_viewed',
  thumb_url: '/api/shots/5/preview?size=thumb',
  ...overrides,
})

const found = (overrides: Partial<ShotSearch> = {}): ShotSearch => ({
  query: 'blurry',
  matched: 'Blurry',
  roll: ROLL,
  count: 1,
  other_rolls: 0,
  shots: [shot()],
  ...overrides,
})

const mounted: { unmount: () => void }[] = []

const passage = () => ({
  title: 'Analysis',
  section: '3. Sharpness',
  path: 'docs/analysis.md',
  snippet: 'Sharpness is measured on the preview.',
  link: `${LINK_BASE}/doc/a`,
})

beforeEach(() => {
  fake.searchShots.mockResolvedValue(found())
  fake.searchDocs.mockResolvedValue({ state: 'ok', passages: [] })
  fake.ask.mockReset()
})

afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.clearAllMocks()
  document.body.innerHTML = ''
})

type Docs = { set: boolean; linkBase: string | null } | null

async function openPanel(
  docs: Docs = { set: true, linkBase: LINK_BASE },
  roll: string | null = ROLL,
) {
  const wrapper = mount(SearchPanel, {
    props: {
      open: true,
      roll,
      docs,
      'onUpdate:open': (open: boolean) => wrapper.setProps({ open }),
    },
    attachTo: document.body,
  })
  mounted.push(wrapper)
  await flushPromises()
  await nextTick()
  return wrapper
}

const field = (): HTMLInputElement => document.querySelector<HTMLInputElement>('#search-field')!
const label = (): string => document.querySelector('label[for="search-field"]')!.textContent!.trim()
const panel = (): HTMLElement => document.querySelector<HTMLElement>('#search-panel')!
const options = (): HTMLElement[] => [...panel().querySelectorAll<HTMLElement>('[role="option"]')]
const pause = (): Promise<void> => new Promise((wait) => setTimeout(wait, PAUSE_MS + 30))
const docsPause = (): Promise<void> => new Promise((wait) => setTimeout(wait, DOCS_PAUSE_MS + 30))

async function type(text: string): Promise<void> {
  field().value = text
  field().dispatchEvent(new Event('input'))
  await nextTick()
}

async function press(key: string, init: KeyboardEventInit = {}): Promise<void> {
  field().dispatchEvent(
    new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init }),
  )
  await flushPromises()
  await nextTick()
}

/** An Ask that waits until the test answers it, its signal, and its steps sent by the test. */
function heldAsk(): {
  signal: () => AbortSignal
  step: (s: AskStep) => Promise<void>
  answer: (a: AskAnswer) => void
  fail: () => void
} {
  let signal: AbortSignal | null = null
  let onStep: (s: AskStep) => void = () => {}
  let resolve: (a: AskAnswer) => void = () => {}
  let reject: (e: unknown) => void = () => {}
  fake.ask.mockImplementation(
    (_q: string, s: AbortSignal, stepped: (s: AskStep) => void) =>
      new Promise<AskAnswer>((ok, no) => {
        signal = s
        onStep = stepped
        resolve = ok
        reject = no
        s.addEventListener('abort', () => no(new ApiError(0, 'aborted', 'Stopped.')))
      }),
  )
  return {
    signal: () => signal!,
    step: async (s) => {
      onStep(s)
      await nextTick()
    },
    answer: (a) => resolve(a),
    fail: () => reject(new ApiError(0, 'no_answer', 'No answer.')),
  }
}

/** The step rows while Ask works, as text, the one now marked with a "▸". */
const stepTexts = (): string[] =>
  [...panel().querySelectorAll<HTMLElement>('#search-steps li')].map(
    (row) => `${row.hasAttribute('data-now') ? '▸ ' : ''}${row.textContent!.trim()}`,
  )

describe('the search panel', () => {
  it('opens on its field, labelled Search, with the help', async () => {
    await openPanel()
    expect(document.activeElement).toBe(field())
    expect(label()).toBe('Search')
    expect(field().getAttribute('role')).toBe('combobox')
    expect(field().placeholder).toBe('how is a shot scored')
    expect(panel().textContent).toContain('Search by')
    expect(panel().textContent).toContain('A question about image-roll:')
    expect(panel().textContent).toContain('Search one kind')
  })

  it('shows the help without the question or the prefixes, and a file name to type, with no server', async () => {
    await openPanel({ set: false, linkBase: null })
    expect(field().placeholder).toBe('DSCF4127')
    expect(panel().textContent).toContain('Search by')
    expect(panel().textContent).not.toContain('A question about image-roll')
    expect(panel().textContent).not.toContain('Search one kind')
  })

  it('asks for shots once the typing pauses, in the roll on screen, and for passages too', async () => {
    await openPanel()
    for (const text of ['b', 'bl', 'blu', 'blurry']) await type(text)
    expect(fake.searchShots).not.toHaveBeenCalled()
    await pause()
    expect(fake.searchShots).toHaveBeenCalledTimes(1)
    expect(fake.searchShots.mock.calls[0]!.slice(0, 2)).toEqual(['blurry', ROLL])
    // Passages wait for the longer pause: the documentation server runs each search to its end.
    expect(fake.searchDocs).not.toHaveBeenCalled()
    await docsPause()
    expect(fake.searchDocs).toHaveBeenCalledTimes(1)
    expect(fake.searchDocs.mock.calls[0]![0]).toBe('blurry')
    expect(fake.ask).not.toHaveBeenCalled()
  })

  it('asks for passages once per 500 ms pause, not per 200 ms one', async () => {
    await openPanel()
    await type('sharp')
    await pause()
    await type('sharpness')
    await pause()
    expect(fake.searchShots).toHaveBeenCalledTimes(2)
    expect(fake.searchDocs).not.toHaveBeenCalled()
    await docsPause()
    expect(fake.searchDocs.mock.calls.map((call) => call[0])).toEqual(['sharpness'])
  })

  it('sends no docs search once Ask is sent, and aborts the one on its way', async () => {
    const signals: AbortSignal[] = []
    fake.searchDocs.mockImplementation(
      (_q: string, signal: AbortSignal) =>
        new Promise(() => {
          signals.push(signal)
        }),
    )
    const held = heldAsk()
    await openPanel()
    await type('how is sharpness')
    await docsPause()
    expect(signals).toHaveLength(1)
    // More words, then ⏎ before their pause ends: Ask goes, and no docs search follows it.
    await type('how is sharpness computed')
    await press('Enter')
    expect(fake.ask).toHaveBeenCalledTimes(1)
    expect(signals[0]!.aborted).toBe(true)
    await docsPause()
    expect(fake.searchDocs).toHaveBeenCalledTimes(1)
    // None while the answer is shown either.
    held.answer({ answer: 'Yes.', sources: [] })
    await flushPromises()
    await docsPause()
    expect(fake.searchDocs).toHaveBeenCalledTimes(1)
    // Back to the results: the passages for the words on screen are asked for at once.
    fake.searchDocs.mockResolvedValue({ state: 'ok', passages: [] })
    await press('Escape')
    expect(fake.searchDocs).toHaveBeenCalledTimes(2)
    expect(fake.searchDocs.mock.calls[1]![0]).toBe('how is sharpness computed')
  })

  it('shows nothing wrong for a superseded docs search, asks again, and that answer fills Docs', async () => {
    fake.searchShots.mockResolvedValue(found({ count: 0, shots: [] }))
    fake.searchDocs.mockResolvedValueOnce({ state: 'superseded', passages: [] })
    fake.searchDocs.mockResolvedValueOnce({ state: 'ok', passages: [passage()] })
    await openPanel()
    await type('sharpness')
    await docsPause()
    await flushPromises()
    expect(fake.searchDocs).toHaveBeenCalledTimes(1)
    // Not "nothing found", and no line: nothing failed.
    expect(panel().textContent).not.toContain('didn’t answer')
    expect(panel().textContent).not.toContain('matches')
    expect(panel().querySelector('[role="alert"]')).toBeNull()
    // The words on screen are asked for again after the pause (review M1), and fill Docs.
    await docsPause()
    await flushPromises()
    expect(fake.searchDocs.mock.calls.map((call) => call[0])).toEqual(['sharpness', 'sharpness'])
    expect(panel().querySelector('[data-kind="doc"]')!.textContent).toContain('Analysis')
  })

  it('sends one random tab id of its own with every docs search (review M1)', async () => {
    await openPanel()
    await type('sharp')
    await docsPause()
    await type('sharpness')
    await docsPause()
    const tabs = fake.searchDocs.mock.calls.map((call) => call[2] as string)
    expect(tabs).toHaveLength(2)
    expect(tabs[0]).toMatch(/^[0-9a-f]{32}$/)
    expect(tabs[1]).toBe(tabs[0])
    for (const wrapper of mounted.splice(0)) wrapper.unmount()
    document.body.innerHTML = ''
    await openPanel()
    await type('blurry')
    await docsPause()
    expect(fake.searchDocs.mock.calls.at(-1)![2]).not.toBe(tabs[0])
  })

  it('asks the documentation server nothing when none is set', async () => {
    await openPanel({ set: false, linkBase: null })
    await type('how is a shot scored')
    await pause()
    await type('docs: sharpness')
    await pause()
    await press('Enter')
    expect(fake.searchDocs).not.toHaveBeenCalled()
    expect(fake.ask).not.toHaveBeenCalled()
    expect(panel().textContent).toContain(
      'No documentation server is set, so there are no docs to search.',
    )
    expect(label()).toBe('Search docs')
  })

  it('lists a shot with the reason searched for set apart as text, and opens it on ⏎', async () => {
    const wrapper = await openPanel()
    await type('blurry')
    await pause()
    await flushPromises()
    const why = panel().querySelector('[data-part="why"]')!
    expect(why.textContent).toBe('Blurry')
    expect(why.children).toHaveLength(0)
    expect(options()[0]!.getAttribute('aria-selected')).toBe('true')
    expect(field().getAttribute('aria-activedescendant')).toBe(options()[0]!.id)
    await press('Enter')
    expect(wrapper.emitted('openShot')).toEqual([[{ roll: ROLL, id: 5 }]])
    expect(wrapper.emitted('update:open')).toEqual([[false]])
  })

  it('says when a photo is shown without its edit, before the reasons, and leaves why to the shot', async () => {
    const at = (size: string) => `/api/shots/5/preview?size=${size}&edit=0123456789abcdef`
    const pictures = { thumb_url: at('thumb'), preview_url: at('preview') }
    const problem = { code: 'preset_missing' as const, message: 'Its preset is gone.', hint: 'Do.' }
    fake.searchShots.mockResolvedValue(
      found({
        shots: [
          shot({ edited_pictures: { ...pictures, problem } }),
          shot({ id: 6, edited_pictures: { ...pictures, problem: null } }),
          shot({ id: 7 }),
        ],
      }),
    )
    await openPanel()
    await type('blurry')
    await pause()
    await flushPromises()
    const [not, edited, plain] = options()
    // Before the reasons: a long line is cut at its end.
    expect(not!.textContent).toMatch(/:35 · Edit not shown · Soft · Blurry/)
    const said = not!.querySelector('[data-part="edit-not-shown"]')!
    expect(said.textContent).toBe('Edit not shown')
    expect(said.classList).toContain('text-ink')
    expect(not!.textContent).not.toContain('Its preset is gone.')
    for (const each of [edited, plain]) expect(each!.textContent).not.toContain('Edit')
  })

  it('reads the prefix: the label follows, and file: asks for no passage', async () => {
    await openPanel()
    await type('file: blurry')
    expect(label()).toBe('Search shots')
    await pause()
    expect(fake.searchShots.mock.calls[0]![0]).toBe('blurry')
    expect(fake.searchDocs).not.toHaveBeenCalled()
  })

  it('sends Ask on ⏎ only, never while typing, and shows the answer and its sources', async () => {
    const held = heldAsk()
    await openPanel()
    await type('how is sharpness computed')
    await pause()
    expect(fake.searchShots).not.toHaveBeenCalled()
    expect(fake.ask).not.toHaveBeenCalled()
    expect(options()[0]!.textContent).toContain('Ask: how is sharpness computed')
    await press('Enter')
    expect(fake.ask).toHaveBeenCalledTimes(1)
    expect(fake.ask.mock.calls[0]![0]).toBe('how is sharpness computed')
    expect(panel().querySelector('[role="status"]')!.textContent).toContain(
      'Asking the documentation server…',
    )
    held.answer({
      answer: 'It is **measured** on the preview.',
      sources: [{ source: 'image-roll', path: 'docs/analysis.md', link: `${LINK_BASE}/doc/a` }],
    })
    await flushPromises()
    expect(panel().textContent).toContain('Answer from the documentation server')
    expect(panel().querySelector('strong')!.textContent).toBe('measured')
    expect(panel().textContent).toContain('Sources')
    expect(options().map((option) => option.textContent?.replace(/\s+/g, ''))).toEqual([
      '1docs/analysis.md',
    ])
  })

  it('lists Ask’s steps as they arrive, beside Stop, and the sources take their place', async () => {
    const held = heldAsk()
    await openPanel()
    await type('would my files be backed up if i use this app?')
    await press('Enter')
    expect(stepTexts()).toEqual(['▸ Asking the documentation server…'])
    expect(panel().querySelector('#search-steps')!.closest('[role="status"]')).not.toBeNull()
    expect(panel().querySelector('#search-stop')).not.toBeNull()
    await held.step({ step: 'thinking' })
    expect(stepTexts()).toEqual(['▸ Asking the documentation server…'])
    await held.step({ step: 'searching', words: 'backup files storage' })
    expect(stepTexts()).toEqual(['▸ Searching the docs for “backup files storage”…'])
    await held.step({ step: 'reading', path: 'README.md' })
    await held.step({ step: 'thinking' })
    await held.step({ step: 'searching', words: null })
    await held.step({ step: 'reading', path: 'README.md' })
    await held.step({ step: 'thinking' })
    expect(stepTexts()).toEqual([
      'Searched the docs for “backup files storage”',
      'Read README.md',
      'Searched the docs',
      '▸ Writing the answer…',
    ])
    const path = [...panel().querySelectorAll('#search-steps li')][1]!.querySelector('.code')!
    expect(path.textContent).toBe('README.md')

    held.answer({
      answer: 'Probably not by the app itself.',
      sources: [{ source: 'image-roll', path: 'README.md', link: `${LINK_BASE}/doc/r` }],
    })
    await flushPromises()
    expect(panel().querySelector('#search-steps')).toBeNull()
    expect(panel().querySelector('#search-stop')).toBeNull()
    expect(panel().textContent).toContain('Sources')
  })

  it('sets the chat’s words and paths as text, never as markup', async () => {
    const held = heldAsk()
    await openPanel()
    await type('how is sharpness computed')
    await press('Enter')
    await held.step({ step: 'searching', words: '<img src=x onerror="window.__ran=1">' })
    await held.step({ step: 'reading', path: '<b>docs/a.md</b>' })
    expect(panel().querySelector('#search-steps img')).toBeNull()
    expect(panel().querySelector('#search-steps b')).toBeNull()
    expect(stepTexts()).toEqual([
      'Searched the docs for “<img src=x onerror="window.__ran=1">”',
      '▸ Reading <b>docs/a.md</b>…',
    ])
  })

  it('draws a source as a link: its path underlined, and the ↗ after it', async () => {
    const held = heldAsk()
    await openPanel()
    await type('how is sharpness computed')
    await press('Enter')
    held.answer({
      answer: 'Yes.',
      sources: [{ source: 'image-roll', path: 'docs/analysis.md', link: `${LINK_BASE}/doc/a` }],
    })
    await flushPromises()
    const row = options()[0]!
    const path = row.querySelector<HTMLElement>('[data-part="source-path"]')!
    expect(path.textContent).toBe('docs/analysis.md')
    expect(path.className).toContain('underline')
    expect(path.className).toContain('underline-offset-3')
    const glyph = row.querySelector('svg[data-glyph="out"]')!
    expect(glyph.getAttribute('aria-hidden')).toBe('true')
    expect(glyph.closest('.text-ink-secondary')).not.toBeNull()
  })

  it('opens a source in a new tab, with no opener', async () => {
    const opened = vi.spyOn(window, 'open').mockReturnValue(null)
    const held = heldAsk()
    await openPanel()
    await type('how is sharpness computed')
    await press('Enter')
    held.answer({
      answer: 'Yes.',
      sources: [{ source: 'image-roll', path: 'docs/analysis.md', link: `${LINK_BASE}/doc/a` }],
    })
    await flushPromises()
    await press('Enter')
    expect(opened).toHaveBeenCalledWith(`${LINK_BASE}/doc/a`, '_blank', 'noopener,noreferrer')
  })

  it('stops the answer on Esc and goes back to the results, still open', async () => {
    const held = heldAsk()
    const wrapper = await openPanel()
    await type('how is sharpness computed')
    await press('Enter')
    await press('Escape')
    expect(held.signal().aborted).toBe(true)
    expect(wrapper.emitted('update:open')).toBeUndefined()
    expect(options()[0]!.textContent).toContain('Ask: how is sharpness computed')
  })

  it('stops the answer on Stop, on a new question, and when the panel closes', async () => {
    let held = heldAsk()
    const wrapper = await openPanel()
    await type('how is sharpness computed')
    await press('Enter')
    panel().querySelector<HTMLButtonElement>('#search-stop')!.click()
    await flushPromises()
    expect(held.signal().aborted).toBe(true)

    held = heldAsk()
    await press('Enter')
    await type('how is a shot scored')
    expect(held.signal().aborted).toBe(true)

    held = heldAsk()
    await press('Enter')
    await wrapper.setProps({ open: false })
    await flushPromises()
    expect(held.signal().aborted).toBe(true)
  })

  it('says the answer didn’t arrive, and asks again on ⏎', async () => {
    const held = heldAsk()
    await openPanel()
    await type('how is sharpness computed')
    await press('Enter')
    held.fail()
    await flushPromises()
    expect(panel().textContent).toContain('The documentation server didn’t finish the answer.')
    heldAsk()
    await press('Enter')
    expect(fake.ask).toHaveBeenCalledTimes(2)
  })

  it('takes no held / into its field', async () => {
    await openPanel()
    await press('/', { repeat: true })
    const event = new KeyboardEvent('keydown', {
      key: '/',
      repeat: true,
      cancelable: true,
      bubbles: true,
    })
    field().dispatchEvent(event)
    expect(event.defaultPrevented).toBe(true)
  })

  it('searches every roll where no roll is on screen, and widens the search on its row', async () => {
    fake.searchShots.mockResolvedValue(found({ other_rolls: 3 }))
    await openPanel()
    await type('blurry')
    await pause()
    await flushPromises()
    const scope = options().find((option) => option.textContent?.includes('Search all rolls'))!
    scope.click()
    await flushPromises()
    expect(fake.searchShots.mock.calls.at(-1)!.slice(0, 2)).toEqual(['blurry', null])
  })

  it('never shows or opens an answer for older words while the newer are on their way (review M2)', async () => {
    // Each shot search waits until the test answers it.
    const held: Record<string, (answer: ShotSearch) => void> = {}
    fake.searchShots.mockImplementation(
      (query: string) => new Promise<ShotSearch>((answer) => (held[query] = answer)),
    )
    const one = shot({ id: 1, name: 'DEMO0001', frame: 1 })
    const five = shot({ id: 5, name: 'DEMO0005', frame: 5 })
    const wrapper = await openPanel({ set: false, linkBase: null })
    await type('DEMO00')
    await pause()
    await type('DEMO0005')
    // The older answer lands during the pause after the newer words.
    held['DEMO00']!(found({ query: 'DEMO00', matched: null, count: 2, shots: [one, five] }))
    await flushPromises()
    expect(options()).toEqual([])
    await press('Enter')
    expect(wrapper.emitted('openShot')).toBeUndefined()
    expect(wrapper.emitted('update:open')).toBeUndefined()

    await pause()
    held['DEMO0005']!(found({ query: 'DEMO0005', matched: null, shots: [five] }))
    await flushPromises()
    expect(options().map((option) => option.id)).toEqual(['search-option-0'])
    await press('Enter')
    expect(wrapper.emitted('openShot')).toEqual([[{ roll: ROLL, id: 5 }]])
  })

  it('shows no shots under “Shots in all rolls” until every roll has answered (review M2)', async () => {
    let wide: (answer: ShotSearch) => void = () => {}
    fake.searchShots.mockImplementation((_query: string, roll: string | null) =>
      roll === null
        ? new Promise<ShotSearch>((answer) => (wide = answer))
        : Promise.resolve(found({ other_rolls: 3 })),
    )
    await openPanel({ set: false, linkBase: null })
    await type('blurry')
    await pause()
    await flushPromises()
    options()
      .find((option) => option.textContent?.includes('Search all rolls'))!
      .click()
    await flushPromises()
    expect(panel().textContent).not.toContain('Shots in this roll')
    expect(panel().textContent).not.toContain('Shots in all rolls')
    expect(options()).toEqual([])
    wide(found({ roll: null, other_rolls: null, count: 4 }))
    await flushPromises()
    expect(panel().textContent).toContain('Shots in all rolls')
    expect(options()).toHaveLength(1)
  })

  it('searches shots for words that read as a question when no server is set (review L1)', async () => {
    await openPanel({ set: false, linkBase: null })
    await type('Canon EOS R5 Mark II')
    await pause()
    await flushPromises()
    expect(fake.searchShots.mock.calls.map((call) => call[0])).toEqual(['Canon EOS R5 Mark II'])
    expect(options()).toHaveLength(1)
  })
})

// The states of a found shot (docs/api.md §4.14; brand-design.md §10, calls 176 to 187).
describe('a found shot’s state', () => {
  const row = async (overrides: Partial<FoundShot>): Promise<HTMLElement> => {
    fake.searchShots.mockResolvedValue(found({ shots: [shot(overrides)] }))
    await openPanel()
    await type('blurry')
    await pause()
    await flushPromises()
    return options()[0]!
  }

  it.each([
    ['kept', 'Kept', 'text-keep'],
    ['rejected', 'Rejected', 'text-reject'],
    ['not_viewed', 'Not viewed', 'text-ink-secondary'],
  ] as const)('%s reads %s, of a photo and of a video', async (state, word, tone) => {
    for (const shape of ['raw+rendered', 'video'] as const) {
      const said = (await row({ state, shape })).querySelector(`span[data-state="${state}"]`)!
      expect(said.textContent!.trim(), shape).toBe(word)
      expect(said.classList.contains(tone), shape).toBe(true)
      mounted.splice(0).forEach((each) => each.unmount())
    }
  })
  it('tags a suggested photo, until it is kept', async () => {
    expect((await row({ suggestion: 'pick' })).textContent).toContain('Suggested')
    mounted.splice(0).forEach((each) => each.unmount())
    expect((await row({ suggestion: 'pick', state: 'kept' })).textContent).not.toContain(
      'Suggested',
    )
  })
  it('tags no photo that is alone in its group', async () => {
    const alone = { suggestion: 'pick', group: { id: 2, position: 1, size: 1 } } as const
    expect((await row(alone)).textContent).not.toContain('Suggested')
  })
  it('puts no mark on the photo', async () => {
    expect((await row({ state: 'rejected', viewed: true })).querySelector('svg.pencil')).toBeNull()
  })
})
