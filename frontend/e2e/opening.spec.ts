// W14: a click or a tap on the focused shot opens it, and on a phone a whole roll can be
// reviewed from the shot view: Keep shot, Next shot, Clear keep, with no trip back to the sheet.
import type { Page } from '@playwright/test'

import {
  DEMO_ROLL,
  apiRoll,
  expect,
  focusedId,
  openSheet,
  readingOrder,
  shotOf,
  test,
  tile,
} from './support/fixtures.ts'

const shotUrl = (id: number): RegExp => new RegExp(`/rolls/${DEMO_ROLL}/shots/${id}$`)
const sheetUrl = new RegExp(`/rolls/${DEMO_ROLL}$`)

/** The boxes of two parts of the page do not share a pixel. */
async function apart(page: Page, first: string, second: string): Promise<boolean> {
  const a = (await page.locator(first).boundingBox())!
  const b = (await page.locator(second).boundingBox())!
  return (
    a.x + a.width <= b.x || b.x + b.width <= a.x || a.y + a.height <= b.y || b.y + b.height <= a.y
  )
}

test('one click on a shot without focus only focuses it, and a second click, however slow, opens it', async ({
  page,
  demo,
}) => {
  const order = readingOrder(await apiRoll(demo)).map((shot) => shot.id)
  await openSheet(page, demo)
  expect(await focusedId(page)).toBe(order[0])

  await tile(page, order[2]!).click()
  expect(await focusedId(page)).toBe(order[2])
  await expect(page).toHaveURL(sheetUrl)

  // Slower than any double click: the second click is a click of its own.
  await page.waitForTimeout(700)
  await expect(page).toHaveURL(sheetUrl)
  await tile(page, order[2]!).click()
  await expect(page).toHaveURL(shotUrl(order[2]!))
  await expect(page.getByRole('heading', { level: 1 })).toBeFocused()

  // Back on the sheet the same shot has focus, so one click opens it again.
  await page.keyboard.press('Escape')
  await expect(tile(page, order[2]!)).toBeFocused()
  await tile(page, order[2]!).click()
  await expect(page).toHaveURL(shotUrl(order[2]!))
})

test('a click on the shot that has focus when the sheet opens opens it', async ({ page, demo }) => {
  const order = readingOrder(await apiRoll(demo)).map((shot) => shot.id)
  await openSheet(page, demo)
  await tile(page, order[0]!).click()
  await expect(page).toHaveURL(shotUrl(order[0]!))
})

test('Retry preview on a shot is pressed without opening the shot', async ({ page, demo }) => {
  const order = readingOrder(await apiRoll(demo)).map((shot) => shot.id)
  await page.route(`**/api/shots/${order[0]}/preview*`, (route) => route.abort())
  await openSheet(page, demo)
  const retry = tile(page, order[0]!).getByRole('button', { name: 'Retry preview' })
  const asked = page.waitForRequest(`**/api/shots/${order[0]}/preview*`)
  await retry.click()
  // The preview is asked for again and fails again. By then a press that had also reached the
  // shot would have opened it.
  await asked
  await expect(retry).toBeVisible()
  await expect(page.locator('[data-part="detail"]')).toHaveCount(0)
  await expect(page).toHaveURL(sheetUrl)
})

test.describe('on a phone, by touch', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true })

  test('a tap gives a shot focus and a second tap opens it', async ({ page, demo }) => {
    const order = readingOrder(await apiRoll(demo)).map((shot) => shot.id)
    await openSheet(page, demo)

    await tile(page, order[1]!).tap()
    expect(await focusedId(page)).toBe(order[1])
    await expect(page).toHaveURL(sheetUrl)
    await page.waitForTimeout(700)
    await tile(page, order[1]!).tap()
    await expect(page).toHaveURL(shotUrl(order[1]!))
  })

  test('the bar’s Open shot opens the shot that has focus', async ({ page, demo }) => {
    const order = readingOrder(await apiRoll(demo)).map((shot) => shot.id)
    await openSheet(page, demo)
    const bar = page.locator('[data-part="phone-bar"]')
    await expect(bar.getByRole('button')).toHaveText(['Keep shot', 'Open shot', /^Edit shot/])

    await tile(page, order[3]!).tap()
    await bar.getByRole('button', { name: 'Open shot' }).tap()
    await expect(page).toHaveURL(shotUrl(order[3]!))
  })

  test('a roll is reviewed from the shot view: Keep shot and Clear keep load the next shot', async ({
    page,
    freshDemo,
  }) => {
    const order = readingOrder(await apiRoll(freshDemo))
    const [first, second, third] = [order[0]!, order[1]!, order[2]!]
    await openSheet(page, freshDemo)
    await tile(page, first.id).tap()
    await expect(page).toHaveURL(shotUrl(first.id))

    const state = page.locator('[data-part="detail"] [data-part="state"]')
    const heading = page.getByRole('heading', { level: 1 })
    const nav = page.locator('[data-part="shot-nav"]')
    const previous = nav.getByRole('button', { name: 'Previous shot' })
    await expect(previous).toBeDisabled()
    await expect(nav.locator('[data-part="shot-place"]')).toHaveText(/^1 of \d+$/)

    // Keep shot keeps the shot and loads the next, as P does.
    await page.getByRole('button', { name: 'Keep shot' }).tap()
    await expect(page).toHaveURL(shotUrl(second.id))
    await expect(heading).toContainText(second.name)
    await expect(state).toHaveText('Undecided')
    // The bar's first button says what its press does: it keeps, then it clears the keep.
    const bar = page.locator('[data-part="phone-bar"]')
    await expect(bar.getByRole('button')).toHaveText(['Keep shot', /^Edit shot/])
    await bar.getByRole('button', { name: 'Keep shot' }).tap()
    await expect(page).toHaveURL(shotUrl(third.id))
    await previous.tap()
    await expect(state).toHaveText('Kept')
    await expect(bar.getByRole('button')).toHaveText(['Clear keep', /^Edit shot/])
    await bar.getByRole('button', { name: 'Clear keep' }).tap()
    await expect(page).toHaveURL(shotUrl(third.id))
    await previous.tap()
    await expect(state).toHaveText('Undecided')
    await expect(bar.getByRole('button')).toHaveText(['Keep shot', /^Edit shot/])

    await expect
      .poll(async () => {
        const roll = await apiRoll(freshDemo)
        return [shotOf(roll, first.id).decision, shotOf(roll, second.id).decision]
      })
      .toEqual(['keep', 'undecided'])

    await previous.tap()
    await expect(page).toHaveURL(shotUrl(first.id))
    await expect(state).toHaveText('Kept')
    // The sheet was never shown again, and going back finds the shot that was on screen.
    await page.getByRole('button', { name: 'Back to contact sheet' }).tap()
    await expect(page).toHaveURL(sheetUrl)
    expect(await focusedId(page)).toBe(first.id)
  })

  test('Next shot reaches every shot of the roll and is off on the last', async ({
    page,
    demo,
  }) => {
    const order = readingOrder(await apiRoll(demo))
    await openSheet(page, demo)
    await tile(page, order[0]!.id).tap()
    const next = page.getByRole('button', { name: 'Next shot' })

    /**
     * The shot is on screen and its overlay's row, if it has one, has come. The row pushes Next
     * shot down when it comes, so a tap on its way then lands on the row.
     */
    const arrived = async ({ id, name }: { id: number; name: string }): Promise<void> => {
      await expect(page).toHaveURL(shotUrl(id))
      await expect(page.getByRole('heading', { level: 1 })).toContainText(name)
      const answer = await demo.fetch(`/api/shots/${id}/overlay`)
      const { overlay } = (await answer.json()) as { overlay: unknown }
      const rows = page.getByRole('group', { name: 'Overlay' })
      await expect(rows).toHaveCount(overlay === null ? 0 : 1)
    }

    await arrived(order[0]!)
    for (const shot of order.slice(1)) {
      await next.tap()
      await arrived(shot)
    }
    await expect(next).toBeDisabled()
    await expect(page.getByRole('button', { name: 'Previous shot' })).toBeEnabled()
    // The controls stay under the thumb: the row is on screen and nothing scrolls sideways.
    await expect(page.locator('[data-part="shot-nav"]')).toBeInViewport()
  })

  test('the row sits under the photo, above the panel, and the bar keeps Keep shot', async ({
    page,
    demo,
  }) => {
    const order = readingOrder(await apiRoll(demo)).map((shot) => shot.id)
    await openSheet(page, demo)
    await tile(page, order[0]!).tap()
    await expect(page).toHaveURL(shotUrl(order[0]!))

    const photo = (await page.locator('[data-part="detail"] figure').boundingBox())!
    const nav = (await page.locator('[data-part="shot-nav"]').boundingBox())!
    const panel = (await page
      .getByRole('complementary', { name: 'About this shot' })
      .boundingBox())!
    expect(nav.y).toBeGreaterThanOrEqual(photo.y + photo.height)
    expect(panel.y).toBeGreaterThanOrEqual(nav.y + nav.height)
    for (const name of ['Previous shot', 'Next shot']) {
      expect((await page.getByRole('button', { name }).boundingBox())!.height).toBe(36)
    }
    await expect(page.locator('[data-part="phone-bar"]').getByRole('button')).toHaveText([
      'Keep shot',
      /^Edit shot/,
    ])
  })

  test('the palette lists Next shot and Previous shot on the shot view', async ({ page, demo }) => {
    const order = readingOrder(await apiRoll(demo)).map((shot) => shot.id)
    await openSheet(page, demo)
    await tile(page, order[1]!).tap()
    await tile(page, order[1]!).tap()
    await expect(page).toHaveURL(shotUrl(order[1]!))

    await page.getByRole('button', { name: 'Commands' }).tap()
    const palette = page.getByRole('dialog')
    await expect(palette.getByRole('option', { name: 'Previous shot' })).toBeVisible()
    await palette.getByRole('option', { name: 'Next shot' }).tap()
    await expect(page).toHaveURL(shotUrl(order[2]!))
  })
})

test('at 640px and wider the shot view has no next and previous row: L and H are in the bar', async ({
  page,
  demo,
}) => {
  await openSheet(page, demo)
  await page.keyboard.press('Enter')
  await expect(page.locator('footer').last()).toContainText('Next and previous')
  await expect(page.locator('[data-part="detail"] figure')).toBeVisible()
  await expect(page.locator('[data-part="shot-nav"]')).toBeHidden()
})

// F24: a video with no poster has a play disc and the words "No preview" in one small box.
for (const width of [1280, 390]) {
  test(`at ${width}px a video’s play disc does not cover “No preview”`, async ({ page, demo }) => {
    const roll = await apiRoll(demo)
    const video = readingOrder(roll).find((shot) => shot.shape === 'video' && !shot.thumb_url)!
    await page.setViewportSize({ width, height: 800 })
    await openSheet(page, demo)
    const shot = `[data-shot-id="${video.id}"]`
    await tile(page, video.id).scrollIntoViewIfNeeded()

    expect(
      await apart(page, `${shot} [data-part="play"]`, `${shot} [data-part="no-preview-words"]`),
    ).toBe(true)
    // Nor do the words reach the tags at the foot of the box.
    const words = (await page.locator(`${shot} [data-part="no-preview-words"]`).boundingBox())!
    const tag = (await page.locator(`${shot} [data-part="tag"]`).last().boundingBox())!
    expect(words.y + words.height).toBeLessThanOrEqual(tag.y)

    // The shot view draws the same two parts, larger.
    await page.goto(`${demo.url}/rolls/${DEMO_ROLL}/shots/${video.id}`)
    await expect(page.getByText('Videos are not scored.')).toBeVisible()
    const detail = '[data-part="detail"] figure'
    expect(
      await apart(page, `${detail} [data-part="play"]`, `${detail} [data-part="no-preview-words"]`),
    ).toBe(true)
  })
}
