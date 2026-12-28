// W2 (mockup 261213-keyboard-review-flow, 2A): E shows the focused shot over the whole window.
// P or U there decides and shows the next shot, still large; E or Esc goes back with the shot on
// screen focused. Every key has a pointer path: a click on the photo, and the bar's buttons.
import AxeBuilder from '@axe-core/playwright'
import type { Page } from '@playwright/test'

import {
  DEMO_ROLL,
  apiRoll,
  expect,
  errorBanners,
  focusedId,
  openSheet,
  readingOrder,
  settled,
  shotOf,
  test,
  tile,
} from './support/fixtures.ts'

const large = (page: Page) => page.getByRole('dialog', { name: /, full screen$/ })
const bar = (page: Page) => page.locator('[data-part="large-bar"]')

test('E opens the large view, P keeps and shows the next shot large, Esc goes back to it', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const [first, second] = [order[0]!, order[1]!]
  await openSheet(page, freshDemo)

  await page.keyboard.press('e')
  await expect(large(page)).toBeVisible()
  await expect(page.getByRole('dialog', { name: `${first.name}, full screen` })).toBeVisible()
  await expect(bar(page)).toContainText(`${first.frame}${first.name}`)
  await expect(bar(page)).toContainText('Undecided')
  await expect(bar(page)).toContainText('Next and previous')
  // Over the whole window: the roll list and the header are under it.
  const box = (await large(page).boundingBox())!
  const viewport = page.viewportSize()!
  expect([box.x, box.y, box.width, box.height]).toEqual([0, 0, viewport.width, viewport.height])

  await page.keyboard.press('p')
  await expect(page.getByRole('dialog', { name: `${second.name}, full screen` })).toBeVisible()
  await expect(large(page).locator('[data-part="toast"]')).toContainText(`Kept ${first.name}.`)
  await expect.poll(async () => shotOf(await apiRoll(freshDemo), first.id).decision).toBe('keep')

  await page.keyboard.press('Escape')
  await expect(large(page)).toHaveCount(0)
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))
  await expect(tile(page, second.id)).toBeFocused()
  await expect(tile(page, first.id).locator('[data-part="state"]')).toHaveText('Kept')
})

/** The dialog whose pixels show at the middle of the window's upper half. */
async function onTop(page: Page): Promise<string | null> {
  // A modal under another takes no pointer, and `elementFromPoint` looks through it, so the page
  // gives every element the pointer back first: what is asked here is what covers what.
  await page.addStyleTag({ content: '* { pointer-events: auto !important; }' })
  return page.evaluate(
    () =>
      document
        .elementFromPoint(innerWidth / 2, innerHeight * 0.3)
        ?.closest('[role="dialog"]')
        ?.getAttribute('data-part') ?? null,
  )
}

for (const [key, part] of [
  ['?', 'shortcut-sheet'],
  ['Control+k', 'palette'],
  ['/', 'search'],
] as const) {
  // The page is opened on Settings and the roll from there, as a person does. The large view then
  // comes after the app's own windows in the document, as it does on every screen but the first one
  // opened, and once covered them.
  test(`${key} opens its window over the large view, on a roll opened from another page`, async ({
    page,
    demo,
  }) => {
    await openSheet(page, demo)
    await page.goto(`${demo.url}/settings`)
    await expect(page.getByText(DEMO_ROLL).first()).toBeVisible()
    await page.keyboard.press('Shift+J')
    await expect(page.locator('[data-shot-id]').first()).toBeVisible()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/shots\/\d+$/)
    await page.keyboard.press('e')
    await expect(large(page)).toBeVisible()

    await page.keyboard.press(key)
    await expect(page.locator(`[data-part="${part}"]`)).toBeVisible()
    expect(await onTop(page)).toBe(part)

    await page.keyboard.press('Escape')
    await expect(page.locator(`[data-part="${part}"]`)).toHaveCount(0)
    await expect(large(page)).toBeVisible()
    expect(await onTop(page)).toBe('large-view')
    // The focus is back in the view too, not on the shot under it.
    await expect(large(page)).toBeFocused()
  })
}

test('L and H move without deciding, E goes back, and Z shows the shot it undid', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)
  await page.keyboard.press('e')
  await page.keyboard.press('l')
  await page.keyboard.press('l')
  await page.keyboard.press('h')
  await expect(bar(page)).toContainText(order[1]!.name)

  await page.keyboard.press('p')
  await expect(bar(page)).toContainText(order[2]!.name)
  await page.keyboard.press('z')
  await expect(bar(page)).toContainText(order[1]!.name)
  await expect(bar(page)).toContainText('Undecided')

  await page.keyboard.press('e')
  await expect(large(page)).toHaveCount(0)
  expect(await focusedId(page)).toBe(order[1]!.id)
  await expect(tile(page, order[1]!.id)).toBeFocused()
  expect((await apiRoll(freshDemo)).roll.counts.kept).toBe(0)
})

test('from the shot detail view: a click on the photo opens it, the bar’s buttons work, a click goes back', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1 })).toContainText(order[0]!.name)

  await page.locator('[data-part="detail-photo"]').click()
  await expect(large(page)).toBeVisible()
  await bar(page).getByRole('button', { name: 'Next shot' }).click()
  await expect(bar(page)).toContainText(order[1]!.name)
  await bar(page).getByRole('button', { name: 'Previous shot' }).click()
  await expect(bar(page)).toContainText(order[0]!.name)
  await bar(page).getByRole('button', { name: 'Keep' }).click()
  await expect(bar(page)).toContainText(order[1]!.name)
  await bar(page).getByRole('button', { name: 'Back' }).click()
  await expect(large(page)).toHaveCount(0)
  // Back on the shot detail view, with the shot that was on screen.
  await expect(page).toHaveURL(new RegExp(`/shots/${order[1]!.id}$`))
  await expect(page.getByRole('heading', { level: 1 })).toBeFocused()

  await page.keyboard.press('e')
  await page.locator('[data-part="large-photo"]').click()
  await expect(large(page)).toHaveCount(0)
  await expect(page.getByRole('heading', { level: 1 })).toContainText(order[1]!.name)
  // Esc from the shot detail view goes on to the sheet as before.
  await page.keyboard.press('Escape')
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))
  await expect(tile(page, order[1]!.id)).toBeFocused()
})

test('the palette has View full screen, and over the view Leave full screen', async ({
  page,
  demo,
}) => {
  await openSheet(page, demo)
  await page.keyboard.press('Control+k')
  await page.keyboard.type('full screen')
  await expect(page.getByRole('option', { name: 'View full screen' })).toBeVisible()
  await page.keyboard.press('Enter')
  await expect(large(page)).toBeVisible()

  await page.keyboard.press('Control+k')
  await expect(page.getByRole('option', { name: 'Leave full screen' })).toBeVisible()
  await expect(page.getByRole('option', { name: 'View full screen' })).toHaveCount(0)
  await page.keyboard.type('leave')
  await page.keyboard.press('Enter')
  await expect(large(page)).toHaveCount(0)
})

test('⇧E in the large view opens the Edit view, and Esc comes back to it', async ({
  page,
  demo,
}) => {
  await openSheet(page, demo)
  await page.keyboard.press('e')
  await page.keyboard.press('ArrowRight')
  const name = await large(page).getByRole('heading').textContent()
  await page.keyboard.press('Shift+E')
  await expect(page.locator('[data-part="edit-view"]')).toBeVisible()
  await expect(large(page)).toHaveCount(0)

  await page.keyboard.press('Escape')
  await expect(large(page)).toBeVisible()
  await expect(large(page).getByRole('heading')).toHaveText(name!)
})

test('a held ⏎ on a button of the bar presses it once', async ({ page, freshDemo }) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)
  await page.keyboard.press('e')
  await expect(large(page)).toBeVisible()

  // Every keydown after the first is a repeat, as a key held down sends them.
  const hold = async (id: string): Promise<void> => {
    await page.locator(`#${id}`).focus()
    for (let i = 0; i < 6; i += 1) await page.keyboard.down('Enter')
    await page.keyboard.up('Enter')
  }
  await hold('large-keep')
  await expect(bar(page)).toContainText(order[1]!.name)
  await hold('large-next')
  await expect(bar(page)).toContainText(order[2]!.name)
  await settled(page)
  await expect(bar(page)).toContainText(order[2]!.name)
  await expect.poll(async () => (await apiRoll(freshDemo)).roll.counts.kept).toBe(1)
  expect(shotOf(await apiRoll(freshDemo), order[0]!.id).decision).toBe('keep')
})

test('L and H on the bar are named by their keys and what they do', async ({ page, demo }) => {
  await openSheet(page, demo)
  await page.keyboard.press('e')
  await expect(bar(page).getByRole('button', { name: 'L Next shot', exact: true })).toBeVisible()
  await expect(
    bar(page).getByRole('button', { name: 'H Previous shot', exact: true }),
  ).toBeVisible()
})

test('a decision the server refuses is said inside the large view, and on the sheet after it', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const [first, second] = [order[0]!, order[1]!]
  await openSheet(page, freshDemo)
  await page.route('**/api/shots/*/decision', (route) =>
    route.fulfill({
      status: 503,
      json: {
        error: {
          code: 'catalogue_busy',
          message: 'Another process holds the catalogue.',
          hint: 'Try again.',
        },
      },
    }),
  )
  await page.keyboard.press('e')
  await page.keyboard.press('p')

  // P moved on, and the refusal shows in the view, above the photo, as an alert. The error panel
  // is counted, not every alert: the toast repeats its own text in a hidden one (errorBanners).
  await expect(bar(page)).toContainText(second.name)
  const inView = large(page).locator('[data-part="error"]')
  await expect(inView).toHaveCount(1)
  await expect(inView).toHaveAttribute('role', 'alert')
  await expect(inView).toContainText(`The keep for ${first.name} wasn’t saved.`)
  await expect(inView).toContainText(`${first.name} is still undecided.`)
  await expect(inView).toContainText('Another process holds the catalogue. Try again.')
  await expect(large(page).locator('[data-part="toast"]')).toHaveCount(0)
  // One copy on the page: the sheet under the view leaves its own out while the view is open.
  await expect(errorBanners(page)).toHaveCount(1)
  const said = await inView.innerText()

  // Show shot puts the refused shot on screen, still large.
  await inView.getByRole('button', { name: 'Show shot' }).click()
  await expect(bar(page)).toContainText(first.name)
  await expect(large(page)).toBeVisible()

  // Back on the sheet the same words stand above it.
  await page.keyboard.press('Escape')
  await expect(large(page)).toHaveCount(0)
  await expect(errorBanners(page)).toHaveCount(1)
  expect(await errorBanners(page).innerText()).toBe(said)

  // And Retry keep works from the view.
  await page.unroute('**/api/shots/*/decision')
  await page.keyboard.press('e')
  await large(page).getByRole('button', { name: 'Retry keep' }).click()
  await expect(large(page).locator('[data-part="error"]')).toHaveCount(0)
  await expect(bar(page)).toContainText('Kept')
  await expect.poll(async () => shotOf(await apiRoll(freshDemo), first.id).decision).toBe('keep')
})

test('Approve roll from the palette over the view leaves focus on Cancel', async ({
  page,
  freshDemo,
}) => {
  await openSheet(page, freshDemo)
  await page.keyboard.press('p')
  await page.keyboard.press('e')
  await expect(large(page)).toBeVisible()
  await page.keyboard.press('Control+k')
  await page.keyboard.type('Approve roll')
  await page.keyboard.press('Enter')

  await expect(large(page)).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Cancel' })).toBeFocused()
  // Focus stays there once the view's own clean-up has run.
  await settled(page)
  await page.evaluate(() => new Promise((resolve) => setTimeout(resolve, 100)))
  await expect(page.getByRole('button', { name: 'Cancel' })).toBeFocused()
})

test('the toast is one toast: it moves into the view and back, and is not shown afresh', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)
  await page.keyboard.press('p')
  const toast = page.locator('[data-part="toast"]')
  await expect(toast).toContainText(`Kept ${order[0]!.name}.`)
  // A mark on the element: a toast drawn afresh would not carry it.
  await toast.evaluate((element) => element.setAttribute('data-mark', 'first'))

  await page.keyboard.press('e')
  await expect(large(page).locator('[data-part="toast"][data-mark="first"]')).toHaveCount(1)
  await page.keyboard.press('Escape')
  await expect(large(page)).toHaveCount(0)
  await expect(page.locator('[data-part="toast"][data-mark="first"]')).toHaveCount(1)
  await expect(toast).toHaveCount(1)
})

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('a tap on the shot detail’s photo opens nothing: the palette is the way in', async ({
    page,
    demo,
  }) => {
    const order = readingOrder(await apiRoll(demo))
    await openSheet(page, demo)
    await page.getByRole('button', { name: 'Open shot' }).click()
    await expect(page.getByRole('heading', { level: 1 })).toContainText(order[0]!.name)

    await page.locator('[data-part="detail-photo"]').click()
    await expect(large(page)).toHaveCount(0)
    // The screen still takes taps: nothing covers it.
    await page.getByRole('button', { name: 'Next shot' }).click()
    await expect(page.getByRole('heading', { level: 1 })).toContainText(order[1]!.name)

    await page.getByRole('button', { name: 'Commands' }).click()
    await page.getByRole('option', { name: 'View full screen' }).click()
    await expect(large(page)).toBeVisible()
    await expect(bar(page)).toContainText(order[1]!.name)
  })
})

test('at 1440 by 900 the photo is fitted whole above the bar, as the mockup measures it', async ({
  page,
  demo,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await openSheet(page, demo)
  await page.keyboard.press('e')
  await settled(page)
  const photo = (await page.locator('[data-part="large-photo"]').boundingBox())!
  const barBox = (await bar(page).boundingBox())!
  // The mockup: 1246 by 831px. The app's bar is the ShortcutBar's height.
  expect(Math.round(photo.height)).toBe(Math.round(barBox.y - 32))
  expect(Math.abs(photo.width - photo.height * 1.5)).toBeLessThan(1)
  expect(Math.abs(photo.width - 1246)).toBeLessThan(8)
})

for (const theme of ['light', 'dark'] as const) {
  test(`axe finds nothing in the large view, in the ${theme} theme`, async ({
    page,
    freshDemo,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    await openSheet(page, freshDemo)
    await page.evaluate((to) => document.documentElement.setAttribute('data-theme', to), theme)
    await page.keyboard.press('e')
    await page.keyboard.press('p') // with the toast on screen too
    await expect(large(page).locator('[data-part="toast"]')).toBeVisible()
    await settled(page)
    const result = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze()
    expect(result.violations.map((each) => each.id)).toEqual([])
  })

  test(`axe finds nothing in the large view with a refused decision, in the ${theme} theme`, async ({
    page,
    freshDemo,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    await openSheet(page, freshDemo)
    await page.evaluate((to) => document.documentElement.setAttribute('data-theme', to), theme)
    await page.route('**/api/shots/*/decision', (route) =>
      route.fulfill({
        status: 503,
        json: { error: { code: 'catalogue_busy', message: 'Busy.', hint: 'Try again.' } },
      }),
    )
    await page.keyboard.press('e')
    await page.keyboard.press('p')
    await expect(large(page).locator('[data-part="error"]')).toHaveCount(1)
    await settled(page)
    const result = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze()
    expect(result.violations.map((each) => each.id)).toEqual([])
  })
}
