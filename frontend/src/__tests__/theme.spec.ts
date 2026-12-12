import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { beforeEach, describe, expect, it, vi } from 'vitest'

import { DEFAULT_THEME, THEME_KEY, initTheme, setTheme, useTheme } from '@/composables/theme'

beforeEach(() => {
  localStorage.clear()
  delete document.documentElement.dataset.theme
  vi.restoreAllMocks()
})

describe('the theme', () => {
  it('is dark until the reviewer chooses otherwise', () => {
    initTheme()
    expect(DEFAULT_THEME).toBe('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
  })

  it('switches, sets the attribute on the page and remembers the choice', () => {
    initTheme()
    const { toggle, theme, other } = useTheme()
    expect(other()).toBe('light')

    toggle()

    expect(theme.value).toBe('light')
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(localStorage.getItem(THEME_KEY)).toBe('light')

    initTheme() // the next visit
    expect(document.documentElement.dataset.theme).toBe('light')
  })

  it('ignores a remembered value that is no theme', () => {
    localStorage.setItem(THEME_KEY, 'sepia')
    initTheme()
    expect(document.documentElement.dataset.theme).toBe('dark')
  })

  it('still switches when storage is off', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('denied')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('denied')
    })
    initTheme()
    setTheme('light')
    expect(document.documentElement.dataset.theme).toBe('light')
  })

  it('shares its key with the script that runs before the first paint', () => {
    const early = readFileSync(resolve(process.cwd(), 'public/theme.js'), 'utf8')
    expect(early).toContain(`'${THEME_KEY}'`)
    expect(early).toContain("'data-theme'")
  })
})
