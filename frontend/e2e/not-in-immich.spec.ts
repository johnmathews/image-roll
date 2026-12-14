// W31: the note that names the files immich-go left out, against a real server. Each roll is
// taken past review by `image-roll demo-upload` (docs/api.md §2.2): the real approve, upload,
// archive and close, with a stand-in for immich-go that contacts no server.
import type { Page } from '@playwright/test'

import { type Demo, imageRoll } from './support/demo.ts'
import {
  type ApiRoll,
  apiRoll,
  DEMO_ROLL,
  expect,
  lines,
  openSheet,
  test,
} from './support/fixtures.ts'

const note = (page: Page) => page.locator('#not-in-immich')
const rows = (page: Page) => note(page).locator('[data-part="not-in-immich-file"]')

/** Takes the demo roll past review with `none`, `one` or `many` files left out. */
async function uploaded(demo: Demo, leftOut: 'none' | 'one' | 'many'): Promise<ApiRoll> {
  await imageRoll(demo.root, ['demo-upload', leftOut])
  return apiRoll(demo)
}

/** Each row as the page shows it: the path in mono and what the log said. */
async function shown(page: Page): Promise<{ path: string; reason: string }[]> {
  return rows(page).evaluateAll((items) =>
    items.map((item) => ({
      path: item.querySelector('code')!.textContent!.trim(),
      reason: item.querySelector('[data-part="not-in-immich-reason"]')!.textContent!.trim(),
    })),
  )
}

test('a roll with one file not in Immich names it under the header', async ({
  page,
  freshDemo,
}) => {
  const roll = await uploaded(freshDemo, 'one')
  expect(roll.roll.state).toBe('closed')
  const files = roll.roll.not_in_immich!.files
  expect(files).toHaveLength(1)
  expect(files[0]!.library_path).toMatch(/^library\/2026\/12\/11\/INDEX\.BIN$/)

  await openSheet(page, freshDemo)
  await expect(note(page)).toBeVisible()
  await expect(page.getByRole('region', { name: 'Files not in Immich' })).toBeVisible()
  await expect(lines(note(page))).toHaveText([
    '1 file isn’t in Immich',
    'immich-go left it out of the upload.',
    'It’s in the library with the other kept files.',
    'To put it in Immich, upload it from there by hand.',
  ])
  expect(await shown(page)).toEqual([
    { path: files[0]!.library_path!, reason: 'discovered unknown file: useless file' },
  ])
  await expect(note(page).getByRole('button')).toHaveCount(0)

  // Under the header, above the grid, beside the path on a desktop.
  const header = (await page.locator('main header').first().boundingBox())!
  const box = (await note(page).boundingBox())!
  const firstShot = (await page.locator('[data-shot-id]').first().boundingBox())!
  expect(box.y).toBeGreaterThanOrEqual(header.y + header.height)
  expect(box.y + box.height).toBeLessThanOrEqual(firstShot.y)
  const path = (await rows(page).first().locator('code').boundingBox())!
  const reason = (await rows(page)
    .first()
    .locator('[data-part="not-in-immich-reason"]')
    .boundingBox())!
  expect(reason.x).toBeGreaterThan(path.x + path.width)

  // Under it on a phone, and the note still fits.
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(note(page)).toBeVisible()
  const phonePath = (await rows(page).first().locator('code').boundingBox())!
  const phoneReason = (await rows(page)
    .first()
    .locator('[data-part="not-in-immich-reason"]')
    .boundingBox())!
  expect(phoneReason.y).toBeGreaterThanOrEqual(phonePath.y + phonePath.height - 1)
  expect(Math.abs(phoneReason.x - phonePath.x)).toBeLessThanOrEqual(1)
})

test('a roll with 14 files shows the first 10, then all of them at one press', async ({
  page,
  freshDemo,
}) => {
  const roll = await uploaded(freshDemo, 'many')
  const files = roll.roll.not_in_immich!.files
  expect(roll.roll.not_in_immich!.count).toBe(14)
  const expected = files.map((file) => ({ path: file.library_path!, reason: file.reason }))

  await openSheet(page, freshDemo)
  await expect(lines(note(page)).first()).toHaveText('14 files aren’t in Immich')
  // The note takes the top of the sheet when the roll opens: nothing scrolls it out of view.
  await expect(lines(note(page)).first()).toBeInViewport({ ratio: 1 })
  await expect(lines(note(page))).toHaveText([
    '14 files aren’t in Immich',
    'immich-go left them out of the upload.',
    'They’re in the library with the other kept files.',
    'To put one in Immich, upload it from there by hand.',
  ])
  expect(await shown(page)).toEqual(expected.slice(0, 10))
  const more = note(page).locator('[data-part="not-in-immich-more"]')
  await expect(more).toContainText('and 4 more')
  const button = more.getByRole('button', { name: 'Show all 14 files' })

  await button.click()
  expect(await shown(page)).toEqual(expected)
  await expect(more).toHaveCount(0)
  await expect(rows(page).nth(10)).toBeFocused()

  // On a phone, from the keyboard: a press of ⏎ on the button does the same.
  await page.setViewportSize({ width: 390, height: 844 })
  await page.reload()
  await expect(rows(page)).toHaveCount(10)
  await expect(lines(note(page)).first()).toBeInViewport({ ratio: 1 })
  await note(page).getByRole('button', { name: 'Show all 14 files' }).focus()
  await page.keyboard.press('Enter')
  await expect(rows(page)).toHaveCount(14)
  await expect(rows(page).nth(10)).toBeFocused()
})

test('a roll with no file left out, and a roll in review, show no note', async ({
  page,
  freshDemo,
  demo,
}) => {
  const inReview = await apiRoll(demo)
  expect(inReview.roll.not_in_immich).toBeNull()
  await openSheet(page, demo)
  await expect(note(page)).toHaveCount(0)

  const roll = await uploaded(freshDemo, 'none')
  expect(roll.roll.not_in_immich).toEqual({ count: 0, files: [] })
  await openSheet(page, freshDemo)
  await expect(page.locator('[data-part="approve-result"]')).toBeVisible()
  await expect(note(page)).toHaveCount(0)
  await expect(page.getByText(/n’t in Immich/)).toHaveCount(0)
})

test('a roll uploaded and not yet in the library says where the file goes', async ({
  page,
  freshDemo,
}) => {
  // A real server shows this only when the archive stops after the upload is recorded, so the
  // roll is rewritten on its way to the page: uploaded, and the file not in the library yet.
  const roll = await uploaded(freshDemo, 'one')
  const pending = {
    ...roll,
    roll: {
      ...roll.roll,
      state: 'uploaded',
      closed: false,
      set_aside: null,
      not_in_immich: {
        count: 1,
        files: roll.roll.not_in_immich!.files.map((file) => ({ ...file, library_path: null })),
      },
    },
  }
  await page.route(`**/api/rolls/${DEMO_ROLL}`, (route) => route.fulfill({ json: pending }))

  await openSheet(page, freshDemo)
  await expect(lines(note(page))).toHaveText([
    '1 file isn’t in Immich',
    'immich-go left it out of the upload.',
    'It goes into the library with the other kept files when the roll is closed.',
    'The list gives its path in the roll.',
    'Once it’s there, upload it by hand to put it in Immich.',
  ])
  expect(await shown(page)).toEqual([
    { path: 'DCIM/MISC/INDEX.BIN', reason: 'discovered unknown file: useless file' },
  ])
})
