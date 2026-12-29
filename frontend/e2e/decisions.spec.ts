// W11 criterion 2: a decision made in the app is in the catalogue's event log, and undo
// restores the previous one.
import type { Page } from '@playwright/test'

import { DEMO_ROLL, eventLog } from './support/demo.ts'
import {
  apiRoll,
  crossed,
  errorBanners,
  expect,
  expectCounts,
  focusedId,
  focusedShot,
  openSheet,
  readingOrder,
  rejected,
  shotOf,
  stateWord,
  test,
  tile,
  type ApiRoll,
} from './support/fixtures.ts'

/** Every shot's state and the header's counts are what the API holds. */
async function expectScreenToMatch(page: Page, roll: ApiRoll): Promise<void> {
  for (const shot of readingOrder(roll)) {
    await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText(stateWord(shot))
  }
  const { kept, not_kept, not_viewed } = roll.roll.counts
  await expectCounts(page, { kept, rejected: not_kept - not_viewed, notViewed: not_viewed })
  expect(await crossed(page)).toEqual(rejected(roll))
}

test('a decision made in the app is in the event log, and undo restores the one before', async ({
  page,
  freshDemo,
}) => {
  const before = await apiRoll(freshDemo)
  const shot = readingOrder(before)[0]!
  expect(shot.decision).toBe('undecided')
  const eventsBefore = await eventLog(freshDemo.root, DEMO_ROLL)
  await openSheet(page, freshDemo)

  await page.keyboard.press('p')
  await expect(page.locator('[data-part="toast"]')).toContainText(`Kept ${shot.name}.`)
  await expect.poll(async () => shotOf(await apiRoll(freshDemo), shot.id).decision).toBe('keep')

  // The catalogue logs the change to the shot, and one line for the action undo will reverse.
  const afterDecision = await eventLog(freshDemo.root, DEMO_ROLL)
  const logged = afterDecision.slice(eventsBefore.length)
  expect(logged.filter((event) => event.shot_id !== null)).toEqual([
    expect.objectContaining({
      action: 'decision_changed',
      actor: 'web',
      shot_id: shot.id,
      old: 'undecided',
      new: 'keep',
    }),
  ])
  expect(logged.filter((event) => event.shot_id === null).map((event) => event.action)).toEqual([
    'decision_action',
  ])
  expect((await apiRoll(freshDemo)).roll.undoable).toBe(1)

  await page.keyboard.press('z')
  await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText('Not viewed')
  await expect
    .poll(async () => shotOf(await apiRoll(freshDemo), shot.id).decision)
    .toBe('undecided')

  const afterUndo = await eventLog(freshDemo.root, DEMO_ROLL)
  expect(afterUndo.slice(afterDecision.length).filter((event) => event.shot_id !== null)).toEqual([
    expect.objectContaining({ shot_id: shot.id, old: 'keep', new: 'undecided' }),
  ])
  expect((await apiRoll(freshDemo)).roll.undoable).toBe(0)
})

test('undo restores the decision before, whatever it was', async ({ page, freshDemo }) => {
  const shot = readingOrder(await apiRoll(freshDemo))[0]!
  await openSheet(page, freshDemo)

  await page.keyboard.press('p')
  await expect.poll(async () => shotOf(await apiRoll(freshDemo), shot.id).decision).toBe('keep')
  await page.keyboard.press('h') // P moved on: back to the kept shot
  await page.keyboard.press('u')
  await expect(page.locator('[data-part="toast"]')).toContainText(
    `Cleared the keep on ${shot.name}.`,
  )
  await expect
    .poll(async () => shotOf(await apiRoll(freshDemo), shot.id).decision)
    .toBe('undecided')
  await page.keyboard.press('z')

  await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText('Kept')
  await expect(page.locator('[data-part="toast"]')).toContainText(
    `Undone. ${shot.name} is kept again.`,
  )
  await expect.poll(async () => shotOf(await apiRoll(freshDemo), shot.id).decision).toBe('keep')
})

test('the Undo button in the toast does what Z does', async ({ page, freshDemo }) => {
  const shot = readingOrder(await apiRoll(freshDemo))[0]!
  await openSheet(page, freshDemo)
  await page.keyboard.press('p')
  await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText('Kept')

  await page.locator('[data-part="toast"]').getByRole('button', { name: /Undo/ }).click()

  await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText('Not viewed')
  await expect
    .poll(async () => shotOf(await apiRoll(freshDemo), shot.id).decision)
    .toBe('undecided')
})

test('a batch is one action: one toast, one undo', async ({ page, freshDemo }) => {
  const before = await apiRoll(freshDemo)
  const suggested = readingOrder(before).filter((shot) => shot.analysis?.suggestion === 'pick')
  expect(suggested.length).toBeGreaterThan(1)
  // A photo alone in its group shows no tag, and is kept all the same.
  const alone = before.groups.filter((group) => group.shots.length === 1)
  expect(alone.some((group) => suggested.includes(group.shots[0]!))).toBe(true)
  const eventsBefore = (await eventLog(freshDemo.root, DEMO_ROLL)).length
  await openSheet(page, freshDemo)

  await page.keyboard.press('Control+k')
  await page.keyboard.type('keep suggested')
  await page.keyboard.press('Enter')

  await expect(page.locator('[data-part="toast"]')).toContainText(`Kept ${suggested.length} shots.`)
  await expect(page.locator('[data-count="kept"] b')).toHaveText(String(suggested.length))
  await expect.poll(async () => (await apiRoll(freshDemo)).roll.counts.kept).toBe(suggested.length)
  const after = await apiRoll(freshDemo)
  expect(after.roll.undoable).toBe(1)
  const logged = (await eventLog(freshDemo.root, DEMO_ROLL)).slice(eventsBefore)
  const changed = logged.filter((event) => event.shot_id !== null)
  expect(changed.map((event) => event.shot_id).sort()).toEqual(
    suggested.map((shot) => shot.id).sort(),
  )
  expect(changed.every((event) => event.old === 'undecided' && event.new === 'keep')).toBe(true)
  expect(logged.filter((event) => event.action === 'decision_action')).toHaveLength(1)

  await page.keyboard.press('z')
  await expect(page.locator('[data-part="toast"]')).toContainText(
    `Undone. ${suggested.length} shots are back as they were.`,
  )
  await expect.poll(async () => (await apiRoll(freshDemo)).roll.counts.kept).toBe(0)
})

test('a decision the server never got is taken back, said, and can be retried', async ({
  page,
  freshDemo,
}) => {
  const shot = readingOrder(await apiRoll(freshDemo))[0]!
  await openSheet(page, freshDemo)
  await page.route('**/api/shots/*/decision', (route) => route.abort())

  await page.keyboard.press('p')

  const alert = page.getByRole('alert')
  await expect(alert).toContainText(`The keep for ${shot.name} wasn’t saved.`)
  await expect(alert).toContainText(`${shot.name} isn’t kept.`)
  await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText('Not viewed')
  await expect(page.locator('[data-count="kept"] b')).toHaveText('0')
  await expect(page.locator('[data-part="toast"]')).toHaveCount(0)
  expect(shotOf(await apiRoll(freshDemo), shot.id).decision).toBe('undecided')

  await page.unroute('**/api/shots/*/decision')
  await alert.getByRole('button', { name: 'Retry keep' }).click()

  await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText('Kept')
  await expect(errorBanners(page)).toHaveCount(0)
  await expect.poll(async () => shotOf(await apiRoll(freshDemo), shot.id).decision).toBe('keep')
})

test('a decision the server refuses is taken back with the server’s reason', async ({
  page,
  freshDemo,
}) => {
  const shot = readingOrder(await apiRoll(freshDemo))[0]!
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

  await page.keyboard.press('p')

  await expect(page.getByRole('alert')).toContainText(
    'Another process holds the catalogue. Try again.',
  )
  await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText('Not viewed')
})

test('writes go out as JSON from the page’s own origin', async ({ page, freshDemo }) => {
  const first = readingOrder(await apiRoll(freshDemo))[0]!
  await openSheet(page, freshDemo)
  const sent: { url: string; method: string; type: string | undefined; body: string | null }[] = []
  page.on('request', (request) => {
    if (request.method() !== 'GET' && request.url().includes('/api/')) {
      sent.push({
        url: new URL(request.url()).pathname,
        method: request.method(),
        type: request.headers()['content-type'],
        body: request.postData(),
      })
    }
  })

  await page.keyboard.press('p')
  await expect(page.locator('[data-part="toast"]')).toContainText(`Kept ${first.name}.`)
  await page.keyboard.press('z')
  await expect(page.locator('[data-part="toast"]')).toContainText('Undone.')

  expect(sent.map((request) => [request.method, request.type, request.body])).toEqual([
    ['PUT', 'application/json', '{"decision":"keep"}'],
    ['POST', 'application/json', '{}'],
  ])
  expect(sent[1]!.url).toBe(`/api/rolls/${DEMO_ROLL}/undo`)
})

// Going back from a shot to its sheet reads the roll again. A decision made on the next shot
// before the first decision is answered must not be wiped by that read.
test('a decision made right after going back to the sheet stays, and the screen ends as the server has it', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const [first, second] = [order[0]!, order[1]!]
  await openSheet(page, freshDemo)
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1 })).toContainText(first.name)

  // The first decision's answer is held back until the test lets it go. The second decision
  // takes 300 ms to reach the server, so a read sent beside it is answered first.
  let letGo!: () => void
  const held = new Promise<void>((resolve) => (letGo = resolve))
  let decisions = 0
  await page.route('**/api/shots/*/decision', async (route) => {
    decisions += 1
    if (decisions === 1) {
      const response = await route.fetch()
      await held
      await route.fulfill({ response })
    } else {
      await new Promise((resolve) => setTimeout(resolve, 300))
      await route.continue()
    }
  })

  await page.keyboard.press('p') // in the detail view: keeps the first, loads the second
  await expect(page.getByRole('heading', { level: 1 })).toContainText(second.name)
  await page.keyboard.press('Escape')
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(second.id))
  await page.keyboard.press('p') // on the next shot, before the first answer
  await expect(tile(page, second.id).locator('[data-part="state"]')).toHaveText('Kept')
  const readAgain = page.waitForResponse(
    (response) =>
      response.request().method() === 'GET' && response.url().endsWith(`/api/rolls/${DEMO_ROLL}`),
  )
  letGo()

  await expect.poll(async () => shotOf(await apiRoll(freshDemo), second.id).decision).toBe('keep')
  await readAgain
  const settled = await apiRoll(freshDemo)
  expect(shotOf(settled, first.id).decision).toBe('keep')
  expect(settled.roll.counts).toMatchObject({ kept: 2, not_kept: settled.roll.counts.shots - 2 })
  await expectScreenToMatch(page, settled)
})

const BUSY = {
  status: 503,
  json: {
    error: {
      code: 'catalogue_busy',
      message: 'Another process holds the catalogue.',
      hint: 'Try again.',
    },
  },
}

// W13 criterion 2 (issue #4): a refused decision's message stays until it is dealt with.
test('a refused decision’s message stays through three more key presses, and its shot says so too', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const [first, second] = [order[0]!, order[1]!]
  await openSheet(page, freshDemo)
  await page.route(`**/api/shots/${first.id}/decision`, (route) => route.fulfill(BUSY))

  await page.keyboard.press('p')

  const message = errorBanners(page)
  await expect(message).toHaveCount(1)
  await expect(message).toContainText(`The keep for ${first.name} wasn’t saved.`)
  await expect(message).toContainText(`${first.name} isn’t kept.`)
  await expect(message).toContainText('Another process holds the catalogue. Try again.')
  const line = tile(page, first.id).locator('[data-part="refused"]')
  await expect(line).toHaveText('Keep wasn’t saved')
  await expect(tile(page, first.id).locator('[data-part="state"]')).toHaveText('Not viewed')

  // Three more key presses: the move the refused keep made, a keep that is saved, and its undo.
  expect(await focusedId(page)).toBe(second.id)
  await page.keyboard.press('p')
  await expect(page.locator('[data-part="toast"]')).toContainText(`Kept ${second.name}.`)
  await page.keyboard.press('z')
  await expect(page.locator('[data-part="toast"]')).toContainText('Undone.')

  await expect(message).toHaveCount(1)
  await expect(message).toContainText(`The keep for ${first.name} wasn’t saved.`)
  await expect(line).toHaveText('Keep wasn’t saved')
  // It stays in view while the sheet scrolls.
  for (let press = 0; press < 30; press += 1) await page.keyboard.press('l')
  await expect(tile(page, first.id)).not.toBeInViewport()
  await expect(message).toBeInViewport()

  // Show shot goes to it. Dismiss message clears the message and the line.
  await message.getByRole('button', { name: 'Show shot' }).click()
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(first.id))
  await expect(tile(page, first.id)).toBeInViewport()
  await message.getByRole('button', { name: 'Dismiss message' }).click()
  await expect(message).toHaveCount(0)
  await expect(line).toHaveCount(0)
  expect(shotOf(await apiRoll(freshDemo), first.id).decision).toBe('undecided')
  expect(shotOf(await apiRoll(freshDemo), second.id).decision).toBe('undecided')
})

// Finding F19: a refused keep, another key, then Approve. Before W13 the next key press removed
// the message, and the roll was approved without the shot: under ADR-0013 it would be deleted.
test('a refused keep is not lost into an approval: Approve roll is off until it is retried or dismissed', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const first = order[0]!
  const total = order.length
  await openSheet(page, freshDemo)
  await page.route(`**/api/shots/${first.id}/decision`, (route) => route.fulfill(BUSY))
  const approvals: string[] = []
  page.on('request', (request) => {
    if (request.url().endsWith('/approve')) approvals.push(request.method())
  })

  await page.keyboard.press('p')
  const message = errorBanners(page)
  await expect(message).toContainText(`The keep for ${first.name} wasn’t saved.`)
  await expect(message).toContainText(`${first.name} isn’t kept.`)
  // Another key: the next shot, which has focus now, is kept, and the server saves it.
  await page.keyboard.press('p')
  await expect(page.locator('[data-count="kept"] b')).toHaveText('1')

  await expect(message).toContainText(`The keep for ${first.name} wasn’t saved.`)
  await expect(tile(page, first.id).locator('[data-part="refused"]')).toHaveText(
    'Keep wasn’t saved',
  )
  const approveRoll = page.getByRole('button', { name: 'Approve roll' })
  await expect(approveRoll).toBeDisabled()
  await expect(page.locator('[data-part="approve-note"]')).toHaveText(
    'Approve roll is off: 1 change wasn’t saved. Retry it, or dismiss its message, first.',
  )
  // The palette's command does not get past it either.
  await page.keyboard.press('Control+k')
  await page.getByRole('dialog').getByRole('option', { name: 'Approve roll' }).click()
  await expect(page.getByRole('button', { name: /^Approve \d+ shots?$/ })).toHaveCount(0)
  expect(approvals).toEqual([])
  expect((await apiRoll(freshDemo)).roll.state).toBe('analysed')

  // Retry keep, once the server takes it: the shot is kept, and Approve roll is back.
  await page.unroute(`**/api/shots/${first.id}/decision`)
  await message.getByRole('button', { name: 'Retry keep' }).click()
  await expect(tile(page, first.id).locator('[data-part="state"]')).toHaveText('Kept')
  await expect(message).toHaveCount(0)
  await expect(approveRoll).toBeEnabled()
  await approveRoll.click()
  await expect(page.getByRole('button', { name: 'Approve 2 shots' })).toBeVisible()
  await expect(page.locator('[data-part="approve-note"]')).toContainText(
    `${total - 2} other photos are deleted`,
  )
  expect(shotOf(await apiRoll(freshDemo), first.id).decision).toBe('keep')
})

// The other way round: a keep the server would not clear must not go to Immich unseen.
test('a refused clear says the shot is still kept, and Approve roll is off until it is dealt with', async ({
  page,
  freshDemo,
}) => {
  const first = readingOrder(await apiRoll(freshDemo))[0]!
  await openSheet(page, freshDemo)
  await page.keyboard.press('p')
  await expect.poll(async () => shotOf(await apiRoll(freshDemo), first.id).decision).toBe('keep')
  await page.route(`**/api/shots/${first.id}/decision`, (route) => route.fulfill(BUSY))

  await page.keyboard.press('h') // P moved on: back to the kept shot
  await page.keyboard.press('u')

  const message = errorBanners(page)
  await expect(message).toContainText(`The change to ${first.name} wasn’t saved.`)
  await expect(message).toContainText(`${first.name} is still kept.`)
  await expect(tile(page, first.id).locator('[data-part="refused"]')).toHaveText(
    'Change wasn’t saved',
  )
  await expect(tile(page, first.id).locator('[data-part="state"]')).toHaveText('Kept')
  await expect(page.locator('[data-count="kept"] b')).toHaveText('1')
  await expect(page.getByRole('button', { name: 'Approve roll' })).toBeDisabled()

  await page.unroute(`**/api/shots/${first.id}/decision`)
  await message.getByRole('button', { name: 'Retry change' }).click()
  await expect(tile(page, first.id).locator('[data-part="state"]')).toHaveText('Rejected')
  await expect(message).toHaveCount(0)
  await expect
    .poll(async () => shotOf(await apiRoll(freshDemo), first.id).decision)
    .toBe('undecided')
})

test('two refused decisions give two messages, and a refusal during the confirm step cancels it', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)
  // Each decision is answered only when the test says so, and then with a refusal.
  let answer!: () => void
  const held = new Promise<void>((resolve) => (answer = resolve))
  await page.route('**/api/shots/*/decision', async (route) => {
    await held
    await route.fulfill(BUSY)
  })

  await page.keyboard.press('p') // keeps the first shot and moves to the second
  await page.keyboard.press('p')
  await page.getByRole('button', { name: 'Approve roll' }).click()
  await expect(page.getByRole('button', { name: 'Approve 2 shots' })).toBeVisible()
  answer()

  const messages = errorBanners(page)
  await expect(messages.filter({ hasText: 'Approve roll was cancelled.' })).toContainText(
    'The decisions changed while it waited for the second press. Check the counts, then approve again.',
  )
  await expect(messages.filter({ hasText: 'wasn’t saved.' })).toHaveCount(2)
  await expect(
    messages.filter({ hasText: `The keep for ${order[1]!.name} wasn’t saved.` }),
  ).toHaveCount(1)
  await expect(
    messages.filter({ hasText: `The keep for ${order[0]!.name} wasn’t saved.` }),
  ).toHaveCount(1)
  await expect(page.getByRole('button', { name: 'Approve roll' })).toBeDisabled()
  await expect(page.locator('[data-part="approve-note"]')).toHaveText(
    'Approve roll is off: 2 changes weren’t saved. Retry each, or dismiss its message, first.',
  )
  await expect(page.locator('[data-part="refused"]')).toHaveCount(2)
  expect((await apiRoll(freshDemo)).roll.state).toBe('analysed')
})
