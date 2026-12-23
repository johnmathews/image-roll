// The Presets page (mockup 261223-preset-comparison, option C) on the demo's made-up preset
// check: a preset that passes, one that fails, one with an export missing and one with a photo
// that was not judged. No test here clicks but those that say so.
import type { Page } from '@playwright/test'

import type { Demo } from './support/demo.ts'
import { expect, openSheet, picturesArrived, settled, test } from './support/fixtures.ts'

const title = (page: Page) => page.locator('[data-part="photo-title"]')
const box = (page: Page) => page.locator('[data-part="photo-box"]')
const zoom = (page: Page) => page.locator('[data-part="zoom"]')

async function open(page: Page, demo: Demo): Promise<void> {
  await page.goto(`${demo.url}/presets`)
  await expect(title(page)).toHaveText('Faded green DSCF4103')
  await picturesArrived(page)
  await settled(page)
}

/** The colour on screen in the middle of a share of the photo's box, as the browser paints it. */
async function painted(page: Page, across: number, down: number): Promise<number[]> {
  const at = (await box(page).boundingBox())!
  const shot = await page.screenshot({
    clip: { x: at.x + at.width * across, y: at.y + at.height * down, width: 24, height: 24 },
  })
  return page.evaluate(
    async (data) => {
      const picture = await createImageBitmap(await (await fetch(data)).blob())
      const canvas = new OffscreenCanvas(picture.width, picture.height)
      const context = canvas.getContext('2d')!
      context.drawImage(picture, 0, 0)
      const { data: dots } = context.getImageData(0, 0, picture.width, picture.height)
      const sums = [0, 0, 0]
      for (let i = 0; i < dots.length; i += 4) {
        for (const c of [0, 1, 2]) sums[c]! += dots[i + c]!
      }
      return sums.map((sum) => sum / (dots.length / 4))
    },
    `data:image/png;base64,${shot.toString('base64')}`,
  )
}

const apart = (a: number[], b: number[]): number =>
  Math.max(...a.map((value, i) => Math.abs(value - b[i]!)))

test.describe('at 1280px, by keyboard alone', () => {
  test.use({ viewport: { width: 1280, height: 900 } })

  test('opens from the side column, on the failure, and goes through every state', async ({
    page,
    demo,
  }) => {
    await openSheet(page, demo)
    await page.getByRole('link', { name: 'Presets' }).focus()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(`${demo.url}/presets`)
    await expect(page).toHaveTitle('Presets · image-roll')
    await expect(page.locator('#presets-title')).toBeFocused()
    await expect(page.getByRole('link', { name: 'Presets' })).toHaveAttribute(
      'aria-current',
      'page',
    )
    await expect(title(page)).toHaveText('Faded green DSCF4103')
    const verdict = page.locator('[data-part="verdict"]')
    await expect(verdict).toHaveText('Fails')
    await expect(page.locator('[data-part="preset"]')).toHaveText([
      /No preset\s*2 of 2/,
      /Clean sky\s*Export missing/,
      /Faded green\s*Fails/,
      /Soft mono\s*Not judged/,
      /Warm evening\s*Passes/,
    ])

    await page.keyboard.press('l')
    await expect(title(page)).toHaveText('Faded green DSCF4112')
    await expect(title(page)).toBeFocused()
    await expect(verdict).toHaveText('Passes')

    await page.keyboard.press('j')
    await expect(title(page)).toHaveText('Soft mono DSCF4112')
    await expect(verdict).toHaveText('Not judged')
    await expect(page.locator('[data-part="why"]')).toContainText('do not show the same photo')
    await expect(box(page)).toHaveCount(0)

    await page.keyboard.press('k')
    await page.keyboard.press('k')
    await expect(title(page)).toHaveText('Clean sky DSCF4112')
    await expect(verdict).toHaveText('Export missing')

    await page.keyboard.press('Escape')
    await expect(page.locator('[data-shot-id]').first()).toBeVisible()
  })

  test('F switches in place: a press stays, and holding it looks and lets go', async ({
    page,
    demo,
  }) => {
    await open(page, demo)
    const before = await box(page).boundingBox()
    await page.keyboard.press('f')
    await expect(box(page)).toHaveAttribute('data-shows', 'lightroom')
    await expect(page.locator('[data-part="lightroom"]')).toBeVisible()
    expect(await box(page).boundingBox()).toEqual(before)
    await page.keyboard.press('f')
    await expect(box(page)).toHaveAttribute('data-shows', 'ours')

    await page.keyboard.down('f')
    await expect(box(page)).toHaveAttribute('data-shows', 'lightroom')
    // Longer than a short press. The rule under test is this time itself.
    await page.waitForTimeout(450)
    await page.keyboard.up('f')
    await expect(box(page)).toHaveAttribute('data-shows', 'ours')
  })

  test('S draws the split at the slider: Lightroom’s colours left of it, image-roll’s right', async ({
    page,
    demo,
  }) => {
    await open(page, demo)
    const left = [0.2, 0.3] as const
    const right = [0.75, 0.3] as const
    const ours = [await painted(page, ...left), await painted(page, ...right)]
    await page.keyboard.press('f')
    const theirs = [await painted(page, ...left), await painted(page, ...right)]
    await page.keyboard.press('f')
    // The two versions can be told apart here, or the rest of the test says nothing.
    expect(Math.max(apart(ours[0]!, theirs[0]!), apart(ours[1]!, theirs[1]!))).toBeGreaterThan(4)

    await page.keyboard.press('s')
    await expect(box(page)).toHaveAttribute('data-shows', 'split')
    expect(apart(await painted(page, ...left), theirs[0]!)).toBeLessThan(1)
    expect(apart(await painted(page, ...right), ours[1]!)).toBeLessThan(1)

    const slider = page.getByRole('slider', { name: /split/i })
    await slider.focus()
    await page.keyboard.press('ArrowRight')
    await expect(slider).toHaveValue('51')
    // The arrow was the slider's, and S still works from it.
    await expect(title(page)).toHaveText('Faded green DSCF4103')
    await page.keyboard.press('s')
    await expect(slider).toHaveCount(0)
  })

  test('D draws the map in place of the photo, and W, + and 0 zoom', async ({ page, demo }) => {
    await open(page, demo)
    await page.keyboard.press('d')
    await expect(box(page)).toHaveAttribute('data-shows', 'map')
    await expect(page.locator('[data-part="map-legend"] li')).toHaveText([
      /^2 or less, \d+% of the photo$/,
      /^2 to 5, \d+%$/,
      /^Over 5, \d+%$/,
    ])
    await page.keyboard.press('w')
    await expect(zoom(page)).toHaveText('4×')
    await page.keyboard.press('+')
    await expect(zoom(page)).toHaveText('8×')
    await page.keyboard.press('Shift+ArrowRight')
    await expect(title(page)).toHaveText('Faded green DSCF4103')
    await page.keyboard.press('0')
    await expect(zoom(page)).toHaveText('1×')
  })

  test('the palette opens the page, and ? lists its keys', async ({ page, demo }) => {
    await openSheet(page, demo)
    await page.keyboard.press('Control+k')
    await page.keyboard.type('presets')
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(`${demo.url}/presets`)
    await expect(title(page)).toHaveText('Faded green DSCF4103')
    await page.keyboard.press('?')
    const sheet = page.getByRole('dialog', { name: 'Keyboard shortcuts' })
    await expect(sheet.locator('section', { hasText: 'Show or hide the split line' })).toBeVisible()
  })

  test('updates by itself while a check runs, and keeps the photo on screen', async ({
    page,
    demo,
  }) => {
    let running: string | null = 'judging'
    await page.route('**/api/presets', async (route) => {
      const answer = await route.fetch()
      const check = (await answer.json()) as { presets: { name: string; photos: object[] }[] }
      if (running !== null) {
        check.presets = check.presets.filter((each) => each.name !== 'Warm evening')
      }
      await route.fulfill({ json: { ...check, running } })
    })
    await open(page, demo)
    await expect(page.locator('[data-part="said"]')).toContainText('A preset check is running.')
    await expect(page.locator('[data-part="preset"]')).toHaveCount(4)
    await page.keyboard.press('l')
    running = null
    await expect(page.locator('[data-part="preset"]')).toHaveCount(5, { timeout: 10_000 })
    await expect(title(page)).toHaveText('Faded green DSCF4112')
    await expect(page.locator('[data-part="said"]')).toHaveText('')
  })
})

test.describe('on a phone, 390px', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })

  test('opens from the foot of the Rolls screen, photo first, with buttons a thumb can hit', async ({
    page,
    demo,
  }) => {
    await page.goto(`${demo.url}/rolls`)
    await page.locator('main').getByRole('link', { name: 'Presets' }).tap()
    await expect(title(page)).toHaveText('Faded green DSCF4103')
    await picturesArrived(page)
    const photo = (await box(page).boundingBox())!
    const picker = (await page.locator('[data-part="picker"]').boundingBox())!
    expect(photo.y).toBeLessThan(picker.y)

    await page.getByRole('button', { name: 'Show Lightroom' }).tap()
    await expect(box(page)).toHaveAttribute('data-shows', 'lightroom')
    await page.getByRole('button', { name: 'Next photo' }).tap()
    await expect(title(page)).toHaveText('Faded green DSCF4112')
    await expect(box(page)).toHaveAttribute('data-shows', 'ours')

    for (const button of await page.locator('[data-part="presets"] button').all()) {
      const at = (await button.boundingBox())!
      const low = await button.evaluate((each) => {
        const { left, width, top, height } = each.getBoundingClientRect()
        const reached = (y: number): boolean => {
          const hit = document.elementFromPoint(left + width / 2, y)
          return hit === null || each.contains(hit)
        }
        return reached(top + height / 2 - 21) && reached(top + height / 2 + 21)
      })
      expect(low, `${await button.textContent()} is ${at.height}px tall`).toBe(true)
    }
  })
})
