// W11 criterion 3: Approve roll promotes the roll and the screen shows the result. An approved
// roll is read-only on screen.
import { existsSync } from 'node:fs'
import { join } from 'node:path'

import { DEMO_ROLL } from './support/demo.ts'
import {
  apiRoll,
  errorBanners,
  expect,
  focusedShot,
  openSheet,
  readingOrder,
  shotOf,
  test,
  tile,
} from './support/fixtures.ts'
import { approve, close, decide, setAsidePath, uploadedNotClosed } from './support/pipeline.ts'

/** A day as the app writes it, in the browser's own zone (playwright.config.ts sets it). */
const day = (iso: string): string =>
  new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Europe/Amsterdam',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date(iso))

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
    `This can’t be undone. 1 kept shot goes to Immich, and ${total - 2} undecided shots are kept with it. 1 rejected shot is set aside and deleted 14 days after the upload finishes.`,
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
    `Approved. ${total - 1} shots are queued for upload to Immich. 1 rejected shot is set aside when the upload finishes, and deleted 14 days later. Decisions on this roll can no longer change.`,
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

  // On a phone the bar of an approved roll holds Open shot alone, and it opens the shot.
  await page.setViewportSize({ width: 375, height: 760 })
  await expect(page.locator('[data-part="phone-bar"]').getByRole('button')).toHaveText([
    'Open shot',
  ])
  await page.getByRole('button', { name: 'Open shot' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toContainText(order[0]!.name)
  await expect(page.locator('[data-part="phone-bar"]')).toHaveCount(0)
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
    page.getByRole('alert').filter({ hasText: `The reject for ${order[0]!.name} wasn’t saved.` }),
  ).toContainText('Another process holds the catalogue. Try again.')
  // The refused reject is still unresolved, so the roll cannot be approved yet.
  await expect(page.getByRole('button', { name: 'Approve roll' })).toBeDisabled()
  await expect(page.locator('[data-part="approve-note"]')).toHaveText(
    'Approve roll is off: 1 change wasn’t saved. Retry it, or dismiss its message, first.',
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
    `Approving sends ${total - 1} shots to Immich, undecided shots included. 1 rejected shot is set aside and deleted 14 days after the upload finishes.`,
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

// W13 criterion 1 (finding F7): the count on the confirm button is what the second press
// approves, so no key changes a decision between the two presses.
test('X, P and Z do nothing while the confirm step shows, and say why', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const total = order.length
  await openSheet(page, freshDemo)
  await page.keyboard.press('x')
  await expect(page.locator('[data-count="rejected"] b')).toHaveText('1')
  await page.keyboard.press('j')
  const decisions: string[] = []
  page.on('request', (request) => {
    if (/\/(decision|decisions|undo)$/.test(request.url())) decisions.push(request.url())
  })

  await page.getByRole('button', { name: 'Approve roll' }).click()
  const confirm = page.getByRole('button', { name: `Approve ${total - 1} shots` })
  await expect(confirm).toBeVisible()
  // Focus is on Cancel. The keys act wherever focus is, so they are pressed as they would be.
  await page.keyboard.press('x')
  // The page has had time to act on the key once the next frame is drawn.
  await page.evaluate(() => new Promise((drawn) => requestAnimationFrame(() => drawn(null))))
  await expect(page.getByRole('button', { name: /^Approve \d+ shots$/ })).toHaveText(
    `Approve ${total - 1} shots`,
  )
  await expect(page.locator('[data-part="toast"]')).toHaveText(
    'Approve roll is waiting for its second press. Cancel it to change a decision.',
  )
  await page.keyboard.press('p')
  await page.keyboard.press('z')

  await expect(confirm).toBeVisible()
  await expect(page.locator('[data-count="rejected"] b')).toHaveText('1')
  await expect(page.locator('[data-count="kept"] b')).toHaveText('0')
  await expect(tile(page, order[1]!.id).locator('[data-part="state"]')).toHaveText('Undecided')
  // The shortcut bar offers no Keep and no Reject while the step shows.
  const bar = page.locator('footer').last()
  await expect(bar).not.toContainText('Keep')
  await expect(bar).not.toContainText('Reject')
  expect(decisions).toEqual([])
  const held = await apiRoll(freshDemo)
  expect(held.roll.counts.rejected).toBe(1)
  expect(shotOf(held, order[1]!.id).decision).toBe('undecided')

  // The palette's commands and a phone's buttons change nothing either.
  await page.keyboard.press('Control+k')
  await page.getByRole('dialog').getByRole('option', { name: 'Reject shot' }).click()
  await expect(confirm).toBeVisible()
  await expect(page.locator('[data-count="rejected"] b')).toHaveText('1')
  await page.setViewportSize({ width: 390, height: 800 })
  await expect(page.locator('[data-part="phone-bar"]').getByRole('button')).toHaveText([
    'Open shot',
  ])
  expect(decisions).toEqual([])

  // Cancel brings the keys back.
  await page.setViewportSize({ width: 1280, height: 720 })
  await page.getByRole('button', { name: 'Cancel' }).click()
  await page.keyboard.press('x')
  await expect(page.locator('[data-count="rejected"] b')).toHaveText('2')
})

// W13 criterion 3: what the confirm step says comes from the API's counts and its
// retention_days. The date is not known before the upload, so the line gives the days.
test('the confirm line gives the counts and the days from the API, and Show rejected filters the sheet', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await decide(freshDemo, [order[0]!.id, order[4]!.id], 'reject')
  await decide(freshDemo, [order[1]!.id], 'keep')
  const { roll } = await apiRoll(freshDemo)
  const { counts, retention_days: days } = roll
  expect(counts).toMatchObject({ kept: 1, rejected: 2 })
  expect(days).toBeGreaterThan(0)
  await openSheet(page, freshDemo)
  const note = page.locator('[data-part="approve-note"]')
  await expect(note).toHaveText(
    `Approving sends ${counts.shots - 2} shots to Immich, undecided shots included. 2 rejected shots are set aside and deleted ${days} days after the upload finishes.`,
  )

  await page.getByRole('button', { name: 'Approve roll' }).click()
  await expect(note).toHaveText(
    `This can’t be undone. 1 kept shot goes to Immich, and ${counts.undecided} undecided shots are kept with it. 2 rejected shots are set aside and deleted ${days} days after the upload finishes.`,
  )
  await expect(
    page.getByRole('button', { name: `Approve ${counts.shots - 2} shots` }),
  ).toBeVisible()

  // Show rejected: the two rejected shots, in their groups, with their marks.
  await page.getByRole('button', { name: 'Show rejected' }).click()
  await expect(page.locator('[data-shot-id]')).toHaveCount(2)
  await expect(tile(page, order[0]!.id)).toBeVisible()
  await expect(tile(page, order[4]!.id)).toBeVisible()
  await expect(page.locator('[data-part="showing"]')).toHaveText(
    'Showing the 2 rejected shots. To change a decision, cancel first.',
  )
  await expect(page.locator('[data-count="shots"] b')).toHaveText(String(counts.shots))
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(order[0]!.id))
  // J walks the rejected shots only, and a shot opens from here with the step still waiting.
  await page.locator('[data-shot-id]').first().click()
  await page.keyboard.press('j')
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(order[4]!.id))
  await page.keyboard.press('j')
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(order[4]!.id))
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1 })).toContainText(order[4]!.name)
  await expect(page.getByRole('button', { name: /Keep shot|Reject shot/ })).toHaveCount(0)
  await page.keyboard.press('p')
  await expect(page.locator('[data-part="toast"]')).toContainText('Approve roll is waiting')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: 'Show all shots' })).toBeVisible()
  expect(shotOf(await apiRoll(freshDemo), order[4]!.id).decision).toBe('reject')

  await page.getByRole('button', { name: 'Show all shots' }).click()
  await expect(page.locator('[data-shot-id]')).toHaveCount(counts.shots)
  await expect(page.locator('[data-part="showing"]')).toHaveCount(0)

  // Cancel from the filtered sheet brings every shot back.
  await page.getByRole('button', { name: 'Show rejected' }).click()
  await expect(page.locator('[data-shot-id]')).toHaveCount(2)
  await page.keyboard.press('Escape')
  await expect(page.locator('[data-shot-id]')).toHaveCount(counts.shots)
  await expect(page.getByRole('button', { name: 'Approve roll' })).toBeVisible()
})

test('a roll with every shot rejected takes a second confirmation, and closes with every shot set aside', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const total = order.length
  await decide(
    freshDemo,
    order.map((shot) => shot.id),
    'reject',
  )
  const days = (await apiRoll(freshDemo)).roll.retention_days
  await openSheet(page, freshDemo)
  const note = page.locator('[data-part="approve-note"]')
  await expect(note).toHaveText(
    `Approving sends nothing to Immich. All ${total} shots are rejected: they are set aside and deleted ${days} days later.`,
  )
  const approvals: (string | null)[] = []
  page.on('request', (request) => {
    if (request.url().endsWith('/approve')) approvals.push(request.postData())
  })

  await page.getByRole('button', { name: 'Approve roll' }).click()
  await page.getByRole('button', { name: 'Approve and upload nothing' }).click()

  // The server answered 409 all_rejected: nothing is approved, and the app asks once more.
  const second = page.getByRole('button', { name: 'Approve and keep nothing' })
  await expect(second).toBeVisible()
  await expect(page.getByRole('button', { name: 'Cancel' })).toBeFocused()
  await expect(note).toHaveText(
    `Every shot on this roll is rejected. Nothing goes to Immich, and all ${total} shots are set aside and deleted ${days} days later. Press again to approve.`,
  )
  await expect(errorBanners(page)).toHaveCount(0)
  expect(approvals).toEqual(['{}'])
  expect((await apiRoll(freshDemo)).roll.state).toBe('analysed')
  await page.keyboard.press('p')
  await expect(page.locator('[data-count="rejected"] b')).toHaveText(String(total))

  await second.click()

  const result = page.locator('[data-part="approve-result"]')
  await expect(result).toHaveText(
    `Approved. Nothing goes to Immich. All ${total} shots are rejected: they are set aside when the roll is closed, and deleted ${days} days later.`,
  )
  expect(approvals).toEqual(['{}', '{"reject_all":true}'])
  expect((await apiRoll(freshDemo)).roll.state).toBe('nothing_kept')
  const list = page.getByRole('navigation', { name: 'Rolls' })
  await expect(list).toContainText(`${total} shots · nothing kept`)
  await expect(page.getByRole('button', { name: /Approve/ })).toHaveCount(0)

  // The close sets every file aside. The sheet names the folder, the files and the day.
  await close(freshDemo)
  await page.reload()
  const closed = (await apiRoll(freshDemo)).roll
  expect(closed.state).toBe('closed')
  expect(closed.set_aside).not.toBeNull()
  await expect(result).toHaveText(
    `Nothing was uploaded. All ${total} shots (${closed.set_aside!.files} files) are in ${setAsidePath()}/ on the server until ${day(closed.set_aside!.delete_after)}, then deleted. To rescue one, copy it out of that folder before then.`,
  )
  await expect(list).toContainText(`${total} shots · closed`)
  await expect(page.locator('[data-shot-id] [data-part="set-aside"]')).toHaveCount(total)
  await expect(page.locator('[data-shot-id] img')).toHaveCount(0)
})

test('an uploaded roll says it is not closed yet, and a closed roll names the folder, the files and the day', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const total = order.length
  const [gone, stays] = [order[0]!, order[1]!]
  await decide(freshDemo, [gone.id, order[4]!.id], 'reject')
  await approve(freshDemo)
  await uploadedNotClosed(freshDemo)
  const uploaded = (await apiRoll(freshDemo)).roll
  expect(uploaded).toMatchObject({ state: 'uploaded', closed: false, set_aside: null })

  await openSheet(page, freshDemo)
  const result = page.locator('[data-part="approve-result"]')
  await expect(result).toHaveText(
    `Uploaded ${total - 2} shots to Immich. The roll isn’t closed yet: 2 rejected shots are set aside when it is, and deleted ${uploaded.retention_days} days later.`,
  )
  const list = page.getByRole('navigation', { name: 'Rolls' })
  await expect(list).toContainText(`${total} shots · uploaded`)
  await expect(tile(page, gone.id).locator('img')).toBeVisible()
  await expect(page.locator('[data-part="set-aside"]')).toHaveCount(0)

  await close(freshDemo)
  await page.reload()
  const closed = (await apiRoll(freshDemo)).roll
  expect(closed).toMatchObject({ state: 'closed', closed: true })
  const aside = closed.set_aside!
  expect(aside).toMatchObject({ path: setAsidePath(), shots: 2 })
  expect(existsSync(join(freshDemo.root, aside.path))).toBe(true)

  await expect(result).toHaveText(
    `Uploaded ${total - 2} shots to Immich. 2 rejected shots (${aside.files} files) are in ${aside.path}/ on the server until ${day(aside.delete_after)}, then deleted. To rescue one, copy it out of that folder before then.`,
  )
  await expect(result.locator('code')).toHaveText(`${aside.path}/`)
  await expect(list).toContainText(`${total} shots · closed`)
  await expect(page.getByRole('button', { name: /Approve|Restore/ })).toHaveCount(0)

  // A set-aside shot says so where its photo was: no image, and no failed preview.
  const setAside = tile(page, gone.id)
  await expect(setAside.locator('[data-part="set-aside"]')).toHaveText('Set aside')
  await expect(setAside.locator('img')).toHaveCount(0)
  await expect(setAside).not.toContainText('No preview')
  await expect(setAside).not.toContainText('Preview didn’t load.')
  await expect(setAside.locator('[data-part="state"]')).toHaveText('Rejected')
  await expect(setAside).toHaveAttribute('aria-label', /set aside/)
  // A kept shot keeps its photo.
  await expect(tile(page, stays.id).locator('img')).toBeVisible()
  await expect(tile(page, stays.id).locator('[data-part="set-aside"]')).toHaveCount(0)

  // The shot view says the same, with where the files are.
  await setAside.click()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1 })).toContainText(gone.name)
  const place = page.locator('[data-part="detail"] [data-part="set-aside"]')
  await expect(place).toContainText('Set aside')
  await expect(place).toContainText(
    `The files are in ${aside.path}/ on the server until ${day(aside.delete_after)}, then deleted.`,
  )
  await expect(page.locator('[data-part="detail"] figure img')).toHaveCount(0)
  await expect(errorBanners(page)).toHaveCount(0)
})
