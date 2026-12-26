// W30: what becomes of the kept shots' edits, before and after the approval (docs/frontend.md §12.1),
// from option A of brand/design-system/mockups/261226-finished-photos/. `image-roll demo-finished`
// brings the demo roll to each state with a real approval, upload and close: only the photo that a
// real server would make is made up. A server in its quiet hours says so of a photo that waits, so a
// test that sees one wait takes both sentences.
import type { ChildProcess } from 'node:child_process'

import type { Locator, Page } from '@playwright/test'

import { violations } from './support/axe.ts'
import { type Demo, imageRoll, startImageRoll } from './support/demo.ts'
import {
  test as base,
  DEMO_ROLL,
  type ApiShot,
  apiRoll,
  expect,
  focusedId,
  lines,
  openSheet,
  settled,
  sheetUrl,
} from './support/fixtures.ts'

/** `run` starts a command that goes on during the test, and the test's end stops it. */
const test = base.extend<{ run: (demo: Demo, ...args: string[]) => void }>({
  run: async ({}, use) => {
    const running: ChildProcess[] = []
    await use((demo, ...args) => {
      running.push(startImageRoll(demo.root, args))
    })
    await Promise.all(
      running.map(
        (each) =>
          new Promise<void>((done) => {
            if (each.exitCode !== null) return done()
            each.once('exit', () => done())
            each.kill('SIGINT')
          }),
      ),
    )
  },
})

const note = (page: Page): Locator => page.locator('#approve-note')
const result = (page: Page): Locator => page.locator('#approve-result')
const line = (page: Page): Locator => page.locator('#finished-photos-line')
const failed = (page: Page): Locator => page.locator('#finished-photos-failed')
const again = (page: Page): Locator => page.locator('#finished-photos-retry')
const notRetried = (page: Page): Locator => page.locator('#finished-photos-not-retried')

const finished = async (demo: Demo) => {
  const { roll } = (await (await demo.fetch(`/api/rolls/${DEMO_ROLL}`)).json()) as {
    roll: { finished_photos: { in_immich: number; making: number; failed: number } | null }
  }
  return roll.finished_photos
}
/** The last of the four edited shots, the one with a preset. */
async function lastEdited(demo: Demo): Promise<ApiShot> {
  const { groups } = await apiRoll(demo)
  const edited = groups
    .flatMap((group) => group.shots as (ApiShot & { edited?: boolean })[])
    .filter((shot) => shot.edited)
    .sort((one, other) => one.id - other.id)
  expect(edited).toHaveLength(4)
  return edited.at(-1)!
}
/** Nothing wider than the screen, and nothing for axe, in both themes. */
async function sound(page: Page): Promise<void> {
  for (const theme of ['light', 'dark']) {
    await page.evaluate((to) => document.documentElement.setAttribute('data-theme', to), theme)
    await settled(page)
    expect(await violations(page), theme).toEqual([])
  }
}
async function fitsAPhone(page: Page): Promise<void> {
  await page.setViewportSize({ width: 375, height: 812 })
  await settled(page)
  const over = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(over).toBeLessThanOrEqual(0)
}

test('the Approve step names the photo that goes without its edits, and approves all the same', async ({
  page,
  freshDemo,
}) => {
  await imageRoll(freshDemo.root, ['demo-finished', 'preset-gone'])
  const { name } = await lastEdited(freshDemo)
  const { counts } = (await apiRoll(freshDemo)).roll
  const facts = [
    `${counts.kept} kept shots go to Immich and the library.`,
    '3 of them are edited. Each gets a finished photo on top of its originals.',
    `${name} goes without its edits: its preset, Golden hour, is gone.`,
    `${counts.not_kept} discarded shots are deleted 14 days after the upload finishes.`,
  ]
  await openSheet(page, freshDemo)
  await expect(lines(note(page))).toHaveText(['Approving this roll', ...facts])

  // By keyboard alone, there and back.
  await page.getByRole('button', { name: 'Approve roll' }).focus()
  await page.keyboard.press('Enter')
  await expect(lines(note(page))).toHaveText([
    'This can’t be undone.',
    ...facts,
    `To give ${name} another preset, cancel and open Edit.`,
  ])
  await sound(page)
  await fitsAPhone(page)
  await page.keyboard.press('Escape')
  await expect(lines(note(page)).first()).toHaveText('Approving this roll')

  // Approve stays on.
  await page.getByRole('button', { name: 'Approve roll' }).focus()
  await page.keyboard.press('Enter')
  await page.getByRole('button', { name: `Approve ${counts.kept} shots` }).focus()
  await page.keyboard.press('Enter')
  await expect(lines(result(page)).first()).toHaveText('Approved.')
  expect((await apiRoll(freshDemo)).roll.state).toBe('approved')
})

test('the line follows the photos while they are made, and stops asking when all are there', async ({
  page,
  freshDemo,
  run,
}) => {
  run(freshDemo, 'demo-finished', 'making', '--seconds', '9')
  await expect.poll(async () => (await finished(freshDemo))?.making, { timeout: 15_000 }).toBe(1)
  let asked = 0
  page.on('request', (request) => {
    if (new URL(request.url()).pathname === '/api/rolls') asked += 1
  })
  await openSheet(page, freshDemo)
  await expect(line(page)).toHaveText(
    '3 of 4 finished photos are in Immich. The last one is being made.',
  )
  await page.keyboard.press('l')
  const focused = await focusedId(page)
  const scrolled = await page.evaluate(() => window.scrollY)

  await expect(line(page)).toHaveText('4 finished photos are in Immich.', { timeout: 15_000 })
  await expect(page.locator('[data-part="finished-photos-said"]')).toHaveText(
    'All 4 finished photos are in Immich.',
  )
  expect(await focusedId(page)).toBe(focused)
  expect(await page.evaluate(() => window.scrollY)).toBe(scrolled)
  await expect(result(page)).not.toHaveAttribute('role', 'status')

  const until = asked
  await page.waitForTimeout(6_000)
  expect(asked).toBe(until)
})

test('a failed photo says why, and Try again puts it back', async ({ page, freshDemo }) => {
  await imageRoll(freshDemo.root, ['demo-finished', 'failed'])
  await openSheet(page, freshDemo)
  await expect(lines(failed(page)).first()).toHaveText('1 finished photo couldn’t be made.')
  await expect(failed(page)).toContainText('Its originals are in Immich and in the library.')
  await expect(failed(page)).toContainText('Its edits are kept.')
  await expect(failed(page)).toContainText('3 other finished photos are in Immich.')
  await expect(failed(page).locator('[data-part="finished-photo-reason"]')).toHaveText([
    'A disk of the server is too full. Free some room on it.',
  ])
  await expect(line(page)).toHaveCount(0)
  await sound(page)

  await again(page).focus()
  await page.keyboard.press('Enter')
  await expect(page.locator('[data-part="toast"]')).toContainText(
    'Put 1 finished photo back in the queue.',
  )
  await expect(failed(page)).toHaveCount(0)
  await expect(line(page)).toHaveText(
    /^3 of 4 finished photos are in Immich\. The last one (is on its way|waits until 09:00, while the server’s disks sleep)\.$/,
  )
  // The button went with its message, so focus is on the photo it was on.
  await expect(page.locator('[data-shot-id]:focus, [data-shot-id] :focus')).toHaveCount(1)
  expect((await finished(freshDemo))?.failed).toBe(0)

  await imageRoll(freshDemo.root, ['demo-finished', 'done'])
  await page.reload()
  await expect(line(page)).toHaveText('4 finished photos are in Immich.')
})

test('a press that the server refuses, or doesn’t answer, says so', async ({ page, freshDemo }) => {
  await imageRoll(freshDemo.root, ['demo-finished', 'failed'])
  await openSheet(page, freshDemo)
  const retry = '**/finished-photos/retry'
  await page.route(retry, (route) =>
    route.fulfill({
      status: 503,
      json: { error: { code: 'catalogue_busy', message: 'The catalogue is in use.', hint: '' } },
    }),
  )
  await again(page).focus()
  await page.keyboard.press('Enter')
  await expect(lines(notRetried(page)).first()).toHaveText('No photo was tried again.')
  await expect(notRetried(page)).toContainText('The catalogue is in use.')
  await expect(again(page)).toBeFocused()
  await sound(page)
  await fitsAPhone(page)

  await page.unroute(retry)
  await page.route(retry, (route) => route.abort())
  await page.keyboard.press('Enter')
  await expect(notRetried(page)).toContainText('The server didn’t answer.')
  expect((await finished(freshDemo))?.failed).toBe(1)

  await page.unroute(retry)
  await page.keyboard.press('Enter')
  await expect(notRetried(page)).toHaveCount(0)
  await expect(failed(page)).toHaveCount(0)
})

test('a photo that another try can’t help has no button, and says what does', async ({
  page,
  freshDemo,
}) => {
  await imageRoll(freshDemo.root, ['demo-finished', 'stuck'])
  await openSheet(page, freshDemo)
  await expect(lines(failed(page)).last()).toHaveText(
    'Another try doesn’t help. Its reason says what does.',
  )
  await expect(failed(page).locator('[data-part="finished-photo-reason"]')).toContainText('--retry')
  await expect(again(page)).toHaveCount(0)
  await sound(page)
  await fitsAPhone(page)
})

test('Edit says why a preset is missing', async ({ page, freshDemo, run }) => {
  await imageRoll(freshDemo.root, ['demo-finished', 'preset-damaged'])
  run(freshDemo, 'demo-raws', 'ready', '--watch', '--seconds', '0')
  const { id, name } = await lastEdited(freshDemo)
  await openSheet(page, freshDemo)
  await expect(note(page)).toContainText(
    `${name} goes without its edits: its preset, Warm evening, is damaged on the server.`,
  )
  await page.goto(`${sheetUrl(freshDemo)}/shots/${id}/edit`)
  const notice = page.locator('#edit-presets-damaged')
  await expect(notice).toBeVisible({ timeout: 15_000 })
  await expect(lines(notice)).toHaveText([
    'Check the presets',
    'The server has damaged LUTs for this camera.',
    'A preset with a damaged LUT isn’t in the list.',
    'Tones and crop work.',
  ])
  await expect(notice).toContainText('Run the preset check again on the server.')
  await expect(page.locator('[data-part="edit-panel"]')).toContainText(
    'Its preset can’t be used now.',
  )
  await sound(page)
  await fitsAPhone(page)
})
