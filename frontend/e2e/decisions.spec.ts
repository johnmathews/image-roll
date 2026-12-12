// W11 criterion 2: a decision made in the app is in the catalogue's event log, and undo
// restores the previous one.
import { DEMO_ROLL, eventLog } from './support/demo.ts'
import { apiRoll, expect, openSheet, readingOrder, shotOf, test, tile } from './support/fixtures.ts'

test('a decision made in the app is in the event log, and undo restores the one before', async ({
  page,
  freshDemo,
}) => {
  const before = await apiRoll(freshDemo)
  const shot = readingOrder(before)[0]!
  expect(shot.decision).toBe('undecided')
  const eventsBefore = await eventLog(freshDemo.root, DEMO_ROLL)
  await openSheet(page, freshDemo)

  await page.keyboard.press('x')
  await expect(page.locator('[data-part="toast"]')).toContainText('Rejected 1 shot.')
  await expect.poll(async () => shotOf(await apiRoll(freshDemo), shot.id).decision).toBe('reject')

  // The catalogue logs the change to the shot, and one line for the action undo will reverse.
  const afterDecision = await eventLog(freshDemo.root, DEMO_ROLL)
  const logged = afterDecision.slice(eventsBefore.length)
  expect(logged.filter((event) => event.shot_id !== null)).toEqual([
    expect.objectContaining({
      action: 'decision_changed',
      actor: 'web',
      shot_id: shot.id,
      old: 'undecided',
      new: 'reject',
    }),
  ])
  expect(logged.filter((event) => event.shot_id === null).map((event) => event.action)).toEqual([
    'decision_action',
  ])
  expect((await apiRoll(freshDemo)).roll.undoable).toBe(1)

  await page.keyboard.press('z')
  await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText('Undecided')
  await expect
    .poll(async () => shotOf(await apiRoll(freshDemo), shot.id).decision)
    .toBe('undecided')

  const afterUndo = await eventLog(freshDemo.root, DEMO_ROLL)
  expect(afterUndo.slice(afterDecision.length).filter((event) => event.shot_id !== null)).toEqual([
    expect.objectContaining({ shot_id: shot.id, old: 'reject', new: 'undecided' }),
  ])
  expect((await apiRoll(freshDemo)).roll.undoable).toBe(0)
})

test('undo restores the decision before, whatever it was', async ({ page, freshDemo }) => {
  const shot = readingOrder(await apiRoll(freshDemo))[0]!
  await openSheet(page, freshDemo)

  await page.keyboard.press('p')
  await page.keyboard.press('x')
  await expect.poll(async () => shotOf(await apiRoll(freshDemo), shot.id).decision).toBe('reject')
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
  await page.keyboard.press('x')

  await page.locator('[data-part="toast"]').getByRole('button', { name: /Undo/ }).click()

  await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText('Undecided')
  await expect
    .poll(async () => shotOf(await apiRoll(freshDemo), shot.id).decision)
    .toBe('undecided')
})

test('a batch is one action: one toast, one undo', async ({ page, freshDemo }) => {
  const before = await apiRoll(freshDemo)
  const suggested = readingOrder(before).filter((shot) => shot.analysis?.suggestion === 'reject')
  expect(suggested.length).toBeGreaterThan(1)
  const eventsBefore = (await eventLog(freshDemo.root, DEMO_ROLL)).length
  await openSheet(page, freshDemo)

  await page.keyboard.press('Control+k')
  await page.keyboard.type('reject suggested')
  await page.keyboard.press('Enter')

  await expect(page.locator('[data-part="toast"]')).toContainText(
    `Rejected ${suggested.length} shots.`,
  )
  await expect(page.locator('[data-count="rejected"] b')).toHaveText(String(suggested.length))
  await expect
    .poll(async () => (await apiRoll(freshDemo)).roll.counts.rejected)
    .toBe(suggested.length)
  const after = await apiRoll(freshDemo)
  expect(after.roll.undoable).toBe(1)
  const logged = (await eventLog(freshDemo.root, DEMO_ROLL)).slice(eventsBefore)
  const changed = logged.filter((event) => event.shot_id !== null)
  expect(changed.map((event) => event.shot_id).sort()).toEqual(
    suggested.map((shot) => shot.id).sort(),
  )
  expect(changed.every((event) => event.old === 'undecided' && event.new === 'reject')).toBe(true)
  expect(logged.filter((event) => event.action === 'decision_action')).toHaveLength(1)

  await page.keyboard.press('z')
  await expect(page.locator('[data-part="toast"]')).toContainText(
    `Undone. ${suggested.length} shots are undecided again.`,
  )
  await expect.poll(async () => (await apiRoll(freshDemo)).roll.counts.rejected).toBe(0)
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
  await expect(alert).toContainText('The decision wasn’t saved.')
  await expect(alert).toContainText(`${shot.name} is back as it was.`)
  await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText('Undecided')
  await expect(page.locator('[data-count="kept"] b')).toHaveText('0')
  await expect(page.locator('[data-part="toast"]')).toHaveCount(0)
  expect(shotOf(await apiRoll(freshDemo), shot.id).decision).toBe('undecided')

  await page.unroute('**/api/shots/*/decision')
  await alert.getByRole('button', { name: 'Retry decision' }).click()

  await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText('Kept')
  await expect(page.getByRole('alert')).toHaveCount(0)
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

  await page.keyboard.press('x')

  await expect(page.getByRole('alert')).toContainText(
    'Another process holds the catalogue. Try again.',
  )
  await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText('Undecided')
})

test('writes go out as JSON from the page’s own origin', async ({ page, freshDemo }) => {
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
  await expect(page.locator('[data-part="toast"]')).toContainText('Kept 1 shot.')
  await page.keyboard.press('z')
  await expect(page.locator('[data-part="toast"]')).toContainText('Undone.')

  expect(sent.map((request) => [request.method, request.type, request.body])).toEqual([
    ['PUT', 'application/json', '{"decision":"keep"}'],
    ['POST', 'application/json', '{}'],
  ])
  expect(sent[1]!.url).toBe(`/api/rolls/${DEMO_ROLL}/undo`)
})
