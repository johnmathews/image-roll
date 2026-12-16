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
  lines,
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

  // The session runs out, and the reader keeps a shot without knowing.
  await signOut(page.context())
  await page.keyboard.press('p')

  await expect(loginScreen(page)).toBeVisible()
  await expect(page).toHaveURL(`${freshDemo.url}/login?next=/rolls/${DEMO_ROLL}`)
  await typeLogin(page)
  await password(page).press('Enter')

  // Back on the sheet: the shot shows what the server holds, and the screen says what was lost.
  await expect(page).toHaveURL(sheetUrl(freshDemo))
  await expect(tile(page, id)).toHaveAttribute('data-state', 'undecided')
  const shot = shotOf(await apiRoll(freshDemo), id)
  await expect(errorBanners(page)).toContainText(`The keep for ${shot.name} wasn’t saved.`)
  expect(shot.decision).toBe('undecided')
  expect((await apiRoll(freshDemo)).roll.counts.kept).toBe(0)

  // Retry keep now saves it.
  await errorBanners(page).getByRole('button', { name: 'Retry keep' }).click()
  await expect.poll(async () => shotOf(await apiRoll(freshDemo), id).decision).toBe('keep')
  await expect(tile(page, id)).toHaveAttribute('data-state', 'keep')
  await expect(errorBanners(page)).toHaveCount(0)
})

/** Fails that many logins through the API, each sent when the server takes one again. */
async function failLogins(demo: Demo, times: number): Promise<void> {
  for (let attempt = 0; attempt < times; attempt += 1) {
    const answer = await fetch(`${demo.url}/api/session`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: DEMO_LOGIN.username, password: 'not-the-password' }),
    })
    expect(answer.status).toBe(401)
    const { error } = (await answer.json()) as { error: { retry_after_seconds: number } }
    await new Promise((done) => setTimeout(done, error.retry_after_seconds * 1000))
  }
}

const countdown = (page: Page) => page.locator('#login-countdown')
const readOut = (page: Page) => page.locator('#login-read-out')

test('a login the server holds back counts the server’s seconds down, and at zero Log in works again', async ({
  page,
  freshDemo,
}) => {
  // Six failures in a row: the server's holds were 1 and 2 seconds, and the next is 4
  // (docs/api.md §1.2). Nothing here shortens them: the wait is the real server's.
  await failLogins(freshDemo, 6)
  await openLoggedOut(page, freshDemo)
  const sent: number[] = []
  page.on('response', (response) => {
    if (response.request().method() === 'POST' && response.url().endsWith('/api/session'))
      sent.push(response.status())
  })
  // Every text the count shows, as the page shows it, so no second can be missed here.
  await page.evaluate(() => {
    const shown: string[] = []
    Object.assign(window, { shown })
    new MutationObserver(() => {
      const text = document.querySelector('#login-countdown')?.textContent?.trim()
      if (text !== undefined && text !== shown.at(-1)) shown.push(text)
    }).observe(document.body, { subtree: true, childList: true, characterData: true })
  })
  await typeLogin(page, 'not-the-password')
  await logInButton(page).click()

  // The seventh failure. The message says the login is paused, why, and what to do.
  const message = errorBanners(page)
  await expect(message).toContainText('The login is paused.')
  await expect(lines(message)).toHaveText([
    'The login is paused.',
    'The user name or the password is wrong.',
    'After 5 failed logins in a row, the server makes the next one wait.',
    'Check both, then log in again when the time is up.',
  ])
  // The count is in plain words, and the button is off while it runs.
  await expect(countdown(page)).toHaveText(/^[1-4] seconds? left$/)
  await expect(logInButton(page)).toBeDisabled()
  // The button cannot hold focus while it is off, so the password field has it.
  await expect(password(page)).toBeFocused()
  await expect(password(page)).toHaveValue('')
  await expect(userName(page)).toHaveValue(DEMO_LOGIN.username)

  // A screen reader hears the message once, with the first figure, and not every second:
  // the count that changes is hidden from it.
  await expect(message).toHaveAttribute('role', 'alert')
  await expect(countdown(page)).toHaveAttribute('aria-hidden', 'true')
  await expect(message.locator('.sr-only')).toHaveText('4 seconds left')
  await expect(readOut(page)).toHaveText('')

  // ⏎ during the wait sends nothing.
  await password(page).fill(DEMO_LOGIN.password)
  await password(page).press('Enter')

  // At zero the message goes, the button works, and focus has not moved.
  await expect(message).toHaveCount(0)
  expect(sent).toEqual([401])
  // It began at the server's 4 seconds and went down by one each second, to 1 and no further.
  expect(await page.evaluate(() => (window as unknown as { shown: string[] }).shown)).toEqual([
    '4 seconds left',
    '3 seconds left',
    '2 seconds left',
    '1 second left',
  ])
  await expect(logInButton(page)).toBeEnabled()
  await expect(readOut(page)).toHaveText('The wait is over. Log in again.')
  await expect(readOut(page)).toHaveAttribute('role', 'status')
  await expect(password(page)).toBeFocused()

  await logInButton(page).click()
  await expect(page).toHaveURL(sheetUrl(freshDemo))
  // The server took the login the screen let through: it was not early.
  expect(sent).toEqual([401, 200])
})

test('a reader who opens the page during a hold learns the wait from the server’s refusal', async ({
  page,
  freshDemo,
}) => {
  // Seven failures: the server takes no login for 4 seconds.
  await failLogins(freshDemo, 6)
  const last = await fetch(`${freshDemo.url}/api/session`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: DEMO_LOGIN.username, password: 'not-the-password' }),
  })
  expect(last.status).toBe(401)

  // A fresh page knows of no wait. The right password, sent early, is refused unchecked.
  await openLoggedOut(page, freshDemo)
  await expect(errorBanners(page)).toHaveCount(0)
  await typeLogin(page)
  const refusal = page.waitForResponse(
    (response) => response.request().method() === 'POST' && response.url().endsWith('/api/session'),
  )
  await password(page).press('Enter')
  const refused = await refusal
  expect(refused.status()).toBe(429)
  const { error } = (await refused.json()) as {
    error: { code: string; retry_after_seconds: number }
  }
  expect(error.code).toBe('login_held')

  const message = errorBanners(page)
  await expect(message).toContainText('The login is paused.')
  await expect(lines(message)).toHaveText([
    'The login is paused.',
    'This login wasn’t checked.',
    'After 5 failed logins in a row, the server makes the next one wait.',
    'Log in again when the time is up.',
  ])
  // The figure read out with the message is the one the server gave, whatever it was.
  await expect(message.locator('.sr-only')).toHaveText(
    error.retry_after_seconds === 1 ? '1 second left' : `${error.retry_after_seconds} seconds left`,
  )
  await expect(logInButton(page)).toBeDisabled()
  // Not checked, so nothing typed is thrown away, and the reader is still out.
  await expect(userName(page)).toHaveValue(DEMO_LOGIN.username)
  await expect(password(page)).toHaveValue(DEMO_LOGIN.password)
  expect(await rollsStatus(page)).toBe(401)

  // When the count ends, the same press logs in.
  await expect(logInButton(page)).toBeEnabled()
  await password(page).press('Enter')
  await expect(page).toHaveURL(sheetUrl(freshDemo))
})

test('the count sits inside the message on a phone, and nothing on the screen moves with reduced motion', async ({
  page,
  freshDemo,
}) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.setViewportSize({ width: 390, height: 760 })
  await failLogins(freshDemo, 6)
  await openLoggedOut(page, freshDemo)
  await typeLogin(page, 'not-the-password')
  await logInButton(page).click()

  await expect(countdown(page)).toHaveText(/^[1-4] seconds? left$/)
  const box = (await errorBanners(page).boundingBox())!
  const count = (await countdown(page).boundingBox())!
  expect(count.x).toBeGreaterThanOrEqual(box.x)
  expect(count.x + count.width).toBeLessThanOrEqual(box.x + box.width)
  expect(box.x + box.width).toBeLessThanOrEqual(390)
  // The count changes as text. Nothing animates it, with or without reduced motion.
  const moves = (): Promise<string> =>
    countdown(page).evaluate((count) => {
      const style = getComputedStyle(count)
      return `${style.animationName} ${style.transitionDuration} ${count.getAnimations().length}`
    })
  expect(await moves()).toBe('none 0s 0')
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  expect(await moves()).toBe('none 0s 0')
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
  await expect(lines(message).nth(1)).toHaveText('The server didn’t answer.')
  await expect(lines(message).nth(2)).toHaveText('This browser is still logged in.')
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
