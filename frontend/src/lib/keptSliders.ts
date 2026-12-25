/**
 * Sliders that are not saved yet, kept for a reload of the page (docs/frontend.md §16.1). They
 * are in the tab's own storage, one entry per preset, and never in another tab. A browser that
 * keeps nothing loses them in a reload, and nothing else changes.
 */
import type { PresetSliders } from '@/api/types'
import { SLIDER_NAMES, SLIDER_RANGE } from '@/lib/tone'

/** Sliders as they stand, and the saved ones they started from. */
export interface Kept {
  sliders: PresetSliders
  from: PresetSliders
}

const KEY = 'image-roll-sliders:'

const isSliders = (value: unknown): value is PresetSliders =>
  typeof value === 'object' &&
  value !== null &&
  SLIDER_NAMES.every((name) => {
    const at = (value as Record<string, unknown>)[name]
    return Number.isInteger(at) && Math.abs(at as number) <= SLIDER_RANGE.max
  })

export function keep(id: string, { sliders, from }: Kept): void {
  try {
    sessionStorage.setItem(KEY + id, JSON.stringify({ sliders, from }))
  } catch {
    // Full, or turned off. An older draft must not come back in place of this one.
    drop(id)
  }
}

/** What was kept for a preset, or null: also when it is nothing this app wrote. */
export function kept(id: string): Kept | null {
  try {
    const found = JSON.parse(sessionStorage.getItem(KEY + id) ?? 'null') as Partial<Kept> | null
    return isSliders(found?.sliders) && isSliders(found.from)
      ? { sliders: found.sliders, from: found.from }
      : null
  } catch {
    return null
  }
}

export function drop(id: string): void {
  try {
    sessionStorage.removeItem(KEY + id)
  } catch {
    // Nothing was kept either.
  }
}

export function dropAll(): void {
  try {
    for (const key of Object.keys(sessionStorage)) {
      if (key.startsWith(KEY)) sessionStorage.removeItem(key)
    }
  } catch {
    // Nothing was kept either.
  }
}
