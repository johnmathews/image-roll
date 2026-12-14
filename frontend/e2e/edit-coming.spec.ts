// W15: Edit is shown as coming (mockup 261212-edit-coming, option 5a). The control is
// aria-disabled, never disabled, so a keyboard and a screen reader find it. A press changes
// nothing and says so. Its key is ⇧E (mockup 261213-keyboard-review-flow): E opens the large view.
import AxeBuilder from '@axe-core/playwright'
import type { Page } from '@playwright/test'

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

const MESSAGE = 'Edit is coming. Nothing changed.'
const toast = (page: Page) => page.locator('[data-part="toast"]')

async function setTheme(page: Page, theme: 'light' | 'dark'): Promise<void> {
  await page.evaluate((to) => document.documentElement.setAttribute('data-theme', to), theme)
  await settled(page)
}

async function counts(page: Page): Promise<string[]> {
  return page.locator('[data-count] b').allTextContents()
}

test('⇧E says Edit is coming on the sheet and changes nothing', async ({ page, demo }) => {
  const order = readingOrder(await apiRoll(demo)).map((shot) => shot.id)
  await openSheet(page, demo)
  const before = await counts(page)

  await page.keyboard.press('Shift+E')
  await expect(page.locator('[data-part="large-view"]')).toHaveCount(0)
  await expect(toast(page)).toContainText(MESSAGE)
  await expect(toast(page).getByRole('button')).toHaveCount(0)
  expect(await counts(page)).toEqual(before)
  expect(await focusedId(page)).toBe(order[0])
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))
})

test('the shortcut bar lists Edit faded and marked aria-disabled', async ({ page, demo }) => {
  await openSheet(page, demo)
  const hint = page.locator('footer [aria-disabled="true"]', { hasText: 'Edit' })
  await expect(hint).toBeVisible()
  await expect(hint.locator('kbd')).toHaveText('⇧EShift E')
  await expect(hint).toHaveCSS('opacity', '0.4')
})

test('on the shot view the Edit shot button takes the keyboard, and a press says so', async ({
  page,
  demo,
}) => {
  await openSheet(page, demo)
  const before = await counts(page)
  await page.keyboard.press('Enter')
  const edit = page.getByRole('button', { name: /Edit shot/ })
  await expect(edit).toBeVisible()
  await expect(edit).toHaveAttribute('aria-disabled', 'true')
  await expect(edit).not.toHaveAttribute('disabled')
  await expect(edit).toHaveCSS('opacity', '0.4')
  await expect(edit).toHaveAccessibleDescription(/Edit is coming\./)

  // Tab from Keep shot reaches Edit shot: Clear keep is off, the shot is not marked keep.
  const url = page.url()
  await expect(page.getByRole('button', { name: /Clear keep/ })).toBeDisabled()
  await page.getByRole('button', { name: /Keep shot/ }).focus()
  await page.keyboard.press('Tab')
  await expect(edit).toBeFocused()

  await page.keyboard.press('Enter')
  await expect(toast(page)).toContainText(MESSAGE)
  expect(page.url()).toBe(url)
  await expect(edit).toBeFocused()

  await page.keyboard.press('Shift+E')
  await expect(toast(page)).toContainText(MESSAGE)
  await page.keyboard.press('Escape')
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))
  expect(await counts(page)).toEqual(before)
})

test('the palette runs Edit shot and shows the message', async ({ page, demo }) => {
  await openSheet(page, demo)
  await page.keyboard.press('Control+k')
  await page.getByRole('textbox').fill('edit')
  await page.keyboard.press('Enter')
  await expect(toast(page)).toContainText(MESSAGE)
})

test('Edit is absent on a roll past review', async ({ page, freshDemo }) => {
  await decide(freshDemo, [readingOrder(await apiRoll(freshDemo))[0]!.id], 'keep')
  await approve(freshDemo)
  await openSheet(page, freshDemo)
  await expect(page.getByRole('button', { name: 'Approve roll' })).toHaveCount(0)
  await page.keyboard.press('Shift+E')
  await expect(toast(page)).toHaveCount(0)
  await expect(page.getByText('Edit', { exact: true })).toHaveCount(0)
})

for (const theme of ['light', 'dark'] as const) {
  test(`axe finds nothing on the shot view with Edit shown, in the ${theme} theme`, async ({
    page,
    demo,
  }) => {
    await openSheet(page, demo)
    await setTheme(page, theme)
    await page.keyboard.press('Shift+E')
    await expect(toast(page)).toBeVisible()
    await settled(page)
    const sheet = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze()
    expect(sheet.violations.map((each) => each.id)).toEqual([])

    await page.keyboard.press('Enter')
    await expect(page.getByRole('button', { name: /Edit shot/ })).toBeVisible()
    await settled(page)
    const detail = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze()
    expect(detail.violations.map((each) => each.id)).toEqual([])
  })
}

test('at 375px the phone bar holds Edit shot and nothing scrolls sideways', async ({
  page,
  demo,
}) => {
  await page.setViewportSize({ width: 375, height: 760 })
  await openSheet(page, demo)
  const edit = page.getByRole('button', { name: /Edit shot/ })
  await expect(edit).toBeVisible()
  await expect(edit).toHaveAttribute('aria-disabled', 'true')
  const box = (await edit.boundingBox())!
  expect(box.height).toBeGreaterThanOrEqual(36)

  // Playwright treats aria-disabled as not enabled, so the tap is forced: a real finger taps.
  await edit.click({ force: true })
  await expect(toast(page)).toContainText(MESSAGE)

  const fits = (): Promise<boolean> =>
    page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
  expect(await fits()).toBe(true)
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: /Edit shot/ }).last()).toBeVisible()
  expect(await fits()).toBe(true)
})
