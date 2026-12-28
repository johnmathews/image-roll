// ADR-0013, keep or nothing: every shot starts undecided, and only a shot marked keep goes on.
// The reader sees two states. Nothing on any screen names a third.
import { existsSync } from 'node:fs'
import { readdir, readFile } from 'node:fs/promises'
import { join } from 'node:path'

import type { Page } from '@playwright/test'

import { DEMO_ROLL, REPO } from './support/demo.ts'
import {
  PHONE_EDITS,
  apiRoll,
  day,
  errorBanners,
  expect,
  focusedShot,
  lines,
  openSheet,
  readingOrder,
  settled,
  shotOf,
  signIn,
  signOut,
  test,
  tile,
  type ApiRoll,
} from './support/fixtures.ts'
import { approve, close, keepAllBut, setAsidePath, uploadedNotClosed } from './support/pipeline.ts'

const toast = (page: Page) => page.locator('[data-part="toast"]')
const count = (page: Page, name: string) => page.locator(`[data-count="${name}"] b`)

/** The one place the old word may show in review: the folder a close moves files to. */
const ALLOWED = '_rejected/'
/**
 * Past review a shot that was not kept is "rejected" (brand-design.md call 63): a word for what
 * the approval did, never a decision. "Reject" as a verb, a key, a button or a filter is still
 * caught, and so is "rejected" on a roll in review.
 */
const PAST_REVIEW: readonly (string | RegExp)[] = [ALLOWED, /\brejected\b/gi]

/** Every place the word is left in a text once the allowed folder name is taken out. */
function leftovers(text: string, allowed: readonly (string | RegExp)[] = [ALLOWED]): string[] {
  let rest = text
  for (const each of allowed) rest = rest.replaceAll(each, '')
  return [...rest.matchAll(/reject/gi)].map((found) =>
    rest.slice(Math.max(0, found.index - 60), found.index + 66),
  )
}

/**
 * The whole document as it stands: text, attributes, ids, classes, data attributes and labels
 * alike. Nothing in it says the old word, apart from the folder's name.
 */
async function saysNoThirdState(page: Page, screen: string, pastReview = false): Promise<void> {
  await settled(page)
  const html = await page.evaluate(() => document.documentElement.outerHTML)
  if (!pastReview) {
    expect(leftovers(html), `${screen} names a third state`).toEqual([])
    return
  }
  // Past review the word may be read or heard (the text and aria-label, which a screen reader
  // says), and nowhere else: no id, class, data attribute or state carries it, so a
  // data-state="rejected" still fails here.
  const { spoken, attributes } = await page.evaluate(() => {
    const all = [...document.querySelectorAll('*')].flatMap((element) => [...element.attributes])
    return {
      spoken: [
        document.body.innerText,
        ...all.filter((a) => a.name === 'aria-label').map((a) => a.value),
      ].join('\n'),
      attributes: all
        .filter((a) => a.name !== 'aria-label')
        .map((a) => `${a.name}="${a.value}"`)
        .join('\n'),
    }
  })
  expect(leftovers(spoken, PAST_REVIEW), `${screen} names a third state`).toEqual([])
  expect(leftovers(attributes), `${screen} names a third state in an attribute`).toEqual([])
}

// Acceptance criterion 1.
test('a roll approved with three keeps uploads exactly those three, and sets every other shot aside', async ({
  page,
  freshDemo,
}) => {
  const order = readingOrder(await apiRoll(freshDemo))
  const total = order.length
  const kept = [order[1]!, order[4]!, order[total - 1]!]
  const keptIds = kept.map((shot) => shot.id)
  await openSheet(page, freshDemo)

  // Three shots are marked keep. Nothing else on the roll is touched.
  for (const shot of kept) {
    await tile(page, shot.id).click()
    await page.keyboard.press('p')
    await expect(tile(page, shot.id).locator('[data-part="state"]')).toHaveText('Kept')
  }
  await expect(count(page, 'kept')).toHaveText('3')
  await expect(count(page, 'not-kept')).toHaveText(String(total - 3))
  const note = page.locator('[data-part="approve-note"]')
  await expect(lines(note)).toHaveText([
    'Approving this roll',
    '3 kept shots go to Immich and the library.',
    `${total - 3} discarded shots are deleted 14 days after the upload finishes.`,
  ])
  const approvals: (string | null)[] = []
  page.on('request', (request) => {
    if (request.url().endsWith('/approve')) approvals.push(request.postData())
  })

  await page.getByRole('button', { name: 'Approve roll' }).click()
  await expect(lines(note)).toHaveText([
    'This can’t be undone.',
    '3 kept shots go to Immich and the library.',
    `${total - 3} discarded shots are deleted 14 days after the upload finishes.`,
  ])
  expect(approvals).toEqual([])
  await page.getByRole('button', { name: 'Approve 3 shots' }).click()
  const result = page.locator('[data-part="approve-result"]')
  await expect(lines(result)).toHaveText([
    'Approved.',
    '3 shots are queued for upload to Immich.',
    `${total - 3} shots are rejected.`,
    'Rejected shots are deleted 14 days after the upload finishes.',
    'Decisions on this roll can no longer change.',
  ])
  // One press, no confirmation beyond the two: only a roll with nothing kept takes a third.
  expect(approvals).toEqual(['{}'])
  const approved = await apiRoll(freshDemo)
  expect(approved.roll.counts).toMatchObject({ kept: 3, not_kept: total - 3, deleted: 0 })
  for (const shot of readingOrder(approved)) {
    expect(shot.outcome, shot.name).toBe(keptIds.includes(shot.id) ? 'kept' : 'not_kept')
  }

  // The real upload, archive and close.
  await uploadedNotClosed(freshDemo)
  await close(freshDemo)
  const closed = await apiRoll(freshDemo)
  expect(closed.roll).toMatchObject({ state: 'closed', closed: true })
  expect(closed.roll.counts).toMatchObject({ kept: 3, not_kept: total - 3, deleted: 0 })
  for (const shot of readingOrder(closed)) {
    expect(shot.outcome, shot.name).toBe(keptIds.includes(shot.id) ? 'kept' : 'set_aside')
    // No decision was written for a shot nobody touched.
    expect(shot.decision, shot.name).toBe(keptIds.includes(shot.id) ? 'keep' : 'undecided')
  }
  const aside = closed.roll.set_aside!
  expect(aside).toMatchObject({ path: setAsidePath(), shots: total - 3 })
  expect(existsSync(join(freshDemo.root, aside.path))).toBe(true)

  await page.reload()
  await expect(lines(result)).toHaveText([
    'Closed.',
    '3 shots are in Immich.',
    `${total - 3} shots are rejected.`,
    `Their ${aside.files} files are in ${aside.path}/ on the server.`,
    `They are deleted on ${day(aside.delete_after)}.`,
    'To rescue one, copy it out of that folder before then.',
  ])
  await expect(count(page, 'kept')).toHaveText('3')
  await expect(page.locator('[data-count="not-kept"]')).toHaveText(`${total - 3}rejected`)
  for (const shot of readingOrder(closed)) {
    const state = tile(page, shot.id).locator('[data-part="state"]')
    if (keptIds.includes(shot.id)) {
      await expect(state).toHaveText('Kept')
      await expect(tile(page, shot.id).locator('[data-part="set-aside"]')).toHaveCount(0)
    } else {
      await expect(state).toHaveText('Rejected')
      await expect(tile(page, shot.id).locator('[data-part="set-aside"]')).toHaveText('Set aside')
    }
  }
  await saysNoThirdState(page, 'the closed roll', true)
})

// Acceptance criterion 2.
test('a roll nobody touched is approved only at the third press, and keeps nothing', async ({
  page,
  freshDemo,
}) => {
  const total = readingOrder(await apiRoll(freshDemo)).length
  await openSheet(page, freshDemo)
  const note = page.locator('[data-part="approve-note"]')
  await expect(lines(note)).toHaveText([
    'Approving this roll',
    'Nothing goes to Immich.',
    `All ${total} shots are discarded.`,
    `They are deleted 14 days after the roll is closed.`,
  ])
  const sent: { body: string | null; answered: number | null }[] = []
  page.on('request', (request) => {
    if (request.url().endsWith('/approve')) sent.push({ body: request.postData(), answered: null })
  })
  page.on('response', (response) => {
    if (response.url().endsWith('/approve')) sent.at(-1)!.answered = response.status()
  })

  // The first press sends nothing.
  await page.getByRole('button', { name: 'Approve roll' }).click()
  const first = page.getByRole('button', { name: 'Approve and upload nothing' })
  await expect(first).toBeVisible()
  await expect(lines(note).first()).toHaveText('This can’t be undone.')
  await expect(lines(note).nth(1)).toHaveText('Nothing goes to Immich.')
  expect(sent).toEqual([])

  // The second press asks the server, which refuses: no shot is kept. Nothing is approved.
  await first.click()
  const second = page.getByRole('button', { name: 'Approve and keep nothing' })
  await expect(second).toBeVisible()
  await expect(lines(note)).toHaveText([
    'No shot on this roll is kept.',
    'Nothing goes to Immich.',
    `All ${total} shots are deleted 14 days after the roll is closed.`,
    'Press again to approve.',
  ])
  expect(sent).toEqual([{ body: '{}', answered: 409 }])
  expect((await apiRoll(freshDemo)).roll).toMatchObject({ state: 'analysed', reviewable: true })
  expect(existsSync(join(freshDemo.root, '20_outbox', DEMO_ROLL))).toBe(false)
  await saysNoThirdState(page, 'the second confirmation')

  // Cancel is still the way out, and it leaves the roll in review.
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: 'Approve roll' })).toBeFocused()
  expect(sent).toHaveLength(1)
  await page.getByRole('button', { name: 'Approve roll' }).click()
  await page.getByRole('button', { name: 'Approve and upload nothing' }).click()
  await expect(second).toBeVisible()

  // The third press says so explicitly.
  await second.click()
  await expect(lines(page.locator('[data-part="approve-result"]'))).toHaveText([
    'Approved.',
    'Nothing goes to Immich.',
    `All ${total} shots are rejected.`,
    'Rejected shots are deleted 14 days after the roll is closed.',
    'Decisions on this roll can no longer change.',
  ])
  expect(sent.map((each) => [each.body, each.answered])).toEqual([
    ['{}', 409],
    ['{}', 409],
    ['{"keep_nothing":true}', 200],
  ])
  const after = await apiRoll(freshDemo)
  expect(after.roll.state).toBe('nothing_kept')
  expect(after.roll.counts).toMatchObject({ kept: 0, not_kept: total })
  await saysNoThirdState(page, 'the roll with nothing kept', true)
})

// Acceptance criterion 3, on the keyboard: X is U's second key (call 87), and never a reject.
test('X clears a keep as U does on the sheet and in the shot view, and a second P leaves it kept', async ({
  page,
  freshDemo,
}) => {
  const [first, second, third] = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)
  const writes: string[] = []
  page.on('request', (request) => {
    if (request.method() !== 'GET' && request.url().includes('/api/')) {
      writes.push(`${request.method()} ${new URL(request.url()).pathname} ${request.postData()}`)
    }
  })
  const drawn = () =>
    page.evaluate(() => new Promise((done) => requestAnimationFrame(() => done(null))))
  const keep = `PUT /api/shots/${first!.id}/decision {"decision":"keep"}`
  const clear = `PUT /api/shots/${first!.id}/decision {"decision":"undecided"}`

  // ⇧X is no key. X on an undecided shot changes nothing and moves on, as U does.
  await page.keyboard.press('Shift+x')
  await drawn()
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(first!.id))
  await page.keyboard.press('x')
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(second!.id))
  await expect(tile(page, first!.id).locator('[data-part="state"]')).toHaveText('Undecided')
  await expect(toast(page)).toHaveCount(0)
  expect(writes).toEqual([])

  // X on a kept shot clears the keep, says so, and moves on; Z brings the keep back.
  await page.keyboard.press('h')
  await page.keyboard.press('p')
  await expect(toast(page)).toContainText(`Kept ${first!.name}.`)
  await expect(count(page, 'kept')).toHaveText('1')
  await page.keyboard.press('h') // P moved on: back to the kept shot
  await page.keyboard.press('x')
  await expect(toast(page)).toContainText(`Cleared the keep on ${first!.name}.`)
  await expect(tile(page, first!.id).locator('[data-part="state"]')).toHaveText('Undecided')
  await expect(count(page, 'kept')).toHaveText('0')
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(second!.id))
  // The requests first: the shot is undecided on the server before the keep arrives there too.
  await expect.poll(() => writes).toEqual([keep, clear])
  await expect
    .poll(async () => shotOf(await apiRoll(freshDemo), first!.id).decision)
    .toBe('undecided')
  await page.keyboard.press('z')
  await expect(toast(page)).toContainText(`Undone. ${first!.name} is kept again.`)
  await expect(count(page, 'kept')).toHaveText('1')
  await expect.poll(async () => shotOf(await apiRoll(freshDemo), first!.id).decision).toBe('keep')

  // P again: the shot stays kept, and focus moves on. A double press never takes a keep away.
  const afterUndo = writes.length
  await page.keyboard.press('p')
  await drawn()
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(second!.id))
  await expect(tile(page, first!.id).locator('[data-part="state"]')).toHaveText('Kept')
  await expect(count(page, 'kept')).toHaveText('1')
  await expect.poll(async () => shotOf(await apiRoll(freshDemo), first!.id).decision).toBe('keep')
  expect(writes).toHaveLength(afterUndo)

  // U clears it too, and Z brings it back.
  await page.keyboard.press('h')
  await page.keyboard.press('u')
  await expect(toast(page)).toContainText(`Cleared the keep on ${first!.name}.`)
  await expect(tile(page, first!.id).locator('[data-part="state"]')).toHaveText('Undecided')
  await expect(count(page, 'kept')).toHaveText('0')
  await expect
    .poll(async () => shotOf(await apiRoll(freshDemo), first!.id).decision)
    .toBe('undecided')
  await page.keyboard.press('z')
  await expect(toast(page)).toContainText(`Undone. ${first!.name} is kept again.`)
  await expect(count(page, 'kept')).toHaveText('1')
  await expect.poll(async () => shotOf(await apiRoll(freshDemo), first!.id).decision).toBe('keep')

  // The shot view: X clears a keep there too and loads the next shot; on an undecided shot it
  // writes nothing and moves on.
  await page.keyboard.press('Enter')
  const heading = page.getByRole('heading', { level: 1 })
  const state = page.locator('[data-part="detail"] [data-part="state"]')
  await expect(heading).toContainText(first!.name)
  await expect(state).toHaveText('Kept')
  const opened = writes.length
  await page.keyboard.press('x')
  await expect(heading).toContainText(second!.name)
  await expect(toast(page)).toContainText(`Cleared the keep on ${first!.name}.`)
  await expect
    .poll(async () => shotOf(await apiRoll(freshDemo), first!.id).decision)
    .toBe('undecided')
  expect(writes.slice(opened)).toEqual([clear])
  await expect(state).toHaveText('Undecided')
  await page.keyboard.press('x')
  await expect(heading).toContainText(third!.name)
  await drawn()
  expect(writes.slice(opened)).toEqual([clear])
  // Z takes back each press: the X that only moved on first, and then the one that cleared the keep.
  await page.keyboard.press('z')
  await expect(heading).toContainText(second!.name)
  await expect(toast(page)).toContainText('It was undecided already.')
  expect(writes.slice(opened)).toEqual([clear])
  await page.keyboard.press('z')
  await expect(heading).toContainText(first!.name)
  await expect(state).toHaveText('Kept')
  await expect.poll(async () => (await apiRoll(freshDemo)).roll.counts.kept).toBe(1)

  // The bar and the palette draw Clear keep with U, its first key: X is never drawn alone.
  await expect(page.locator('kbd', { hasText: /^X$/ })).toHaveCount(0)
  await page.keyboard.press('Control+k')
  const palette = page.getByRole('dialog')
  await expect(palette.getByRole('option', { name: 'Keep shot' })).toBeVisible()
  await expect(palette.getByRole('option', { name: 'Clear keep' })).toContainText('U')
  await expect(palette.locator('kbd', { hasText: /^X$/ })).toHaveCount(0)
  await page.keyboard.press('Escape')
  // Clear keep is offered only for a kept shot: the next one is undecided.
  await page.keyboard.press('l')
  await expect(heading).toContainText(second!.name)
  await page.keyboard.press('Control+k')
  await expect(palette.getByRole('option', { name: 'Keep shot' })).toBeVisible()
  await expect(palette.getByRole('option', { name: 'Clear keep' })).toHaveCount(0)
  await page.keyboard.press('Escape')
  await page.keyboard.press('h')
  await page.keyboard.press('Control+k')
  await palette.getByRole('option', { name: 'Clear keep' }).click()
  await expect(state).toHaveText('Undecided')
  await expect.poll(async () => (await apiRoll(freshDemo)).roll.counts.kept).toBe(0)
})

// Acceptance criterion 3, on every screen the suite can reach.
test.describe('no screen names a third state', () => {
  test.setTimeout(90_000)

  test('a roll in review: login, rolls, sheet, palette, shot view, messages and the confirm step', async ({
    page,
    freshDemo,
  }) => {
    const order = readingOrder(await apiRoll(freshDemo))
    const suggested = order.find((shot) => shot.analysis?.suggestion === 'skip')!
    expect(suggested).toBeDefined()

    await signOut(page.context())
    await page.goto(`${freshDemo.url}/login`)
    await expect(page.getByLabel('Password')).toBeVisible()
    await saysNoThirdState(page, 'the login screen')

    await signIn(page.context(), freshDemo)
    await page.goto(`${freshDemo.url}/rolls`)
    await expect(page.getByRole('main')).toContainText(DEMO_ROLL)
    await saysNoThirdState(page, 'the roll list')

    // The sheet, with every tile drawn: the tags of the analysis are on it.
    await openSheet(page, freshDemo)
    await expect(tile(page, suggested.id)).toContainText('Suggested skip')
    await saysNoThirdState(page, 'the untouched sheet')
    await page.keyboard.press('p')
    await expect(toast(page)).toContainText(`Kept ${order[0]!.name}.`)
    await saysNoThirdState(page, 'the sheet after a keep')
    await page.keyboard.press('h') // P moved on: back to the kept shot
    await page.keyboard.press('u')
    await expect(toast(page)).toContainText(`Cleared the keep on ${order[0]!.name}.`)
    await saysNoThirdState(page, 'the sheet after a keep is cleared')
    await page.keyboard.press('z')
    await expect(toast(page)).toContainText('Undone.')
    await saysNoThirdState(page, 'the sheet after an undo')

    // The palette, with a kept shot in focus and with all its commands listed.
    await page.keyboard.press('Control+k')
    await expect(page.getByRole('dialog').getByRole('option', { name: 'Clear keep' })).toBeVisible()
    await expect(page.getByRole('dialog').getByRole('option', { name: 'Keep picks' })).toBeVisible()
    await saysNoThirdState(page, 'the command palette')
    await page.keyboard.type('reject')
    await expect(page.getByRole('dialog').getByRole('option')).toHaveCount(0)
    await page.keyboard.press('Escape')

    // The shot view of a kept shot, of an undecided one and of a suggested skip.
    await page.keyboard.press('Enter')
    await expect(page.getByRole('heading', { name: 'Files' })).toBeVisible()
    await expect(page.getByRole('button', { name: /Clear keep/ })).toBeEnabled()
    await saysNoThirdState(page, 'the shot view of a kept shot')
    await page.keyboard.press('l')
    await expect(page.getByRole('button', { name: /Clear keep/ })).toBeDisabled()
    await saysNoThirdState(page, 'the shot view of an undecided shot')
    await page.goto(`${freshDemo.url}/rolls/${DEMO_ROLL}/shots/${suggested.id}`)
    await expect(page.locator('[data-part="detail"]')).toContainText('Suggested skip')
    await expect(page.getByRole('heading', { name: 'Files' })).toBeVisible()
    await saysNoThirdState(page, 'the shot view of a suggested skip')

    // A keep and a clear the server refuses.
    await openSheet(page, freshDemo)
    await page.route('**/api/shots/*/decision', (route) =>
      route.fulfill({
        status: 500,
        json: {
          error: { code: 'operation_failed', message: 'The catalogue failed.', hint: 'Try again.' },
        },
      }),
    )
    await page.keyboard.press('u') // the kept first shot, then on to the second
    await page.keyboard.press('p')
    await expect(errorBanners(page)).toHaveCount(2)
    await expect(page.locator('[data-part="refused"]')).toHaveCount(2)
    await saysNoThirdState(page, 'the sheet with two changes that were not saved')
    await page.unroute('**/api/shots/*/decision')
    for (let left = 2; left > 0; left -= 1) {
      await page.getByRole('button', { name: 'Dismiss message' }).first().click()
      await expect(errorBanners(page)).toHaveCount(left - 1)
    }
    await expect(errorBanners(page)).toHaveCount(0)

    // The confirm step, and its one filter.
    await page.getByRole('button', { name: 'Approve roll' }).click()
    await expect(page.getByRole('button', { name: 'Approve 1 shot', exact: true })).toBeVisible()
    await saysNoThirdState(page, 'the confirm step')
    await page.keyboard.press('p')
    await expect(toast(page)).toContainText('Approve roll is waiting')
    await page.getByRole('button', { name: 'Show discarded' }).click()
    await expect(page.locator('[data-part="showing"]')).toBeVisible()
    await expect(page.locator('[data-shot-id]')).toHaveCount(order.length - 1)
    await saysNoThirdState(page, 'the sheet showing only the discarded shots')

    // A phone, at 390px: the sheet with its bar, and the shot view.
    await page.keyboard.press('Escape')
    await page.setViewportSize({ width: 390, height: 844 })
    await expect(page.locator('[data-part="phone-bar"]')).toBeVisible()
    await saysNoThirdState(page, 'the sheet on a phone')
    await page.getByRole('button', { name: 'Open shot' }).click()
    await expect(page.locator('[data-part="shot-nav"]')).toBeVisible()
    await saysNoThirdState(page, 'the shot view on a phone')
    await page.setViewportSize({ width: 1280, height: 720 })
    await page.keyboard.press('Escape')

    // Approved.
    await page.getByRole('button', { name: 'Approve roll' }).click()
    await page.getByRole('button', { name: 'Approve 1 shot', exact: true }).click()
    await expect(page.locator('[data-part="approve-result"]')).toContainText('Approved.')
    await saysNoThirdState(page, 'the approved roll', true)
    await page.keyboard.press('p')
    await expect(toast(page)).toContainText('Decisions on this roll can no longer change.')
    await page.keyboard.press('Control+k')
    await expect(page.getByRole('dialog')).toBeVisible()
    await saysNoThirdState(page, 'the palette of an approved roll', true)
    await page.keyboard.press('Escape')
    await page.keyboard.press('l')
    await page.keyboard.press('Enter')
    await expect(page.getByRole('heading', { name: 'Files' })).toBeVisible()
    await expect(page.locator('[data-part="detail"] [data-part="state"]')).toHaveText('Rejected')
    await saysNoThirdState(page, 'a shot of an approved roll', true)
  })

  test('a roll past review: uploaded, closed with shots set aside, and after they are deleted', async ({
    page,
    freshDemo,
  }) => {
    const order = readingOrder(await apiRoll(freshDemo))
    const gone = order[0]!
    await keepAllBut(freshDemo, order, [gone.id, order[4]!.id])
    await approve(freshDemo)
    await uploadedNotClosed(freshDemo)
    await openSheet(page, freshDemo)
    await expect(page.locator('[data-part="approve-result"]')).toContainText('isn’t closed yet')
    await saysNoThirdState(page, 'the uploaded roll', true)

    await close(freshDemo)
    await page.reload()
    await expect(page.locator('[data-part="set-aside-path"]')).toHaveText(`${setAsidePath()}/`)
    await expect(page.locator('[data-shot-id] [data-part="set-aside"]')).toHaveCount(2)
    // The folder's name is the one place the word is left, and it is there.
    const html = await page.evaluate(() => document.documentElement.outerHTML)
    expect(html).toContain(ALLOWED)
    await saysNoThirdState(page, 'the closed roll', true)
    await page.goto(`${freshDemo.url}/rolls`)
    await expect(page.getByRole('main')).toContainText('closed')
    await saysNoThirdState(page, 'the roll list with a closed roll', true)
    await page.goto(`${freshDemo.url}/rolls/${DEMO_ROLL}/shots/${gone.id}`)
    await expect(page.locator('[data-part="detail"] [data-part="set-aside"]')).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Files' })).toBeVisible()
    await saysNoThirdState(page, 'a shot that was set aside', true)
    await page.setViewportSize({ width: 390, height: 844 })
    await saysNoThirdState(page, 'a shot that was set aside, on a phone', true)
    await page.setViewportSize({ width: 1280, height: 720 })

    // Fourteen days on, the sweep has deleted the files. The suite cannot move the server's
    // clock, so the roll the server gives is rewritten on its way to the page: what the API
    // answers then (docs/api.md §4.2) is pinned by tests/web.
    const closed = await apiRoll(freshDemo)
    const swept = (shot: ApiRoll['not_scored'][number]) =>
      shot.outcome === 'set_aside' ? { ...shot, outcome: 'deleted', thumb_url: null } : shot
    const summary = {
      ...closed.roll,
      set_aside: null,
      counts: { ...closed.roll.counts, deleted: closed.roll.counts.not_kept },
    }
    await page.route(`**/api/rolls/${DEMO_ROLL}`, (route) =>
      route.fulfill({
        json: {
          roll: summary,
          groups: closed.groups.map((group) => ({ ...group, shots: group.shots.map(swept) })),
          not_scored: closed.not_scored.map(swept),
        },
      }),
    )
    await openSheet(page, freshDemo)
    await expect(lines(page.locator('[data-part="approve-result"]'))).toHaveText([
      'Closed.',
      `${order.length - 2} shots are in Immich.`,
      'The 2 rejected shots were deleted.',
    ])
    await expect(page.locator('[data-shot-id] [data-part="deleted"]')).toHaveText([
      'Deleted',
      'Deleted',
    ])
    await expect(tile(page, gone.id)).toHaveAttribute('aria-label', /deleted/i)
    await saysNoThirdState(page, 'the closed roll after its deletion', true)
    await tile(page, gone.id).click()
    await page.keyboard.press('Enter')
    await expect(lines(page.locator('[data-part="detail"] [data-part="deleted"]'))).toHaveText([
      'This shot was rejected.',
      'Its files were deleted after the roll was closed.',
    ])
    await saysNoThirdState(page, 'a shot that was deleted', true)
  })
})

// The built app itself. The pages above show what a reader can reach. This reads every string
// the app could ever show: the built scripts, styles and page.
test('the built app holds the word nowhere but in code that settles promises and the past-review word', async () => {
  const built = join(REPO, 'src', 'image_roll', 'web', 'static')
  const files = (await readdir(built, { recursive: true })).filter((name) =>
    /\.(js|css|html|svg|json|webmanifest)$/.test(name),
  )
  expect(files.some((name) => name.endsWith('.js'))).toBe(true)
  // JavaScript's own names, in the libraries the bundle carries (Vue Router, Pinia and Vite's
  // preloader): `Promise.reject` and the `rejected` status of `Promise.allSettled`. Neither is
  // ever shown. The app's own source has neither (client.ts names its executor `fail`).
  // The app's own word past review, "rejected" (call 63), is allowed as that word only.
  const language = [/Promise\.reject\b/g]
  for (const name of files) {
    const text = await readFile(join(built, name), 'utf8')
    expect(leftovers(text, [...PAST_REVIEW, ...language]), name).toEqual([])
  }
})

// The check itself: it must find the word when it is there, or it proves nothing.
test('the check finds the word in text, in an attribute and in any case', async ({
  page,
  demo,
}) => {
  await openSheet(page, demo)
  await saysNoThirdState(page, 'the sheet')
  for (const plant of [
    (shot: Element) => shot.setAttribute('data-state', 'reject'),
    (shot: Element) => shot.setAttribute('aria-label', 'Rejected'),
    (shot: Element) => shot.append('REJECT'),
    (shot: Element) => shot.classList.add('text-reject'),
  ]) {
    await page.reload()
    await expect(focusedShot(page)).toBeVisible()
    await focusedShot(page).evaluate(plant)
    const html = await page.evaluate(() => document.documentElement.outerHTML)
    expect(leftovers(html)).toHaveLength(1)
  }
  expect(leftovers('in _rejected/roll-1/ and _Rejected/ and `Promise.reject(e)`')).toHaveLength(2)
  // Past review the word "rejected" is allowed, and the verb is not.
  expect(leftovers('31 shots are rejected. Reject shot. R rejects.', PAST_REVIEW)).toHaveLength(2)
})

// A phone, 390 by 844: the bar's buttons, their widths and their targets.
test.describe('the phone’s bar at 390px', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true })

  /**
   * Every button of the bar: the same width, nothing cut, and 44px or more to press. The shot
   * view's star row above them is measured on its own (stars.spec.ts).
   */
  async function evenAndLarge(page: Page, howMany: number): Promise<void> {
    const buttons = page.locator('[data-part="phone-bar"] button:not([role="radio"])')
    const boxes = await buttons.evaluateAll((buttons) =>
      buttons.map((button) => {
        // The height a press can land on: the button's row, as a11y.spec.ts measures it.
        const box = button.getBoundingClientRect()
        const x = box.left + box.width / 2
        const middle = box.top + box.height / 2
        const takes = (y: number): boolean => {
          const hit = document.elementFromPoint(x, y)
          return hit !== null && button.contains(hit)
        }
        let height = 0
        while (height < 60 && takes(middle - height / 2 - 1) && takes(middle + height / 2)) {
          height += 2
        }
        return {
          top: box.top,
          width: box.width,
          height,
          cut: button.scrollWidth > button.clientWidth,
        }
      }),
    )
    expect(boxes).toHaveLength(howMany)
    for (const box of boxes) {
      // Even among those of its own row.
      const first = boxes.find((other) => other.top === box.top)!
      expect(Math.abs(box.width - first.width)).toBeLessThanOrEqual(1)
      expect(box.height).toBeGreaterThanOrEqual(44)
      expect(box.cut).toBe(false)
    }
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true)
  }

  test('the sheet has Keep shot, Open shot and Edit shot, and the first follows the focused shot', async ({
    page,
    freshDemo,
  }) => {
    const order = readingOrder(await apiRoll(freshDemo))
    await openSheet(page, freshDemo)
    const buttons = page.locator('[data-part="phone-bar"]').getByRole('button')
    await expect(buttons).toHaveText(['Keep shot', 'Open shot', /^Edit shot/, ...PHONE_EDITS])
    await evenAndLarge(page, 3 + PHONE_EDITS.length)

    // Keep shot keeps the shot and moves focus to the next, as P does.
    await buttons.first().tap()
    await expect(tile(page, order[0]!.id).locator('[data-part="state"]')).toHaveText('Kept')
    await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(order[1]!.id))
    await expect(buttons).toHaveText(['Keep shot', 'Open shot', /^Edit shot/, ...PHONE_EDITS])
    await tile(page, order[0]!.id).tap()
    await expect(buttons).toHaveText(['Clear keep', 'Open shot', /^Edit shot/, ...PHONE_EDITS])
    await evenAndLarge(page, 3 + PHONE_EDITS.length)
    await tile(page, order[1]!.id).tap()
    await expect(buttons).toHaveText(['Keep shot', 'Open shot', /^Edit shot/, ...PHONE_EDITS])
    await tile(page, order[0]!.id).tap()
    await expect(buttons).toHaveText(['Clear keep', 'Open shot', /^Edit shot/, ...PHONE_EDITS])
    await tile(page, order[0]!.id).tap()
    // A second tap on the focused shot opens it: the shot view's bar has no Open shot.
    await expect(buttons).toHaveText(['Clear keep', /^Edit shot/, ...PHONE_EDITS])
    await evenAndLarge(page, 2 + PHONE_EDITS.length)
    // Clear keep clears it and loads the next shot, which is undecided.
    await buttons.first().tap()
    await expect(page.getByRole('heading', { level: 1 })).toContainText(order[1]!.name)
    await expect(page.locator('[data-part="detail"] [data-part="state"]')).toHaveText('Undecided')
    await expect(buttons).toHaveText(['Keep shot', /^Edit shot/, ...PHONE_EDITS])
    await expect
      .poll(async () => shotOf(await apiRoll(freshDemo), order[0]!.id).decision)
      .toBe('undecided')

    // Past review the sheet's bar holds Open shot alone, and the shot view has no bar.
    await keepAllBut(freshDemo, order, [order[0]!.id])
    await approve(freshDemo)
    await openSheet(page, freshDemo)
    await expect(buttons).toHaveText(['Open shot'])
    await evenAndLarge(page, 1)
    await buttons.first().tap()
    await expect(page.locator('[data-part="shot-nav"]')).toBeVisible()
    await expect(page.locator('[data-part="phone-bar"]')).toHaveCount(0)
  })

  test('nothing scrolls sideways at 375px, on a kept shot or in the confirm step', async ({
    page,
    freshDemo,
  }) => {
    await page.setViewportSize({ width: 375, height: 760 })
    const fits = () =>
      page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
    await openSheet(page, freshDemo)
    await page.getByRole('button', { name: 'Keep shot' }).tap()
    // Focus moved on: a tap brings it back to the kept shot.
    await page.locator('[data-shot-id]').first().tap()
    await expect(page.getByRole('button', { name: 'Clear keep' })).toBeVisible()
    expect(await fits()).toBe(true)
    await page.getByRole('button', { name: 'Approve roll' }).tap()
    await expect(page.getByRole('button', { name: 'Show discarded' })).toBeVisible()
    expect(await fits()).toBe(true)
    await page.getByRole('button', { name: 'Show discarded' }).tap()
    await expect(page.locator('[data-part="showing"]')).toBeVisible()
    expect(await fits()).toBe(true)
  })
})
