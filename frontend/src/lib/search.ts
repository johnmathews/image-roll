/**
 * The search panel's rules (components/SearchPanel/README.md, mockup 261213-search, A): the
 * prefix, the question, what the panel shows for what was found, and a search that asks once
 * the typing pauses and keeps only the newest answer (docs/frontend.md §14).
 */
import type { AskStep, DocsSearch, FoundShot, Passage, ShotSearch } from '@/api/types'

import * as copy from './copy'
import { safeLink } from './markdown'

/** Which kind a prefix narrows the search to: Docs alone, Shots alone, or both. */
export type Only = 'docs' | 'shots' | null

export interface Parsed {
  /** The words after the prefix, as typed. */
  query: string
  only: Only
}

/** Shorter than this, nothing is asked: the server would find nothing. */
export const MIN_QUERY = 2
/** The shots listed before "Show all". */
export const SHOWN = 6
/** How long the typing pauses before the panel asks for shots: their search is local and cheap. */
export const PAUSE_MS = 200
/**
 * How long the typing pauses before the panel asks for passages. The documentation server runs
 * each search to its end behind one inference slot, which Ask's own searches share, so a search
 * per short pause held a question up by seconds (docs/frontend.md §14 item 3).
 */
export const DOCS_PAUSE_MS = 500
/** The longest query sent: the server refuses one over 200 characters. */
export const MAX_QUERY = 200

const PREFIX = /^\s*(docs|file|image):\s*/i

/** Reads `docs:`, `file:` or `image:` at the start, in any case, with or without a space. */
export function parseQuery(text: string): Parsed {
  const prefix = PREFIX.exec(text)
  if (!prefix) return { query: text, only: null }
  return {
    query: text.slice(prefix[0].length),
    only: prefix[1]!.toLowerCase() === 'docs' ? 'docs' : 'shots',
  }
}

/** The field's label, which says which kind is searched. */
export function fieldLabel(only: Only): string {
  if (only === 'docs') return copy.search.labelDocs
  if (only === 'shots') return copy.search.labelShots
  return copy.search.title
}

const QUESTION = /^(how|what|why|when|where|which|who|does|do|is|are|can|should|will)\b/i

/** True when the words read as a question: a question word first, a "?" last, or 4 words or more. */
export function isQuestion(query: string): boolean {
  const words = query.trim()
  if (!words) return false
  return QUESTION.test(words) || words.endsWith('?') || words.split(/\s+/).length >= 4
}

/** The words that are sent: trimmed, spaces run together, at most 200 characters. */
export const sent = (query: string): string => query.trim().replace(/\s+/g, ' ').slice(0, MAX_QUERY)

/**
 * What is wanted for the words typed: shots, passages, or neither. A question is for the
 * documentation server alone, so with none set every search is of shots (review L1).
 */
export function wanted(parsed: Parsed, docsSet: boolean): { shots: boolean; docs: boolean } {
  const query = sent(parsed.query)
  if (query.length < MIN_QUERY) return { shots: false, docs: false }
  const question = docsSet && isQuestion(query)
  return {
    shots: parsed.only === 'shots' || (parsed.only === null && !question),
    docs: docsSet && parsed.only !== 'shots',
  }
}

export interface Found {
  parsed: Parsed
  /** True when the server has the documentation server's settings. */
  docsSet: boolean
  /** The documentation web app's address: a passage links there or nowhere. */
  linkBase: string | null
  /** The last shot search's answer, `failed`, or null before one. */
  shots: ShotSearch | 'failed' | null
  /** The last docs search's answer, `failed`, or null before one. */
  docs: DocsSearch | 'failed' | null
  /** True while a search for the words typed is on its way. */
  pending: boolean
  /** On a roll's sheet the roll's shots; `all` after "Search all rolls", or with no roll. */
  scope: 'roll' | 'all'
  showAll: boolean
}

export type Row =
  | { kind: 'heading'; text: string }
  | { kind: 'shot'; shot: FoundShot; matched: string | null; allRolls: boolean }
  | { kind: 'doc'; passage: Omit<Passage, 'link'> & { link: string | null } }
  | { kind: 'ask'; question: string }
  | { kind: 'more'; count: number }
  | { kind: 'scope'; more: number }
  | { kind: 'down'; text: string }

export type Body =
  | { kind: 'help'; docs: boolean }
  | { kind: 'line'; text: string; quiet?: boolean }
  | { kind: 'none'; text: string }
  | { kind: 'rows'; rows: Row[] }

/** A row ⏎ acts on: everything but a heading and a line. */
export type Choice = Extract<Row, { kind: 'shot' | 'doc' | 'ask' | 'more' | 'scope' }>

export const selectable = (rows: readonly Row[]): Choice[] =>
  rows.filter((row): row is Choice => row.kind !== 'heading' && row.kind !== 'down')

/** What the panel shows for the words typed and what was found for them. */
export function panelBody(input: Found): Body {
  const { parsed, docsSet } = input
  const query = parsed.query.trim()
  if (!query && parsed.only === null) return { kind: 'help', docs: docsSet }
  if (parsed.only === 'docs' && !docsSet) return { kind: 'line', text: copy.search.docsNotSet }
  if (!query) {
    const text = parsed.only === 'docs' ? copy.search.typeDocs : copy.search.typeShots
    return { kind: 'line', text, quiet: true }
  }

  const docsAnswer = input.docs
  // A docs search that says none is set is as no server.
  const docsOn = docsSet && !(docsAnswer !== 'failed' && docsAnswer?.state === 'not_set')
  const want = wanted(parsed, docsOn)
  const question = isQuestion(query)
  const docsDown =
    want.docs &&
    (docsAnswer === 'failed' || (docsAnswer !== null && docsAnswer.state === 'no_answer'))
  const passages =
    want.docs && docsAnswer !== null && docsAnswer !== 'failed' && docsAnswer.state === 'ok'
      ? docsAnswer.passages.map((passage) => ({
          ...passage,
          link: safeLink(passage.link, input.linkBase),
        }))
      : []
  const canAsk =
    want.docs && !docsDown && (question || passages.length > 0 || parsed.only === 'docs')
  const askTop = canAsk && (question || parsed.only === 'docs')
  const ask: Row = { kind: 'ask', question: sent(query) }

  const rows: Row[] = []
  if (askTop) rows.push(ask)
  if (want.shots) rows.push(...shotRows(input))
  if (want.docs) {
    if (docsDown) {
      rows.push({ kind: 'heading', text: copy.search.docs })
      rows.push({ kind: 'down', text: copy.search.docsDown })
    } else if (passages.length > 0 || (canAsk && !askTop)) {
      rows.push({ kind: 'heading', text: copy.search.docs })
      for (const passage of passages) rows.push({ kind: 'doc', passage })
      if (canAsk && !askTop) rows.push(ask)
    }
  }
  if (rows.length === 0 && !input.pending) {
    const kind =
      parsed.only === 'shots' || !docsOn ? 'shots' : parsed.only === 'docs' ? 'docs' : 'both'
    return { kind: 'none', text: copy.search.none(query, kind) }
  }
  return { kind: 'rows', rows }
}

function shotRows(input: Found): Row[] {
  const found = input.shots
  const heading: Row = {
    kind: 'heading',
    text: input.scope === 'all' ? copy.search.shotsAll : copy.search.shotsHere,
  }
  if (found === 'failed') return [heading, { kind: 'down', text: copy.search.shotsDown }]
  if (found === null) return []
  const elsewhere = input.scope === 'roll' ? (found.other_rolls ?? 0) : 0
  if (found.shots.length === 0 && elsewhere === 0) return []
  const listed = input.showAll ? found.shots : found.shots.slice(0, SHOWN)
  const rows: Row[] = [heading]
  for (const shot of listed) {
    rows.push({ kind: 'shot', shot, matched: found.matched, allRolls: input.scope === 'all' })
  }
  if (!input.showAll && found.count > SHOWN) rows.push({ kind: 'more', count: found.count })
  if (elsewhere > 0) rows.push({ kind: 'scope', more: elsewhere })
  return rows
}

/** A row of the step list while Ask works (mockup 261214-ask-answer, 2B). */
export type StepRow =
  | { kind: 'asking' }
  | { kind: 'searching'; words: string | null }
  | { kind: 'reading'; path: string; again?: true }
  | { kind: 'writing' }

/** The most step rows listed: the newest. The public chat takes at most 3 tool rounds. */
export const MAX_STEP_ROWS = 20

/**
 * The rows for the steps reported so far; the last is the step now. "Asking" stands alone
 * until a search or a read. "Writing" comes when the chat thinks after a step, and a doc read
 * again shows as "Reading <path>…": both are only ever the last row, and any step after them
 * takes their place, so the doc's earlier "Read" row stays once (brand-design calls 82, 85).
 */
export function stepRows(steps: readonly AskStep[]): StepRow[] {
  const rows: StepRow[] = []
  const read = new Set<string>()
  const passing = (row: StepRow | undefined): boolean =>
    row?.kind === 'writing' || (row?.kind === 'reading' && row.again === true)
  for (const step of steps) {
    if (passing(rows.at(-1)) && !(step.step === 'thinking' && rows.at(-1)!.kind === 'writing')) {
      rows.pop()
    }
    if (step.step === 'thinking') {
      if (rows.length > 0 && rows.at(-1)!.kind !== 'writing') rows.push({ kind: 'writing' })
    } else if (step.step === 'searching') {
      rows.push({ kind: 'searching', words: step.words })
    } else if (read.has(step.path)) {
      rows.push({ kind: 'reading', path: step.path, again: true })
    } else {
      read.add(step.path)
      rows.push({ kind: 'reading', path: step.path })
    }
  }
  return rows.length > 0 ? rows.slice(-MAX_STEP_ROWS) : [{ kind: 'asking' }]
}

/** The most steps an answer keeps: the newest. The list shows far fewer (`MAX_STEP_ROWS`). */
export const MAX_STEPS_KEPT = 200

/** `steps` with `step` added, keeping the newest {@link MAX_STEPS_KEPT}. */
export function keepStep(steps: readonly AskStep[], step: AskStep): AskStep[] {
  return [...steps, step].slice(-MAX_STEPS_KEPT)
}

/**
 * A step row's words: the lead, then the chat's search words (shown in curly quotes) or a doc's
 * path (shown in code), then the ellipsis of the step now. The panel sets each part as text.
 */
export interface StepText {
  lead: string
  words?: string
  path?: string
  end: string
}

/** The words of a step row, `now` for the last row and done for the rest (copy.search.steps). */
export function stepText(row: StepRow, now: boolean): StepText {
  const { steps } = copy.search
  const end = now ? steps.nowEnd : ''
  switch (row.kind) {
    case 'asking':
      return { lead: steps.asking, end: '' }
    case 'writing':
      return { lead: steps.writing, end: '' }
    case 'searching':
      if (row.words === null) {
        return { lead: now ? steps.searchingNoWords.now : steps.searchingNoWords.done, end: '' }
      }
      return { lead: now ? steps.searching.now : steps.searching.done, words: row.words, end }
    case 'reading':
      return { lead: now ? steps.reading.now : steps.reading.done, path: row.path, end }
  }
}

/** What a search passes on: its answer, or its failure, with what it was asked. */
export type Outcome<A, T> = { ok: true; value: T; args: A } | { ok: false; error: unknown; args: A }

export interface Latest<A> {
  /** Asks once the typing pauses, or at once with `now`. */
  ask(args: A, now?: boolean): void
  /** Forgets the request waiting for its pause, and aborts the one on its way. */
  cancel(): void
}

/**
 * A search that asks once the typing pauses for `pauseMs`, aborts the request before each new
 * one, and passes on only the newest request's answer: a slower, older answer that comes back
 * afterwards is dropped by its sequence number, whatever its request did with the abort.
 */
export function latest<A, T>(
  run: (args: A, signal: AbortSignal) => Promise<T>,
  done: (outcome: Outcome<A, T>) => void,
  pauseMs: number = PAUSE_MS,
): Latest<A> {
  let timer: ReturnType<typeof setTimeout> | undefined
  let controller: AbortController | null = null
  let sequence = 0

  const go = (args: A): void => {
    controller?.abort()
    const mine = new AbortController()
    controller = mine
    sequence += 1
    const number = sequence
    const current = (): boolean => number === sequence && !mine.signal.aborted
    run(args, mine.signal).then(
      (value) => {
        if (current()) done({ ok: true, value, args })
      },
      (error: unknown) => {
        if (current()) done({ ok: false, error, args })
      },
    )
  }

  return {
    ask(args, now = false) {
      clearTimeout(timer)
      if (now) go(args)
      else timer = setTimeout(() => go(args), pauseMs)
    },
    cancel() {
      clearTimeout(timer)
      controller?.abort()
      controller = null
      sequence += 1
    },
  }
}
