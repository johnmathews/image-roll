// W11 criterion 1, second half: J, K, P, X, Z and ⏎ work without a mouse. No test here clicks.
import {
  DEMO_ROLL,
  apiRoll,
  expect,
  focusedId,
  focusedShot,
  hasFocus,
  openSheet,
  readingOrder,
  test,
  tile,
} from './support/fixtures.ts'

test('J and K walk every shot across the groups and stop at the ends', async ({ page, demo }) => {
  const order = readingOrder(await apiRoll(demo)).map((shot) => shot.id)
  await openSheet(page, demo)
  expect(await focusedId(page)).toBe(order[0])

  const walked: number[] = [order[0]!]
  for (let press = 1; press < order.length; press += 1) {
    await page.keyboard.press('j')
    walked.push(await focusedId(page))
  }
  expect(walked).toEqual(order)

  await page.keyboard.press('j') // the last shot: J stays
  expect(await focusedId(page)).toBe(order.at(-1))
  await page.keyboard.press('k')
  expect(await focusedId(page)).toBe(order.at(-2))
  await page.keyboard.press('ArrowLeft')
  expect(await focusedId(page)).toBe(order.at(-3))
  await page.keyboard.press('ArrowRight')
  expect(await focusedId(page)).toBe(order.at(-2))
})

test('the focused shot holds the browser’s focus and the ring, and scrolls into view', async ({
  page,
  demo,
}) => {
  const order = readingOrder(await apiRoll(demo)).map((shot) => shot.id)
  await openSheet(page, demo)

  for (let press = 0; press < order.length - 1; press += 1) await page.keyboard.press('j')
  const last = tile(page, order.at(-1)!)
  await expect(last).toBeFocused()
  await expect(last).toBeInViewport()
  const ring = await last.evaluate((element) => {
    const style = getComputedStyle(element)
    return `${style.outlineStyle} ${style.outlineWidth} ${style.outlineOffset}`
  })
  expect(ring).toBe('solid 2px 2px')
})

test('the arrows move by a row, into the next group', async ({ page, demo }) => {
  const roll = await apiRoll(demo)
  await openSheet(page, demo)
  const first = roll.groups[0]!.shots[0]!.id
  const below = roll.groups[1]!.shots[0]!.id

  await page.keyboard.press('ArrowDown')
  expect(await focusedId(page)).toBe(below)
  const from = await tile(page, first).boundingBox()
  const to = await tile(page, below).boundingBox()
  expect(Math.abs(from!.x - to!.x)).toBeLessThan(4) // the same column
  expect(to!.y).toBeGreaterThan(from!.y)

  await page.keyboard.press('ArrowUp')
  expect(await focusedId(page)).toBe(first)
})

test('the sheet is one tab stop', async ({ page, demo }) => {
  await openSheet(page, demo)
  await expect(page.locator('[data-shot-id][tabindex="0"]')).toHaveCount(1)
  await expect(focusedShot(page)).toBeFocused()

  await page.keyboard.press('Tab')
  const onShot = await page.evaluate(() => document.activeElement?.hasAttribute('data-shot-id'))
  expect(onShot).toBe(false)
  await page.keyboard.press('Shift+Tab')
  await expect(focusedShot(page)).toBeFocused()
})

test('P keeps, X rejects and Z undoes, and the counts and the toast follow', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)
  const [first, second] = [order[0]!, order[1]!]
  const count = (name: string) => page.locator(`[data-count="${name}"] b`)

  await page.keyboard.press('p')
  await expect(tile(page, first.id).locator('[data-part="state"]')).toHaveText('Kept')
  await expect(tile(page, first.id).locator('svg.pencil')).toHaveAttribute('data-state', 'keep')
  await expect(count('kept')).toHaveText('1')
  await expect(page.locator('[data-part="toast"]')).toContainText('Kept 1 shot.')

  await page.keyboard.press('j')
  await page.keyboard.press('x')
  await expect(tile(page, second.id).locator('[data-part="state"]')).toHaveText('Rejected')
  await expect(tile(page, second.id).locator('svg.pencil')).toHaveAttribute('data-state', 'reject')
  await expect(count('rejected')).toHaveText('1')
  await expect(count('undecided')).toHaveText(String(order.length - 2))
  await expect(page.locator('[data-part="toast"]')).toContainText('Rejected 1 shot.')
  await expect(page.locator('[data-part="approve-note"]')).toContainText(
    `Approving sends ${order.length - 1} shots to Immich, undecided shots included. 1 rejected shot stays in the inbox.`,
  )

  await page.keyboard.press('z')
  await expect(tile(page, second.id).locator('[data-part="state"]')).toHaveText('Undecided')
  await expect(count('rejected')).toHaveText('0')
  await expect(page.locator('[data-part="toast"]')).toContainText(
    `Undone. ${second.name} is undecided again.`,
  )
  await expect(page.locator('[data-part="toast"]').getByRole('button')).toHaveCount(0)

  await page.keyboard.press('z')
  await expect(tile(page, first.id).locator('[data-part="state"]')).toHaveText('Undecided')
  expect(await focusedId(page)).toBe(first.id) // focus goes to the shot the undo restored
  await page.keyboard.press('z')
  await expect(page.locator('[data-part="toast"]')).toContainText('Nothing to undo.')
  expect(await hasFocus(page)).toBe(true)
})

test('⏎ opens the shot, J and K move on, and Esc goes back to the same shot', async ({
  page,
  demo,
}) => {
  const order = readingOrder(await apiRoll(demo))
  await openSheet(page, demo)
  await page.keyboard.press('j')
  await page.keyboard.press('j')
  const opened = order[2]!

  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}/shots/${opened.id}$`))
  await expect(page.getByRole('heading', { level: 1 })).toContainText(opened.name)
  await expect(page.getByRole('heading', { level: 1 })).toBeFocused()

  await page.keyboard.press('j')
  await expect(page.getByRole('heading', { level: 1 })).toContainText(order[3]!.name)
  await expect(page).toHaveURL(new RegExp(`/shots/${order[3]!.id}$`))
  await page.keyboard.press('k')
  await page.keyboard.press('k')
  await expect(page.getByRole('heading', { level: 1 })).toContainText(order[1]!.name)
  expect(await hasFocus(page)).toBe(true)

  await page.keyboard.press('Escape')
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))
  await expect(tile(page, order[1]!.id)).toBeFocused()
  expect(await focusedId(page)).toBe(order[1]!.id)
})

test('P and X work in the shot detail view, and the sheet shows the result', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)
  await page.keyboard.press('Enter')
  const state = page
    .getByRole('complementary', { name: 'About this shot' })
    .locator('[data-part="state"]')

  await page.keyboard.press('x')
  await expect(state).toHaveText('Rejected')
  await page.keyboard.press('p')
  await expect(state).toHaveText('Kept')
  await page.keyboard.press('Escape')
  await expect(tile(page, order[0]!.id).locator('[data-part="state"]')).toHaveText('Kept')
})

test('the command palette opens on the keyboard, runs a command and gives focus back', async ({
  page,
  demo,
}) => {
  const order = readingOrder(await apiRoll(demo)).map((shot) => shot.id)
  await openSheet(page, demo)
  await page.keyboard.press('j')

  await page.keyboard.press('Control+k')
  const palette = page.getByRole('dialog', { name: 'Search and commands' })
  await expect(palette).toBeVisible()
  await expect(palette.getByRole('textbox')).toBeFocused()
  await expect(palette.getByRole('option').first()).toHaveAttribute('data-highlighted', '')
  await expect(palette.getByRole('option', { name: /edit/i })).toHaveCount(0)

  // Typing in the field is typing: J, K, P and X do nothing to the sheet.
  await page.keyboard.type('jkpx')
  expect(await focusedId(page)).toBe(order[1])
  await expect(palette).toContainText('No command or roll matches “jkpx”.')
  await expect(page.locator('[data-count="kept"] b')).toHaveText('0')

  await page.keyboard.press('Escape')
  await expect(palette).toBeHidden()
  await expect(focusedShot(page)).toBeFocused()

  await page.keyboard.press('Control+k')
  await page.keyboard.type('open')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(new RegExp(`/shots/${order[1]}$`))
})

test('the theme switches from the palette and is remembered', async ({ page, demo }) => {
  await openSheet(page, demo)
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')

  await page.keyboard.press('Control+k')
  await page.keyboard.type('light theme')
  await page.keyboard.press('Enter')
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
  await expect(focusedShot(page)).toBeFocused()

  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
  await page.keyboard.press('Control+k')
  await expect(page.getByRole('option', { name: 'Switch to dark theme' })).toBeVisible()
})
