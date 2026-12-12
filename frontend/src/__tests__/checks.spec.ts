// @vitest-environment node
// The two checks that hold the app to the design system's tokens must be able to fail. Each is
// run here on a seeded input, so a check that stops catching anything fails this suite.
import { spawnSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'

import { afterEach, describe, expect, it } from 'vitest'

const frontend = process.cwd()

// This file is in src/, which the check reads. So the colours it seeds are put together here,
// and no line of it holds one whole.
const HEX = ['#', 'ff0000'].join('')
const DARK_HEX = ['#', '120f0c'].join('')
const RGB = ['rgb', '(255 0 0)'].join('')
const OKLCH = ['oklch', '(60% 0.2 20)'].join('')
const RED_CLASS = ['text', 'red', '500'].join('-')
const WHITE_CLASS = ['bg', 'white'].join('-')
const BLACK = ['bla', 'ck'].join('')
const scratch: string[] = []

function folder(): string {
  const made = mkdtempSync(join(tmpdir(), 'image-roll-checks-'))
  scratch.push(made)
  return made
}

function run(script: string, args: string[]): { status: number | null; said: string } {
  const result = spawnSync('node', [resolve(frontend, 'scripts', script), ...args], {
    encoding: 'utf8',
  })
  return { status: result.status, said: result.stdout + result.stderr }
}

afterEach(() => {
  for (const made of scratch.splice(0)) rmSync(made, { recursive: true, force: true })
})

describe('the raw-colour check', () => {
  it('passes a folder that names only roles', () => {
    const src = folder()
    writeFileSync(
      join(src, 'Clean.vue'),
      '<template><p id="wax" class="bg-canvas text-ink-secondary shadow-(--shadow-overlay)">ok</p></template>\n' +
        '<style>.a { outline: 2px solid var(--focus); color: var(--keep); }</style>\n',
    )
    const { status, said } = run('check-raw-colours.mjs', [src])
    expect(said).toContain('no raw colour')
    expect(status).toBe(0)
  })

  it.each([
    ['a hex colour', `.a { color: ${HEX}; }`, 'style.css'],
    ['a colour function', `.a { color: ${RGB}; }`, 'style.css'],
    ['a colour function', `.a { color: ${OKLCH}; }`, 'style.css'],
    ['a Tailwind palette class', `<template><p class="${RED_CLASS}">x</p></template>`, 'A.vue'],
    [
      'a Tailwind black or white class',
      `<template><p class="${WHITE_CLASS}">x</p></template>`,
      'A.vue',
    ],
    ['a colour keyword in a declaration', `.a { border: 1px solid ${BLACK}; }`, 'style.css'],
    ['a hex colour', `export const fill = '${DARK_HEX}'`, 'lib/paint.ts'],
  ])('fails on %s: %s', (what, line, name) => {
    const src = folder()
    mkdirSync(join(src, 'lib'), { recursive: true })
    writeFileSync(join(src, name), `${line}\n`)
    const { status, said } = run('check-raw-colours.mjs', [src])
    expect(said).toContain(`${name}:1: ${what}`)
    expect(status).toBe(1)
  })

  it('leaves the generated tokens.css alone, and no other file', () => {
    const src = folder()
    mkdirSync(join(src, 'styles'))
    writeFileSync(join(src, 'styles', 'tokens.css'), `:root { --canvas: ${DARK_HEX}; }\n`)
    expect(run('check-raw-colours.mjs', [src]).status).toBe(0)
    writeFileSync(join(src, 'styles', 'main.css'), `:root { --mine: ${DARK_HEX}; }\n`)
    expect(run('check-raw-colours.mjs', [src]).status).toBe(1)
  })

  it('passes the app as it is', () => {
    expect(run('check-raw-colours.mjs', []).status).toBe(0)
  })
})

describe('the stale-tokens check', () => {
  const tokensCss = resolve(frontend, 'src', 'styles', 'tokens.css')

  it('passes the app as it is', () => {
    const { status, said } = run('tokens.mjs', ['--check'])
    expect(said).toContain('match the design system')
    expect(status).toBe(0)
  })

  it('fails on a tokens.css edited by hand', () => {
    const edited = join(folder(), 'tokens.css')
    const css = readFileSync(tokensCss, 'utf8')
    expect(css).toContain('--space-4: 16px')
    writeFileSync(edited, css.replace('--space-4: 16px', '--space-4: 17px'))

    const { status, said } = run('tokens.mjs', ['--check', '--css', edited])

    expect(said).toContain('differs from what tokens.json generates')
    expect(said).toContain('Run: npm run tokens')
    expect(status).toBe(1)
  })

  it('fails when tokens.css is missing', () => {
    const { status, said } = run('tokens.mjs', ['--check', '--css', join(folder(), 'tokens.css')])
    expect(said).toContain('is missing')
    expect(status).toBe(1)
  })
})
