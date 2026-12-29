// W11 criterion 3: Approve roll promotes the roll and the screen shows the result. An approved
// roll is read-only on screen.
import { existsSync } from 'node:fs'
import { join } from 'node:path'

import { DEMO_ROLL } from './support/demo.ts'
import {
  apiRoll,
  countsAsServed,
  day,
  errorBanners,
  expect,
  focusedId,
  focusedShot,
  lines,
  openSheet,
  readingOrder,
  shotOf,
  test,
  tile,
} from './support/fixtures.ts'
import {
  approve,
  close,
  decide,
  keepAllBut,
  setAsidePath,
  uploadedNotClosed,
} from './support/pipeline.ts'

test('approving takes two presses, promotes the roll and shows the result', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const total = order.length
  await openSheet(page, freshDemo)
  await page.keyboard.press('l')
  await page.keyboard.press('p')
  await expect(page.locator('[data-count="kept"] b')).toHaveText('1')
  // The first shot was left without a keep, so it is rejected.
  await expect(tile(page, order[0]!.id).locator('[data-part="state"]')).toHaveText('Rejected')
  const { notViewed: unseen } = await countsAsServed(page, freshDemo)

  // The first press sends nothing. It asks once more, with focus on Cancel.
  await page.getByRole('button', { name: 'Approve roll' }).click()
  const confirm = page.getByRole('button', { name: 'Approve 1 shot', exact: true })
  await expect(confirm).toBeVisible()
  await expect(page.getByRole('button', { name: 'Cancel' })).toBeFocused()
  await expect(lines(page.locator('[data-part="approve-note"]'))).toHaveText([
    'This can’t be undone.',
    '1 kept photo goes to Immich and the library.',
    `${total - 1} other photos are deleted 14 days after the upload finishes.`,
    `${unseen} of those you haven’t viewed.`,
  ])
  expect((await apiRoll(freshDemo)).roll.state).toBe('analysed')

  // Esc cancels, and focus is back on the button.
  await page.keyboard.press('Escape')
  await expect(confirm).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Approve roll' })).toBeFocused()
  expect((await apiRoll(freshDemo)).roll.state).toBe('analysed')

  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: 'Cancel' })).toBeFocused()
  await confirm.click()

  // A heading and a list, the whole block a status (W1, mockup 261213-lists-not-prose).
  await expect(lines(page.locator('[data-part="approve-result"]'))).toHaveText([
    'Approved.',
    '1 shot is queued for upload to Immich.',
    `${total - 1} shots are rejected.`,
    'Rejected shots are deleted 14 days after the upload finishes.',
    'Decisions on this roll can no longer change.',
  ])
  await expect(page.locator('[data-part="approve-result"] ul li')).toHaveCount(4)
  await expect(page.locator('[data-part="approve-result"]')).toHaveAttribute('role', 'status')
  await expect(focusedShot(page)).toBeFocused()

  const after = await apiRoll(freshDemo)
  expect(after.roll.state).toBe('approved')
  expect(after.roll.reviewable).toBe(false)
  expect(after.roll.counts).toMatchObject({ kept: 1, not_kept: total - 1 })
  // Past review "rejected" counts every shot that was not kept, and nothing is "not viewed".
  await expect(page.locator('[data-count="not-viewed"]')).toHaveCount(0)
  await expect(page.locator('[data-count="rejected"]')).toHaveText(`${total - 1}rejected`)
  expect(existsSync(join(freshDemo.root, '20_outbox', DEMO_ROLL))).toBe(true)
  await expect(page.getByRole('navigation', { name: 'Rolls' })).toContainText('waiting for upload')
})

test('an approved roll is read-only on screen', async ({ page, freshDemo }) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)
  await page.keyboard.press('p')
  await page.getByRole('button', { name: 'Approve roll' }).click()
  await page.getByRole('button', { name: 'Approve 1 shot', exact: true }).click()
  await expect(page.locator('[data-part="approve-result"]')).toBeVisible()

  // No Approve, and the keys do nothing and say why.
  await expect(page.getByRole('button', { name: /Approve/ })).toHaveCount(0)
  await page.keyboard.press('l')
  await page.keyboard.press('p')
  await expect(page.locator('[data-part="toast"]')).toHaveText(
    'Decisions on this roll can no longer change.',
  )
  await page.keyboard.press('h')
  await page.keyboard.press('u')
  await page.keyboard.press('z')
  // Past review the state line says what the approval did with the shot.
  await expect(tile(page, order[1]!.id).locator('[data-part="state"]')).toHaveText('Rejected')
  await expect(tile(page, order[0]!.id).locator('[data-part="state"]')).toHaveText('Kept')
  const after = await apiRoll(freshDemo)
  expect(shotOf(after, order[1]!.id).decision).toBe('undecided')
  expect(shotOf(after, order[0]!.id).decision).toBe('keep')
  // P past review left focus where it was, so K brought it back to the second shot.
  expect(await focusedId(page)).toBe(order[1]!.id)

  // The shortcut bar no longer offers Keep and Reject, and the palette has no such command.
  const bar = page.locator('footer').last()
  await expect(bar).not.toContainText('Keep')
  await expect(bar).not.toContainText('Reject')
  await page.keyboard.press('Control+k')
  const palette = page.getByRole('dialog')
  await expect(palette.getByRole('option', { name: 'Open shot' })).toBeVisible()
  await expect(
    palette.getByRole('option', { name: /Keep |Clear|Reject|Approve|Undo/ }),
  ).toHaveCount(0)
  await page.keyboard.press('Escape')

  // The detail view has no Keep shot and no Clear keep.
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1 })).toContainText(order[1]!.name)
  await expect(page.getByRole('button', { name: /Keep shot|Clear keep/ })).toHaveCount(0)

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
  const [shot, other] = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)

  // The other window: the same server. It keeps a shot and approves, from this page's origin.
  await decide(freshDemo, [other!.id], 'keep')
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
  await expect(tile(page, shot!.id).locator('[data-part="state"]')).toHaveText('Rejected')
  await expect(tile(page, other!.id).locator('[data-part="state"]')).toHaveText('Kept')
  await expect(page.getByRole('button', { name: 'Approve roll' })).toHaveCount(0)
  await expect(page.locator('[data-part="approve-result"]')).toContainText('Approved.')
})

test('a failed approval brings the button back and says why', async ({ page, freshDemo }) => {
  await decide(freshDemo, [readingOrder(await apiRoll(freshDemo))[0]!.id], 'keep')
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
  await page.getByRole('button', { name: 'Approve 1 shot', exact: true }).click()

  const alert = page.getByRole('alert')
  await expect(alert).toContainText('The roll wasn’t approved.')
  await expect(alert).toContainText('DEMO0001.DNG in the inbox no longer matches its checksum.')
  await expect(page.getByRole('button', { name: 'Approve roll' })).toBeVisible()
  expect((await apiRoll(freshDemo)).roll.state).toBe('analysed')
})

// Approving cannot be undone, and every shot that is not marked keep is deleted after it. It
// must never go out with other decisions than the ones on the confirm line.
test('an approval is not sent when the decision made just before it is refused', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)
  // The keep is answered only when the test says so, and then with a refusal.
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

  await page.keyboard.press('p')
  await page.getByRole('button', { name: 'Approve roll' }).click()
  await page.getByRole('button', { name: 'Approve 1 shot', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Approving…' })).toBeVisible()
  answer()

  const notApproved = page.getByRole('alert').filter({ hasText: 'The roll wasn’t approved.' })
  await expect(notApproved).toContainText(
    'A change made just before it wasn’t saved. Check the counts, then approve again.',
  )
  await expect(
    page.getByRole('alert').filter({ hasText: `The keep for ${order[0]!.name} wasn’t saved.` }),
  ).toContainText('Another process holds the catalogue. Try again.')
  // The refused keep is still unresolved, so the roll cannot be approved yet.
  await expect(page.getByRole('button', { name: 'Approve roll' })).toBeDisabled()
  await expect(page.locator('[data-part="approve-note"]')).toHaveText(
    'Approve roll is off: 1 change wasn’t saved. Retry it, or dismiss its message, first.',
  )
  await expect(tile(page, order[0]!.id).locator('[data-part="state"]')).toHaveText('Not viewed')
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
  // This page's own keep is answered first: an answer that comes after the other window's
  // write shows the page the server's counts, and the confirm line would then be right.
  const saved = page.waitForResponse(
    (answer) => answer.url().endsWith('/decision') && answer.request().method() === 'PUT',
  )
  await page.keyboard.press('p')
  await saved
  await expect(page.locator('[data-part="toast"]')).toContainText(`Kept ${order[0]!.name}.`)
  // Another window keeps a shot. This page is not told.
  const keptElsewhere = await page.evaluate(async (id) => {
    const answer = await fetch(`/api/shots/${id}/decision`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ decision: 'keep' }),
    })
    return answer.status
  }, order[3]!.id)
  expect(keptElsewhere).toBe(200)
  const approvals: string[] = []
  page.on('request', (request) => {
    if (request.url().endsWith('/approve')) approvals.push(request.method())
  })

  await page.getByRole('button', { name: 'Approve roll' }).click()
  await page.getByRole('button', { name: 'Approve 1 shot', exact: true }).click()

  await expect(errorBanners(page)).toContainText('The roll wasn’t approved.')
  await expect(lines(errorBanners(page))).toHaveText([
    'The roll wasn’t approved.',
    'The server holds other decisions than the ones on screen when Approve was pressed.',
    'The counts now show the server’s.',
    'Check them, then approve again.',
  ])
  await expect(page.locator('[data-count="kept"] b')).toHaveText('2')
  await expect(tile(page, order[3]!.id).locator('[data-part="state"]')).toHaveText('Kept')
  await expect(lines(page.locator('[data-part="approve-note"]'))).toHaveText([
    'Approving this roll',
    '2 kept photos go to Immich and the library.',
    `${total - 2} other photos are deleted 14 days after the upload finishes.`,
    `${(await countsAsServed(page, freshDemo)).notViewed} of those you haven’t viewed.`,
  ])
  expect(approvals).toEqual([])
  expect((await apiRoll(freshDemo)).roll.state).toBe('analysed')

  // The counts are now the server's, so approving again goes through.
  await page.getByRole('button', { name: 'Approve roll' }).click()
  await page.getByRole('button', { name: 'Approve 2 shots' }).click()
  await expect(lines(page.locator('[data-part="approve-result"]')).nth(1)).toHaveText(
    '2 shots are queued for upload to Immich.',
  )
  expect(approvals).toEqual(['POST'])
})

// W13 criterion 1 (finding F7): the count on the confirm button is what the second press
// approves, so no key changes a decision between the two presses.
test('U, P and Z do nothing while the confirm step shows, and say why', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)
  // P keeps and moves on: the first two shots are kept, then K goes back to the second.
  await page.keyboard.press('p')
  await page.keyboard.press('p')
  await page.keyboard.press('h')
  await expect(page.locator('[data-count="kept"] b')).toHaveText('2')
  await expect.poll(async () => (await apiRoll(freshDemo)).roll.counts.kept).toBe(2)
  const decisions: string[] = []
  page.on('request', (request) => {
    if (/\/(decision|decisions|undo)$/.test(request.url())) decisions.push(request.url())
  })

  await page.getByRole('button', { name: 'Approve roll' }).click()
  const confirm = page.getByRole('button', { name: 'Approve 2 shots' })
  await expect(confirm).toBeVisible()
  // Focus is on Cancel. The keys act wherever focus is, so they are pressed as they would be.
  // The second shot has the sheet's focus and is kept: U would clear it.
  await page.keyboard.press('u')
  // The page has had time to act on the key once the next frame is drawn.
  await page.evaluate(() => new Promise((drawn) => requestAnimationFrame(() => drawn(null))))
  await expect(page.getByRole('button', { name: /^Approve \d+ shots?$/ })).toHaveText(
    'Approve 2 shots',
  )
  await expect(page.locator('[data-part="toast"]')).toHaveText(
    'Approve roll is waiting for its second press. Cancel it to change a decision.',
  )
  await page.keyboard.press('z')
  // The third shot has no keep: P would keep it.
  await page.keyboard.press('l')
  await page.keyboard.press('p')

  await expect(confirm).toBeVisible()
  await expect(page.locator('[data-count="kept"] b')).toHaveText('2')
  await expect(tile(page, order[1]!.id).locator('[data-part="state"]')).toHaveText('Kept')
  await expect(tile(page, order[2]!.id).locator('[data-part="state"]')).toHaveText('Rejected')
  // The shortcut bar offers no Keep and no Clear while the step shows.
  const bar = page.locator('footer').last()
  await expect(bar).not.toContainText('Keep')
  await expect(bar).not.toContainText('Clear')
  expect(decisions).toEqual([])
  const held = await apiRoll(freshDemo)
  expect(held.roll.counts.kept).toBe(2)
  expect(shotOf(held, order[2]!.id).decision).toBe('undecided')

  // The palette's commands and a phone's buttons change nothing either.
  await page.keyboard.press('Control+k')
  await page.getByRole('dialog').getByRole('option', { name: 'Keep shot' }).click()
  await expect(confirm).toBeVisible()
  await expect(page.locator('[data-count="kept"] b')).toHaveText('2')
  await page.setViewportSize({ width: 390, height: 800 })
  await expect(page.locator('[data-part="phone-bar"]').getByRole('button')).toHaveText([
    'Open shot',
  ])
  expect(decisions).toEqual([])

  // Cancel brings the keys back.
  await page.setViewportSize({ width: 1280, height: 720 })
  await page.getByRole('button', { name: 'Cancel' }).click()
  await page.keyboard.press('p')
  await expect(page.locator('[data-count="kept"] b')).toHaveText('3')
})

// W13 criterion 3: what the confirm step says comes from the API's counts and its
// retention_days. The date is not known before the upload, so the line gives the days.
test('the confirm line gives the counts and the days from the API, and Show discarded filters the sheet', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const left = [order[0]!, order[4]!]
  await keepAllBut(
    freshDemo,
    order,
    left.map((shot) => shot.id),
  )
  const { roll } = await apiRoll(freshDemo)
  const { counts, retention_days: days } = roll
  expect(counts).toMatchObject({ kept: counts.shots - 2, not_kept: 2 })
  expect(days).toBeGreaterThan(0)
  await openSheet(page, freshDemo)
  const note = page.locator('[data-part="approve-note"]')
  await expect(lines(note)).toHaveText([
    'Approving this roll',
    `${counts.kept} kept photos go to Immich and the library.`,
    `2 other photos are deleted ${days} days after the upload finishes.`,
    '2 of those you haven’t viewed.',
  ])
  // The heading and its list sit at the right on a desktop, their text at the left.
  const [line, button] = [
    (await note.boundingBox())!,
    (await page.getByRole('button', { name: 'Approve roll' }).boundingBox())!,
  ]
  expect(Math.abs(line.x + line.width - (button.x + button.width))).toBeLessThan(1)
  await expect(note.locator('ul')).toHaveCSS('text-align', 'left')

  await page.getByRole('button', { name: 'Approve roll' }).click()
  await expect(lines(note)).toHaveText([
    'This can’t be undone.',
    `${counts.kept} kept photos go to Immich and the library.`,
    `2 other photos are deleted ${days} days after the upload finishes.`,
    '2 of those you haven’t viewed.',
  ])
  await expect(page.getByRole('button', { name: `Approve ${counts.kept} shots` })).toBeVisible()

  // Show discarded: the two shots that will be deleted, in their groups.
  await page.getByRole('button', { name: 'Show discarded' }).click()
  await expect(page.locator('[data-shot-id]')).toHaveCount(2)
  await expect(tile(page, left[0]!.id)).toBeVisible()
  await expect(tile(page, left[1]!.id)).toBeVisible()
  await expect(page.locator('[data-part="showing"]')).toHaveText(
    'Showing the 2 discarded shots. To change a decision, cancel first.',
  )
  await expect(page.locator('[data-count="shots"] b')).toHaveText(String(counts.shots))
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(left[0]!.id))
  // L walks those shots only, and a shot opens from here with the step still waiting.
  // No click first: the first shot has focus, and a click on the focused shot opens it.
  await page.keyboard.press('l')
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(left[1]!.id))
  await page.keyboard.press('l')
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(left[1]!.id))
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1 })).toContainText(left[1]!.name)
  await expect(page.getByRole('button', { name: /Keep shot|Clear keep/ })).toHaveCount(0)
  await page.keyboard.press('p')
  await expect(page.locator('[data-part="toast"]')).toContainText('Approve roll is waiting')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: 'Show all shots' })).toBeVisible()
  expect(shotOf(await apiRoll(freshDemo), left[1]!.id).decision).toBe('undecided')

  await page.getByRole('button', { name: 'Show all shots' }).click()
  await expect(page.locator('[data-shot-id]')).toHaveCount(counts.shots)
  await expect(page.locator('[data-part="showing"]')).toHaveCount(0)

  // Cancel from the filtered sheet brings every shot back.
  await page.getByRole('button', { name: 'Show discarded' }).click()
  await expect(page.locator('[data-shot-id]')).toHaveCount(2)
  await page.keyboard.press('Escape')
  await expect(page.locator('[data-shot-id]')).toHaveCount(counts.shots)
  await expect(page.getByRole('button', { name: 'Approve roll' })).toBeVisible()
})

// ADR-0013: every shot starts without a mark, so a roll nobody has touched has nothing kept.
test('a roll with no shot kept takes a second confirmation, and closes with every shot set aside', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const total = order.length
  const { retention_days: days, counts } = (await apiRoll(freshDemo)).roll
  const unseen = counts.not_viewed
  await openSheet(page, freshDemo)
  const note = page.locator('[data-part="approve-note"]')
  await expect(lines(note)).toHaveText([
    'Approving this roll',
    'Nothing goes to Immich.',
    `All ${total} photos are deleted ${days} days after the roll is closed.`,
    `${unseen} of those you haven’t viewed.`,
  ])
  const approvals: (string | null)[] = []
  page.on('request', (request) => {
    if (request.url().endsWith('/approve')) approvals.push(request.postData())
  })

  await page.getByRole('button', { name: 'Approve roll' }).click()
  // Neither would change what shows: every shot is discarded.
  await expect(page.getByRole('button', { name: 'Show discarded' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Approve and upload nothing' }).click()

  // The server answered 409 no_shot_kept: nothing is approved, and the app asks once more.
  const second = page.getByRole('button', { name: 'Approve and keep nothing' })
  await expect(second).toBeVisible()
  await expect(page.getByRole('button', { name: 'Cancel' })).toBeFocused()
  await expect(lines(note)).toHaveText([
    'No photo on this roll is kept.',
    'Nothing goes to Immich.',
    `All ${total} photos are deleted ${days} days after the roll is closed.`,
    `${unseen} of those you haven’t viewed.`,
    'Press again to approve.',
  ])
  await expect(errorBanners(page)).toHaveCount(0)
  expect(approvals).toEqual(['{}'])
  expect((await apiRoll(freshDemo)).roll.state).toBe('analysed')
  await page.keyboard.press('p')
  await expect(page.locator('[data-count="kept"] b')).toHaveText('0')

  await second.click()

  const result = page.locator('[data-part="approve-result"]')
  await expect(lines(result)).toHaveText([
    'Approved.',
    'Nothing goes to Immich.',
    `All ${total} shots are rejected.`,
    `Rejected shots are deleted ${days} days after the roll is closed.`,
    'Decisions on this roll can no longer change.',
  ])
  expect(approvals).toEqual(['{}', '{"keep_nothing":true}'])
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
  await expect(lines(result)).toHaveText([
    'Closed.',
    'Nothing was uploaded.',
    `All ${total} shots are rejected.`,
    `Their ${closed.set_aside!.files} files are in ${setAsidePath()}/ on the server.`,
    `They are deleted on ${day(closed.set_aside!.delete_after)}.`,
    'To rescue one, copy it out of that folder before then.',
  ])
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
  await keepAllBut(freshDemo, order, [gone.id, order[4]!.id])
  await approve(freshDemo)
  await uploadedNotClosed(freshDemo)
  const uploaded = (await apiRoll(freshDemo)).roll
  expect(uploaded).toMatchObject({ state: 'uploaded', closed: false, set_aside: null })
  expect(uploaded.counts).toMatchObject({ kept: total - 2, not_kept: 2, deleted: 0 })

  await openSheet(page, freshDemo)
  const result = page.locator('[data-part="approve-result"]')
  await expect(lines(result)).toHaveText([
    'Uploaded.',
    `${total - 2} shots are in Immich.`,
    'The roll isn’t closed yet.',
    '2 shots are rejected.',
    `Rejected shots are deleted ${uploaded.retention_days} days after the roll is closed.`,
  ])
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

  await expect(lines(result)).toHaveText([
    'Closed.',
    `${total - 2} shots are in Immich.`,
    '2 shots are rejected.',
    `Their ${aside.files} files are in ${aside.path}/ on the server.`,
    `They are deleted on ${day(aside.delete_after)}.`,
    'To rescue one, copy it out of that folder before then.',
  ])
  await expect(result.locator('code')).toHaveText(`${aside.path}/`)
  await expect(list).toContainText(`${total} shots · closed`)
  await expect(page.locator('[data-count="rejected"]')).toHaveText('2rejected')
  await expect(page.getByRole('button', { name: /Approve|Restore/ })).toHaveCount(0)

  // A set-aside shot says so where its photo was: no image, and no failed preview.
  const setAside = tile(page, gone.id)
  await expect(setAside.locator('[data-part="set-aside"]')).toHaveText('Set aside')
  await expect(setAside.locator('img')).toHaveCount(0)
  await expect(setAside).not.toContainText('No preview')
  await expect(setAside).not.toContainText('Preview didn’t load.')
  await expect(setAside).toHaveAttribute('aria-label', /set aside/)
  // A kept shot keeps its photo.
  await expect(tile(page, stays.id).locator('img')).toBeVisible()
  await expect(tile(page, stays.id).locator('[data-part="set-aside"]')).toHaveCount(0)
  await expect(tile(page, stays.id).locator('[data-part="state"]')).toHaveText('Kept')
  await expect(setAside.locator('[data-part="state"]')).toHaveText('Rejected')

  // The shot view says the same, with where the files are.
  await setAside.click()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1 })).toContainText(gone.name)
  const place = page.locator('[data-part="detail"] [data-part="set-aside"]')
  await expect(place).toContainText('Set aside')
  await expect(lines(place)).toHaveText([
    `The files are in ${aside.path}/ on the server.`,
    `They are deleted on ${day(aside.delete_after)}.`,
  ])
  await expect(page.locator('[data-part="detail"] figure img')).toHaveCount(0)
  await expect(errorBanners(page)).toHaveCount(0)
})
