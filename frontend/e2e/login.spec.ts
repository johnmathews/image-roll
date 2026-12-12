// W12: the login screen, on a server that asks for the demo login. Every test here starts
// logged out: the fixtures sign a browser in, so each one signs out first.
import type { Page } from '@playwright/test'

import { DEMO_LOGIN, type Demo, startDemo } from './support/demo.ts'
import {
  DEMO_ROLL,
  apiRoll,
  errorBanners,
  expect,
  focusedId,
  openSheet,
  readingOrder,
  shotOf,
  sheetUrl,
  signOut,
  test,
  tile,
} from './support/fixtures.ts'

const userName = (page: Page) => page.getByLabel('User name')
const password = (page: Page) => page.getByLabel('Password')
const logInButton = (page: Page) => page.getByRole('button', { name: 'Log in' })
const loginScreen = (page: Page) => page.locator('#login-screen')

/** Opens an address of a demo with no session in the browser. */
async function openLoggedOut(page: Page, demo: Demo, path = '/'): Promise<void> {
  await signOut(page.context())
  await page.goto(`${demo.url}${path}`)
  await expect(loginScreen(page)).toBeVisible()
}

async function typeLogin(page: Page, pass: string = DEMO_LOGIN.password): Promise<void> {
  await userName(page).fill(DEMO_LOGIN.username)
  await password(page).fill(pass)
}

/** What the API answers this browser for the roll list: 200 with a session, 401 without. */
const rollsStatus = (page: Page): Promise<number> =>
  page.evaluate(async () => (await fetch('/api/rolls')).status)

test('logged out, the app shows the login screen; demo logs in to the roll list; Log out returns to the login screen', async ({
  page,
  freshDemo,
}) => {
  await openLoggedOut(page, freshDemo)

  // The login screen and nothing of the app: no roll list, no shots, no message yet.
  await expect(page).toHaveURL(`${freshDemo.url}/login`)
  await expect(page.getByRole('heading', { level: 1, name: 'image-roll' })).toBeVisible()
  await expect(userName(page)).toBeFocused()
  await expect(page.getByRole('navigation', { name: 'Rolls' })).toHaveCount(0)
  await expect(page.locator('[data-shot-id]')).toHaveCount(0)
  await expect(errorBanners(page)).toHaveCount(0)
  expect(await rollsStatus(page)).toBe(401)

  await typeLogin(page)
  await logInButton(page).click()

  // The roll list, with the demo roll opened as the newest roll in review.
  await expect(page.getByRole('navigation', { name: 'Rolls' }).getByRole('link')).toContainText(
    DEMO_ROLL,
  )
  await expect(page).toHaveURL(sheetUrl(freshDemo))
  await expect(page.locator('[data-shot-id]').first()).toBeVisible()
  await expect(loginScreen(page)).toHaveCount(0)
  expect(await rollsStatus(page)).toBe(200)

  await page.keyboard.press('Control+k')
  await page.getByRole('option', { name: 'Log out' }).click()

  await expect(loginScreen(page)).toBeVisible()
  await expect(page).toHaveURL(`${freshDemo.url}/login`)
  await expect(page.locator('[data-shot-id]')).toHaveCount(0)
  await expect(userName(page)).toBeFocused()
  await expect(userName(page)).toHaveValue('')
  // The session is gone from the browser, not only from the screen.
  expect(await rollsStatus(page)).toBe(401)
})

test('a wrong password says what happened and what to do, and never which of the two was wrong', async ({
  page,
  freshDemo,
}) => {
  await openLoggedOut(page, freshDemo)
  await typeLogin(page, 'not-the-password')
  await password(page).press('Enter')

  const message = errorBanners(page)
  await expect(message).toHaveCount(1)
  await expect(message).toHaveAttribute('role', 'alert')
  await expect(message).toContainText('The login didn’t work.')
  await expect(message).toContainText(
    'The user name or the password is wrong. Check both, then log in again.',
  )
  // The user name stays, the password is emptied and has focus, and the reader is still out.
  await expect(userName(page)).toHaveValue(DEMO_LOGIN.username)
  await expect(password(page)).toHaveValue('')
  await expect(password(page)).toBeFocused()
  await expect(loginScreen(page)).toBeVisible()
  expect(await rollsStatus(page)).toBe(401)

  // A wrong user name with the right password reads exactly the same.
  const wrongPassword = await message.innerText()
  await userName(page).fill('someone-else')
  await password(page).fill(DEMO_LOGIN.password)
  await logInButton(page).click()
  await expect(password(page)).toHaveValue('')
  await expect(userName(page)).toHaveValue('someone-else')
  expect(await message.innerText()).toBe(wrongPassword)

  // The right pair then works, and the message goes with the screen.
  await typeLogin(page)
  await password(page).press('Enter')
  await expect(page).toHaveURL(sheetUrl(freshDemo))
  await expect(errorBanners(page)).toHaveCount(0)
})

test('an empty field is said before anything is sent', async ({ page, freshDemo }) => {
  await openLoggedOut(page, freshDemo)
  let sent = 0
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/api/session')) sent += 1
  })

  await userName(page).fill(DEMO_LOGIN.username)
  await logInButton(page).click()

  await expect(errorBanners(page)).toContainText('The login wasn’t sent.')
  await expect(errorBanners(page)).toContainText(
    'The user name or the password is empty. Fill in both, then log in.',
  )
  await expect(password(page)).toBeFocused()
  expect(sent).toBe(0)
})

test('a login leads back to the address that was asked for', async ({ page, freshDemo }) => {
  const shot = readingOrder(await apiRoll(freshDemo))[3]!
  const address = `/rolls/${DEMO_ROLL}/shots/${shot.id}`

  await openLoggedOut(page, freshDemo, address)
  await expect(page).toHaveURL(`${freshDemo.url}/login?next=${address}`)

  await typeLogin(page)
  await password(page).press('Enter')

  await expect(page).toHaveURL(`${freshDemo.url}${address}`)
  await expect(page.getByRole('heading', { level: 1 })).toContainText(shot.name)
})

test('a session that ends during a review sends the reader to log in, and the unsaved decision is said on the way back', async ({
  page,
  freshDemo,
}) => {
  await openSheet(page, freshDemo)
  const id = await focusedId(page)
  await expect(tile(page, id)).toHaveAttribute('data-state', 'undecided')

  // The session runs out, and the reader rejects a shot without knowing.
  await signOut(page.context())
  await page.keyboard.press('x')

  await expect(loginScreen(page)).toBeVisible()
  await expect(page).toHaveURL(`${freshDemo.url}/login?next=/rolls/${DEMO_ROLL}`)
  await typeLogin(page)
  await password(page).press('Enter')

  // Back on the sheet: the shot shows what the server holds, and the screen says what was lost.
  await expect(page).toHaveURL(sheetUrl(freshDemo))
  await expect(tile(page, id)).toHaveAttribute('data-state', 'undecided')
  await expect(errorBanners(page)).toContainText('The reject for DEMO0001 wasn’t saved.')
  expect(shotOf(await apiRoll(freshDemo), id).decision).toBe('undecided')
  expect((await apiRoll(freshDemo)).roll.counts.rejected).toBe(0)

  // Retry reject now saves it.
  await errorBanners(page).getByRole('button', { name: 'Retry reject' }).click()
  await expect.poll(async () => shotOf(await apiRoll(freshDemo), id).decision).toBe('reject')
  await expect(tile(page, id)).toHaveAttribute('data-state', 'reject')
  await expect(errorBanners(page)).toHaveCount(0)
})

test('a login the server makes wait says that it is waiting, without a time', async ({
  page,
  freshDemo,
}) => {
  // Five failures in a row: the server makes the next attempt wait 1 second (docs/api.md §1.2).
  for (let attempt = 0; attempt < 5; attempt += 1) {
    const answer = await fetch(`${freshDemo.url}/api/session`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: DEMO_LOGIN.username, password: 'not-the-password' }),
    })
    expect(answer.status).toBe(401)
  }
  await openLoggedOut(page, freshDemo)
  await typeLogin(page)
  // Hold the server's answer until the test has looked at the waiting screen.
  let release = (): void => {}
  const looked = new Promise<void>((done) => (release = done))
  await page.route('**/api/session', async (route) => {
    if (route.request().method() !== 'POST') return route.continue()
    const response = await route.fetch()
    await looked
    await route.fulfill({ response })
  })
  await password(page).press('Enter')

  // At once: the button says what is happening.
  await expect(page.getByRole('button', { name: 'Logging in…' })).toHaveAttribute(
    'aria-busy',
    'true',
  )
  await expect(errorBanners(page)).toHaveCount(0)

  // After a second with no answer: the message, and the button switched off.
  const message = errorBanners(page)
  await expect(message).toContainText('The login is waiting for the server.')
  await expect(message).toContainText(
    'After 5 failed logins in a row, the server makes each new one wait, for up to 30 seconds.',
  )
  await expect(logInButton(page)).toBeDisabled()
  // The server gives no time left, so the screen counts nothing down.
  expect(await message.innerText()).not.toMatch(/\d:\d\d/)
  await expect(userName(page)).toHaveValue(DEMO_LOGIN.username)

  release()
  // The wait over, the right password logs in.
  await expect(page).toHaveURL(sheetUrl(freshDemo))
})

test('a logout the server did not confirm says the reader is still logged in, and Retry log out works', async ({
  page,
  freshDemo,
}) => {
  await openSheet(page, freshDemo)
  await page.route('**/api/session', (route) =>
    route.request().method() === 'DELETE' ? route.abort() : route.continue(),
  )
  await page.keyboard.press('Control+k')
  await page.getByRole('option', { name: 'Log out' }).click()

  const message = page.locator('#logout-message')
  await expect(message).toContainText('The logout didn’t work.')
  await expect(message).toContainText('The server didn’t answer. This browser is still logged in.')
  // Still in the app, and still logged in.
  await expect(page).toHaveURL(sheetUrl(freshDemo))
  await expect(page.locator('[data-shot-id]').first()).toBeVisible()
  expect(await rollsStatus(page)).toBe(200)

  await page.unroute('**/api/session')
  await message.getByRole('button', { name: 'Retry log out' }).click()

  await expect(loginScreen(page)).toBeVisible()
  expect(await rollsStatus(page)).toBe(401)
})

test('the command palette does not open on the login screen', async ({ page, freshDemo }) => {
  await openLoggedOut(page, freshDemo)
  await page.keyboard.press('Control+k')
  await typeLogin(page)
  await expect(page.getByRole('dialog')).toHaveCount(0)

  await password(page).press('Enter')
  // Nor is it left open for the app behind the login.
  await expect(page.locator('[data-shot-id]').first()).toBeVisible()
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

test('on a phone the fields and the button are 44px tall, and on a desktop 32px and 28px', async ({
  page,
  freshDemo,
}) => {
  const heights = async (): Promise<number[]> =>
    Promise.all(
      [userName(page), password(page), logInButton(page)].map(
        async (each) => (await each.boundingBox())!.height,
      ),
    )
  await openLoggedOut(page, freshDemo)
  expect(await heights()).toEqual([32, 32, 28])

  await page.setViewportSize({ width: 390, height: 760 })
  expect(await heights()).toEqual([44, 44, 44])
  // 16px text, so a phone does not zoom the page when a field takes focus.
  expect(await userName(page).evaluate((field) => getComputedStyle(field).fontSize)).toBe('16px')
  const panel = (await page.locator('#login-form').boundingBox())!
  const button = (await logInButton(page).boundingBox())!
  expect(button.width).toBeGreaterThan(panel.width - 60)
})

test.describe('a server with no login', () => {
  let open: Demo

  test.beforeAll(async () => {
    open = await startDemo({ login: false })
  })
  test.afterAll(async () => {
    await open.stop()
  })

  test('opens on the roll with no login screen and no Log out command', async ({ page }) => {
    await page.goto(open.url)

    await expect(page).toHaveURL(sheetUrl(open))
    await expect(page.locator('[data-shot-id]').first()).toBeVisible()
    await expect(loginScreen(page)).toHaveCount(0)

    await page.keyboard.press('Control+k')
    await expect(page.getByRole('option', { name: 'Switch to light theme' })).toBeVisible()
    await expect(page.getByRole('option', { name: 'Log out' })).toHaveCount(0)
  })

  test('has no login screen at its address either', async ({ page }) => {
    await page.goto(`${open.url}/login`)

    await expect(page).toHaveURL(sheetUrl(open))
    await expect(loginScreen(page)).toHaveCount(0)
  })
})

test('a logged-in reader who opens the login address goes on to the app', async ({
  page,
  demo,
}) => {
  await page.goto(`${demo.url}/login`)

  await expect(page).toHaveURL(sheetUrl(demo))
  await expect(loginScreen(page)).toHaveCount(0)
})
