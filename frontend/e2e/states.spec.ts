// The states a screen can be in besides "a roll in review": nothing yet, nothing reachable,
// nothing by that name, a roll waiting for analysis, a preview that fails. And the words on
// every screen, held to the design system's banned list.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import type { Page } from '@playwright/test'

import { REPO, startDemo } from './support/demo.ts'
import {
  DEMO_ROLL,
  apiRoll,
  errorBanners,
  expect,
  focusedShot,
  lines,
  openSheet,
  readingOrder,
  sheetUrl,
  signIn,
  signOut,
  test,
  tile,
} from './support/fixtures.ts'

test('before the first roll, the app says what will appear and how', async ({ page }) => {
  const empty = await startDemo({ roll: false })
  try {
    await signIn(page.context(), empty)
    await page.goto(empty.url)
    await expect(page.getByRole('main')).toContainText(
      'No rolls yet. Plug a card into the server and the roll appears here once the copy is verified.',
    )
    await expect(page.getByRole('navigation', { name: 'Rolls' })).toContainText('No rolls yet')
    await expect(errorBanners(page)).toHaveCount(0)
  } finally {
    await empty.stop()
  }
})

test('a dataset that is not set up says so and gives the command', async ({ page }) => {
  const bare = await startDemo({ init: false })
  try {
    await signIn(page.context(), bare)
    await page.goto(bare.url)
    const alert = page.getByRole('alert')
    await expect(alert).toContainText('The photos dataset isn’t set up.')
    await expect(alert.locator('code')).toHaveText('image-roll init')
  } finally {
    await bare.stop()
  }
})

test('a server that does not answer is said, and Retry rolls recovers', async ({ page, demo }) => {
  await page.route('**/api/**', (route) => route.abort())
  await page.goto(demo.url)
  const alert = page.getByRole('alert')
  await expect(alert).toContainText('The rolls didn’t load.')
  await expect(lines(alert)).toHaveText([
    'The rolls didn’t load.',
    'The server didn’t answer.',
    'Nothing on it has changed.',
    'Check that image-roll is running on the server.',
  ])

  await page.unroute('**/api/**')
  await alert.getByRole('button', { name: 'Retry rolls' }).click()
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))
  await expect(page.locator('[data-shot-id]').first()).toBeVisible()
})

test('a roll that does not load is said, and Retry roll recovers', async ({ page, demo }) => {
  await page.route(`**/api/rolls/${DEMO_ROLL}`, (route) => route.abort())
  await page.goto(sheetUrl(demo))
  const alert = page.getByRole('alert')
  await expect(alert).toContainText(`The roll ${DEMO_ROLL} didn’t load.`)

  await page.unroute(`**/api/rolls/${DEMO_ROLL}`)
  await alert.getByRole('button', { name: 'Retry roll' }).click()
  await expect(page.locator('[data-shot-id]').first()).toBeVisible()
  await expect(errorBanners(page)).toHaveCount(0)
})

test('the header keeps its place while the roll loads', async ({ page, demo }) => {
  let release = (): void => {}
  const held = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(`**/api/rolls/${DEMO_ROLL}`, async (route) => {
    await held
    await route.continue()
  })
  await page.goto(sheetUrl(demo))

  const header = page.getByRole('main').locator('header').first()
  await expect(header.getByRole('heading', { level: 1 })).toHaveText(DEMO_ROLL)
  // The counts come from the roll list until the roll itself has loaded.
  await expect(header.locator('[data-count="shots"] b')).toHaveText(/^\d+$/)
  await expect(page.getByRole('main')).toContainText('Loading…')
  const loading = await header.boundingBox()

  release()
  await expect(page.locator('[data-shot-id]').first()).toBeVisible()
  await expect(page.getByRole('button', { name: 'Approve roll' })).toBeVisible()
  expect((await header.boundingBox())?.height).toBe(loading?.height)
})

test('an unknown roll, an unknown shot and an unknown page each say what is missing', async ({
  page,
  demo,
}) => {
  await page.goto(`${demo.url}/rolls/2020-01-01_nothing_01`)
  await expect(page.getByRole('alert')).toContainText(
    'There is no roll named 2020-01-01_nothing_01.',
  )
  await expect(page.getByRole('alert').getByRole('link', { name: 'Show rolls' })).toBeVisible()

  await page.goto(`${sheetUrl(demo)}/shots/987654`)
  await expect(page.getByRole('alert')).toContainText(
    `There is no shot 987654 on the roll ${DEMO_ROLL}.`,
  )
  await page.getByRole('alert').getByRole('link', { name: 'Back to contact sheet' }).click()
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))

  await page.goto(`${sheetUrl(demo)}/shots/not-a-number`)
  await expect(page.getByRole('alert')).toContainText('There is no shot not-a-number')

  await page.goto(`${demo.url}/somewhere/else`)
  await expect(page.getByRole('alert')).toContainText('There is no page at /somewhere/else.')
})

test('a deep link to a shot opens it, and Esc goes to its sheet with it focused', async ({
  page,
  demo,
}) => {
  const shot = readingOrder(await apiRoll(demo))[6]!
  await page.goto(`${sheetUrl(demo)}/shots/${shot.id}`)
  await expect(page.getByRole('heading', { level: 1 })).toContainText(shot.name)
  await expect(page.getByRole('complementary', { name: 'About this shot' })).toContainText('Files')

  await page.keyboard.press('Escape')
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))
  await expect(tile(page, shot.id)).toBeFocused()
})

test('a roll waiting for analysis shows its shots, says so and can still be reviewed', async ({
  page,
  demo,
}) => {
  // The demo roll is always analysed, so this state is drawn from its own payload with the
  // analysis taken out: the shape the API gives for an `ingested` roll (docs/api.md §4.3).
  const roll = await apiRoll(demo)
  const shots = readingOrder(roll)
    .sort((a, b) => a.frame - b.frame)
    .map((shot) => ({ ...shot, analysis: null, thumb_url: null, preview_url: null }))
  await page.route(`**/api/rolls/${DEMO_ROLL}`, (route) =>
    route.fulfill({
      json: { roll: { ...roll.roll, state: 'ingested' }, groups: [], not_scored: shots },
    }),
  )
  await page.goto(sheetUrl(demo))

  await expect(page.getByRole('main')).toContainText(
    'This roll hasn’t been analysed yet. Scores and groups appear once it has.',
  )
  await expect(page.getByRole('main').locator('code')).toHaveText(
    `sudo image-roll-analyse ${DEMO_ROLL}`,
  )
  await expect(page.locator('[data-shot-id]')).toHaveCount(shots.length)
  const photo = shots.find((shot) => shot.shape !== 'video')!
  await expect(tile(page, photo.id)).toContainText('Not scored yet')
  await expect(page.getByRole('button', { name: 'Approve roll' })).toBeVisible()
})

test('a preview that fails to load says so on the shot, and Retry preview loads it', async ({
  page,
  demo,
}) => {
  const shot = readingOrder(await apiRoll(demo)).find((each) => each.thumb_url !== null)!
  const thumb = `**${shot.thumb_url!.split('?')[0]}*`
  await page.route(thumb, (route) => route.abort())
  await openSheet(page, demo)

  const card = tile(page, shot.id)
  await expect(card).toContainText('Preview didn’t load.')
  await expect(card).toContainText(shot.name) // the caption is unchanged

  await page.unroute(thumb)
  await card.getByRole('button', { name: 'Retry preview' }).click()
  await expect(card.locator('img')).toBeVisible()
  await expect(card).not.toContainText('Preview didn’t load.')
})

test('a failed upload is said on the sheet and in the roll list', async ({ page, demo }) => {
  const roll = await apiRoll(demo)
  const upload = {
    status: 'failed',
    reason: 'Immich refused the API key. Run: image-roll upload x --retry',
  }
  // Past review the counts say what the approval kept: here, every shot.
  const counts = { ...roll.roll.counts, kept: roll.roll.counts.shots, not_kept: 0 }
  const head = { ...roll.roll, state: 'approved', reviewable: false, upload, counts }
  await page.route(`**/api/rolls/${DEMO_ROLL}`, (route) =>
    route.fulfill({ json: { ...roll, roll: head } }),
  )
  await page.route('**/api/rolls', (route) => route.fulfill({ json: { rolls: [head] } }))
  await page.goto(sheetUrl(demo))

  const alert = page.getByRole('alert')
  await expect(alert).toContainText('The upload to Immich failed.')
  await expect(alert).toContainText(`The ${roll.roll.counts.shots} shots are safe in the outbox.`)
  await expect(alert).toContainText('Immich refused the API key.')
  await expect(page.getByRole('navigation', { name: 'Rolls' })).toContainText('Upload failed')
})

test('below 1000px the roll list is one press away', async ({ page, demo }) => {
  await page.setViewportSize({ width: 800, height: 700 })
  await openSheet(page, demo)
  await expect(page.getByRole('navigation', { name: 'Rolls' })).toBeHidden()

  await page.getByRole('link', { name: 'Rolls' }).click()
  await expect(page).toHaveURL(/\/rolls$/)
  await page
    .getByRole('main')
    .getByRole('link', { name: new RegExp(DEMO_ROLL) })
    .click()
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))

  await page.getByRole('button', { name: 'Commands' }).click()
  await expect(page.getByRole('dialog', { name: 'Commands', exact: true })).toBeVisible()
})

test('a phone has Keep shot, Open shot and Edit shot as buttons, acting on the tapped shot', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await page.setViewportSize({ width: 375, height: 760 })
  await openSheet(page, freshDemo)

  await tile(page, order[1]!.id).click()
  const bar = page.locator('[data-part="phone-bar"]')
  const second = ['Turn photo', 'Auto exposure']
  await expect(bar.getByRole('button')).toHaveText([
    'Keep shot',
    'Open shot',
    /^Edit shot/,
    ...second,
  ])
  await page.getByRole('button', { name: 'Keep shot' }).click()
  await expect(tile(page, order[1]!.id).locator('[data-part="state"]')).toHaveText('Kept')
  // Keep shot moves focus on, as P does. Back on the kept shot the first button clears the keep.
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(order[2]!.id))
  await tile(page, order[1]!.id).click()
  await expect(bar.getByRole('button')).toHaveText([
    'Clear keep',
    'Open shot',
    /^Edit shot/,
    ...second,
  ])
  await page.getByRole('button', { name: 'Clear keep' }).click()
  await expect(tile(page, order[1]!.id).locator('[data-part="state"]')).toHaveText('Undecided')
  await tile(page, order[1]!.id).click()
  await page.getByRole('button', { name: 'Keep shot' }).click()
  await expect(tile(page, order[1]!.id).locator('[data-part="state"]')).toHaveText('Kept')
  // The button follows the shot that has focus: Keep shot moved it to the next, undecided one.
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(order[2]!.id))
  await expect(bar.getByRole('button')).toHaveText([
    'Keep shot',
    'Open shot',
    /^Edit shot/,
    ...second,
  ])
  await tile(page, order[1]!.id).click()
  await expect(bar.getByRole('button')).toHaveText([
    'Clear keep',
    'Open shot',
    /^Edit shot/,
    ...second,
  ])
  const edit = page.getByRole('button', { name: /Edit shot/ })
  await expect(edit).toBeEnabled()
  // The buttons of a row share the bar's width equally, and none is cut. (a11y.spec.ts measures the
  // height their row gives a press.)
  const widths = await bar
    .locator('button')
    .evaluateAll((buttons) =>
      buttons.map((button) => [button.clientWidth, button.scrollWidth] as const),
    )
  expect(widths).toHaveLength(5)
  for (const row of [widths.slice(0, 3), widths.slice(3)]) {
    for (const [shown, needed] of row) {
      expect(Math.abs(shown - row[0]![0])).toBeLessThanOrEqual(1)
      expect(needed).toBeLessThanOrEqual(shown)
    }
  }

  await page.getByRole('button', { name: 'Open shot' }).click()
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}/shots/${order[1]!.id}$`))
  await page.getByRole('button', { name: 'Edit shot' }).click()
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}/shots/${order[1]!.id}/edit$`))
})

// F25: a page with no icon makes the browser ask for /favicon.ico, and the 404 is an error in
// the console, where a real error would be looked for.
test('a page load logs no console error, and the tab has its icon', async ({ page, demo }) => {
  const errors: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('response', (response) => {
    if (response.status() >= 400) errors.push(`${response.status()} ${response.url()}`)
  })

  await openSheet(page, demo)
  await page.keyboard.press('Enter')
  await expect(page.getByText('Files', { exact: true })).toBeVisible()
  await page.goto(`${demo.url}/rolls`)
  await expect(page.getByRole('main').getByRole('link')).toHaveCount(1)

  const icon = await page.locator('link[rel="icon"]').getAttribute('href')
  expect(icon).toBe('/favicon.svg')
  const answer = await page.request.get(`${demo.url}${icon}`)
  expect(answer.status()).toBe(200)
  expect(answer.headers()['content-type']).toContain('image/svg+xml')
  // What a browser asks for when a page names no icon is still not there: the page names one.
  expect(errors).toEqual([])
})

test('the login screen has the tab icon too, with no session', async ({ page, demo }) => {
  await signOut(page.context())
  await page.goto(demo.url)
  await expect(page.getByLabel('User name')).toBeVisible()
  await expect(page.locator('link[rel="icon"]')).toHaveAttribute('href', '/favicon.svg')
  expect((await page.request.get(`${demo.url}/favicon.svg`)).status()).toBe(200)
})

test.describe('the words on screen', () => {
  const checks = JSON.parse(
    readFileSync(join(REPO, 'brand', 'design-system', 'checks.json'), 'utf8'),
  ) as { forbidden_words: string[] }

  async function heldToTheVoice(page: Page, screen: string): Promise<void> {
    // The roll's name and file names are data, so the check reads the page without them.
    const text = (await page.locator('body').innerText()).toLowerCase()
    for (const word of checks.forbidden_words) {
      expect(text, `${screen} says "${word}"`).not.toMatch(new RegExp(`\\b${word}\\b`))
    }
    expect(text, `${screen} has an exclamation mark`).not.toContain('!')
  }

  test('no screen says a banned word or shouts', async ({ page, freshDemo }) => {
    await openSheet(page, freshDemo)
    await page.keyboard.press('p')
    await heldToTheVoice(page, 'the contact sheet')

    await page.keyboard.press('Control+k')
    await expect(page.getByRole('dialog')).toBeVisible()
    await heldToTheVoice(page, 'the command palette')
    await page.keyboard.press('Escape')

    await page.keyboard.press('Enter')
    await expect(page.getByText('Files', { exact: true })).toBeVisible()
    await heldToTheVoice(page, 'the shot detail view')
    await page.keyboard.press('Escape')

    await page.getByRole('button', { name: 'Approve roll' }).click()
    await heldToTheVoice(page, 'the second step of Approve roll')
    await page.getByRole('button', { name: /^Approve \d+ shots?$/ }).click()
    await expect(page.locator('[data-part="approve-result"]')).toBeVisible()
    await heldToTheVoice(page, 'the approved roll')
  })
})
