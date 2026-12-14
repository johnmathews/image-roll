/**
 * The documentation server's answer is markdown (docs/api.md §4.16). This reads a small set of
 * it into parts that `components/SearchAnswer.vue` sets as text: paragraphs, headings, lists,
 * code blocks, and inside a line code, bold, italic and links. Nothing here makes HTML. Raw HTML
 * in the answer stays as its characters, a table's rows become lines with " · " between the
 * cells, as the passages flatten them, and a link to anything but an `http` or `https` address
 * keeps its words and loses its address (docs/frontend.md §14).
 *
 * Every part is read in time linear in its length: no pattern here can backtrack, and a line is
 * cut at 4 KB, so no answer, however it is written, can hold up the tab (review M1).
 */

export type Inline =
  | { kind: 'text'; text: string }
  | { kind: 'code'; text: string }
  | { kind: 'strong'; text: string }
  | { kind: 'em'; text: string }
  | { kind: 'link'; text: string; href: string }

export type Block =
  | { kind: 'p'; inlines: Inline[] }
  | { kind: 'h'; inlines: Inline[] }
  | { kind: 'ul' | 'ol'; items: Inline[][] }
  | { kind: 'pre'; text: string }

/** The longest answer read: the stream's own limit is 512 KiB, and an answer is a few KiB. */
export const MAX_ANSWER = 64 * 1024

/** The longest address a link may have. */
const MAX_LINK = 2048

/**
 * The address, as the browser reads it, when it is an absolute `http` or `https` address with no
 * user name or password, and, when `base` is given, on the same origin. Otherwise null: a
 * `javascript:` or `data:` address, a relative one, and anything that is not text.
 */
export function safeLink(url: unknown, base?: string | null): string | null {
  if (typeof url !== 'string' || url.length === 0 || url.length > MAX_LINK) return null
  let parsed: URL
  try {
    parsed = new URL(url)
  } catch {
    return null
  }
  if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') return null
  if (parsed.username !== '' || parsed.password !== '') return null
  if (base) {
    try {
      if (new URL(base).origin !== parsed.origin) return null
    } catch {
      return null
    }
  }
  return parsed.href
}

/** Joins each text part to the one before it, so the parts read as the answer was written. */
function push(parts: Inline[], part: Inline): void {
  const last = parts.at(-1)
  if (part.kind === 'text' && last?.kind === 'text') last.text += part.text
  else if (part.kind !== 'text' || part.text !== '') parts.push(part)
}

/** The longest link text read. */
const MAX_LINK_TEXT = 512

const isSpace = (char: string | undefined): boolean =>
  char === ' ' || char === '\t' || char === '\n' || char === '\r' || char === '\f' || char === '\v'

/**
 * Where each mark next appears in a line, found with `indexOf` and remembered: the parser only
 * moves forward, so a mark found once is not looked for again until the parser passes it. Every
 * line is read in linear time whatever it holds, and no regular expression here can backtrack
 * (review M1).
 */
function marksOf(line: string): (mark: string, from: number) => number {
  const next = new Map<string, number>()
  return (mark, from) => {
    const known = next.get(mark)
    if (known !== undefined && (known === -1 || known >= from)) return known
    const found = line.indexOf(mark, from)
    next.set(mark, found)
    return found
  }
}

/** A `[words](address)` at `at`: the words, the address and where it ends, or null. */
function readLink(
  line: string,
  at: number,
  find: (mark: string, from: number) => number,
): { words: string; url: string; end: number } | null {
  const close = find(']', at + 1)
  if (close <= at + 1 || close - at - 1 > MAX_LINK_TEXT || line[close + 1] !== '(') return null
  // The address: no space, and brackets one deep at most, as in a docs anchor "(c)".
  let depth = 0
  const limit = Math.min(line.length, close + 2 + MAX_LINK + 1)
  for (let i = close + 2; i < limit; i += 1) {
    const char = line[i]
    if (isSpace(char)) return null
    if (char === '(') {
      if (depth === 1) return null
      depth = 1
    } else if (char === ')') {
      if (depth === 0)
        return { words: line.slice(at + 1, close), url: line.slice(close + 2, i), end: i + 1 }
      depth = 0
    }
  }
  return null
}

const AUTOLINK = /<(https?:\/\/[^\s<>]{1,2048})>/y

/** One line of text into its parts. */
export function parseInline(line: string): Inline[] {
  const parts: Inline[] = []
  const find = marksOf(line)
  /** The closing mark after `from`, on a run of text that is not empty, or -1. */
  const closing = (mark: string, from: number): number => {
    const found = find(mark, from)
    return found > from ? found : -1
  }
  let at = 0
  let text = ''
  const flush = (): void => {
    push(parts, { kind: 'text', text })
    text = ''
  }
  while (at < line.length) {
    const char = line[at]!
    if (char === '`') {
      const end = closing('`', at + 1)
      if (end !== -1) {
        flush()
        push(parts, { kind: 'code', text: line.slice(at + 1, end) })
        at = end + 1
        continue
      }
    }
    const strong = line.startsWith('**', at) ? '**' : line.startsWith('__', at) ? '__' : null
    if (strong) {
      const end = closing(strong, at + 2)
      if (end !== -1) {
        flush()
        push(parts, { kind: 'strong', text: line.slice(at + 2, end) })
        at = end + 2
        continue
      }
    }
    // A single * or _ opens italic only at a word's start, so snake_case stays as it is.
    if ((char === '*' || char === '_') && (at === 0 || /[\s(]/.test(line[at - 1]!))) {
      if (line[at + 1] !== ' ') {
        const end = closing(char, at + 1)
        if (end !== -1 && line[end - 1] !== ' ') {
          flush()
          push(parts, { kind: 'em', text: line.slice(at + 1, end) })
          at = end + 1
          continue
        }
      }
    }
    if (char === '[') {
      const link = readLink(line, at, find)
      if (link) {
        flush()
        const href = safeLink(link.url)
        push(
          parts,
          href ? { kind: 'link', text: link.words, href } : { kind: 'text', text: link.words },
        )
        at = link.end
        continue
      }
    }
    if (char === '<') {
      AUTOLINK.lastIndex = at
      const auto = AUTOLINK.exec(line)
      const href = auto ? safeLink(auto[1]) : null
      if (auto && href) {
        flush()
        push(parts, { kind: 'link', text: auto[1]!, href })
        at += auto[0].length
        continue
      }
    }
    text += char
    at += 1
  }
  flush()
  return parts
}

/** Lines of one paragraph or list item, each read on its own and joined with a space. */
function parseLines(lines: readonly string[]): Inline[] {
  const parts: Inline[] = []
  lines.forEach((line, index) => {
    if (index > 0) push(parts, { kind: 'text', text: ' ' })
    for (const part of parseInline(line)) push(parts, part)
  })
  return parts
}

/** The longest line read: text past it is cut, so no line costs more than this to read. */
export const MAX_LINE = 4096

const HEADING = /^#{1,6}\s+(.*)$/
const BULLET = /^\s*[-*+]\s+(.*)$/
const NUMBERED = /^\s*\d{1,9}[.)]\s+(.*)$/
const FENCE = /^\s*(```|~~~)/

/** A heading's words: trailing spaces gone, and a closing run of "#" after a space. */
function headingText(raw: string): string {
  let end = raw.length
  while (end > 0 && isSpace(raw[end - 1])) end -= 1
  let hashes = end
  while (hashes > 0 && raw[hashes - 1] === '#') hashes -= 1
  if (hashes < end && (hashes === 0 || isSpace(raw[hashes - 1]))) {
    end = hashes
    while (end > 0 && isSpace(raw[end - 1])) end -= 1
  }
  return raw.slice(0, end)
}

/** A line of three or more "-", "*" or "_", spaces aside. */
function isRule(line: string): boolean {
  const bare = line.replace(/\s+/g, '')
  return bare.length >= 3 && /^(?:-+|\*+|_+)$/.test(bare)
}

/** A table's line under its head: cells of two or more "-", each with a ":" at either end. */
function isTableRule(line: string): boolean {
  let bare = line.replace(/\s+/g, '')
  if (bare.startsWith('|')) bare = bare.slice(1)
  if (bare.endsWith('|')) bare = bare.slice(0, -1)
  return bare !== '' && bare.split('|').every((cell) => /^:?-{2,}:?$/.test(cell))
}

/** A table row's cells, joined with " · ". */
const tableRow = (line: string): string =>
  line
    .trim()
    .replace(/^\||\|$/g, '')
    .split('|')
    .map((cell) => cell.trim())
    .join(' · ')

/** The answer, read into its parts. */
export function parseMarkdown(source: string): Block[] {
  const lines = source
    .slice(0, MAX_ANSWER)
    .replace(/\r\n?/g, '\n')
    .split('\n')
    .map((line) => line.slice(0, MAX_LINE))
  const blocks: Block[] = []
  let paragraph: string[] = []
  // Declared this way so the checker does not narrow it to null: `endList` sets it too.
  let list = null as { kind: 'ul' | 'ol'; items: string[][] } | null

  const endParagraph = (): void => {
    if (paragraph.length > 0) blocks.push({ kind: 'p', inlines: parseLines(paragraph) })
    paragraph = []
  }
  const endList = (): void => {
    if (list) blocks.push({ kind: list.kind, items: list.items.map(parseLines) })
    list = null
  }
  const end = (): void => {
    endParagraph()
    endList()
  }

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i]!
    if (FENCE.test(line)) {
      end()
      const fence = line.trim().slice(0, 3)
      const code: string[] = []
      for (i += 1; i < lines.length && !lines[i]!.trim().startsWith(fence); i += 1) {
        code.push(lines[i]!)
      }
      blocks.push({ kind: 'pre', text: code.join('\n') })
      continue
    }
    if (line.trim() === '') {
      end()
      continue
    }
    const heading = HEADING.exec(line)
    if (heading) {
      end()
      blocks.push({ kind: 'h', inlines: parseInline(headingText(heading[1]!)) })
      continue
    }
    if (isRule(line)) {
      end()
      continue
    }
    if (line.trim().startsWith('|')) {
      end()
      if (!isTableRule(line)) blocks.push({ kind: 'p', inlines: parseInline(tableRow(line)) })
      continue
    }
    const bullet = BULLET.exec(line)
    const numbered = bullet ? null : NUMBERED.exec(line)
    const item = bullet ?? numbered
    if (item) {
      endParagraph()
      const kind = bullet ? 'ul' : 'ol'
      if (list?.kind !== kind) {
        endList()
        list = { kind, items: [] }
      }
      list.items.push([item[1]!])
      continue
    }
    const quoted = line.replace(/^\s*>\s?/, '')
    // A line under a list item, indented, carries the item on.
    if (list && /^\s+/.test(line)) {
      list.items.at(-1)!.push(quoted.trim())
      continue
    }
    endList()
    paragraph.push(quoted.trim())
  }
  end()
  return blocks
}
