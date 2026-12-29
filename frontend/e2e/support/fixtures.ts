/**
 * What every end-to-end test starts from: a real API with a demo roll.
 *
 * `demo` is one server per worker, for tests that only look. `freshDemo` is a new dataset and a
 * new server for one test, for tests that decide, undo or approve, so no test depends on what
 * another left behind. Each dataset is its own copy of the one the run built (demo.ts). A test
 * on `demo` that sends a decision, an undo, an approval or a preset's look fails: undoing it
 * does not help,
 * because the test can end before the undo is sent, and the next test then finds a kept shot.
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
  type Request,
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

/**
 * Makes a route a test adds to a loaded page work from its first request. Chromium applies the
 * first route of a page a few milliseconds after `page.route` returns, and a request sent in
 * between goes past it: a decision meant to fail is saved. With a route from before the page
 * loads, which matches nothing, later ones apply at once.
 */
const interceptFromTheStart = (context: BrowserContext): Promise<unknown> =>
  context.route('http://no-such-host.invalid/**', (route) => route.abort())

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
    await interceptFromTheStart(context)
    // Counted when it is sent, so one still on its way when the test ends counts too. One the
    // test itself stopped never reached the server.
    const changes = new Map<Request, string>()
    // Every L leaves a shot behind, and marks it viewed. Those marks are answered here and never
    // reach the server, so the next test finds the roll as it was.
    await context.route('**/api/rolls/*/viewed', (route) => route.fulfill({ json: { counts: {} } }))
    context.on('request', (request) => {
      const { pathname } = new URL(request.url())
      if (pathname.endsWith('/viewed')) return
      if (request.method() !== 'GET' && /^\/api\/(shots|rolls|presets)\//.test(pathname)) {
        changes.set(request, `${request.method()} ${pathname}`)
      }
    })
    context.on('requestfailed', (request) => changes.delete(request))
    await use(workerDemo)
    expect(
      [...changes.values()],
      'changes to the demo roll other tests share: use freshDemo',
    ).toEqual([])
  },
  freshDemo: [
    async ({ context }, use) => {
      const demo = await startDemo()
      await signIn(context, demo)
      await interceptFromTheStart(context)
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

/** A day as the app writes it, in the browser's own zone (playwright.config.ts sets it). */
export function day(iso: string): string {
  const parts = (at: Date): string[] =>
    new Intl.DateTimeFormat('en-US', {
      timeZone: 'Europe/Amsterdam',
      year: 'numeric',
      month: 'short',
      day: 'numeric',
    })
      .format(at)
      .split(/,? /)
  const [month, date, year] = parts(new Date(iso))
  const thisYear = parts(new Date())[2]
  return year === thisYear ? `${date} ${month}` : `${date} ${month} ${year}`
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

/** The second row of a phone's bar, wherever a shot can be edited (docs/frontend.md §5.1). */
export const PHONE_EDITS: readonly string[] = ['Turn photo', 'Auto exposure']

/** The roll as the API has it now. */
export interface ApiShot {
  id: number
  name: string
  frame: number
  shape: string
  decision: 'keep' | 'undecided'
  /** True once the reviewer moved on from the shot, or decided on it (docs/api.md §4.27). */
  viewed: boolean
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
    counts: Record<'shots' | 'kept' | 'not_kept' | 'not_viewed' | 'deleted' | 'videos', number>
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

/** The word for a shot of a roll in review, as the API has it. A video reads like a photo. */
export const stateWord = (shot: ApiShot): string =>
  shot.decision === 'keep' ? 'Kept' : shot.viewed ? 'Rejected' : 'Not viewed'

/** The words the header counts a roll in review with, after "shots" and before "videos". */
export async function expectCounts(
  page: Page,
  { kept, rejected, notViewed }: { kept: number; rejected: number; notViewed: number },
): Promise<void> {
  const count = (name: string) => page.locator(`[data-count="${name}"]`)
  await expect(count('kept')).toHaveText(`${kept}kept`)
  await expect(count('rejected')).toHaveText(`${rejected}rejected`)
  await expect(count('not-viewed')).toHaveText(`${notViewed}not viewed`)
}

/**
 * The counts of the header, once they are the server's. A mark is on the screen at once and goes out
 * about a second later, so the two agree after a moment.
 */
export async function countsAsServed(
  page: Page,
  demo: Demo,
): Promise<{ kept: number; rejected: number; notViewed: number }> {
  let counts = { kept: 0, rejected: 0, notViewed: 0 }
  await expect(async () => {
    const { kept, not_kept, not_viewed } = (await apiRoll(demo)).roll.counts
    counts = { kept, rejected: not_kept - not_viewed, notViewed: not_viewed }
    for (const [name, count] of [
      ['kept', counts.kept],
      ['rejected', counts.rejected],
      ['not-viewed', counts.notViewed],
    ] as const) {
      expect(await page.locator(`[data-count="${name}"] b`).textContent()).toBe(String(count))
    }
  }).toPass({ timeout: 5000 })
  return counts
}

/** The shots with a red cross on the sheet, by id. */
export const crossed = (page: Page): Promise<number[]> =>
  page
    .locator('[data-shot-id]:has(svg.pencil[data-state="reject"])')
    .evaluateAll((tiles) => tiles.map((each) => Number(each.getAttribute('data-shot-id'))))

/** The shots that should have one while the roll is in review, by id. */
export const rejected = (roll: ApiRoll): number[] =>
  readingOrder(roll)
    .filter((shot) => shot.decision !== 'keep' && shot.viewed)
    .map((shot) => shot.id)

/** True while the page's focus is on something: it is never left on the body. */
export const hasFocus = (page: Page): Promise<boolean> =>
  page.evaluate(() => document.activeElement !== null && document.activeElement !== document.body)

/** Waits until both versions on the Presets page are drawn, so a check sees the final page. */
export const picturesArrived = (page: Page): Promise<unknown> =>
  page.waitForFunction(() => {
    const versions = [...document.querySelectorAll<HTMLImageElement>('[data-version]')]
    return versions.length === 2 && versions.every((each) => each.complete && each.naturalWidth > 0)
  })

/**
 * The title of the Presets page on a photo with a preset, whatever the two verdicts are:
 * "Faded green Fails 1 badly DSCF4103 Fails badly".
 */
export const showing = (preset: string, photo: string): RegExp =>
  new RegExp(`^${preset}\\s.*\\s${photo}\\s`)
