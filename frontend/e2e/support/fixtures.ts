/**
 * What every end-to-end test starts from: a real API with a demo roll.
 *
 * `demo` is one server per worker, for tests that only look. `freshDemo` is a new dataset and a
 * new server for one test, for tests that decide, undo or approve, so no test depends on what
 * another left behind. Each dataset is its own copy of the one the run built (demo.ts).
 *
 * Every server asks for the demo login. `startDemo` logs in once through the API, and both
 * fixtures put that session's cookie into the test's browser, so a test opens the app logged
 * in without typing into the form. A test of the login screen starts with `signOut`.
 */
import {
  test as base,
  type BrowserContext,
  expect,
  type Locator,
  type Page,
} from '@playwright/test'

import { DEMO_ROLL, type Demo, SESSION_COOKIE, startDemo } from './demo.ts'

export { DEMO_ROLL, expect }

/**
 * Gives a browser the session `startDemo` logged in with. Cookies ignore the port, so the
 * browser holds one session at a time: sign in again before going to another demo.
 */
export async function signIn(context: BrowserContext, demo: Demo): Promise<void> {
  if (demo.session === null) return
  await context.addCookies([
    {
      name: SESSION_COOKIE,
      value: demo.session,
      domain: '127.0.0.1',
      path: '/api',
      httpOnly: true,
      sameSite: 'Lax',
    },
  ])
}

/** Takes the session away from a browser, as when it has run out. The server keeps it. */
export const signOut = (context: BrowserContext): Promise<void> =>
  context.clearCookies({ name: SESSION_COOKIE })

export const test = base.extend<{ demo: Demo; freshDemo: Demo }, { workerDemo: Demo }>({
  workerDemo: [
    async ({}, use) => {
      const demo = await startDemo()
      await use(demo)
      await demo.stop()
    },
    { scope: 'worker', timeout: 60_000 },
  ],
  demo: async ({ workerDemo, context }, use) => {
    await signIn(context, workerDemo)
    await use(workerDemo)
  },
  freshDemo: [
    async ({ context }, use) => {
      const demo = await startDemo()
      await signIn(context, demo)
      await use(demo)
      await demo.stop()
    },
    { timeout: 60_000 },
  ],
})

export const sheetUrl = (demo: Demo): string => `${demo.url}/rolls/${DEMO_ROLL}`

/** Opens the demo roll's contact sheet and waits until its shots are drawn. */
export async function openSheet(page: Page, demo: Demo): Promise<void> {
  await signIn(page.context(), demo)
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

/**
 * The lines of a message with several facts, in reading order: its heading, each fact of its
 * list (or its one fact), and what to do (foundations.md "Lists"). Check them with
 * `toHaveText([...])`, one string per line.
 */
export const lines = (block: Locator): Locator =>
  block.locator(
    '[data-part="heading"], [data-part="facts"] > li, [data-part="fact"], [data-part="closing"]',
  )

export const tile = (page: Page, id: number) => page.locator(`[data-shot-id="${id}"]`)

/** The roll as the API has it now. */
export interface ApiShot {
  id: number
  name: string
  frame: number
  shape: string
  decision: 'keep' | 'undecided'
  /** A kept shot's stars, 1 to 5, or null. */
  rating: number | null
  outcome: null | 'kept' | 'not_kept' | 'set_aside' | 'deleted'
  duration_seconds: number | null
  resolution: null | { width: number; height: number }
  thumb_url: string | null
  analysis: null | {
    score: number | null
    rank: number | null
    reasons: string[]
    suggestion: 'pick' | 'skip' | 'none'
    suggestion_reason: string | null
  }
}
export interface ApiRoll {
  roll: {
    name: string
    state: string
    reviewable: boolean
    undoable: number
    counts: Record<'shots' | 'kept' | 'not_kept' | 'deleted' | 'videos', number>
    upload: { status: string; reason: string | null }
    closed: boolean
    retention_days: number
    set_aside: null | {
      path: string
      files: number
      shots: number
      set_aside_at: string
      delete_after: string
    }
    /** Null until the upload is recorded (docs/api.md §4.2.2). */
    not_in_immich: null | {
      count: number
      files: { path: string; library_path: string | null; reason: string }[]
    }
  }
  groups: {
    id: number
    position: number
    kind: string
    /** The suggested pick, or null when the group has none. */
    pick_shot_id: number | null
    shots: ApiShot[]
  }[]
  not_scored: ApiShot[]
}

export async function apiRoll(demo: Demo): Promise<ApiRoll> {
  const answer = await demo.fetch(`/api/rolls/${DEMO_ROLL}`)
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
