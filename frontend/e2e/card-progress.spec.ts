// W29: the card copy's band, against a real server whose progress records the demo writes
// (`image-roll demo-card`, docs/api.md §2.1). Each test has its own dataset and server.
import type { Page } from '@playwright/test'

import { type Demo, imageRoll } from './support/demo.ts'
import { DEMO_ROLL, errorBanners, expect, sheetUrl, signIn, test } from './support/fixtures.ts'

/** Writes one state of the demo card into the demo's dataset, once. */
const card = (demo: Demo, state: string): Promise<string> =>
  imageRoll(demo.root, ['demo-card', state, '--once'])

const band = (page: Page) => page.locator('#card-progress')
const part = (page: Page, name: string) => band(page).locator(`[data-part="${name}"]`)

async function open(page: Page, demo: Demo, path = `/rolls/${DEMO_ROLL}`): Promise<void> {
  await signIn(page.context(), demo)
  await page.goto(`${demo.url}${path}`)
}

test('a running copy shows at the top of the sheet, the roll list and the shot detail', async ({
  page,
  freshDemo,
}) => {
  await card(freshDemo, 'copying')
  await open(page, freshDemo)
  await expect(band(page)).toHaveAttribute('data-state', 'copying')
  await expect(part(page, 'card-step')).toHaveText('Copying the card')
  await expect(part(page, 'card-left')).toHaveText(/^The card can be removed in about 2\d minutes$/)
  await expect(part(page, 'card-figures')).toHaveText('81 of 1,844 files · 4.8 of 109 GB · 85 MB/s')
  await expect(band(page).getByRole('progressbar', { name: 'Card copy' })).toHaveAttribute(
    'aria-valuenow',
    '4',
  )
  await expect(page.locator('[data-part="card-status"]')).toHaveText('Copying the card')

  // At the top of the main column, above the sheet's header.
  const top = (await band(page).boundingBox())!
  const header = (await page.locator('main header').first().boundingBox())!
  expect(top.y + top.height).toBeLessThanOrEqual(header.y + 1)

  await page.goto(`${freshDemo.url}/rolls`)
  await expect(part(page, 'card-step')).toHaveText('Copying the card')
  await page.goto(sheetUrl(freshDemo))
  await page.locator('[data-shot-id][aria-current="true"]').click()
  await expect(page.getByRole('button', { name: 'Back to contact sheet' })).toBeVisible()
  await expect(part(page, 'card-step')).toHaveText('Copying the card')
})

test('on a phone the time left takes a line of its own', async ({ page, freshDemo }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await card(freshDemo, 'copying')
  await open(page, freshDemo)
  const step = (await part(page, 'card-step').boundingBox())!
  const left = (await part(page, 'card-left').boundingBox())!
  expect(left.y).toBeGreaterThan(step.y + step.height - 1)
  expect(Math.abs(left.x - step.x)).toBeLessThan(2)
})

test('the card can be removed while the analysis runs, and the roll list gives its figures', async ({
  page,
  freshDemo,
}) => {
  await card(freshDemo, 'removable')
  await open(page, freshDemo)
  await expect(band(page)).toHaveAttribute('data-state', 'analysing')
  await expect(band(page)).toContainText(
    'The card can be removed. Don’t format it until the roll is in Immich.',
  )
  await expect(part(page, 'card-figures')).toHaveText(`Analysing 412 of 936 shots of ${DEMO_ROLL}`)
  await expect(part(page, 'card-left')).toHaveText(/^About \d minutes left$/)
  await expect(page.locator('aside nav').getByRole('link', { name: DEMO_ROLL })).toContainText(
    'Analysing 412 of 936 shots',
  )
})

test('a ready roll opens from the band, and the band goes', async ({ page, freshDemo }) => {
  await card(freshDemo, 'ready')
  await open(page, freshDemo, '/rolls')
  await expect(band(page)).toHaveAttribute('data-state', 'ready')
  await expect(part(page, 'card-step')).toHaveText(`${DEMO_ROLL} is ready for review.`)
  await expect(band(page).locator('[data-part="facts"] > li').first()).toHaveText(
    'It holds 43 shots.',
  )
  await band(page).getByRole('button', { name: 'Open roll' }).click()
  await expect(page).toHaveURL(sheetUrl(freshDemo))
  await expect(page.locator('[data-shot-id]').first()).toBeVisible()
  await expect(band(page)).toHaveCount(0)
  await page.reload()
  await expect(page.locator('[data-shot-id]').first()).toBeVisible()
  await expect(band(page)).toHaveCount(0)
})

test('a stalled copy says so, keeps its figures and gives the command to see why', async ({
  page,
  freshDemo,
}) => {
  await card(freshDemo, 'stalled')
  await open(page, freshDemo)
  await expect(band(page)).toHaveAttribute('data-stalled', 'true')
  await expect(part(page, 'card-left')).toHaveText('No progress for 3 minutes')
  await expect(part(page, 'card-figures')).toHaveText('1,203 of 1,844 files · 71.1 of 109 GB')
  await expect(part(page, 'card-stalled').locator('[data-part="facts"] > li')).toHaveText([
    'The card reader may have stopped answering.',
    'Nothing on the card changed.',
  ])
  await expect(part(page, 'card-stalled').locator('[data-part="closing"] code')).toHaveText(
    "journalctl -u 'image-roll-ingest@*' -n 20",
  )
})

test('a failed copy is the usual error panel, and Dismiss message takes it away', async ({
  page,
  freshDemo,
}) => {
  await card(freshDemo, 'failed')
  await open(page, freshDemo)
  const panel = band(page).locator('[data-part="error"]')
  await expect(panel).toHaveAttribute('role', 'alert')
  await expect(panel).toContainText('The card wasn’t copied.')
  await expect(panel).toContainText('Nothing on the card changed.')
  await expect(panel).toContainText('Input/output error')
  await expect(panel).toContainText('then run the ingest again')
  await expect(errorBanners(page)).toHaveCount(1)
  await panel.getByRole('button', { name: 'Dismiss message' }).click()
  await expect(band(page)).toHaveCount(0)
  await expect(errorBanners(page)).toHaveCount(0)
})

test('with no card copy there is no band, and a new state shows at the next poll', async ({
  page,
  freshDemo,
}) => {
  test.setTimeout(60_000)
  await open(page, freshDemo)
  await expect(page.locator('[data-shot-id]').first()).toBeVisible()
  await expect(band(page)).toHaveCount(0)
  await expect(page.locator('[data-part="card-status"]')).toHaveText('')

  // A run under way: polled every 3 seconds. The idle pace is 15.
  await card(freshDemo, 'copying')
  await expect(band(page)).toHaveAttribute('data-state', 'copying', { timeout: 17_000 })
  await card(freshDemo, 'ready')
  await expect(band(page)).toHaveAttribute('data-state', 'ready', { timeout: 5_000 })
  await card(freshDemo, 'clear')
  await expect(band(page)).toHaveCount(0, { timeout: 17_000 })
})
