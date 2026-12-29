// ADR-0013, keep or nothing: every shot starts without a mark, and only a shot marked keep goes on.
// The reader sees three states: Kept, Rejected for a shot that was left without a keep, and Not
// viewed (ADR-0056). Every screen says the same three, and each is the one the server has.
import { existsSync } from 'node:fs'
import { readdir, readFile } from 'node:fs/promises'
import { join } from 'node:path'

import type { Page } from '@playwright/test'

import { type Demo, DEMO_ROLL, REPO } from './support/demo.ts'
import {
  PHONE_EDITS,
  apiRoll,
  countsAsServed,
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
  stateWord,
  test,
  tile,
  type ApiRoll,
} from './support/fixtures.ts'
import { approve, close, keepAllBut, setAsidePath, uploadedNotClosed } from './support/pipeline.ts'

const toast = (page: Page) => page.locator('[data-part="toast"]')
const count = (page: Page, name: string) => page.locator(`[data-count="${name}"] b`)

/** The words the app had for a shot before 2026-12-29, read or heard anywhere. */
const OLD_WORDS = /undecided|not kept|\bpick(s|ed)?\b/gi
/** The folder a close moves files to. */
const FOLDER = '_rejected/'
/**
 * How "reject" may stand on a screen. In review: the state "Rejected", its count, the key hint
 * "Reject" and the button "Reject shot". Past review nobody rejects anything any more, so only
 * "rejected" is left (brand-design.md calls 63 and 176).
 */
const REJECT = {
  review: [FOLDER, /\brejected\b/gi, /\bReject shot\b/g, /\bReject\b/g],
  past: [FOLDER, /\brejected\b/gi],
} as const

/** Every place a text says "reject" in another way than those. */
function leftovers(text: string, allowed: readonly (string | RegExp)[]): string[] {
  let rest = text
  for (const each of allowed) rest = rest.replaceAll(each, '')
  return [...rest.matchAll(/reject/gi)].map((found) =>
    rest.slice(Math.max(0, found.index - 60), found.index + 66),
  )
}

/** What a reader sees and what a screen reader says: the text and every `aria-label`. */
const spoken = (page: Page): Promise<string> =>
  page.evaluate(() =>
    [
      document.body.innerText,
      ...[...document.querySelectorAll('[aria-label]')].map((each) =>
        each.getAttribute('aria-label'),
      ),
    ].join('\n'),
  )

/** The state each shot on the screen shows: its word, and whether a cross lies over its photo. */
const shown = (page: Page): Promise<Record<string, string>> =>
  page.evaluate(() =>
    Object.fromEntries(
      [...document.querySelectorAll('[data-shot-id]')].map((tile) => [
        tile.getAttribute('data-shot-id'),
        [
          (tile.querySelector('[data-part="state"]')?.textContent ?? '').trim(),
          tile.querySelector('svg.pencil[data-state="reject"]') ? 'crossed' : '',
        ].join(' '),
      ]),
    ),
  )

/** The same, as the API has it. A shot whose files have left the roll has no photo to cross. */
function expected(roll: ApiRoll, ids: readonly string[]): Record<string, string> {
  const words = readingOrder(roll).map((shot) => {
    const word =
      shot.outcome === null ? stateWord(shot) : shot.outcome === 'kept' ? 'Kept' : 'Rejected'
    const photo = shot.outcome === null || shot.outcome === 'not_kept'
    return [String(shot.id), `${word} ${word === 'Rejected' && photo ? 'crossed' : ''}`]
  })
  return Object.fromEntries(words.filter(([id]) => ids.includes(id!)))
}

/**
 * Three states and no other: Kept, Rejected and Not viewed. No old word is left on the screen,
 * "reject" stands only where it may, and with a `demo` every word and every red cross on the
 * screen is the one the server has. A wrong cross is the worst this screen could show.
 */
async function saysThreeStates(
  page: Page,
  screen: string,
  { demo, when = 'review' }: { demo?: Demo; when?: keyof typeof REJECT } = {},
): Promise<void> {
  await settled(page)
  const text = await spoken(page)
  expect(text.match(OLD_WORDS), `${screen} has an old word`).toBeNull()
  expect(leftovers(text, REJECT[when]), `${screen} says "reject"`).toEqual([])
  if (!demo) return
  // The marks go out about a second after the key press.
  await expect(async () => {
    const drawn = await shown(page)
    expect(drawn, screen).toEqual(expected(await apiRoll(demo), Object.keys(drawn)))
  }).toPass({ timeout: 5000 })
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
  // The shots the clicks left without a keep are rejected.
  const { notViewed: unseen } = await countsAsServed(page, freshDemo)
  const note = page.locator('[data-part="approve-note"]')
  await expect(lines(note)).toHaveText([
    'Approving this roll',
    '3 kept photos go to Immich and the library.',
    `${total - 3} other photos are deleted 14 days after the upload finishes.`,
    `${unseen} of those you haven’t viewed.`,
  ])
  const approvals: (string | null)[] = []
  page.on('request', (request) => {
    if (request.url().endsWith('/approve')) approvals.push(request.postData())
  })

  await page.getByRole('button', { name: 'Approve roll' }).click()
  await expect(lines(note)).toHaveText([
    'This can’t be undone.',
    '3 kept photos go to Immich and the library.',
    `${total - 3} other photos are deleted 14 days after the upload finishes.`,
    `${unseen} of those you haven’t viewed.`,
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
  await expect(page.locator('[data-count="rejected"]')).toHaveText(`${total - 3}rejected`)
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
  await saysThreeStates(page, 'the closed roll', { demo: freshDemo, when: 'past' })
})

// Acceptance criterion 2.
test('a roll nobody touched is approved only at the third press, and keeps nothing', async ({
  page,
  freshDemo,
}) => {
  const roll = await apiRoll(freshDemo)
  const total = readingOrder(roll).length
  await openSheet(page, freshDemo)
  const note = page.locator('[data-part="approve-note"]')
  await expect(lines(note)).toHaveText([
    'Approving this roll',
    'Nothing goes to Immich.',
    `All ${total} photos are deleted 14 days after the roll is closed.`,
    `${roll.roll.counts.not_viewed} of those you haven’t viewed.`,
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
    'No photo on this roll is kept.',
    'Nothing goes to Immich.',
    `All ${total} photos are deleted 14 days after the roll is closed.`,
    `${roll.roll.counts.not_viewed} of those you haven’t viewed.`,
    'Press again to approve.',
  ])
  expect(sent).toEqual([{ body: '{}', answered: 409 }])
  expect((await apiRoll(freshDemo)).roll).toMatchObject({ state: 'analysed', reviewable: true })
  expect(existsSync(join(freshDemo.root, '20_outbox', DEMO_ROLL))).toBe(false)
  await saysThreeStates(page, 'the second confirmation', { demo: freshDemo })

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
  await saysThreeStates(page, 'the roll with nothing kept', { demo: freshDemo, when: 'past' })
})

// Acceptance criterion 3, on the keyboard: X rejects, and U is its second key (call 177).
test('X rejects a shot and clears its keep, as U does, on the sheet and in the shot view, and a second P leaves it kept', async ({
  page,
  freshDemo,
}) => {
  const [first, second, third] = readingOrder(await apiRoll(freshDemo))
  await openSheet(page, freshDemo)
  // The decisions and the undos. The marks of the shots that were left go out on their own.
  const writes: string[] = []
  page.on('request', (request) => {
    if (request.url().endsWith('/viewed')) return
    if (request.method() !== 'GET' && request.url().includes('/api/')) {
      writes.push(`${request.method()} ${new URL(request.url()).pathname} ${request.postData()}`)
    }
  })
  const drawn = () =>
    page.evaluate(() => new Promise((done) => requestAnimationFrame(() => done(null))))
  const keep = `PUT /api/shots/${first!.id}/decision {"decision":"keep"}`
  const clear = `PUT /api/shots/${first!.id}/decision {"decision":"undecided"}`

  // ⇧X is no key. X on a shot with no mark crosses it and moves on, and sends no decision.
  await page.keyboard.press('Shift+x')
  await drawn()
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(first!.id))
  await page.keyboard.press('x')
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(second!.id))
  await expect(tile(page, first!.id).locator('[data-part="state"]')).toHaveText('Rejected')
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
  await expect(tile(page, first!.id).locator('[data-part="state"]')).toHaveText('Rejected')
  await expect(count(page, 'kept')).toHaveText('0')
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(second!.id))
  // The requests first: the keep is cleared on the server before the keep arrives there too.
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
  await expect(tile(page, first!.id).locator('[data-part="state"]')).toHaveText('Rejected')
  await expect(count(page, 'kept')).toHaveText('0')
  await expect
    .poll(async () => shotOf(await apiRoll(freshDemo), first!.id).decision)
    .toBe('undecided')
  await page.keyboard.press('z')
  await expect(toast(page)).toContainText(`Undone. ${first!.name} is kept again.`)
  await expect(count(page, 'kept')).toHaveText('1')
  await expect.poll(async () => shotOf(await apiRoll(freshDemo), first!.id).decision).toBe('keep')

  // The shot view: X clears a keep there too and loads the next shot; on a shot with no keep it
  // sends no decision and moves on.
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
  await expect(state).toHaveText('Rejected')
  await page.keyboard.press('x')
  await expect(heading).toContainText(third!.name)
  await drawn()
  expect(writes.slice(opened)).toEqual([clear])
  // Z takes back each press: the X that only moved on first, and then the one that cleared the keep.
  await page.keyboard.press('z')
  await expect(heading).toContainText(second!.name)
  // The H before it left this shot too, so its cross was there already.
  await expect(toast(page)).toContainText('It was rejected already.')
  expect(writes.slice(opened)).toEqual([clear])
  await page.keyboard.press('z')
  await expect(heading).toContainText(first!.name)
  await expect(state).toHaveText('Kept')
  await expect.poll(async () => (await apiRoll(freshDemo)).roll.counts.kept).toBe(1)

  // The bar says X for Reject, and U is its second key: the palette has it on Clear keep.
  await expect(page.locator('footer').last()).toContainText('X Reject')
  await page.keyboard.press('Control+k')
  const palette = page.getByRole('dialog')
  await expect(palette.getByRole('option', { name: 'Keep shot' })).toBeVisible()
  await expect(palette.getByRole('option', { name: 'Clear keep' })).toContainText('U')
  await page.keyboard.press('Escape')
  // Clear keep is offered only for a kept shot: the next one has no keep.
  await page.keyboard.press('l')
  await expect(heading).toContainText(second!.name)
  await page.keyboard.press('Control+k')
  await expect(palette.getByRole('option', { name: 'Keep shot' })).toBeVisible()
  await expect(palette.getByRole('option', { name: 'Clear keep' })).toHaveCount(0)
  await page.keyboard.press('Escape')
  await page.keyboard.press('h')
  await page.keyboard.press('Control+k')
  await palette.getByRole('option', { name: 'Clear keep' }).click()
  await expect(state).toHaveText('Rejected')
  await expect.poll(async () => (await apiRoll(freshDemo)).roll.counts.kept).toBe(0)
})

// Acceptance criterion 3, on every screen the suite can reach.
test.describe('every screen says the same three states', () => {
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
    await saysThreeStates(page, 'the login screen')

    await signIn(page.context(), freshDemo)
    await page.goto(`${freshDemo.url}/rolls`)
    await expect(page.getByRole('main')).toContainText(DEMO_ROLL)
    await saysThreeStates(page, 'the roll list')

    // The sheet, with every tile drawn: the tags of the analysis are on it.
    await openSheet(page, freshDemo)
    await expect(tile(page, suggested.id)).toContainText('Suggested skip')
    await saysThreeStates(page, 'the untouched sheet', { demo: freshDemo })
    await page.keyboard.press('p')
    await expect(toast(page)).toContainText(`Kept ${order[0]!.name}.`)
    await saysThreeStates(page, 'the sheet after a keep', { demo: freshDemo })
    await page.keyboard.press('h') // P moved on: back to the kept shot
    await page.keyboard.press('u')
    await expect(toast(page)).toContainText(`Cleared the keep on ${order[0]!.name}.`)
    await saysThreeStates(page, 'the sheet after a keep is cleared', { demo: freshDemo })
    await page.keyboard.press('z')
    await expect(toast(page)).toContainText('Undone.')
    await saysThreeStates(page, 'the sheet after an undo', { demo: freshDemo })

    // The palette, with a kept shot in focus and with all its commands listed.
    await page.keyboard.press('Control+k')
    await expect(page.getByRole('dialog').getByRole('option', { name: 'Clear keep' })).toBeVisible()
    await expect(
      page.getByRole('dialog').getByRole('option', { name: 'Keep suggested photos' }),
    ).toBeVisible()
    await saysThreeStates(page, 'the command palette')
    await page.keyboard.type('reject')
    await expect(page.getByRole('dialog').getByRole('option')).toHaveCount(0)
    await page.keyboard.press('Escape')

    // The shot view of a kept shot, of one with no keep and of a suggested skip.
    await page.keyboard.press('Enter')
    await expect(page.getByRole('heading', { name: 'Files' })).toBeVisible()
    await expect(page.getByRole('button', { name: /Clear keep/ })).toBeEnabled()
    await saysThreeStates(page, 'the shot view of a kept shot')
    await page.keyboard.press('l')
    await expect(page.getByRole('button', { name: /Clear keep/ })).toBeDisabled()
    await saysThreeStates(page, 'the shot view of a shot with no keep')
    await page.goto(`${freshDemo.url}/rolls/${DEMO_ROLL}/shots/${suggested.id}`)
    await expect(page.locator('[data-part="detail"]')).toContainText('Suggested skip')
    await expect(page.getByRole('heading', { name: 'Files' })).toBeVisible()
    await saysThreeStates(page, 'the shot view of a suggested skip')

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
    await saysThreeStates(page, 'the sheet with two changes that were not saved', {
      demo: freshDemo,
    })
    await page.unroute('**/api/shots/*/decision')
    for (let left = 2; left > 0; left -= 1) {
      await page.getByRole('button', { name: 'Dismiss message' }).first().click()
      await expect(errorBanners(page)).toHaveCount(left - 1)
    }
    await expect(errorBanners(page)).toHaveCount(0)

    // The confirm step, and its one filter.
    await page.getByRole('button', { name: 'Approve roll' }).click()
    await expect(page.getByRole('button', { name: 'Approve 1 shot', exact: true })).toBeVisible()
    await saysThreeStates(page, 'the confirm step', { demo: freshDemo })
    await page.keyboard.press('p')
    await expect(toast(page)).toContainText('Approve roll is waiting')
    await page.getByRole('button', { name: 'Show discarded' }).click()
    await expect(page.locator('[data-part="showing"]')).toBeVisible()
    await expect(page.locator('[data-shot-id]')).toHaveCount(order.length - 1)
    await saysThreeStates(page, 'the sheet showing only the discarded shots', { demo: freshDemo })

    // A phone, at 390px: the sheet with its bar, and the shot view.
    await page.keyboard.press('Escape')
    await page.setViewportSize({ width: 390, height: 844 })
    await expect(page.locator('[data-part="phone-bar"]')).toBeVisible()
    await saysThreeStates(page, 'the sheet on a phone', { demo: freshDemo })
    await page.getByRole('button', { name: 'Open shot' }).click()
    await expect(page.locator('[data-part="shot-nav"]')).toBeVisible()
    await saysThreeStates(page, 'the shot view on a phone')
    await page.setViewportSize({ width: 1280, height: 720 })
    await page.keyboard.press('Escape')

    // Approved.
    await page.getByRole('button', { name: 'Approve roll' }).click()
    await page.getByRole('button', { name: 'Approve 1 shot', exact: true }).click()
    await expect(page.locator('[data-part="approve-result"]')).toContainText('Approved.')
    await saysThreeStates(page, 'the approved roll', { demo: freshDemo, when: 'past' })
    await page.keyboard.press('p')
    await expect(toast(page)).toContainText('Decisions on this roll can no longer change.')
    await page.keyboard.press('Control+k')
    await expect(page.getByRole('dialog')).toBeVisible()
    await saysThreeStates(page, 'the palette of an approved roll', { when: 'past' })
    await page.keyboard.press('Escape')
    await page.keyboard.press('l')
    await page.keyboard.press('Enter')
    await expect(page.getByRole('heading', { name: 'Files' })).toBeVisible()
    await expect(page.locator('[data-part="detail"] [data-part="state"]')).toHaveText('Rejected')
    await saysThreeStates(page, 'a shot of an approved roll', { when: 'past' })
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
    await saysThreeStates(page, 'the uploaded roll', { demo: freshDemo, when: 'past' })

    await close(freshDemo)
    await page.reload()
    await expect(page.locator('[data-part="set-aside-path"]')).toHaveText(`${setAsidePath()}/`)
    await expect(page.locator('[data-shot-id] [data-part="set-aside"]')).toHaveCount(2)
    // The folder's name is on the screen as it is on the server.
    expect(await spoken(page)).toContain(FOLDER)
    await saysThreeStates(page, 'the closed roll', { demo: freshDemo, when: 'past' })
    await page.goto(`${freshDemo.url}/rolls`)
    await expect(page.getByRole('main')).toContainText('closed')
    await saysThreeStates(page, 'the roll list with a closed roll', { when: 'past' })
    await page.goto(`${freshDemo.url}/rolls/${DEMO_ROLL}/shots/${gone.id}`)
    await expect(page.locator('[data-part="detail"] [data-part="set-aside"]')).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Files' })).toBeVisible()
    await saysThreeStates(page, 'a shot that was set aside', { when: 'past' })
    await page.setViewportSize({ width: 390, height: 844 })
    await saysThreeStates(page, 'a shot that was set aside, on a phone', { when: 'past' })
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
    await saysThreeStates(page, 'the closed roll after its deletion', { when: 'past' })
    await tile(page, gone.id).click()
    await page.keyboard.press('Enter')
    await expect(lines(page.locator('[data-part="detail"] [data-part="deleted"]'))).toHaveText([
      'This shot was rejected.',
      'Its files were deleted after the roll was closed.',
    ])
    await saysThreeStates(page, 'a shot that was deleted', { when: 'past' })
  })
})

// The built app itself. The pages above show what a reader can reach. This reads every string
// the app could ever show: the built scripts, styles and page.
test('the built app holds no old name of a state, a tag or a panel', async () => {
  const built = join(REPO, 'src', 'image_roll', 'web', 'static')
  const files = (await readdir(built, { recursive: true })).filter((name) =>
    /\.(js|css|html|svg|json|webmanifest)$/.test(name),
  )
  expect(files.some((name) => name.endsWith('.js'))).toBe(true)
  const texts = await Promise.all(files.map((name) => readFile(join(built, name), 'utf8')))
  // With a capital, as a screen writes a state: `undecided` in small letters is the API's word.
  for (const [at, text] of texts.entries()) {
    expect(text.match(/Undecided|Not kept|["'`>]Pick["'`<]|Scoring weights/g), files[at]).toBeNull()
  }
  const all = texts.join('\n')
  for (const word of ['Rejected', 'Not viewed', 'Suggested', 'Suggestions']) {
    expect(all).toContain(word)
  }
})

// The check itself: it must find a wrong word and a wrong cross, or it proves nothing.
test('the check finds an old word, "reject" out of place, and a word or a cross the server does not have', async ({
  page,
  demo,
}) => {
  const roll = await apiRoll(demo)
  const [first] = readingOrder(roll).filter((shot) => stateWord(shot) === 'Not viewed')
  await openSheet(page, demo)
  await saysThreeStates(page, 'the sheet', { demo })
  const card = tile(page, first!.id)
  const wrong = async (plant: (shot: Element) => void): Promise<void> => {
    await page.reload()
    await expect(card).toBeVisible()
    await card.evaluate(plant)
    let found = false
    await saysThreeStates(page, 'planted', { demo }).catch(() => (found = true))
    expect(found, String(plant)).toBe(true)
  }
  await wrong((shot) => shot.append('Undecided'))
  await wrong((shot) => shot.setAttribute('aria-label', 'Shot 1, not kept'))
  await wrong((shot) => shot.append('the group’s pick'))
  await wrong((shot) => shot.append('REJECTS'))
  await wrong((shot) => {
    shot.querySelector('[data-part="state"]')!.textContent = 'Rejected'
  })
  await wrong((shot) =>
    shot.insertAdjacentHTML('beforeend', '<svg class="pencil" data-state="reject"></svg>'),
  )
  expect(leftovers('31 shots are rejected. Reject shot. R rejects.', REJECT.review)).toHaveLength(1)
  // Past review nothing is rejected by a key or a button any more.
  expect(leftovers('31 shots are rejected. Reject shot. R rejects.', REJECT.past)).toHaveLength(2)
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
    // Clear keep clears it and loads the next shot, which has no keep.
    await buttons.first().tap()
    await expect(page.getByRole('heading', { level: 1 })).toContainText(order[1]!.name)
    await expect(page.locator('[data-part="detail"] [data-part="state"]')).toHaveText('Rejected')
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
