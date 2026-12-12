/**
 * The theme: dark by default, light on request, remembered on this device.
 *
 * `data-theme` on <html> is always set, so the tokens, Tailwind's `dark:` variant and the
 * accessibility test's theme switch all follow one attribute. public/theme.js applies the
 * remembered theme before the first paint.
 */
import { readonly, ref } from 'vue'

export type Theme = 'dark' | 'light'

export const THEME_KEY = 'image-roll-theme'
export const DEFAULT_THEME: Theme = 'dark'

const isTheme = (value: unknown): value is Theme => value === 'dark' || value === 'light'

function remembered(): Theme | null {
  try {
    const value = localStorage.getItem(THEME_KEY)
    return isTheme(value) ? value : null
  } catch {
    return null // storage is off
  }
}

const theme = ref<Theme>(DEFAULT_THEME)

function apply(next: Theme): void {
  theme.value = next
  document.documentElement.dataset.theme = next
}

/** Reads the remembered theme and sets it on the page. Called once, before the app mounts. */
export function initTheme(): void {
  apply(remembered() ?? DEFAULT_THEME)
}

export function setTheme(next: Theme): void {
  apply(next)
  try {
    localStorage.setItem(THEME_KEY, next)
  } catch {
    // Storage is off: the theme holds until the page is closed.
  }
}

export function useTheme() {
  return {
    theme: readonly(theme),
    /** The theme a switch would lead to. */
    other: (): Theme => (theme.value === 'dark' ? 'light' : 'dark'),
    toggle: (): void => setTheme(theme.value === 'dark' ? 'light' : 'dark'),
  }
}
