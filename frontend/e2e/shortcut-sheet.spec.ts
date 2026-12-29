// W3 (mockup 261213-shortcut-sheet, A): `?` opens the sheet of keyboard shortcuts, ⌘K stays the
// palette, named Commands, and the new keys ⇧A, ⇧J, ⇧K, ⇧T and G then R or C. No test here clicks
// but the one for the Close button.
import AxeBuilder from '@axe-core/playwright'
import type { Page } from '@playwright/test'

import {
  DEMO_ROLL,
  apiRoll,
  errorBanners,
  expect,
  focusedId,
  focusedShot,
  openSheet,
  readingOrder,
  settled,
  test,
  tile,
} from './support/fixtures.ts'

const sheet = (page: Page) => page.getByRole('dialog', { name: 'Keyboard shortcuts' })
const rowNames = (page: Page) =>
  sheet(page).locator('[data-part="shortcut-row"] [data-part="name"]')

/** The distinct left edges of the groups: one per column. */
const columns = (page: Page): Promise<number> =>
  sheet(page)
    .locator('section')
    .evaluateAll(
      (sections) =>
        new Set(sections.map((section) => Math.round(section.getBoundingClientRect().left))).size,
    )

async function violations(page: Page): Promise<string[]> {
  const found = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  return found.violations.map(
    (violation) =>
      `${violation.id}: ${violation.nodes.map((node) => node.target.join(' ')).join(', ')}`,
  )
}

test('? opens the sheet; words and one character narrow it; Esc gives focus back to the shot', async ({
  page,
  demo,
}) => {
  const order = readingOrder(await apiRoll(demo)).map((shot) => shot.id)
  await openSheet(page, demo)
  await page.keyboard.press('l')

  await page.keyboard.press('?')
  await expect(sheet(page)).toBeVisible()
  const field = sheet(page).getByRole('textbox', { name: 'Find a shortcut' })
  await expect(field).toBeFocused()
  await expect(sheet(page).locator('section h3')).toHaveText([
    'Moving',
    'Deciding',
    'Viewing',
    'Going to',
    'Editing',
    'Cropping',
    'Presets',
    'Define preset',
    'App',
  ])

  await page.keyboard.type('full')
  // Back to contact sheet's note names full screen: G goes back from there too (call 88).
  await expect(rowNames(page)).toHaveText(['Full screen', 'Back to contact sheet'])
  await expect(sheet(page).locator('[data-part="shortcut-row"] kbd')).toHaveText(['E', 'Esc', 'G'])
  await expect(sheet(page).locator('mark')).toHaveText(['Full', 'full'])

  await field.fill('g')
  await expect(rowNames(page)).toHaveText([
    'Back to contact sheet',
    'Roll list',
    'Contact sheet',
    'Settings',
    'Profile',
  ])
  await expect(sheet(page).locator('kbd[data-found]')).toHaveCount(5)

  await field.fill('rotate')
  await expect(sheet(page)).toContainText('No shortcut matches “rotate”.')

  // Typing in the filter is typing: P keeps nothing.
  await field.fill('')
  await page.keyboard.type('p')
  await expect(page.locator('[data-count="kept"] b')).toHaveText('0')

  await page.keyboard.press('Escape')
  await expect(sheet(page)).toBeHidden()
  await expect(focusedShot(page)).toBeFocused()
  expect(await focusedId(page)).toBe(order[1])
})

test('Close gives focus back to the shot too, and a held ? opens the sheet once', async ({
  page,
  demo,
}) => {
  await openSheet(page, demo)
  await page.keyboard.down('Shift')
  await page.keyboard.down('?')
  await page.keyboard.down('?') // repeats land in the filter, which takes no held ?
  await page.keyboard.down('?')
  await page.keyboard.up('?')
  await page.keyboard.up('Shift')
  await expect(sheet(page)).toBeVisible()
  await expect(sheet(page).getByRole('textbox', { name: 'Find a shortcut' })).toHaveValue('')
  await sheet(page).getByRole('button', { name: 'Close' }).click()
  await expect(sheet(page)).toBeHidden()
  await expect(focusedShot(page)).toBeFocused()
})

test('⌘K is the palette, named Commands; its Keyboard shortcuts row opens the sheet, and back', async ({
  page,
  demo,
}) => {
  await openSheet(page, demo)
  await page.keyboard.press('Control+k')
  const palette = page.getByRole('dialog', { name: 'Commands', exact: true })
  await expect(palette).toBeVisible()
  await expect(palette.getByText('Commands', { exact: true }).first()).toBeVisible()
  await expect(palette.getByRole('option', { name: /Approve roll/ })).toContainText(/⇧A|Shift A/)
  await expect(palette.getByRole('option', { name: /Roll list/ })).toContainText('then')

  await page.keyboard.type('short')
  await expect(palette.getByRole('option')).toHaveText([/Keyboard shortcuts/])
  await page.keyboard.press('Enter')
  await expect(palette).toBeHidden()
  await expect(sheet(page)).toBeVisible()
  await expect(sheet(page).getByRole('textbox', { name: 'Find a shortcut' })).toBeFocused()

  // The sheet's foot names the palette, and ⌘K opens it from there: one window at a time.
  await expect(sheet(page).locator('footer')).toContainText('Commands')
  await page.keyboard.press('Control+k')
  await expect(sheet(page)).toBeHidden()
  await expect(palette).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(focusedShot(page)).toBeFocused()
})

test('the sheet sits in five columns at 1440px, four at 1000px and one under 640px, clean to axe in both themes', async ({
  page,
  demo,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await openSheet(page, demo)
  await page.keyboard.press('?')
  await settled(page)
  expect(await columns(page)).toBe(5)
  const box = await sheet(page).boundingBox()
  expect(box!.y).toBe(56)
  expect(box!.width).toBeLessThanOrEqual(1240)

  for (const theme of ['dark', 'light'] as const) {
    await page.evaluate((to) => document.documentElement.setAttribute('data-theme', to), theme)
    await settled(page)
    expect(await violations(page), theme).toEqual([])
  }

  await page.setViewportSize({ width: 1000, height: 640 })
  await settled(page)
  expect(await columns(page)).toBe(4)

  await page.setViewportSize({ width: 600, height: 720 })
  await settled(page)
  expect(await columns(page)).toBe(1)
  const field = sheet(page).getByRole('textbox', { name: 'Find a shortcut' })
  expect((await field.boundingBox())!.height).toBe(44)
  await expect(field).toHaveCSS('font-size', '16px')
  await expect(sheet(page).locator('footer')).toBeHidden()
  expect(await violations(page)).toEqual([])
})

test('? Shortcuts is in the shortcut bar, and after G the bar lists where G goes', async ({
  page,
  demo,
}) => {
  // The page's clock stands still but where the test moves it, so G's 1.5 seconds pass when the
  // test says so and never between two keys.
  await page.clock.install()
  await openSheet(page, demo)
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000))
  const bar = page.locator('footer').filter({ hasText: 'Shortcuts' })
  await expect(bar).toContainText('Commands')

  await page.keyboard.press('g')
  const go = page.locator('[data-part="go"]')
  await expect(go).toHaveAttribute('aria-live', 'polite')
  await expect(go).toContainText('Roll list')
  await expect(go).toContainText('Contact sheet')
  await expect(go).toContainText('Cancel')
  // A stray G times out after 1.5 seconds, and the hints come back.
  await page.clock.runFor(1499)
  await expect(go).toContainText('Roll list')
  await page.clock.runFor(1)
  await expect(go).toHaveText('')
  await expect(bar).toContainText('Shortcuts')

  // After G, P is a place and not Keep shot: it opens Profile and keeps nothing.
  await page.keyboard.press('g')
  await expect(go).toContainText('Profile')
  await page.keyboard.press('p')
  await expect(page).toHaveURL(`${demo.url}/profile`)
  await expect(go).toHaveText('')
  await page.keyboard.press('g')
  await page.keyboard.press('c')
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))
  await expect(page.locator('[data-count="kept"] b')).toHaveText('0')
})

test('G then R shows the roll list, and G then C the contact sheet of the last roll open', async ({
  page,
  demo,
}) => {
  await openSheet(page, demo)
  await page.keyboard.press('g')
  await page.keyboard.press('r')
  await expect(page).toHaveURL(/\/rolls$/)

  await page.keyboard.press('g')
  await page.keyboard.press('c')
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))
  await expect(page.locator('[data-shot-id]').first()).toBeVisible()
})

// Call 88: in full screen and in the shot view G goes back to the grid at once, as Esc does, and
// the same press starts the G keys.
test('G goes back to the sheet at once from the large view and the shot view, and G then a place carries on', async ({
  page,
  demo,
}) => {
  const order = readingOrder(await apiRoll(demo)).map((shot) => shot.id)
  const large = page.getByRole('dialog', { name: /full screen/ })
  const onSheet = new RegExp(`/rolls/${DEMO_ROLL}$`)
  await openSheet(page, demo)
  await page.keyboard.press('l')

  // Full screen over the sheet: G closes it, with the same shot focused.
  await page.keyboard.press('e')
  await expect(large).toBeVisible()
  await page.keyboard.press('g')
  await expect(large).toBeHidden()
  await expect(tile(page, order[1]!)).toBeFocused()
  await expect(page.locator('[data-part="go"]')).toContainText('Roll list')
  await page.keyboard.press('Escape') // ends the G wait, and does nothing else

  // The shot view: G goes back to the sheet, as Esc does.
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(new RegExp(`/shots/${order[1]}$`))
  await page.keyboard.press('g')
  await expect(page).toHaveURL(onSheet)
  await expect(tile(page, order[1]!)).toBeFocused()
  await page.keyboard.press('Escape')

  // Full screen over the shot view: G goes all the way to the sheet, not to the shot view.
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/shots\//)
  await page.keyboard.press('e')
  await expect(large).toBeVisible()
  await page.keyboard.press('g')
  await expect(large).toBeHidden()
  await expect(page).toHaveURL(onSheet)
  await expect(tile(page, order[1]!)).toBeFocused()
  await page.keyboard.press('Escape')

  // G then R from full screen over the shot view, at keyboard speed, ends on the roll list.
  await page.keyboard.press('Enter')
  await page.keyboard.press('e')
  await expect(large).toBeVisible()
  await page.keyboard.press('g')
  await page.keyboard.press('r')
  await expect(page).toHaveURL(/\/rolls$/)

  // G then S from the shot view ends on Settings.
  await page.keyboard.press('g')
  await page.keyboard.press('c')
  await expect(page).toHaveURL(onSheet)
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/shots\//)
  await page.keyboard.press('g')
  await page.keyboard.press('s')
  await expect(page).toHaveURL(/\/settings$/)
})

test('G on the sheet only starts the G keys: nothing moves or closes', async ({ page, demo }) => {
  await openSheet(page, demo)
  const before = await focusedId(page)
  await page.keyboard.press('g')
  await expect(page.locator('[data-part="go"]')).toContainText('Roll list')
  await page.keyboard.press('Escape')
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))
  expect(await focusedId(page)).toBe(before)
})

test('⇧J and ⇧K move between rolls in the roll list’s order', async ({ page, demo }) => {
  // A second roll after the demo roll, in the list only: the sheet of it need not load.
  const next = '2026-12-12_demo_02'
  await page.route('**/api/rolls', async (route) => {
    const answer = await route.fetch()
    const { rolls } = (await answer.json()) as { rolls: { name: string }[] }
    await route.fulfill({
      response: answer,
      json: { rolls: [...rolls, { ...rolls[0]!, name: next }] },
    })
  })
  await openSheet(page, demo)

  await page.keyboard.press('Shift+J')
  await expect(page).toHaveURL(new RegExp(`/rolls/${next}$`))
  await page.keyboard.press('Shift+J') // the last roll: nothing
  await expect(page).toHaveURL(new RegExp(`/rolls/${next}$`))
  await page.keyboard.press('Shift+K')
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))
})

test('⇧T switches the theme, and again switches it back', async ({ page, demo }) => {
  await openSheet(page, demo)
  const theme = () => page.evaluate(() => document.documentElement.dataset.theme)
  const before = await theme()
  await page.keyboard.press('Shift+T')
  expect(await theme()).not.toBe(before)
  await page.keyboard.press('Shift+T')
  expect(await theme()).toBe(before)
})

test('⇧A then Esc cancels, with focus on the confirm button between', async ({ page, demo }) => {
  await openSheet(page, demo)
  await page.keyboard.press('Shift+A')
  await expect(page.locator('#approve-confirm')).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(page.locator('#approve-confirm')).toBeHidden()
  await expect(page.locator('#approve-roll')).toBeFocused()
  const roll = await apiRoll(demo)
  expect(roll.roll.state).not.toBe('approved')
})

test('⇧A from the large view lands on the confirm button too', async ({ page, demo }) => {
  await openSheet(page, demo)
  await page.keyboard.press('e')
  await expect(page.getByRole('dialog', { name: /full screen/ })).toBeVisible()
  await page.keyboard.press('Shift+A')
  await expect(page.getByRole('dialog', { name: /full screen/ })).toBeHidden()
  await expect(page.locator('#approve-confirm')).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(page.locator('#approve-roll')).toBeFocused()
})

test('⇧A from the shot view goes to the sheet with focus on the confirm button', async ({
  page,
  demo,
}) => {
  await openSheet(page, demo)
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/shots\//)
  await page.keyboard.press('Shift+A')
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))
  await expect(page.locator('#approve-confirm')).toBeFocused()
  await page.keyboard.press('Escape')
})

test('⇧A then ⏎ approves the roll', async ({ page, freshDemo }) => {
  await openSheet(page, freshDemo)
  await page.keyboard.press('p') // one shot kept, so the second press approves
  await expect(page.locator('[data-count="kept"] b')).toHaveText('1')
  await page.keyboard.press('Shift+A')
  await expect(page.locator('#approve-confirm')).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('[data-part="approve-result"]')).toContainText('Approved.')
  const roll = await apiRoll(freshDemo)
  expect(roll.roll.state).toBe('approved')
})

test('⇧A on a roll with nothing kept: the keep-nothing step has focus on Cancel, so ⏎ ⏎ never approves', async ({
  page,
  freshDemo,
}) => {
  await openSheet(page, freshDemo)
  await expect(page.locator('[data-count="kept"] b')).toHaveText('0')
  await page.keyboard.press('Shift+A')
  await expect(page.locator('#approve-confirm')).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('#approve-confirm')).toHaveText('Approve and keep nothing')
  await expect(page.locator('#approve-cancel')).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('#approve-roll')).toBeVisible()
  expect((await apiRoll(freshDemo)).roll.state).not.toBe('approved')
})

test('a press of Approve roll after ⇧A puts focus on Cancel', async ({ page, demo }) => {
  await openSheet(page, demo)
  await page.keyboard.press('Shift+A')
  await expect(page.locator('#approve-confirm')).toBeFocused()
  await page.keyboard.press('Escape')
  await page.locator('#approve-roll').click()
  await expect(page.locator('#approve-cancel')).toBeFocused()
  await page.keyboard.press('Escape')
})

test('a G before the palette opens leaves what is typed in it alone', async ({ page, demo }) => {
  await page.setViewportSize({ width: 900, height: 700 })
  await openSheet(page, demo)
  await page.keyboard.press('g')
  await page.getByRole('button', { name: 'Commands' }).first().click()
  const palette = page.getByRole('dialog', { name: 'Commands', exact: true })
  await expect(palette).toBeVisible()
  // Well inside G's 1.5 seconds.
  await page.keyboard.type('roll')
  await expect(palette.getByRole('textbox')).toHaveValue('roll', { timeout: 500 })
  await expect(page.locator('[data-part="go"]')).toHaveText('', { timeout: 500 })
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))
})

test('a held G keeps waiting for its place', async ({ page, demo }) => {
  await openSheet(page, demo)
  await page.keyboard.down('g')
  await page.keyboard.down('g')
  await page.keyboard.up('g')
  await expect(page.locator('[data-part="go"]')).toContainText('Roll list')
  await page.keyboard.press('r')
  await expect(page).toHaveURL(/\/rolls$/)
})

test('? over the large view, then Esc: focus is back in the large view, and Esc leaves it', async ({
  page,
  demo,
}) => {
  await openSheet(page, demo)
  await page.keyboard.press('e')
  const large = page.getByRole('dialog', { name: /full screen/ })
  await expect(large).toBeVisible()
  await page.keyboard.press('?')
  await expect(sheet(page)).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(sheet(page)).toBeHidden()
  await expect
    .poll(() => page.evaluate(() => document.activeElement?.closest('[role="dialog"]') !== null))
    .toBe(true)
  await expect(large).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(large).toBeHidden()
  await expect(focusedShot(page)).toBeFocused()
})

test('⇧A on an approved roll says why, as P does', async ({ page, freshDemo }) => {
  await openSheet(page, freshDemo)
  await page.keyboard.press('p')
  await page.keyboard.press('Shift+A')
  await page.keyboard.press('Enter')
  await expect(page.locator('[data-part="approve-result"]')).toContainText('Approved.')
  const toast = page
    .getByRole('region', { name: /Notifications/ })
    .getByText('Decisions on this roll can no longer change.')
  await expect(toast).toBeHidden()
  await page.keyboard.press('Shift+A')
  await expect(toast).toBeVisible()
})

test('⇧A with a change that wasn’t saved says Approve roll is off, and stays on the shot view', async ({
  page,
  demo,
}) => {
  await openSheet(page, demo)
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/shots\//)
  await page.route('**/api/shots/*/decision', (route) => route.abort())
  await page.keyboard.press('p')
  // The error, not any alert: the toast "Kept ..." is one too, and shows before the refusal.
  await expect(errorBanners(page)).toBeVisible()
  const here = page.url()
  await page.keyboard.press('Shift+A')
  await expect(
    page
      .getByRole('region', { name: /Notifications/ })
      .getByText(/Approve roll is off: 1 change wasn’t saved/),
  ).toBeVisible()
  expect(page.url()).toBe(here)
})
