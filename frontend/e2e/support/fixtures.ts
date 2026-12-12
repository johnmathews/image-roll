/**
 * What every end-to-end test starts from: a real API with a demo roll.
 *
 * `demo` is one server per worker, for tests that only look. `freshDemo` is a new dataset and a
 * new server for one test, for tests that decide, undo or approve, so no test depends on what
 * another left behind. Each dataset is its own copy of the one the run built (demo.ts).
 */
import { test as base, expect, type Page } from '@playwright/test'

import { DEMO_ROLL, type Demo, startDemo } from './demo.ts'

export { DEMO_ROLL, expect }

export const test = base.extend<{ freshDemo: Demo }, { demo: Demo }>({
  demo: [
    async ({}, use) => {
      const demo = await startDemo()
      await use(demo)
      await demo.stop()
    },
    { scope: 'worker', timeout: 60_000 },
  ],
  freshDemo: [
    async ({}, use) => {
      const demo = await startDemo()
      await use(demo)
      await demo.stop()
    },
    { timeout: 60_000 },
  ],
})

export const sheetUrl = (demo: Demo): string => `${demo.url}/rolls/${DEMO_ROLL}`

/** Opens the demo roll's contact sheet and waits until its shots are drawn. */
export async function openSheet(page: Page, demo: Demo): Promise<void> {
  await page.goto(sheetUrl(demo))
  await expect(page.locator('[data-shot-id]').first()).toBeVisible()
  await settled(page)
}

/** Waits for fonts and for every animation and transition to finish, so a check sees the final page. */
export async function settled(page: Page): Promise<void> {
  await page.evaluate(async () => {
    await document.fonts.ready
    await Promise.all(
      document.getAnimations().map((animation) => animation.finished.catch(() => null)),
    )
  })
}

/** The shot that has focus on the sheet, by the id the API gives it. */
export const focusedShot = (page: Page) => page.locator('[data-shot-id][aria-current="true"]')

export async function focusedId(page: Page): Promise<number> {
  return Number(await focusedShot(page).getAttribute('data-shot-id'))
}

/**
 * The error banners on screen. Asking for every `alert` would also count the undo toast,
 * whose text the toast library repeats in a hidden `alert` for screen readers.
 */
export const errorBanners = (page: Page) => page.locator('[data-part="error"]')

export const tile = (page: Page, id: number) => page.locator(`[data-shot-id="${id}"]`)

/** The roll as the API has it now. */
export interface ApiShot {
  id: number
  name: string
  frame: number
  shape: string
  decision: 'keep' | 'reject' | 'undecided'
  duration_seconds: number | null
  thumb_url: string | null
  analysis: null | {
    score: number | null
    rank: number | null
    reasons: string[]
    suggestion: 'pick' | 'reject' | 'none'
    suggestion_reason: string | null
  }
}
export interface ApiRoll {
  roll: {
    name: string
    state: string
    reviewable: boolean
    undoable: number
    counts: Record<'shots' | 'kept' | 'rejected' | 'undecided' | 'videos', number>
    upload: { status: string; reason: string | null }
  }
  groups: { id: number; position: number; kind: string; shots: ApiShot[] }[]
  not_scored: ApiShot[]
}

export async function apiRoll(demo: Demo): Promise<ApiRoll> {
  const answer = await fetch(`${demo.url}/api/rolls/${DEMO_ROLL}`)
  if (!answer.ok) throw new Error(`GET the demo roll answered ${answer.status}`)
  return (await answer.json()) as ApiRoll
}

/** Every shot in the order J walks them: the groups, then the photos left out, then the videos. */
export function readingOrder(roll: ApiRoll): ApiShot[] {
  const left = roll.not_scored
  return [
    ...roll.groups.flatMap((group) => group.shots),
    ...left.filter((shot) => shot.shape !== 'video'),
    ...left.filter((shot) => shot.shape === 'video'),
  ]
}

export const shotOf = (roll: ApiRoll, id: number): ApiShot => {
  const found = readingOrder(roll).find((shot) => shot.id === id)
  if (!found) throw new Error(`the demo roll has no shot ${id}`)
  return found
}

/** True while the page's focus is on something: it is never left on the body. */
export const hasFocus = (page: Page): Promise<boolean> =>
  page.evaluate(() => document.activeElement !== null && document.activeElement !== document.body)
