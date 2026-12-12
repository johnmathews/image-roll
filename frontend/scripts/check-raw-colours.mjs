// Fails when a raw colour appears in src/: every colour comes from the design system's roles.
//
//   node scripts/check-raw-colours.mjs [folder]
//
// It rejects hex colours, colour functions, Tailwind's own palette (bg-red-500, text-white) and
// CSS colour keywords in a declaration. The one file that may hold colours is the generated
// src/styles/tokens.css. Use a role instead: bg-canvas, text-ink-secondary, var(--keep).
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { dirname, join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const frontend = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const root = resolve(process.argv[2] ?? join(frontend, 'src'))
const GENERATED = join('styles', 'tokens.css')
const EXTENSIONS = ['.vue', '.ts', '.tsx', '.css', '.html']

const PALETTE =
  'slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose'
const UTILITY =
  'bg|text|border|outline|ring|fill|stroke|shadow|from|via|to|decoration|divide|accent|caret|placeholder'
const KEYWORDS =
  'white|black|red|green|blue|yellow|orange|purple|pink|gray|grey|silver|maroon|navy|teal|olive|lime|aqua|fuchsia'

const RULES = [
  ['a hex colour', /#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b/],
  ['a colour function', /\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(/],
  ['a Tailwind palette class', new RegExp(`\\b(?:${UTILITY})-(?:${PALETTE})-[0-9]{2,3}\\b`)],
  ['a Tailwind black or white class', new RegExp(`\\b(?:${UTILITY})-(?:white|black)\\b`)],
  [
    'a colour keyword in a declaration',
    new RegExp(
      `\\b(?:color|background|background-color|border(?:-[a-z]+)?-color|border|outline|outline-color|fill|stroke|box-shadow)\\s*:[^;]*\\b(?:${KEYWORDS})\\b`,
    ),
  ],
]

function* files(folder) {
  for (const name of readdirSync(folder).sort()) {
    const path = join(folder, name)
    if (statSync(path).isDirectory()) yield* files(path)
    else if (EXTENSIONS.some((extension) => name.endsWith(extension))) yield path
  }
}

const found = []
for (const path of files(root)) {
  const shown = relative(root, path)
  if (shown === GENERATED) continue
  readFileSync(path, 'utf8')
    .split('\n')
    .forEach((line, index) => {
      for (const [what, pattern] of RULES) {
        const match = pattern.exec(line)
        if (match) found.push(`${shown}:${index + 1}: ${what}: ${match[0]}`)
      }
    })
}

if (found.length > 0) {
  for (const line of found) console.error(`colours: ${line}`)
  console.error(
    `colours: ${found.length} raw colour${found.length === 1 ? '' : 's'} in ${relative(frontend, root) || '.'}. ` +
      'Use a role from the design system: bg-canvas, text-ink-secondary, var(--keep).',
  )
  process.exit(1)
}
console.log(`colours: no raw colour in ${relative(frontend, root) || '.'}.`)
