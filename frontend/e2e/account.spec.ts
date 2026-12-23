// W5 (mockup 261213-account-settings-profile, 1A and 2A): the account's three rows, the Profile
// page that changes the password, and the Settings page, against a real server.
//
// The test that changes the password does it on a fresh demo of its own (`freshDemo`), so no
// other test meets the new password: every other server still takes demo / demo-password.
import type { Page } from '@playwright/test'

import { DEMO_LOGIN, type Demo, startDemo } from './support/demo.ts'
import { DEMO_ROLL, expect, lines, openSheet, sheetUrl, signIn, test } from './support/fixtures.ts'

const NEW_PASSWORD = 'a long new pass phrase'

const accountRows = (page: Page) => page.getByRole('navigation', { name: 'Account' })
const field = (page: Page, label: string) => page.getByLabel(label, { exact: true })

async function fillPassword(page: Page, current: string, next: string, again = next) {
  await field(page, 'Current password').fill(current)
  await field(page, 'New password').fill(next)
  await field(page, 'New password again').fill(again)
}

test('W5 criterion 1: changing the password keeps this browser in, logs every other out, and the new one logs in', async ({
  page,
  browser,
  freshDemo,
}) => {
  await page.goto(`${freshDemo.url}/profile`)
  await expect(page.locator('#profile-title')).toBeFocused()
  await expect(page.locator('#profile-title')).toHaveText('demo')
  await expect(page.locator('#profile-facts')).toContainText('The one set in the settings file')

  await fillPassword(page, DEMO_LOGIN.password, NEW_PASSWORD)
  await page.getByRole('button', { name: 'Change password' }).click()

  // The result is a status list, plain: a heading and three facts.
  const result = page.locator('#password-result')
  await expect(result).toHaveAttribute('role', 'status')
  await expect(lines(result)).toHaveText([
    'Password changed.',
    'This browser stays logged in.',
    'Every other browser and device is logged out.',
    'Each of them logs in again with the new password.',
  ])
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(field(page, 'Current password')).toHaveValue('')
  await expect(page.locator('#profile-facts')).toContainText('Changed here on')
  await expect(page.locator('#profile-facts')).toContainText(
    'The catalogue holds it now. The settings file’s password no longer logs in.',
  )

  // This browser stays in: its new cookie is good.
  expect(await page.evaluate(async () => (await fetch('/api/rolls')).status)).toBe(200)

  // Another browser that held the old session is logged out at its next request.
  const other = await browser.newContext()
  await signIn(other, freshDemo)
  const otherPage = await other.newPage()
  await otherPage.goto(sheetUrl(freshDemo))
  await expect(otherPage.locator('#login-screen')).toBeVisible()
  // The old password no longer logs in there; the new one does.
  await otherPage.getByLabel('User name').fill(DEMO_LOGIN.username)
  await otherPage.getByLabel('Password').fill(DEMO_LOGIN.password)
  await otherPage.getByRole('button', { name: 'Log in' }).click()
  await expect(otherPage.getByRole('alert')).toContainText('The login didn’t work.')
  await other.close()

  // Log out from the row, with no question, then log in with the new password.
  await accountRows(page).getByRole('button', { name: 'Log out' }).click()
  await expect(page.locator('#login-screen')).toBeVisible()
  await expect(page.getByLabel('User name')).toBeFocused()
  await page.getByLabel('User name').fill(DEMO_LOGIN.username)
  await page.getByLabel('Password').fill(NEW_PASSWORD)
  await page.getByRole('button', { name: 'Log in' }).click()
  await expect(page.locator('#login-screen')).toHaveCount(0)
  await expect(page.getByRole('navigation', { name: 'Rolls' })).toBeVisible()
})

test('W5 criterion 2: a 9-character password is turned down in the browser, with the count', async ({
  page,
  demo,
}) => {
  let sent = 0
  await page.route('**/api/account/password', async (route) => {
    sent += 1
    await route.continue()
  })
  await page.goto(`${demo.url}/profile`)
  await fillPassword(page, DEMO_LOGIN.password, 'nine char')
  await field(page, 'New password again').press('Enter')

  const alert = page.getByRole('alert')
  await expect(lines(alert)).toHaveText([
    'The password wasn’t changed.',
    'The new password has 9 characters. It needs at least 15.',
  ])
  await expect(field(page, 'New password')).toBeFocused()
  await expect(field(page, 'New password')).toHaveValue('')
  await expect(field(page, 'New password again')).toHaveValue('')
  await expect(field(page, 'New password')).toHaveAccessibleDescription('At least 15 characters.')
  expect(sent).toBe(0)
})

test('a wrong current password is the server’s check: the field is emptied and takes focus', async ({
  page,
  freshDemo,
}) => {
  await page.goto(`${freshDemo.url}/profile`)
  await fillPassword(page, 'not-the-password', NEW_PASSWORD)
  await page.getByRole('button', { name: 'Change password' }).click()

  await expect(lines(page.getByRole('alert'))).toHaveText([
    'The password wasn’t changed.',
    'The current password is wrong. Type it again, then change the password.',
  ])
  await expect(field(page, 'Current password')).toHaveValue('')
  await expect(field(page, 'Current password')).toBeFocused()
  await expect(field(page, 'New password')).toHaveValue(NEW_PASSWORD)
})

test('W5 criterion 3: Settings lists each fact with its setting, and the theme switch works', async ({
  page,
  demo,
}) => {
  await page.goto(`${demo.url}/settings`)
  await expect(page.locator('#settings-title')).toBeFocused()
  await expect(page.locator('#settings-title')).toHaveText(/^image-roll \d+\.\d+\.\d+/)

  const facts = page.locator('#settings-server')
  for (const [name, setting] of [
    ['Photos', 'IMAGE_ROLL_PHOTOS_ROOT'],
    ['Immich server', 'IMAGE_ROLL_IMMICH_SERVER'],
    ['Immich API key', 'IMAGE_ROLL_IMMICH_API_KEY'],
    ['Documentation server', 'IMAGE_ROLL_DOCS_LINK_BASE'],
  ] as const) {
    const row = facts.locator('div').filter({ has: page.locator('dt', { hasText: name }) })
    await expect(row.locator('[data-part="where"]')).toContainText(setting)
  }
  await expect(facts).toContainText('Deleted 14 days after the upload finishes')
  await expect(facts).toContainText('End after 7 days unused, and 30 days after the login')
  await expect(page.locator('#settings-note')).toContainText('Set on the server, not here')

  const html = page.locator('html')
  const before = await html.getAttribute('data-theme')
  const after = before === 'dark' ? 'light' : 'dark'
  await page.getByRole('button', { name: `Switch to ${after} theme` }).click()
  await expect(html).toHaveAttribute('data-theme', after)
  await expect(page.locator('#settings-theme')).toContainText(after === 'dark' ? 'Dark' : 'Light')
  await expect(page.getByRole('button', { name: `Switch to ${before} theme` })).toBeVisible()
})

test.describe('at 1440px', () => {
  test.use({ viewport: { width: 1440, height: 900 } })

  test('the side column holds the four rows; the open page is marked; Esc goes back to the roll', async ({
    page,
    demo,
  }) => {
    await openSheet(page, demo)
    const rows = accountRows(page)
    await expect(rows.getByRole('listitem')).toHaveText([
      'Presets',
      'Profile',
      'Settings',
      'Log out',
    ])
    await expect(rows.locator('[aria-current="page"]')).toHaveCount(0)

    await rows.getByRole('link', { name: 'Profile' }).click()
    await expect(page).toHaveURL(`${demo.url}/profile`)
    await expect(rows.getByRole('link', { name: 'Profile' })).toHaveAttribute(
      'aria-current',
      'page',
    )
    // No roll is current while an account page is open.
    await expect(
      page.getByRole('navigation', { name: 'Rolls' }).locator('[aria-current="page"]'),
    ).toHaveCount(0)
    await expect(page).toHaveTitle('Profile · image-roll')

    await page.keyboard.press('Escape')
    await expect(page).toHaveURL(sheetUrl(demo))
  })

  test('G then S and G then P open the pages, the palette names both, and the sheet lists both', async ({
    page,
    demo,
  }) => {
    await openSheet(page, demo)
    await page.keyboard.press('g')
    await expect(page.locator('[data-part="go"]')).toContainText('SSettings')
    await page.keyboard.press('s')
    await expect(page).toHaveURL(`${demo.url}/settings`)

    await page.keyboard.press('g')
    await page.keyboard.press('p')
    await expect(page).toHaveURL(`${demo.url}/profile`)

    // On Profile the palette offers Settings and not itself.
    await page.keyboard.press('Control+k')
    await expect(page.getByRole('option', { name: /Open settings/ })).toBeVisible()
    await expect(page.getByRole('option', { name: /Open profile/ })).toHaveCount(0)
    await page.getByRole('option', { name: /Open settings/ }).click()
    await expect(page).toHaveURL(`${demo.url}/settings`)

    await page.keyboard.press('?')
    const sheet = page.getByRole('dialog')
    await expect(sheet.getByText('Settings', { exact: true })).toBeVisible()
    await expect(sheet.getByText('Profile', { exact: true })).toBeVisible()
    await page.keyboard.press('Escape')

    // Esc on Settings goes back to the roll open last.
    await page.keyboard.press('Escape')
    await expect(page).toHaveURL(`${demo.url}/rolls/${DEMO_ROLL}`)
  })
})

test('the wait after five wrong current passwords puts focus in the emptied current password', async ({
  page,
  freshDemo,
}) => {
  await page.goto(`${freshDemo.url}/profile`)
  const submit = page.locator('#password-submit')
  for (let tries = 0; tries < 8 && !(await submit.isDisabled()); tries += 1) {
    await fillPassword(page, `wrong-${tries}`, NEW_PASSWORD)
    await submit.click()
    await expect(page.getByRole('alert')).toBeVisible()
  }
  await expect(submit).toBeDisabled()
  await expect(page.locator('#password-countdown')).toBeVisible()
  await expect(field(page, 'Current password')).toBeFocused()
  await expect(field(page, 'Current password')).toHaveValue('')
})

test.describe('typed passwords stay', () => {
  test.use({ viewport: { width: 1440, height: 900 } })

  test('Esc and G then S or C leave Profile only once every field is empty', async ({
    page,
    demo,
  }) => {
    await openSheet(page, demo)
    await page.keyboard.press('g')
    await page.keyboard.press('p')
    await expect(page).toHaveURL(`${demo.url}/profile`)
    await fillPassword(page, DEMO_LOGIN.password, NEW_PASSWORD)
    await page.locator('#password-submit').focus()

    for (const keys of [['Escape'], ['g', 's'], ['g', 'c'], ['g', 'r']]) {
      for (const key of keys) await page.keyboard.press(key)
      await expect(page).toHaveURL(`${demo.url}/profile`)
    }
    await expect(field(page, 'Current password')).toHaveValue(DEMO_LOGIN.password)
    await expect(field(page, 'New password again')).toHaveValue(NEW_PASSWORD)

    // The sidebar is a choice the reader makes with the pointer: it still leaves.
    for (const label of ['Current password', 'New password', 'New password again']) {
      await field(page, label).fill('')
    }
    await page.locator('#password-submit').focus()
    await page.keyboard.press('Escape')
    await expect(page).toHaveURL(sheetUrl(demo))
  })
})

test.describe('a server with no login', () => {
  let open: Demo

  test.beforeAll(async () => {
    open = await startDemo({ login: false })
  })
  test.afterAll(async () => {
    await open.stop()
  })

  test('has Presets, Profile and Settings and no Log out row, beside the sheet and on the phone’s Rolls screen', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto(open.url)
    await expect(page.locator('[data-shot-id]').first()).toBeVisible()
    await expect(accountRows(page).getByRole('listitem')).toHaveText([
      'Presets',
      'Profile',
      'Settings',
    ])

    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto(`${open.url}/rolls`)
    const rows = page.getByRole('main').getByRole('navigation', { name: 'Account' })
    await expect(rows.getByRole('listitem')).toHaveText(['Presets', 'Profile', 'Settings'])
  })
})

test.describe('on a phone, 390px', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })

  test('the rows sit at the foot of the Rolls screen, 44px tall, and not in the top bar', async ({
    page,
    demo,
  }) => {
    await openSheet(page, demo)
    await expect(page.locator('aside').getByRole('navigation', { name: 'Account' })).toBeHidden()
    await page.locator('aside').getByRole('link', { name: 'Rolls' }).click()
    await expect(page).toHaveURL(`${demo.url}/rolls`)

    const rows = page.locator('main').getByRole('navigation', { name: 'Account' })
    await expect(rows.getByRole('listitem')).toHaveText([
      'Presets',
      'Profile',
      'Settings',
      'Log out',
    ])
    for (const row of await rows.locator('a, button').all()) {
      const box = await row.boundingBox()
      expect(box?.height).toBeGreaterThanOrEqual(44)
    }

    await rows.getByRole('link', { name: 'Settings' }).click()
    await expect(page).toHaveURL(`${demo.url}/settings`)
    // A phone has no keys: no shortcut bar.
    await expect(page.locator('footer').filter({ hasText: 'Commands' })).toBeHidden()
  })
})
