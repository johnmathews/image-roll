// W7 (mockup 261213-search, A): the search panel's rules, its debounced search that keeps only
// the newest answer, the markdown of the documentation server's answer set as text, and the
// client's calls to the three search endpoints, the Ask stream included.
import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  ApiError,
  ENDPOINTS,
  type Fetcher,
  createClient,
  readServerEvents,
  readStep,
} from '@/api/client'
import type { AskStep, DocsSearch, FoundShot, Passage, ShotSearch } from '@/api/types'
import SearchAnswer from '@/components/SearchAnswer.vue'
import { parseMarkdown, safeLink } from '@/lib/markdown'
import {
  type Found,
  type Row,
  fieldLabel,
  isQuestion,
  latest,
  panelBody,
  parseQuery,
  PAUSE_MS,
  selectable,
  keepStep,
  MAX_STEPS_KEPT,
  stepRows,
  stepText,
  wanted,
} from '@/lib/search'

afterEach(() => {
  vi.restoreAllMocks()
  vi.useRealTimers()
})

const LINK_BASE = 'https://documentation.itsa-pizza.com'

function shot(overrides: Partial<FoundShot> = {}): FoundShot {
  return {
    id: 5,
    roll: '2026-12-11_demo_01',
    key: 'DCIM/100DEMO/DEMO0005',
    name: 'DEMO0005',
    frame: 5,
    shape: 'raw+rendered',
    capture_time: '2026-12-11T13:35:01.800000',
    make: 'Demo',
    model: 'Demo Camera',
    group: { id: 2, position: 1, size: 5 },
    reasons: ['Blurry'],
    suggestion: 'skip',
    decision: 'undecided',
    outcome: null,
    viewed: false,
    state: 'not_viewed',
    thumb_url: '/api/shots/5/preview?size=thumb',
    ...overrides,
  }
}

function shots(count: number, overrides: Partial<ShotSearch> = {}): ShotSearch {
  return {
    query: 'demo',
    matched: null,
    roll: '2026-12-11_demo_01',
    count,
    other_rolls: 0,
    shots: Array.from({ length: Math.min(count, 200) }, (_, i) =>
      shot({ id: i + 1, frame: i + 1 }),
    ),
    ...overrides,
  }
}

function passage(overrides: Partial<Passage> = {}): Passage {
  return {
    title: 'Analysis',
    section: '5. Scoring and the tuning file › 5.1 Blurry and Soft',
    path: 'docs/analysis.md',
    snippet: 'One sharpness score gives one word.',
    link: `${LINK_BASE}/doc/image-roll%3Adocs%2Fanalysis.md#51-blurry-and-soft`,
    ...overrides,
  }
}

const docsOk = (...passages: Passage[]): DocsSearch => ({ state: 'ok', passages })

function found(text: string, overrides: Partial<Found> = {}): Found {
  return {
    parsed: parseQuery(text),
    docsSet: true,
    linkBase: LINK_BASE,
    shots: null,
    docs: null,
    pending: false,
    scope: 'roll',
    showAll: false,
    ...overrides,
  }
}

/** The rows as words: "heading Docs", "ask how is …", "shot 5". */
function said(rows: Row[]): string[] {
  return rows.map((row) => {
    switch (row.kind) {
      case 'heading':
        return `heading ${row.text}`
      case 'shot':
        return `shot ${row.shot.id}`
      case 'doc':
        return `doc ${row.passage.section}`
      case 'ask':
        return `ask ${row.question}`
      case 'more':
        return `more ${row.count}`
      case 'scope':
        return `scope ${row.more}`
      case 'down':
        return `down ${row.text}`
    }
  })
}

const rowsOf = (input: Found): string[] => {
  const body = panelBody(input)
  if (body.kind !== 'rows') throw new Error(`expected rows, got ${body.kind}`)
  return said(body.rows)
}

describe('the prefix', () => {
  it('is read at the start only, in any case, with or without a space after the colon', () => {
    expect(parseQuery('docs: sharpness')).toEqual({ query: 'sharpness', only: 'docs' })
    expect(parseQuery('DOCS:sharpness')).toEqual({ query: 'sharpness', only: 'docs' })
    expect(parseQuery('  Docs:   how')).toEqual({ query: 'how', only: 'docs' })
    expect(parseQuery('file: DSCF41')).toEqual({ query: 'DSCF41', only: 'shots' })
    expect(parseQuery('Image:blurry')).toEqual({ query: 'blurry', only: 'shots' })
    expect(parseQuery('IMAGE: ')).toEqual({ query: '', only: 'shots' })
  })

  it('is part of the query anywhere else, or misspelt', () => {
    expect(parseQuery('blurry docs: x')).toEqual({ query: 'blurry docs: x', only: null })
    expect(parseQuery('doc: x')).toEqual({ query: 'doc: x', only: null })
    expect(parseQuery('files: x')).toEqual({ query: 'files: x', only: null })
    expect(parseQuery('docs x')).toEqual({ query: 'docs x', only: null })
    expect(parseQuery('')).toEqual({ query: '', only: null })
  })

  it('gives the field its label', () => {
    expect(fieldLabel(null)).toBe('Search')
    expect(fieldLabel('docs')).toBe('Search docs')
    expect(fieldLabel('shots')).toBe('Search shots')
  })
})

describe('the question', () => {
  it('starts with a question word, ends with “?”, or has four words or more', () => {
    for (const q of [
      'how is a shot scored',
      'How',
      'what is soft',
      'why blurry',
      'does it delete',
      'can I undo',
      'sharpness?',
      'one two three four',
      '  is it  ',
    ]) {
      expect(isQuestion(q), q).toBe(true)
    }
  })

  it('is not a word that only begins like one, a file name, a reason or a date', () => {
    for (const q of [
      'Howard',
      'whatever',
      'DSCF41',
      'blurry',
      'exact duplicate',
      '2026-12-11',
      '',
    ]) {
      expect(isQuestion(q), q).toBe(false)
    }
  })
})

describe('what the panel shows', () => {
  it('shows the help with nothing typed, without the question when no server is set', () => {
    expect(panelBody(found(''))).toEqual({ kind: 'help', docs: true })
    expect(panelBody(found('   '))).toEqual({ kind: 'help', docs: true })
    expect(panelBody(found('', { docsSet: false }))).toEqual({ kind: 'help', docs: false })
  })

  it('says what to type after a prefix with nothing after it', () => {
    expect(panelBody(found('docs:'))).toEqual({
      kind: 'line',
      text: 'Type a question or a few words about image-roll.',
      quiet: true,
    })
    expect(panelBody(found('image: '))).toEqual({
      kind: 'line',
      text: 'Type a file name, a date, a camera or a reason.',
      quiet: true,
    })
  })

  it('says why docs: lists nothing with no documentation server set', () => {
    const line = {
      kind: 'line',
      text: 'No documentation server is set, so there are no docs to search.',
    }
    expect(panelBody(found('docs: sharpness', { docsSet: false }))).toEqual(line)
    expect(panelBody(found('docs:', { docsSet: false }))).toEqual(line)
  })

  it('puts the Ask row on top for a question, then the passages, and asks for no shot', () => {
    const input = found('how is sharpness computed', { docs: docsOk(passage(), passage()) })
    expect(rowsOf(input)).toEqual([
      'ask how is sharpness computed',
      'heading Docs',
      'doc 5. Scoring and the tuning file › 5.1 Blurry and Soft',
      'doc 5. Scoring and the tuning file › 5.1 Blurry and Soft',
    ])
  })

  it('offers Ask for a question before the passages arrive', () => {
    expect(rowsOf(found('how is a shot scored', { pending: true }))).toEqual([
      'ask how is a shot scored',
    ])
  })

  it('lists Docs alone after docs:, with Ask on top whatever the words and without the prefix', () => {
    const input = found('docs: sharpness', { docs: docsOk(passage()), shots: shots(3) })
    expect(rowsOf(input)).toEqual([
      'ask sharpness',
      'heading Docs',
      'doc 5. Scoring and the tuning file › 5.1 Blurry and Soft',
    ])
  })

  it('lists Shots alone after file: or image:, with no Docs and no Ask', () => {
    for (const text of ['file: blurry', 'image: blurry', 'file: how is a shot scored']) {
      const input = found(text, { shots: shots(2), docs: docsOk(passage()) })
      expect(rowsOf(input), text).toEqual(['heading Shots in this roll', 'shot 1', 'shot 2'])
    }
  })

  it('lists Shots, then Docs with Ask last, for a word that is no question', () => {
    const input = found('blurry', {
      shots: shots(2, { other_rolls: 3, matched: 'Blurry' }),
      docs: docsOk(passage()),
    })
    expect(rowsOf(input)).toEqual([
      'heading Shots in this roll',
      'shot 1',
      'shot 2',
      'scope 3',
      'heading Docs',
      'doc 5. Scoring and the tuning file › 5.1 Blurry and Soft',
      'ask blurry',
    ])
  })

  it('leaves Docs and Ask out when a word finds no passage', () => {
    expect(rowsOf(found('DEMO', { shots: shots(2), docs: docsOk() }))).toEqual([
      'heading Shots in this roll',
      'shot 1',
      'shot 2',
    ])
  })

  it('shows the first 6 shots and “Show all”, then all of them', () => {
    const input = found('DEMO', { shots: shots(15), docs: docsOk() })
    const first = rowsOf(input)
    expect(first.filter((row) => row.startsWith('shot'))).toHaveLength(6)
    expect(first.at(-1)).toBe('more 15')
    const all = rowsOf({ ...input, showAll: true })
    expect(all.filter((row) => row.startsWith('shot'))).toHaveLength(15)
    expect(all).not.toContain('more 15')
  })

  it('names the wider search “Shots in all rolls” and drops its row', () => {
    const input = found('blurry', {
      scope: 'all',
      shots: shots(2, { roll: null, other_rolls: null }),
      docs: docsOk(),
    })
    expect(rowsOf(input)).toEqual(['heading Shots in all rolls', 'shot 1', 'shot 2'])
  })

  it('offers all rolls when only other rolls match', () => {
    const input = found('IMG_04', { shots: shots(0, { other_rolls: 2 }), docs: docsOk() })
    expect(rowsOf(input)).toEqual(['heading Shots in this roll', 'scope 2'])
  })

  it('says the documentation server didn’t answer, under Docs, with no Ask', () => {
    const downs: (DocsSearch | 'failed')[] = ['failed', { state: 'no_answer', passages: [] }]
    for (const docs of downs) {
      expect(rowsOf(found('blurry', { shots: shots(1), docs }))).toEqual([
        'heading Shots in this roll',
        'shot 1',
        'heading Docs',
        'down The documentation server didn’t answer, so no docs are listed.',
      ])
      expect(rowsOf(found('how is a shot scored', { docs }))).toEqual([
        'heading Docs',
        'down The documentation server didn’t answer, so no docs are listed.',
      ])
    }
  })

  it('takes a docs search that answers not_set as no server', () => {
    const input = found('how is a shot scored', { docs: { state: 'not_set', passages: [] } })
    expect(panelBody(input)).toEqual({
      kind: 'none',
      text: 'No shot matches “how is a shot scored”.',
    })
  })

  it('says the shot search didn’t answer, under the shots’ heading', () => {
    expect(rowsOf(found('file: DEMO', { shots: 'failed' }))).toEqual([
      'heading Shots in this roll',
      'down The server didn’t answer, so no shots are listed.',
    ])
  })

  it('lists no Docs and no Ask with no documentation server set', () => {
    const input = found('how is a shot scored', { docsSet: false, docs: docsOk(passage()) })
    expect(panelBody(input)).toEqual({
      kind: 'none',
      text: 'No shot matches “how is a shot scored”.',
    })
    // With no Ask to offer, words that read as a question are searched as shots (review L1).
    expect(rowsOf(found('Canon EOS R5 Mark II', { docsSet: false, shots: shots(1) }))).toEqual([
      'heading Shots in this roll',
      'shot 1',
    ])
    expect(rowsOf(found('blurry', { docsSet: false, shots: shots(1) }))).toEqual([
      'heading Shots in this roll',
      'shot 1',
    ])
  })

  it('says nothing matches, by the kind searched, once nothing is pending', () => {
    expect(panelBody(found('aprove', { shots: shots(0), docs: docsOk() }))).toEqual({
      kind: 'none',
      text: 'No shot or doc matches “aprove”.',
    })
    expect(panelBody(found('docs: aprove', { docs: docsOk() }))).toMatchObject({ kind: 'rows' })
    expect(panelBody(found('file: aprove', { shots: shots(0) }))).toEqual({
      kind: 'none',
      text: 'No shot matches “aprove”.',
    })
    expect(panelBody(found('aprove', { docsSet: false, shots: shots(0) }))).toEqual({
      kind: 'none',
      text: 'No shot matches “aprove”.',
    })
    expect(panelBody(found('aprove', { pending: true }))).toEqual({ kind: 'rows', rows: [] })
  })

  it('drops a passage whose link is not on the documentation web app’s address', () => {
    const input = found('blurry', {
      shots: shots(0),
      docs: docsOk(
        passage({ link: 'javascript:alert(1)' }),
        passage({ link: 'https://elsewhere.example/doc/x' }),
        passage({ section: 'kept' }),
      ),
    })
    const body = panelBody(input)
    if (body.kind !== 'rows') throw new Error(body.kind)
    const links = body.rows.flatMap((row) => (row.kind === 'doc' ? [row.passage.link] : []))
    expect(links).toEqual([null, null, passage().link])
  })

  it('lets every row but a heading and a line be highlighted', () => {
    const input = found('blurry', {
      shots: shots(7, { other_rolls: 1 }),
      docs: 'failed',
    })
    const body = panelBody(input)
    if (body.kind !== 'rows') throw new Error(body.kind)
    expect(selectable(body.rows).map((row) => row.kind)).toEqual([
      ...Array<string>(6).fill('shot'),
      'more',
      'scope',
    ])
  })
})

describe('what is asked for', () => {
  it('searches shots for any words when no documentation server is set (review L1)', () => {
    for (const words of ['Canon EOS R5 Mark II', 'which camera', 'DSCF4127?', 'is it sharp']) {
      expect(wanted(parseQuery(words), false), words).toEqual({ shots: true, docs: false })
    }
    expect(wanted(parseQuery('which camera'), true)).toEqual({ shots: false, docs: true })
    expect(wanted(parseQuery('docs: which camera'), false)).toEqual({ shots: false, docs: false })
  })
})

describe('the steps while Ask works (mockup 261214-ask-answer, 2B)', () => {
  const search = (words: string | null): AskStep => ({ step: 'searching', words })
  const read = (path: string): AskStep => ({ step: 'reading', path })
  const thinking: AskStep = { step: 'thinking' }

  it('says it is asking until a step comes, and leaves that out once one does', () => {
    expect(stepRows([])).toEqual([{ kind: 'asking' }])
    expect(stepRows([thinking])).toEqual([{ kind: 'asking' }])
    expect(stepRows([thinking, search('backup files storage')])).toEqual([
      { kind: 'searching', words: 'backup files storage' },
    ])
  })

  it('adds the writing row only after a step, and only ever as the last row', () => {
    expect(stepRows([search('a'), thinking])).toEqual([
      { kind: 'searching', words: 'a' },
      { kind: 'writing' },
    ])
    expect(stepRows([search('a'), thinking, thinking])).toEqual([
      { kind: 'searching', words: 'a' },
      { kind: 'writing' },
    ])
    // Another search takes the writing row's place: it is never kept as a done row.
    expect(stepRows([search('a'), thinking, search('b')])).toEqual([
      { kind: 'searching', words: 'a' },
      { kind: 'searching', words: 'b' },
    ])
    expect(stepRows([read('README.md'), thinking, read('docs/api.md')])).toEqual([
      { kind: 'reading', path: 'README.md' },
      { kind: 'reading', path: 'docs/api.md' },
    ])
  })

  it('lists a doc read again once, as the mockup’s question did', () => {
    const steps = [
      search('backup files storage'),
      search('backup strategy image-roll photos'),
      read('README.md'),
      search('is the library backed up?'),
      read('README.md'),
      thinking,
    ]
    expect(stepRows(steps)).toEqual([
      { kind: 'searching', words: 'backup files storage' },
      { kind: 'searching', words: 'backup strategy image-roll photos' },
      { kind: 'reading', path: 'README.md' },
      { kind: 'searching', words: 'is the library backed up?' },
      { kind: 'writing' },
    ])
    // A read again after the writing row takes its place, as the step now (review L4).
    expect(stepRows([read('README.md'), thinking, read('README.md')])).toEqual([
      { kind: 'reading', path: 'README.md' },
      { kind: 'reading', path: 'README.md', again: true },
    ])
  })

  it('shows a doc read again as the step now, never kept as a done row (review L4)', () => {
    const steps = [read('A.md'), search('x'), thinking, read('A.md')]
    expect(stepRows(steps)).toEqual([
      { kind: 'reading', path: 'A.md' },
      { kind: 'searching', words: 'x' },
      { kind: 'reading', path: 'A.md', again: true },
    ])
    expect(stepText(stepRows(steps)[2]!, true)).toEqual({ lead: 'Reading', path: 'A.md', end: '…' })
    // The next step takes its place; the earlier "Read A.md" stays once.
    expect(stepRows([...steps, search('y')])).toEqual([
      { kind: 'reading', path: 'A.md' },
      { kind: 'searching', words: 'x' },
      { kind: 'searching', words: 'y' },
    ])
    expect(stepRows([...steps, thinking]).at(-1)).toEqual({ kind: 'writing' })
  })

  it('keeps the newest 200 steps of an answer', () => {
    let steps: AskStep[] = []
    for (let n = 0; n < 250; n += 1) steps = keepStep(steps, search(`w${n}`))
    expect(steps).toHaveLength(MAX_STEPS_KEPT)
    expect(MAX_STEPS_KEPT).toBe(200)
    expect(steps[0]).toEqual(search('w50'))
    expect(steps.at(-1)).toEqual(search('w249'))
  })

  it('words each row as the mockup’s table does, now and done', () => {
    const flat = (row: Parameters<typeof stepText>[0], now: boolean): string => {
      const text = stepText(row, now)
      const middle =
        text.words !== undefined ? ` “${text.words}”` : text.path ? ` ${text.path}` : ''
      return `${text.lead}${middle}${text.end}`
    }
    expect(flat({ kind: 'asking' }, true)).toBe('Asking the documentation server…')
    expect(flat({ kind: 'searching', words: 'backup' }, true)).toBe(
      'Searching the docs for “backup”…',
    )
    expect(flat({ kind: 'searching', words: 'backup' }, false)).toBe(
      'Searched the docs for “backup”',
    )
    expect(flat({ kind: 'searching', words: null }, true)).toBe('Searching the docs…')
    expect(flat({ kind: 'searching', words: null }, false)).toBe('Searched the docs')
    expect(flat({ kind: 'reading', path: 'README.md' }, true)).toBe('Reading README.md…')
    expect(flat({ kind: 'reading', path: 'README.md' }, false)).toBe('Read README.md')
    expect(flat({ kind: 'writing' }, true)).toBe('Writing the answer…')
  })

  it('keeps a search with no words, and lists the 20 newest rows at most', () => {
    expect(stepRows([search(null)])).toEqual([{ kind: 'searching', words: null }])
    const many = Array.from({ length: 25 }, (_, n) => search(`words ${n}`))
    const rows = stepRows(many)
    expect(rows).toHaveLength(20)
    expect(rows[0]).toEqual({ kind: 'searching', words: 'words 5' })
    expect(rows.at(-1)).toEqual({ kind: 'searching', words: 'words 24' })
  })
})

describe('the search as the query is typed', () => {
  it('asks once per pause, with the last words typed', async () => {
    vi.useFakeTimers()
    const run = vi.fn(async (q: string) => q)
    const done = vi.fn()
    const search = latest(run, done)
    for (const q of ['D', 'DE', 'DEM', 'DEMO']) {
      search.ask(q)
      vi.advanceTimersByTime(PAUSE_MS - 1)
    }
    expect(run).not.toHaveBeenCalled()
    vi.advanceTimersByTime(1)
    expect(run).toHaveBeenCalledTimes(1)
    expect(run.mock.calls[0]![0]).toBe('DEMO')
    await vi.runAllTimersAsync()
    expect(done).toHaveBeenCalledWith({ ok: true, value: 'DEMO', args: 'DEMO' })
  })

  it('never lets a slower, older answer replace a newer one, and aborts the older request', async () => {
    const answers = new Map<string, (value: string) => void>()
    const signals = new Map<string, AbortSignal>()
    const run = (q: string, signal: AbortSignal) =>
      new Promise<string>((resolve) => {
        answers.set(q, resolve)
        signals.set(q, signal)
      })
    const done = vi.fn()
    const search = latest(run, done)
    search.ask('old', true)
    search.ask('new', true)
    expect(signals.get('old')!.aborted).toBe(true)
    expect(signals.get('new')!.aborted).toBe(false)
    answers.get('new')!('new answer')
    await Promise.resolve()
    answers.get('old')!('old answer')
    await new Promise((wait) => setTimeout(wait, 0))
    expect(done.mock.calls).toEqual([[{ ok: true, value: 'new answer', args: 'new' }]])
  })

  it('drops a failure of an older request too, and passes on the newest one’s', async () => {
    const fails: ((error: Error) => void)[] = []
    const run = () => new Promise<string>((_resolve, reject) => fails.push(reject))
    const done = vi.fn()
    const search = latest(run, done)
    search.ask('a', true)
    search.ask('b', true)
    fails[0]!(new Error('old'))
    fails[1]!(new Error('new'))
    await new Promise((wait) => setTimeout(wait, 0))
    expect(done).toHaveBeenCalledTimes(1)
    expect(done.mock.calls[0]![0]).toMatchObject({ ok: false, args: 'b' })
  })

  it('cancels a request waiting for its pause, and one on its way', async () => {
    vi.useFakeTimers()
    let signal: AbortSignal | null = null
    const run = vi.fn((_q: string, s: AbortSignal) => {
      signal = s
      return Promise.resolve('x')
    })
    const done = vi.fn()
    const search = latest(run, done)
    search.ask('waiting')
    search.cancel()
    vi.advanceTimersByTime(PAUSE_MS * 2)
    expect(run).not.toHaveBeenCalled()
    search.ask('sent', true)
    search.cancel()
    expect(signal!.aborted).toBe(true)
    await vi.runAllTimersAsync()
    expect(done).not.toHaveBeenCalled()
  })
})

describe('links', () => {
  it('opens only an http or https address', () => {
    expect(safeLink('https://documentation.itsa-pizza.com/doc/x#a')).toBe(
      'https://documentation.itsa-pizza.com/doc/x#a',
    )
    expect(safeLink('http://example.org/')).toBe('http://example.org/')
    for (const bad of [
      'javascript:alert(1)',
      'JavaScript:alert(1)',
      ' javascript:alert(1)',
      'data:text/html,<script>alert(1)</script>',
      'vbscript:x',
      'file:///etc/passwd',
      'mailto:a@b.c',
      '/doc/relative',
      '//evil.example/x',
      'https://user:pass@example.org/',
      '',
      42,
      null,
    ]) {
      expect(safeLink(bad), String(bad)).toBeNull()
    }
  })

  it('keeps a link on one address when it is given', () => {
    expect(safeLink(`${LINK_BASE}/doc/x`, LINK_BASE)).toBe(`${LINK_BASE}/doc/x`)
    expect(safeLink('https://evil.example/doc/x', LINK_BASE)).toBeNull()
    expect(safeLink('http://documentation.itsa-pizza.com/doc/x', LINK_BASE)).toBeNull()
  })
})

describe('the answer’s markdown', () => {
  it('reads paragraphs, lists, headings, code, bold, italic and links', () => {
    const blocks = parseMarkdown(
      [
        '## How it is scored',
        '',
        'The score is `value / (value + 100)`, **from 0** to *nearly 1*.',
        'It reads [the analysis doc](https://documentation.itsa-pizza.com/doc/a).',
        '',
        '- Blurry below the floor',
        '- Soft above it',
        '',
        '1. one',
        '2. two',
        '',
        '```',
        'blur_floor = 0.05',
        '```',
        '| Signal | Score |',
        '| --- | --- |',
        '| sharpness | 0.4 |',
      ].join('\n'),
    )
    expect(blocks).toEqual([
      { kind: 'h', inlines: [{ kind: 'text', text: 'How it is scored' }] },
      {
        kind: 'p',
        inlines: [
          { kind: 'text', text: 'The score is ' },
          { kind: 'code', text: 'value / (value + 100)' },
          { kind: 'text', text: ', ' },
          { kind: 'strong', text: 'from 0' },
          { kind: 'text', text: ' to ' },
          { kind: 'em', text: 'nearly 1' },
          { kind: 'text', text: '. It reads ' },
          {
            kind: 'link',
            text: 'the analysis doc',
            href: 'https://documentation.itsa-pizza.com/doc/a',
          },
          { kind: 'text', text: '.' },
        ],
      },
      {
        kind: 'ul',
        items: [
          [{ kind: 'text', text: 'Blurry below the floor' }],
          [{ kind: 'text', text: 'Soft above it' }],
        ],
      },
      { kind: 'ol', items: [[{ kind: 'text', text: 'one' }], [{ kind: 'text', text: 'two' }]] },
      { kind: 'pre', text: 'blur_floor = 0.05' },
      { kind: 'p', inlines: [{ kind: 'text', text: 'Signal · Score' }] },
      { kind: 'p', inlines: [{ kind: 'text', text: 'sharpness · 0.4' }] },
    ])
  })

  it('drops a link to anything but http or https and keeps its words', () => {
    expect(parseMarkdown('[x](javascript:alert(1)) and [y](data:text/html,hi)')).toEqual([
      {
        kind: 'p',
        inlines: [{ kind: 'text', text: 'x and y' }],
      },
    ])
  })

  it('reads a hostile 64 KB answer of any shape in time that grows with its length (review M1)', () => {
    const answersOf = (n: number): Record<string, string> => ({
      'a heading with spaces': '# a' + ' '.repeat(n) + 'x',
      'a heading of space-hash pairs': '# a' + ' #'.repeat(n / 2) + ' x',
      'a table rule with spaces': '|--' + ' '.repeat(n) + 'x',
      'a rule of dashes': '- ' + '- '.repeat(n / 2) + 'x',
      brackets: '['.repeat(n),
      'a bracket then words': '[' + 'a'.repeat(n),
      'links never closed': '[a]('.repeat(n / 4),
      backticks: '`'.repeat(n),
      stars: '*'.repeat(n),
      'spaced stars': ' *a'.repeat(n / 3),
      'spaced underscores': ' _a'.repeat(n / 3),
      'angle brackets': '<http://a'.repeat(n / 9),
      'lines of 4 KB': ('# a' + ' '.repeat(4000) + 'x\n').repeat(Math.ceil(n / 4096)),
      'a list carried on': '- a\n  b\n'.repeat(n / 8),
    })
    /** The processor time a read takes, in ms: a busy machine stretches the time on the clock. */
    const read = (answer: string): number => {
      const start = process.cpuUsage()
      parseMarkdown(answer)
      const { user, system } = process.cpuUsage(start)
      return (user + system) / 1000
    }
    // 16 times the length takes 16 times as long in linear time and up to 256 times in quadratic
    // time. The best reading of each counts, over at least five rounds and as many as it takes for
    // the growth to show as linear: more rounds take the noise out, and never the growth. Under
    // 10 ms there is too little to compare, and nothing to hold up a tab.
    const n = 64 * 1024 - 16
    const short = answersOf(n / 16)
    for (const [name, long] of Object.entries(answersOf(n))) {
      let part = Infinity
      let whole = Infinity
      const linear = (): boolean => whole < 10 || whole / part < 32
      for (let round = 0; round < 5 || (round < 50 && !linear()); round += 1) {
        part = Math.min(part, read(short[name]!))
        const took = read(long)
        // A pattern that backtracks takes seconds: say so at once.
        expect(took, name).toBeLessThan(2000)
        whole = Math.min(whole, took)
      }
      expect(linear(), `${name}: ${part} ms, and ${whole} ms at 16 times the length`).toBe(true)
    }
  })

  it('cuts a line past 4 KB, and still reads a heading with trailing hashes', () => {
    const [block] = parseMarkdown('x'.repeat(5000))
    expect(block).toEqual({ kind: 'p', inlines: [{ kind: 'text', text: 'x'.repeat(4096) }] })
    expect(parseMarkdown('## Scoring ##  ')).toEqual([
      { kind: 'h', inlines: [{ kind: 'text', text: 'Scoring' }] },
    ])
    expect(parseMarkdown('# C#')).toEqual([{ kind: 'h', inlines: [{ kind: 'text', text: 'C#' }] }])
  })

  it('keeps raw HTML as its characters', () => {
    expect(parseMarkdown('<script>alert(1)</script>')).toEqual([
      { kind: 'p', inlines: [{ kind: 'text', text: '<script>alert(1)</script>' }] },
    ])
  })

  it('sets a hostile answer as text: nothing runs and the bad link is gone (pin of L5)', () => {
    const hostile = [
      '<img src=x onerror="window.__ran = true">',
      '',
      '[x](javascript:alert(1)) <script>window.__ran = true</script>',
      '',
      '<a href="javascript:alert(1)">y</a> [ok](https://documentation.itsa-pizza.com/doc/a)',
      '',
      '<iframe src="https://evil.example"></iframe>',
    ].join('\n')
    const wrapper = mount(SearchAnswer, { props: { markdown: hostile }, attachTo: document.body })
    const root = wrapper.element as HTMLElement
    expect(root.querySelector('img, script, iframe')).toBeNull()
    const links = [...root.querySelectorAll('a')]
    expect(links.map((a) => a.getAttribute('href'))).toEqual([
      'https://documentation.itsa-pizza.com/doc/a',
    ])
    expect(links[0]!.getAttribute('target')).toBe('_blank')
    expect(links[0]!.getAttribute('rel')).toBe('noopener noreferrer')
    expect(root.textContent).toContain('<img src=x onerror="window.__ran = true">')
    expect(root.textContent).toContain('<script>window.__ran = true</script>')
    expect((window as unknown as { __ran?: boolean }).__ran).toBeUndefined()
    wrapper.unmount()
  })
})

/** A response whose body arrives in the chunks given, then ends, or stays open. */
function streamed(chunks: string[], { end = true, status = 200 } = {}): Response {
  const encoder = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      if (end) controller.close()
    },
  })
  return new Response(body, { status, headers: { 'Content-Type': 'text/event-stream' } })
}

const ANSWER_EVENT =
  'event: answer\r\ndata: {"answer": "Sharpness is **measured**.", "sources": [{"source": "image-roll", "path": "docs/analysis.md", "link": "https://documentation.itsa-pizza.com/doc/a"}]}\r\n\r\n'

describe('the search calls', () => {
  it('names the three search endpoints for the contract check', () => {
    const names = ENDPOINTS.map((endpoint) => `${endpoint.method} ${endpoint.path}`)
    expect(names).toEqual(
      expect.arrayContaining([
        'GET /api/search/shots',
        'GET /api/search/docs',
        'POST /api/search/ask',
      ]),
    )
  })

  it('asks for shots with the query and the roll, and for every roll without it', async () => {
    const fetcher = vi.fn<Fetcher>(async () => new Response(JSON.stringify(shots(1))))
    const client = createClient(fetcher)
    await client.searchShots('DEMO 00', '2026-12-11_demo_01')
    await client.searchShots('blurry', null)
    expect(fetcher.mock.calls.map((call) => call[0])).toEqual([
      '/api/search/shots?q=DEMO+00&roll=2026-12-11_demo_01',
      '/api/search/shots?q=blurry',
    ])
  })

  it('sends the panel’s tab id with a docs search, and none without one', async () => {
    const fetcher = vi.fn<Fetcher>(async () => new Response(JSON.stringify(docsOk())))
    const client = createClient(fetcher)
    await client.searchDocs('blurry', undefined, '0123abcd')
    await client.searchDocs('blurry')
    expect(new Headers(fetcher.mock.calls[0]![1]?.headers).get('X-Search-Tab')).toBe('0123abcd')
    expect(new Headers(fetcher.mock.calls[1]![1]?.headers).has('X-Search-Tab')).toBe(false)
  })

  it('reads escaped characters in a step as the characters they are', () => {
    expect(readStep('{"step":"searching","words":"caf\\u00e9 \\u2019s"}')).toEqual({
      step: 'searching',
      words: 'café ’s',
    })
  })

  it('asks for passages with the query', async () => {
    const fetcher = vi.fn<Fetcher>(async () => new Response(JSON.stringify(docsOk())))
    expect(await createClient(fetcher).searchDocs('a & b')).toEqual(docsOk())
    expect(fetcher.mock.calls[0]![0]).toBe('/api/search/docs?q=a+%26+b')
  })

  it('gives a search up when its signal aborts', async () => {
    const fetcher: Fetcher = (_input, init) =>
      new Promise((_resolve, reject) =>
        init?.signal?.addEventListener('abort', () => reject(new DOMException('', 'AbortError'))),
      )
    const controller = new AbortController()
    const call = createClient(fetcher).searchShots('DEMO', null, controller.signal)
    controller.abort()
    await expect(call).rejects.toMatchObject({ code: 'aborted' })
  })

  it('posts the question and reads the answer from the event stream', async () => {
    const fetcher = vi.fn<Fetcher>(async () =>
      streamed([
        ': keep-alive\r\n\r\nevent: status\r\ndata: {"step": "thinking"}\r\n\r\n',
        ANSWER_EVENT.slice(0, 40),
        ANSWER_EVENT.slice(40),
      ]),
    )
    const answer = await createClient(fetcher).ask('how is sharpness computed')
    expect(answer).toEqual({
      answer: 'Sharpness is **measured**.',
      sources: [
        {
          source: 'image-roll',
          path: 'docs/analysis.md',
          link: 'https://documentation.itsa-pizza.com/doc/a',
        },
      ],
    })
    const [path, init] = fetcher.mock.calls[0]!
    expect(path).toBe('/api/search/ask')
    expect(init?.method).toBe('POST')
    expect(JSON.parse(String(init?.body))).toEqual({ question: 'how is sharpness computed' })
    expect(new Headers(init?.headers).get('Content-Type')).toBe('application/json')
  })

  it('reports each step as it arrives, before the answer', async () => {
    const steps: AskStep[] = []
    const controller = new AbortController()
    const call = createClient(async () =>
      streamed(
        [
          'event: status\ndata: {"step":"thinking"}\n\n',
          'event: status\ndata: {"step":"searching","words":"backup files storage"}\n\n',
          'event: status\ndata: {"step":"reading","source":"image-roll","path":"README.md"}\n\n',
        ],
        { end: false },
      ),
    ).ask('q', controller.signal, (step) => steps.push(step))
    await vi.waitFor(() => expect(steps).toHaveLength(3))
    expect(steps).toEqual([
      { step: 'thinking' },
      { step: 'searching', words: 'backup files storage' },
      { step: 'reading', path: 'README.md' },
    ])
    controller.abort()
    await expect(call).rejects.toMatchObject({ code: 'aborted' })
  })

  it('drops a step it does not know, words that are not short text, and a read with no path', async () => {
    const status = (data: string): string => `event: status\ndata: ${data}\n\n`
    const emoji = '📷'.repeat(120) // 120 characters, 240 UTF-16 units: kept
    const steps: AskStep[] = []
    const answer = await createClient(async () =>
      streamed([
        status('{"step":"deleting"}'),
        status('{"step":42}'),
        status('not json'),
        status('["searching"]'),
        status('null'),
        status('{"step":"searching","words":42}'),
        status('{"step":"searching","words":""}'),
        status(`{"step":"searching","words":"${'x'.repeat(121)}"}`),
        status(`{"step":"searching","words":"${emoji}"}`),
        status('{"step":"reading","path":7}'),
        status('{"step":"reading"}'),
        status('{"step":"reading","path":""}'),
        status(`{"step":"reading","path":"${'d'.repeat(1001)}"}`),
        status('{"step":"reading","path":"docs/api.md","more":"<b>x</b>"}'),
        ANSWER_EVENT,
      ]),
    ).ask('q', undefined, (step) => steps.push(step))
    expect(answer.answer).toBe('Sharpness is **measured**.')
    expect(steps).toEqual([
      { step: 'searching', words: null },
      { step: 'searching', words: null },
      { step: 'searching', words: null },
      { step: 'searching', words: emoji },
      { step: 'reading', path: 'docs/api.md' },
    ])
  })

  it('takes an error event, a stream that ends early and a refusal as no answer', async () => {
    const cases: Response[] = [
      streamed(['event: error\ndata: {"state": "no_answer"}\n\n']),
      streamed(['event: status\ndata: {"step": "searching"}\n\n']),
      streamed(['event: answer\ndata: {"answer": 42}\n\n']),
      // An empty reply: the chat ran out of tool rounds before it wrote one.
      streamed(['event: answer\ndata: {"answer": "", "sources": []}\n\n']),
      streamed(['event: answer\ndata: {"answer": " \\n ", "sources": []}\n\n']),
      streamed(['event: answer\ndata: not json\n\n']),
      new Response(
        JSON.stringify({ error: { code: 'docs_server_not_set', message: 'x', hint: null } }),
        { status: 409 },
      ),
      new Response('Too many', { status: 429 }),
      new Response('Bad', { status: 400 }),
      new Response('Down', { status: 503 }),
    ]
    for (const response of cases) {
      const call = createClient(async () => response).ask('q')
      await expect(call).rejects.toMatchObject({ code: 'no_answer' })
    }
    await expect(
      createClient(async () => {
        throw new TypeError('offline')
      }).ask('q'),
    ).rejects.toMatchObject({ code: 'no_answer' })
  })

  it('gives up on a stream that says nothing for 60 seconds', async () => {
    vi.useFakeTimers()
    const call = createClient(async () => streamed([': keep-alive\n\n'], { end: false })).ask('q')
    const seen = call.catch((error: unknown) => error)
    await vi.advanceTimersByTimeAsync(60_000)
    expect(await seen).toMatchObject({ code: 'no_answer' })
  })

  it('stops reading when its signal aborts', async () => {
    const controller = new AbortController()
    const call = createClient(async () => streamed([], { end: false })).ask('q', controller.signal)
    controller.abort()
    await expect(call).rejects.toBeInstanceOf(ApiError)
    await expect(call).rejects.toMatchObject({ code: 'aborted' })
  })

  it('tells the login listener when the session has run out', async () => {
    const loginRequired = vi.fn()
    const response = new Response(
      JSON.stringify({ error: { code: 'login_required', message: 'x', hint: null } }),
      { status: 401 },
    )
    await expect(createClient(async () => response, loginRequired).ask('q')).rejects.toMatchObject({
      code: 'login_required',
    })
    expect(loginRequired).toHaveBeenCalledTimes(1)
  })
})

describe('the event stream', () => {
  it('reads events split across chunks and line ends of any kind, and skips comments', () => {
    const read = readServerEvents()
    expect(read('event: status\r\ndata: {"step"')).toEqual([])
    expect(
      read(': "thinking"}\r\n\r\n: keep-alive\n\nevent: answer\rdata: a\rdata: b\r\r'),
    ).toEqual([
      { event: 'status', data: '{"step": "thinking"}' },
      { event: 'answer', data: 'a\nb' },
    ])
    expect(read('data: plain\n\n')).toEqual([{ event: 'message', data: 'plain' }])
  })

  it('reads a CRLF split between two chunks as one line end, with an empty chunk between (review L2)', () => {
    for (const between of [[], ['']]) {
      const read = readServerEvents()
      expect(read('data: a\r')).toEqual([])
      for (const empty of between) expect(read(empty)).toEqual([])
      expect(read('\ndata: b\r\n\r\n')).toEqual([{ event: 'message', data: 'a\nb' }])
    }
  })
})
