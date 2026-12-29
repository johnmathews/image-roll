// Stars on keepers (#7, mockup 261216-star-ratings, John's picks of 2026-12-16), against a real
// demo roll. 1 to 5 keep the shot with that many stars and move on, as P does; 0 clears the stars
// and keeps the shot; X clears the keep and its stars; Z undoes; a phone rates from the star row
// under the shot detail; a closed roll shows its keepers' stars and takes no new rating.
//
// The demo roll starts with nothing kept and no stars: each test keeps and rates its own shots,
// through the keys or through the API (`rate` in support/pipeline.ts).
import type { Page } from '@playwright/test'

import {
  apiRoll,
  expect,
  focusedShot,
  openSheet,
  readingOrder,
  shotOf,
  test,
  tile,
} from './support/fixtures.ts'
import { approve, close, keepAllBut, rate, uploadedNotClosed } from './support/pipeline.ts'

const toast = (page: Page) => page.locator('[data-part="toast"]')
/** The stars after Kept on a tile: one image named "3 stars", absent when there are none. */
const starsOn = (page: Page, id: number) => tile(page, id).locator('[data-part="stars"]')

test('3 keeps a shot with no mark with 3 stars, draws them after Kept, and moves on', async ({
  page,
  freshDemo,
}) => {
  // The second shot: the sheet opens on the first, and a click on the focused tile opens it.
  const first = readingOrder(await apiRoll(freshDemo))[1]!
  await openSheet(page, freshDemo)
  await tile(page, first.id).click()

  await page.keyboard.press('3')

  await expect(tile(page, first.id).locator('[data-part="state"]')).toHaveText('Kept')
  await expect(starsOn(page, first.id)).toHaveAttribute('aria-label', '3 stars')
  await expect(starsOn(page, first.id).locator('svg')).toHaveCount(3)
  await expect(tile(page, first.id)).toHaveAttribute('aria-label', /, kept, 3 stars,/)
  await expect(toast(page)).toContainText(`Kept ${first.name} with 3 stars.`)
  await expect(focusedShot(page)).not.toHaveAttribute('data-shot-id', String(first.id))
  await expect
    .poll(async () => shotOf(await apiRoll(freshDemo), first.id))
    .toMatchObject({ decision: 'keep', rating: 3 })
})

test('0 clears the stars and keeps the shot; the same rating again changes nothing', async ({
  page,
  freshDemo,
}) => {
  const shot = readingOrder(await apiRoll(freshDemo))[1]!
  await rate(freshDemo, shot.id, 4)
  await openSheet(page, freshDemo)
  await tile(page, shot.id).click()
  await expect(starsOn(page, shot.id)).toHaveAttribute('aria-label', '4 stars')

  // The rating it has: nothing is sent and no toast shows, and focus still moves.
  const sent: string[] = []
  page.on('request', (request) => {
    if (request.method() === 'PUT') sent.push(request.postData() ?? '')
  })
  await page.keyboard.press('4')
  await expect(focusedShot(page)).not.toHaveAttribute('data-shot-id', String(shot.id))
  expect(sent).toEqual([])
  await expect(toast(page)).toHaveCount(0)

  await tile(page, shot.id).click()
  await page.keyboard.press('0')
  await expect(toast(page)).toContainText(`Cleared the stars on ${shot.name}.`)
  await expect(starsOn(page, shot.id)).toHaveCount(0)
  await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText('Kept')
  // The tile shows it at once. The request waits for the mark of the shot the click left.
  await expect.poll(() => sent).toEqual(['{"decision":"keep","rating":null}'])
  await expect
    .poll(async () => shotOf(await apiRoll(freshDemo), shot.id))
    .toMatchObject({ decision: 'keep', rating: null })
})

test('X clears the keep and its stars, and Z brings both back', async ({ page, freshDemo }) => {
  const shot = readingOrder(await apiRoll(freshDemo))[1]!
  await rate(freshDemo, shot.id, 3)
  await openSheet(page, freshDemo)
  await tile(page, shot.id).click()

  await page.keyboard.press('x')
  await expect(toast(page)).toContainText(`Cleared the keep and the 3 stars on ${shot.name}.`)
  await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText('Rejected')
  await expect(starsOn(page, shot.id)).toHaveCount(0)
  await expect
    .poll(async () => shotOf(await apiRoll(freshDemo), shot.id))
    .toMatchObject({ decision: 'undecided', rating: null })

  await page.keyboard.press('z')
  await expect(toast(page)).toContainText(`Undone. ${shot.name} is kept with 3 stars again.`)
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(shot.id))
  await expect(starsOn(page, shot.id)).toHaveAttribute('aria-label', '3 stars')
  await expect
    .poll(async () => shotOf(await apiRoll(freshDemo), shot.id))
    .toMatchObject({ decision: 'keep', rating: 3 })
})

test('Z undoes a rating: the shot has no mark again', async ({ page, freshDemo }) => {
  const shot = readingOrder(await apiRoll(freshDemo))[1]!
  await openSheet(page, freshDemo)
  await tile(page, shot.id).click()
  await page.keyboard.press('5')
  await expect(starsOn(page, shot.id)).toHaveAttribute('aria-label', '5 stars')

  await page.keyboard.press('z')
  await expect(toast(page)).toContainText(`Undone. ${shot.name} has no mark again.`)
  await expect(starsOn(page, shot.id)).toHaveCount(0)
  await expect
    .poll(async () => shotOf(await apiRoll(freshDemo), shot.id))
    .toMatchObject({ decision: 'undecided', rating: null })
})

test.describe('a phone at 390px', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true })

  test('rates from the star row under the shot detail, and the sheet’s bar has none', async ({
    page,
    freshDemo,
  }) => {
    // The second shot and the one after it: the first tap on a tile that is not focused
    // focuses it, and the second opens it.
    const [, shot, next] = readingOrder(await apiRoll(freshDemo))
    await openSheet(page, freshDemo)
    await expect(page.locator('[data-part="phone-bar"]')).toBeVisible()
    await expect(page.locator('#phone-stars')).toHaveCount(0)

    await tile(page, shot!.id).tap()
    await tile(page, shot!.id).tap()
    const row = page.getByRole('radiogroup', { name: `Stars for ${shot!.name}` })
    await expect(row).toBeVisible()
    await expect(row.getByRole('radio')).toHaveCount(5)
    // The panel's control is the desktop's: a phone has the row.
    await expect(page.locator('#detail-stars')).toBeHidden()
    for (const box of await row
      .getByRole('radio')
      .evaluateAll((stars) => stars.map((star) => star.getBoundingClientRect().height))) {
      expect(box).toBeGreaterThanOrEqual(44)
    }
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true)

    await row.getByRole('radio', { name: '2 stars' }).tap()
    await expect(page.getByRole('heading', { level: 1 })).toContainText(next!.name)
    await expect
      .poll(async () => shotOf(await apiRoll(freshDemo), shot!.id))
      .toMatchObject({ decision: 'keep', rating: 2 })
  })
})

test('a closed roll shows its keepers’ stars and takes no new rating', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const rated = order[1]!
  await keepAllBut(
    freshDemo,
    order,
    order.slice(3).map((shot) => shot.id),
  )
  await rate(freshDemo, rated.id, 3)
  await approve(freshDemo)
  await uploadedNotClosed(freshDemo)
  await close(freshDemo)
  expect(shotOf(await apiRoll(freshDemo), rated.id)).toMatchObject({ outcome: 'kept', rating: 3 })

  await openSheet(page, freshDemo)
  await expect(starsOn(page, rated.id)).toHaveAttribute('aria-label', '3 stars')
  await tile(page, rated.id).click()
  await page.keyboard.press('1')
  await expect(toast(page)).toContainText('Decisions on this roll can no longer change.')
  await expect(starsOn(page, rated.id)).toHaveAttribute('aria-label', '3 stars')
  await expect(page.locator('footer')).not.toContainText('Rate')

  // The shot detail: the stars after Kept, and no control to change them.
  await page.keyboard.press('Enter')
  await expect(page.locator('[data-part="detail"] [data-part="stars"]')).toHaveAttribute(
    'aria-label',
    '3 stars',
  )
  await expect(page.getByRole('radiogroup')).toHaveCount(0)
  await expect(page.getByRole('button', { name: /Clear stars/ })).toHaveCount(0)
  expect(shotOf(await apiRoll(freshDemo), rated.id).rating).toBe(3)
})
