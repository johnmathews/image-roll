// W11 criterion 3: Approve roll promotes the roll and the screen shows the result. An approved
// roll is read-only on screen.
import { existsSync } from 'node:fs'
import { join } from 'node:path'

import { DEMO_ROLL } from './support/demo.ts'
import {
  apiRoll,
  expect,
  focusedShot,
  openSheet,
  readingOrder,
  shotOf,
  test,
  tile,
} from './support/fixtures.ts'

test('approving takes two presses, promotes the roll and shows the result', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const total = order.length
  await openSheet(page, freshDemo)
  await page.keyboard.press('x')
  await page.keyboard.press('j')
  await page.keyboard.press('p')
  await expect(page.locator('[data-count="kept"] b')).toHaveText('1')

  // The first press sends nothing. It asks once more, with focus on Cancel.
  await page.getByRole('button', { name: 'Approve roll' }).click()
  const confirm = page.getByRole('button', { name: `Approve ${total - 1} shots` })
  await expect(confirm).toBeVisible()
  await expect(page.getByRole('button', { name: 'Cancel' })).toBeFocused()
  await expect(page.locator('[data-part="approve-note"]')).toHaveText(
    `This can’t be undone. ${total - 1} shots go to Immich, undecided shots included. 1 rejected shot stays in the inbox.`,
  )
  expect((await apiRoll(freshDemo)).roll.state).toBe('analysed')

  // Esc cancels, and focus is back on the button.
  await page.keyboard.press('Escape')
  await expect(confirm).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Approve roll' })).toBeFocused()
  expect((await apiRoll(freshDemo)).roll.state).toBe('analysed')

  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: 'Cancel' })).toBeFocused()
  await confirm.click()

  await expect(page.locator('[data-part="approve-result"]')).toHaveText(
    `Approved. ${total - 1} shots are queued for upload to Immich. 1 rejected shot stays in the inbox. Decisions on this roll can no longer change.`,
  )
  await expect(page.locator('[data-part="approve-result"]')).toHaveAttribute('role', 'status')
  await expect(focusedShot(page)).toBeFocused()

  const after = await apiRoll(freshDemo)
  expect(after.roll.state).toBe('approved')
  expect(after.roll.reviewable).toBe(false)
  expect(existsSync(join(freshDemo.root, '20_outbox', DEMO_ROLL))).toBe(true)
  await expect(page.getByRole('navigation', { name: 'Rolls' })).toContainText('waiting for upload')
})

test('an approved roll is read-only on screen', async ({ page, freshDemo }) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)
  await page.keyboard.press('x')
  await page.getByRole('button', { name: 'Approve roll' }).click()
  await page.getByRole('button', { name: /^Approve \d+ shots$/ }).click()
  await expect(page.locator('[data-part="approve-result"]')).toBeVisible()

  // No Approve, and the keys do nothing and say why.
  await expect(page.getByRole('button', { name: /Approve/ })).toHaveCount(0)
  await page.keyboard.press('j')
  await page.keyboard.press('p')
  await expect(page.locator('[data-part="toast"]')).toHaveText(
    'Decisions on this roll can no longer change.',
  )
  await page.keyboard.press('x')
  await page.keyboard.press('z')
  await expect(tile(page, order[1]!.id).locator('[data-part="state"]')).toHaveText('Undecided')
  await expect(tile(page, order[0]!.id).locator('[data-part="state"]')).toHaveText('Rejected')
  const after = await apiRoll(freshDemo)
  expect(shotOf(after, order[1]!.id).decision).toBe('undecided')
  expect(shotOf(after, order[0]!.id).decision).toBe('reject')

  // The shortcut bar no longer offers Keep and Reject, and the palette has no such command.
  const bar = page.locator('footer').last()
  await expect(bar).not.toContainText('Keep')
  await expect(bar).not.toContainText('Reject')
  await page.keyboard.press('Control+k')
  const palette = page.getByRole('dialog')
  await expect(palette.getByRole('option', { name: 'Open shot' })).toBeVisible()
  await expect(palette.getByRole('option', { name: /Keep|Reject|Approve|Undo/ })).toHaveCount(0)
  await page.keyboard.press('Escape')

  // The detail view has no Keep shot and no Reject shot.
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1 })).toContainText(order[1]!.name)
  await expect(page.getByRole('button', { name: /Keep shot|Reject shot/ })).toHaveCount(0)

  // After a reload the roll is still read-only, and the result is no longer announced.
  await page.goto(`${freshDemo.url}/rolls/${DEMO_ROLL}`)
  await expect(page.locator('[data-part="approve-result"]')).toContainText('Approved.')
  await expect(page.locator('[data-part="approve-result"]')).not.toHaveAttribute('role', 'status')
  await expect(page.getByRole('button', { name: /Approve/ })).toHaveCount(0)

  // A phone has no action bar on an approved roll.
  await page.setViewportSize({ width: 375, height: 760 })
  await expect(page.getByRole('button', { name: /Keep shot|Reject shot/ })).toHaveCount(0)
})

test('a roll approved from another window turns read-only here, with the reason', async ({
  page,
  freshDemo,
}) => {
  const shot = readingOrder(await apiRoll(freshDemo))[0]!
  await openSheet(page, freshDemo)

  // The other window: the same server, approved through the API from this page's origin.
  const approved = await page.evaluate(async (roll) => {
    const answer = await fetch(`/api/rolls/${roll}/approve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
    })
    return answer.status
  }, DEMO_ROLL)
  expect(approved).toBe(200)

  await page.keyboard.press('p')

  await expect(page.getByRole('alert')).toContainText('This roll has been approved')
  await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText('Undecided')
  await expect(page.getByRole('button', { name: 'Approve roll' })).toHaveCount(0)
  await expect(page.locator('[data-part="approve-result"]')).toContainText('Approved.')
})

test('a failed approval brings the button back and says why', async ({ page, freshDemo }) => {
  await openSheet(page, freshDemo)
  await page.route('**/api/rolls/*/approve', (route) =>
    route.fulfill({
      status: 500,
      json: {
        error: {
          code: 'operation_failed',
          message: 'DEMO0001.DNG in the inbox no longer matches its checksum.',
          hint: 'Check the file on the server.',
        },
      },
    }),
  )

  await page.getByRole('button', { name: 'Approve roll' }).click()
  await page.getByRole('button', { name: /^Approve \d+ shots$/ }).click()

  const alert = page.getByRole('alert')
  await expect(alert).toContainText('The roll wasn’t approved.')
  await expect(alert).toContainText('DEMO0001.DNG in the inbox no longer matches its checksum.')
  await expect(page.getByRole('button', { name: 'Approve roll' })).toBeVisible()
  expect((await apiRoll(freshDemo)).roll.state).toBe('analysed')
})

// Approving cannot be undone and sends every shot that is not rejected. It must never go out
// with other decisions than the ones on the confirm line.
test('an approval is not sent when the decision made just before it is refused', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const total = order.length
  await openSheet(page, freshDemo)
  // The reject is answered only when the test says so, and then with a refusal.
  let answer!: () => void
  const held = new Promise<void>((resolve) => (answer = resolve))
  await page.route('**/api/shots/*/decision', async (route) => {
    await held
    await route.fulfill({
      status: 503,
      json: {
        error: {
          code: 'catalogue_busy',
          message: 'Another process holds the catalogue.',
          hint: 'Try again.',
        },
      },
    })
  })
  const approvals: string[] = []
  page.on('request', (request) => {
    if (request.url().endsWith('/approve')) approvals.push(request.method())
  })

  await page.keyboard.press('x')
  await page.getByRole('button', { name: 'Approve roll' }).click()
  await page.getByRole('button', { name: `Approve ${total - 1} shots` }).click()
  await expect(page.getByRole('button', { name: 'Approving…' })).toBeVisible()
  answer()

  const notApproved = page.getByRole('alert').filter({ hasText: 'The roll wasn’t approved.' })
  await expect(notApproved).toContainText(
    'A change made just before it wasn’t saved. Check the counts, then approve again.',
  )
  await expect(
    page.getByRole('alert').filter({ hasText: 'The decision wasn’t saved.' }),
  ).toContainText('Another process holds the catalogue. Try again.')
  await expect(page.getByRole('button', { name: 'Approve roll' })).toBeVisible()
  await expect(page.locator('[data-part="approve-note"]')).toHaveText(
    `Approving sends ${total} shots to Immich, undecided shots included.`,
  )
  await expect(tile(page, order[0]!.id).locator('[data-part="state"]')).toHaveText('Undecided')
  expect(approvals).toEqual([])
  const after = await apiRoll(freshDemo)
  expect(after.roll.state).toBe('analysed')
  expect(existsSync(join(freshDemo.root, '20_outbox', DEMO_ROLL))).toBe(false)
})

test('an approval is not sent when the server holds other decisions than the confirm line', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const total = order.length
  await openSheet(page, freshDemo)
  // Another window rejects a shot. This page is not told.
  const rejected = await page.evaluate(async (id) => {
    const answer = await fetch(`/api/shots/${id}/decision`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ decision: 'reject' }),
    })
    return answer.status
  }, order[3]!.id)
  expect(rejected).toBe(200)
  const approvals: string[] = []
  page.on('request', (request) => {
    if (request.url().endsWith('/approve')) approvals.push(request.method())
  })

  await page.getByRole('button', { name: 'Approve roll' }).click()
  await page.getByRole('button', { name: `Approve ${total} shots` }).click()

  await expect(page.getByRole('alert')).toContainText('The roll wasn’t approved.')
  await expect(page.getByRole('alert')).toContainText(
    'The server holds other decisions than the ones on screen when Approve was pressed. The counts now show the server’s. Check them, then approve again.',
  )
  await expect(page.locator('[data-count="rejected"] b')).toHaveText('1')
  await expect(tile(page, order[3]!.id).locator('[data-part="state"]')).toHaveText('Rejected')
  await expect(page.locator('[data-part="approve-note"]')).toHaveText(
    `Approving sends ${total - 1} shots to Immich, undecided shots included. 1 rejected shot stays in the inbox.`,
  )
  expect(approvals).toEqual([])
  expect((await apiRoll(freshDemo)).roll.state).toBe('analysed')

  // The counts are now the server's, so approving again goes through.
  await page.getByRole('button', { name: 'Approve roll' }).click()
  await page.getByRole('button', { name: `Approve ${total - 1} shots` }).click()
  await expect(page.locator('[data-part="approve-result"]')).toContainText(
    `Approved. ${total - 1} shots are queued for upload to Immich.`,
  )
  expect(approvals).toEqual(['POST'])
})
