// W11 criterion 1, second half: H, J, K, L, P, U, X, Z and ⏎ work without a mouse. No test here
// clicks. The moves are vim's beside the arrows (brand-design.md §10, call 87).
import type { Page } from '@playwright/test'

import {
  DEMO_ROLL,
  apiRoll,
  countsAsServed,
  expect,
  focusedId,
  focusedShot,
  hasFocus,
  openSheet,
  readingOrder,
  shotOf,
  test,
  tile,
} from './support/fixtures.ts'

/** Holds a key down: one press, then the repeats a keyboard sends until the key is let go. */
async function hold(page: Page, key: string, repeats: number): Promise<void> {
  await page.keyboard.down(key)
  for (let repeat = 0; repeat < repeats; repeat += 1) await page.keyboard.down(key)
  await page.keyboard.up(key)
}

test('L and H walk every shot across the groups and stop at the ends', async ({ page, demo }) => {
  const order = readingOrder(await apiRoll(demo)).map((shot) => shot.id)
  await openSheet(page, demo)
  expect(await focusedId(page)).toBe(order[0])

  const walked: number[] = [order[0]!]
  for (let press = 1; press < order.length; press += 1) {
    await page.keyboard.press('l')
    walked.push(await focusedId(page))
  }
  expect(walked).toEqual(order)

  await page.keyboard.press('l') // the last shot: L stays
  expect(await focusedId(page)).toBe(order.at(-1))
  await page.keyboard.press('h')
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

  for (let press = 0; press < order.length - 1; press += 1) await page.keyboard.press('l')
  const last = tile(page, order.at(-1)!)
  await expect(last).toBeFocused()
  await expect(last).toBeInViewport()
  const ring = await last.evaluate((element) => {
    const style = getComputedStyle(element)
    return `${style.outlineStyle} ${style.outlineWidth} ${style.outlineOffset}`
  })
  // The current shot's ring is the keep ring's weight (brand design call 89).
  expect(ring).toBe('solid 4px 2px')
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

test('J and K move by a row as ↓ and ↑ do, and never to the next shot', async ({ page, demo }) => {
  const roll = await apiRoll(demo)
  await openSheet(page, demo)
  const first = roll.groups[0]!.shots[0]!.id
  const below = roll.groups[1]!.shots[0]!.id
  expect(roll.groups[0]!.shots[1]!.id).not.toBe(below) // the next shot is not the one below

  await page.keyboard.press('j')
  expect(await focusedId(page)).toBe(below)
  await page.keyboard.press('k')
  expect(await focusedId(page)).toBe(first)
  await page.keyboard.press('k') // the top row: K stays, as ↑ does
  expect(await focusedId(page)).toBe(first)

  // The shot detail view has no rows: J and K do nothing there, as ↓ and ↑ do nothing.
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(new RegExp(`/shots/${first}$`))
  await page.keyboard.press('j')
  await page.keyboard.press('k')
  await expect(page).toHaveURL(new RegExp(`/shots/${first}$`))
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

test('P keeps, U clears the keep and Z undoes, and the counts and the toast follow', async ({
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
  await expect(page.locator('[data-part="toast"]')).toContainText(`Kept ${first.name}.`)
  expect(await focusedId(page)).toBe(second.id) // P moves on, as L does

  const none = await countsAsServed(page, freshDemo)
  expect(none.rejected + none.notViewed).toBe(order.length - 1)
  await expect(page.locator('[data-part="approve-note"]')).toContainText(
    `${order.length - 1} other photos are deleted 14 days after the upload finishes.`,
  )

  await page.keyboard.press('p')
  await expect(tile(page, second.id).locator('[data-part="state"]')).toHaveText('Kept')
  await expect(count('kept')).toHaveText('2')
  await page.keyboard.press('h')
  await page.keyboard.press('u')
  await expect(tile(page, second.id).locator('[data-part="state"]')).toHaveText('Rejected')
  await expect(tile(page, second.id).locator('svg.pencil')).toHaveAttribute('data-state', 'reject')
  await expect(count('kept')).toHaveText('1')
  await expect(page.locator('[data-part="toast"]')).toContainText(
    `Cleared the keep on ${second.name}.`,
  )
  expect(await focusedId(page)).toBe(order[2]!.id)

  await page.keyboard.press('z')
  await expect(tile(page, second.id).locator('[data-part="state"]')).toHaveText('Kept')
  expect(await focusedId(page)).toBe(second.id) // focus goes back to the shot the undo restored
  await expect(count('kept')).toHaveText('2')
  await expect(page.locator('[data-part="toast"]')).toContainText(
    `Undone. ${second.name} is kept again.`,
  )
  await expect(page.locator('[data-part="toast"]').getByRole('button')).toHaveText(/^Redo/)

  // Nobody had left either of them before its keep, so an undo gives neither a cross.
  await page.keyboard.press('z')
  await expect(tile(page, second.id).locator('[data-part="state"]')).toHaveText('Not viewed')
  await page.keyboard.press('z')
  await expect(tile(page, first.id).locator('[data-part="state"]')).toHaveText('Not viewed')
  expect(await focusedId(page)).toBe(first.id) // focus goes to the shot the undo restored
  await page.keyboard.press('z')
  await expect(page.locator('[data-part="toast"]')).toContainText('Nothing to undo.')
  expect(await hasFocus(page)).toBe(true)
})

test('⏎ opens the shot, L and H move on, and Esc goes back to the same shot', async ({
  page,
  demo,
}) => {
  const order = readingOrder(await apiRoll(demo))
  await openSheet(page, demo)
  await page.keyboard.press('l')
  await page.keyboard.press('l')
  const opened = order[2]!

  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}/shots/${opened.id}$`))
  await expect(page.getByRole('heading', { level: 1 })).toContainText(opened.name)
  await expect(page.getByRole('heading', { level: 1 })).toBeFocused()

  await page.keyboard.press('l')
  await expect(page.getByRole('heading', { level: 1 })).toContainText(order[3]!.name)
  await expect(page).toHaveURL(new RegExp(`/shots/${order[3]!.id}$`))
  await page.keyboard.press('h')
  await page.keyboard.press('h')
  await expect(page.getByRole('heading', { level: 1 })).toContainText(order[1]!.name)
  expect(await hasFocus(page)).toBe(true)

  await page.keyboard.press('Escape')
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))
  await expect(tile(page, order[1]!.id)).toBeFocused()
  expect(await focusedId(page)).toBe(order[1]!.id)
})

test('P and U work in the shot detail view, load the next shot, and the sheet shows the result', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)
  await page.keyboard.press('Enter')
  const heading = page.getByRole('heading', { level: 1 })
  const state = page
    .getByRole('complementary', { name: 'About this shot' })
    .locator('[data-part="state"]')

  const clear = page.getByRole('button', { name: /Clear keep/ })
  await expect(clear).toBeDisabled()
  await page.keyboard.press('p')
  // The next shot loads: the first is kept behind it.
  await expect(heading).toContainText(order[1]!.name)
  await expect(page).toHaveURL(new RegExp(`/shots/${order[1]!.id}$`))
  await expect(heading).toBeFocused()
  await expect(state).toHaveText('Not viewed')
  await page.keyboard.press('h')
  await expect(state).toHaveText('Kept')
  await expect(clear).toBeEnabled()
  await page.keyboard.press('u')
  await expect(heading).toContainText(order[1]!.name)
  await page.keyboard.press('h')
  await expect(state).toHaveText('Rejected')
  await page.keyboard.press('p')
  await page.keyboard.press('Escape')
  await expect(tile(page, order[0]!.id).locator('[data-part="state"]')).toHaveText('Kept')
  await expect(tile(page, order[1]!.id)).toBeFocused()
})

test('P on the last shot keeps it and leaves focus there', async ({ page, freshDemo }) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)
  for (let press = 1; press < order.length; press += 1) await page.keyboard.press('l')
  const last = order.at(-1)!

  await page.keyboard.press('p')

  await expect(tile(page, last.id).locator('[data-part="state"]')).toHaveText('Kept')
  expect(await focusedId(page)).toBe(last.id)
  await expect(tile(page, last.id)).toBeFocused()
})

test('P moves across a group boundary, and P on a kept shot moves on with no toast', async ({
  page,
  freshDemo,
}) => {
  const roll = await apiRoll(freshDemo)
  const group = roll.groups[0]!.shots
  const next = roll.groups[1]!.shots[0]!
  await openSheet(page, freshDemo)
  for (let press = 1; press < group.length; press += 1) await page.keyboard.press('l')

  await page.keyboard.press('p') // the last shot of the first group
  await expect(page.locator('[data-part="toast"]')).toContainText(`Kept ${group.at(-1)!.name}.`)
  expect(await focusedId(page)).toBe(next.id)
  await expect(tile(page, next.id)).toBeFocused()

  await expect.poll(async () => (await apiRoll(freshDemo)).roll.counts.kept).toBe(1)
  // The marks of the shots that were left go out on their own, about a second later.
  const writes: string[] = []
  page.on('request', (request) => {
    if (request.url().endsWith('/viewed')) return
    if (request.method() !== 'GET') writes.push(request.url())
  })

  await page.keyboard.press('h') // back to the kept shot
  await page.keyboard.press('p') // kept already: nothing changes, focus moves on
  expect(await focusedId(page)).toBe(next.id)
  await page.keyboard.press('u') // no keep to clear: a cross, no decision, and focus moves on
  expect(await focusedId(page)).toBe(roll.groups[1]!.shots[1]?.id ?? roll.groups[2]!.shots[0]!.id)
  // No new toast, and the one from the keep goes: its Undo would take back these presses first.
  await expect(page.locator('[data-part="toast"]')).toHaveCount(0)
  expect(writes).toEqual([])
})

test('a quick double P keeps two shots, and the toast names the second, which Z undoes', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)

  await page.keyboard.press('p')
  await page.keyboard.press('p')
  await expect(page.locator('[data-part="toast"]')).toContainText(`Kept ${order[1]!.name}.`)
  await expect.poll(async () => (await apiRoll(freshDemo)).roll.counts.kept).toBe(2)

  await page.keyboard.press('z')
  await expect(tile(page, order[1]!.id).locator('[data-part="state"]')).toHaveText('Not viewed')
  await expect(tile(page, order[0]!.id).locator('[data-part="state"]')).toHaveText('Kept')
  expect(await focusedId(page)).toBe(order[1]!.id)
})

test('the command palette opens on the keyboard, runs a command and gives focus back', async ({
  page,
  demo,
}) => {
  const order = readingOrder(await apiRoll(demo)).map((shot) => shot.id)
  await openSheet(page, demo)
  await page.keyboard.press('l')

  await page.keyboard.press('Control+k')
  const palette = page.getByRole('dialog', { name: 'Commands', exact: true })
  await expect(palette).toBeVisible()
  await expect(palette.getByRole('textbox')).toBeFocused()
  await expect(palette.getByRole('option').first()).toHaveAttribute('data-highlighted', '')
  const edit = palette.getByRole('option', { name: 'Edit shot' })
  await expect(edit).toBeVisible()
  await expect(edit).not.toHaveAttribute('aria-disabled')
  await expect(edit).not.toHaveAttribute('data-disabled')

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
  // The palette opens only once the app knows the reader is logged in, so wait for the sheet.
  await expect(focusedShot(page)).toBeVisible()
  await page.keyboard.press('Control+k')
  await expect(page.getByRole('option', { name: 'Switch to dark theme' })).toBeVisible()
})

test('a held Z undoes one action, not every action', async ({ page, freshDemo }) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)
  // P keeps and moves on: three presses keep the first three shots.
  for (let shot = 0; shot < 3; shot += 1) await page.keyboard.press('p')
  await expect.poll(async () => (await apiRoll(freshDemo)).roll.counts.kept).toBe(3)
  const undos: string[] = []
  page.on('request', (request) => {
    if (request.url().endsWith('/undo')) undos.push(request.method())
  })

  await hold(page, 'z', 8)
  await expect(page.locator('[data-part="toast"]')).toContainText('Undone.')
  // Writes go to the server in order, so once this keep is saved every undo before it has run.
  // Focus went to the shot the undo restored, the third: the fourth is kept from there.
  await page.keyboard.press('l')
  await page.keyboard.press('p')
  await expect
    .poll(async () => shotOf(await apiRoll(freshDemo), order[3]!.id).decision)
    .toBe('keep')

  const after = await apiRoll(freshDemo)
  expect(undos).toEqual(['POST'])
  expect(
    readingOrder(after)
      .map((shot) => shot.decision)
      .slice(0, 4),
  ).toEqual([
    'keep',
    'keep',
    'undecided', // the third keep was undone, and one undo only
    'keep',
  ])
  await expect(page.locator('[data-count="kept"] b')).toHaveText('3')
  await expect(tile(page, order[0]!.id).locator('[data-part="state"]')).toHaveText('Kept')
})

test('a held ⏎ on a button presses it once: Retry undo undoes one action', async ({
  page,
  freshDemo,
}) => {
  await openSheet(page, freshDemo)
  // P keeps and moves on: three presses keep the first three shots.
  for (let shot = 0; shot < 3; shot += 1) await page.keyboard.press('p')
  await expect.poll(async () => (await apiRoll(freshDemo)).roll.counts.kept).toBe(3)
  await page.route('**/undo', (route) => route.abort())
  await page.keyboard.press('z')
  const retry = page.getByRole('button', { name: 'Retry undo' })
  await expect(retry).toBeVisible()
  await page.unroute('**/undo')
  const undos: string[] = []
  page.on('request', (request) => {
    if (request.url().endsWith('/undo')) undos.push(request.method())
  })

  await retry.focus()
  await hold(page, 'Enter', 6)
  await expect(page.locator('[data-part="toast"]')).toContainText('Undone.')
  // Writes go to the server in order: once this keep is saved, every undo before it has run.
  // One undo left two keeps, and focus on the third shot, so this keep makes three.
  await page.keyboard.press('p')
  await expect.poll(async () => (await apiRoll(freshDemo)).roll.counts.kept).toBe(3)
  await expect(page.locator('[data-count="kept"] b')).toHaveText('3')

  expect(undos).toEqual(['POST'])
})

test('a held L keeps walking, and a held P, U or ⏎ acts once and moves once', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)

  await hold(page, 'l', 4)
  expect(await focusedId(page)).toBe(order[5]!.id)
  await hold(page, 'h', 2)
  expect(await focusedId(page)).toBe(order[2]!.id)

  // The marks of the shots that were left go out on their own, about a second later.
  const writes: string[] = []
  page.on('request', (request) => {
    if (request.url().endsWith('/viewed')) return
    if (request.method() !== 'GET') writes.push(new URL(request.url()).pathname)
  })
  await hold(page, 'p', 6)
  await expect.poll(async () => (await apiRoll(freshDemo)).roll.counts.kept).toBe(1)
  expect(await focusedId(page)).toBe(order[3]!.id) // one keep, one move
  await page.keyboard.press('h')
  await hold(page, 'u', 6)
  await expect.poll(async () => (await apiRoll(freshDemo)).roll.counts.kept).toBe(0)
  expect(writes).toEqual([
    `/api/shots/${order[2]!.id}/decision`,
    `/api/shots/${order[2]!.id}/decision`,
  ])

  expect(await focusedId(page)).toBe(order[3]!.id)

  // A held ⏎ opens the shot and goes no further.
  await hold(page, 'Enter', 6)
  await expect(page).toHaveURL(new RegExp(`/shots/${order[3]!.id}$`))
})

test('a held L or J marks the shot it starts from and none that it flies past', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const crossed = async (): Promise<number[]> =>
    page
      .locator('[data-shot-id][data-mark="reject"]')
      .evaluateAll((all) => all.map((each) => Number(each.getAttribute('data-shot-id'))))
  await openSheet(page, freshDemo)
  const before = new Set(await crossed())

  await hold(page, 'l', 4)
  const stop = await focusedId(page)
  expect(stop).toBe(order[5]!.id)
  expect(new Set(await crossed())).toEqual(new Set([...before, order[0]!.id]))

  await hold(page, 'j', 3)
  expect(await focusedId(page)).not.toBe(stop)
  expect(new Set(await crossed())).toEqual(new Set([...before, order[0]!.id, stop]))
})

test('a held palette shortcut opens the palette once', async ({ page, demo }) => {
  await openSheet(page, demo)

  await page.keyboard.down('Control')
  await hold(page, 'k', 3) // one press and three repeats: four toggles would close it again
  await page.keyboard.up('Control')

  await expect(page.getByRole('dialog', { name: 'Commands', exact: true })).toBeVisible()
})
