// W31: how many kept photos are ready to edit, in the sheet's header (docs/frontend.md §12.2), from
// option A of brand/design-system/mockups/261226-ready-to-edit/. `image-roll demo-raws --kept`
// prepares the demo's kept photos as the render queue would. A disk without room and a server in
// its quiet hours can't be had on every machine, so those two answers are made up.
import type { Locator, Page } from '@playwright/test'

import { violations } from './support/axe.ts'
import { type Demo, imageRoll } from './support/demo.ts'
import {
  DEMO_ROLL,
  apiRoll,
  expect,
  focusedId,
  openSheet,
  readingOrder,
  settled,
  test,
} from './support/fixtures.ts'
import { approve, decide } from './support/pipeline.ts'

const READY = `**/api/rolls/${DEMO_ROLL}/ready-to-edit`
const count = (page: Page): Locator => page.locator('#ready-to-edit')
const prepare = (demo: Demo, how: string): Promise<string> =>
  imageRoll(demo.root, ['demo-raws', how, '--kept'])

const isPair = (shot: { shape: string }): boolean => shot.shape === 'raw+rendered'

test('the count follows the keeps and the server, and goes when all are ready', async ({
  page,
  freshDemo,
}) => {
  const [first, ...others] = readingOrder(await apiRoll(freshDemo))
    .filter(isPair)
    .slice(0, 3)
  await decide(
    freshDemo,
    others.map((shot) => shot.id),
    'keep',
  )
  await prepare(freshDemo, 'ready')
  await openSheet(page, freshDemo)
  await expect(page.locator('[data-count="kept"] b')).toHaveText('2')
  await expect(count(page)).toHaveCount(0)

  // By keyboard. The count comes by itself, and focus stays where the keep took it.
  expect(await focusedId(page)).toBe(first!.id)
  await page.keyboard.press('p')
  await expect(page.locator('[data-count="kept"] b')).toHaveText('3')
  const focused = await focusedId(page)
  const scrolled = await page.evaluate(() => window.scrollY)
  await expect(count(page)).toHaveText('2of 3 ready to edit')
  expect(await focusedId(page)).toBe(focused)
  expect(await page.evaluate(() => window.scrollY)).toBe(scrolled)

  await prepare(freshDemo, 'failed')
  await page.reload()
  await expect(count(page)).toHaveText('2of 3 ready to edit, 1 couldn’t be prepared')

  // Undo: every kept photo is ready again.
  await page.keyboard.press('z')
  await expect(page.locator('[data-count="kept"] b')).toHaveText('2')
  await expect(count(page)).toHaveCount(0)
})

test('a roll with no kept RAW file shows no count, and a failed question no error', async ({
  page,
  freshDemo,
}) => {
  const answered = page.waitForResponse(READY)
  await openSheet(page, freshDemo)
  expect(await (await answered).json()).toBeNull()
  await expect(count(page)).toHaveCount(0)

  const pair = readingOrder(await apiRoll(freshDemo)).find(isPair)!
  await decide(freshDemo, [pair.id], 'keep')
  await page.route(READY, (route) =>
    route.fulfill({
      status: 503,
      json: { error: { code: 'dataset_not_ready', message: 'No disk.', hint: '' } },
    }),
  )
  const failed = page.waitForResponse(READY)
  await page.reload()
  await failed
  await expect(page.locator('[data-count="kept"] b')).toHaveText('1')
  await expect(count(page)).toHaveCount(0)
  await expect(page.locator('[data-part="error"]')).toHaveCount(0)
})

// Not years away: a timer holds no more than 24 days.
const QUIET = `${new Date(Date.now() + 24 * 3_600_000).toISOString().slice(0, 10)}T09:00:00+01:00`

test('in the quiet hours a keep takes the count away until the server has a new one', async ({
  page,
  freshDemo,
}) => {
  const its = { ready: 1, of: 2, given_up: 0, held_up_by: null, waits_until: QUIET }
  await page.route(READY, (route) => route.fulfill({ json: its }))
  await openSheet(page, freshDemo)
  await expect(count(page)).toHaveText('1of 2 ready to edit, more from 09:00')
  await page.keyboard.press('p')
  await expect(page.locator('[data-count="kept"] b')).toHaveText('1')
  await expect(count(page)).toHaveCount(0)
})

// John's yes of 2026-12-26: a phone keeps a line for the count while the roll is in review.
// At 600 px the count would fit beside the others, and at 200% the spaces grow and the type doesn't.
for (const [width, root] of [
  [375, 100],
  [375, 200],
  [600, 100],
  [1024, 100],
] as const) {
  test(`at ${width} px and a root font of ${root}% the photos keep their place as the count comes and goes`, async ({
    page,
    demo,
  }) => {
    let its: object | null = null
    await page.route(READY, (route) => route.fulfill({ json: its }))
    await page.setViewportSize({ width, height: 812 })
    await openSheet(page, demo)
    await page.addStyleTag({ content: `html { font-size: ${root}% }` })
    await settled(page)
    const place = async (): Promise<number> =>
      (await page.locator('[data-shot-id]').first().boundingBox())!.y
    const says = async (answer: object | null, words: string | null): Promise<void> => {
      its = answer
      // The reader comes back to the tab, so the page asks again.
      await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
      if (words === null) await expect(count(page)).toHaveCount(0)
      else await expect(count(page)).toHaveText(words)
    }
    const without = await place()
    const awake = { ready: 12, of: 17, given_up: 0, held_up_by: null, waits_until: null }
    await says(awake, '12of 17 ready to edit')
    expect(await place(), 'the count came').toBe(without)
    await says(null, null)
    expect(await place(), 'the count went').toBe(without)
    await says({ ...awake, waits_until: QUIET }, '12of 17 ready to edit, more from 09:00')
    expect(await place(), 'with the quiet hours').toBe(without)
  })
}

test('the line kept on a phone is nothing to a screen reader, and goes with the review', async ({
  page,
  freshDemo,
}) => {
  await page.setViewportSize({ width: 375, height: 812 })
  await page.route(READY, (route) => route.fulfill({ json: null }))
  const counts = page.locator('[data-part="counts"]')
  const freeLine = page.locator('[data-part="free-line"]')
  await openSheet(page, freshDemo)
  expect((await freeLine.boundingBox())!.height).toBeGreaterThan(16)
  // Five counts and no sixth item, empty or not.
  const {
    shots,
    kept: keeps,
    not_kept: rest,
    not_viewed: unseen,
    videos,
  } = (await apiRoll(freshDemo)).roll.counts
  expect(await counts.locator('..').ariaSnapshot()).toBe(
    [
      '- list:',
      `  - listitem: ${shots} shots`,
      `  - listitem: ${keeps} kept`,
      `  - listitem: ${rest - unseen} rejected`,
      `  - listitem: ${unseen} not viewed`,
      `  - listitem: ${videos} videos`,
    ].join('\n'),
  )

  await decide(freshDemo, [readingOrder(await apiRoll(freshDemo))[0]!.id], 'keep')
  await approve(freshDemo)
  await openSheet(page, freshDemo)
  await expect(page.locator('[data-count="rejected"]')).toContainText('rejected')
  await expect(freeLine).toHaveCount(0)
})

const SAYS = [
  [{ held_up_by: null, waits_until: null }, ''],
  [{ held_up_by: null, waits_until: QUIET }, ', more from 09:00'],
  [{ held_up_by: 'no_room', waits_until: null }, ', no room on the server for more'],
  [{ held_up_by: 'not_started', waits_until: null }, ', the server hasn’t started on the rest'],
  [
    { held_up_by: 'program', waits_until: QUIET, given_up: 1 },
    ', a program on the server is missing or wrong, 1 couldn’t be prepared',
  ],
] as const
test('each reason fits the header at 1280 and 375 px, and axe finds nothing', async ({
  page,
  demo,
}) => {
  let its: object = {}
  await page.route(READY, (route) =>
    route.fulfill({ json: { ready: 12, of: 17, given_up: 0, ...its } }),
  )
  for (const [answer, words] of SAYS) {
    its = answer
    await page.setViewportSize({ width: 1280, height: 800 })
    await openSheet(page, demo)
    await expect(count(page)).toHaveText(`12of 17 ready to edit${words}`)
    // The counts wrap in their own room: the button stands at the right whatever they say.
    const button = await page.getByRole('button', { name: 'Approve roll' }).boundingBox()
    const title = await page.getByRole('heading', { level: 1 }).boundingBox()
    expect(button!.x + button!.width, words).toBeGreaterThan(1200)
    expect(button!.y, words).toBeLessThan(title!.y + title!.height)
    await page.setViewportSize({ width: 375, height: 812 })
    await settled(page)
    const over = await page.evaluate(() => {
      const screen = document.documentElement
      const box = document.querySelector('#ready-to-edit')!.getBoundingClientRect()
      return Math.max(screen.scrollWidth, box.right) - screen.clientWidth
    })
    expect(over, words).toBeLessThanOrEqual(0)
    await expect(page.getByRole('button', { name: 'Approve roll' })).toBeInViewport({ ratio: 1 })
  }
  for (const theme of ['light', 'dark']) {
    await page.evaluate((to) => document.documentElement.setAttribute('data-theme', to), theme)
    await settled(page)
    expect(await violations(page), theme).toEqual([])
  }
})
