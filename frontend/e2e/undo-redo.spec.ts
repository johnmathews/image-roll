// ⌘Z takes back the last action, whatever it was, and ⇧⌘Z brings it back (ADR-0055), against a real
// server: on the contact sheet, in the shot view, full screen, in Edit and in crop mode.
import type { Locator, Page } from '@playwright/test'

import { violations } from './support/axe.ts'
import type { Demo } from './support/demo.ts'
import { expect, focusedId, openSheet, settled, sheetUrl, test, tile } from './support/fixtures.ts'

const JPG = 9
const UNDO = 'ControlOrMeta+z'
const REDO = 'ControlOrMeta+Shift+z'

const toast = (page: Page): Locator => page.locator('[data-part="toast"]')
const kept = (page: Page): Promise<number> =>
  page.locator('[data-shot-id][aria-label*=", kept" i]').count()

async function shotOf(demo: Demo, id: number) {
  const answer = await demo.fetch(`/api/shots/${id}`)
  return (await answer.json()).shot as {
    decision: string
    rating: number | null
    edit: { document: { turn: number; exposure: number; straighten: number } }
  }
}

test('every key of a review goes back one at a time, and forward again', async ({
  page,
  freshDemo,
}) => {
  await openSheet(page, freshDemo)
  await tile(page, JPG).click()
  await page.keyboard.press('r')
  await expect(toast(page)).toContainText('Turned DEMO0009')
  await page.keyboard.press('p')
  await expect(toast(page)).toContainText('Kept DEMO0009.')
  const second = (await focusedId(page))!
  expect(second).not.toBe(JPG)
  // X on a photo that is undecided: nothing to change, and it moves on.
  await page.keyboard.press('x')
  await expect.poll(() => focusedId(page)).not.toBe(second)
  const third = (await focusedId(page))!
  await page.keyboard.press('3')
  await expect(toast(page)).toContainText('3 stars')

  await page.keyboard.press(UNDO)
  await expect(toast(page)).toContainText('is undecided again.')
  expect(await focusedId(page)).toBe(third)
  await page.keyboard.press(UNDO)
  await expect(toast(page)).toContainText('It was undecided already.')
  expect(await focusedId(page)).toBe(second)
  expect((await shotOf(freshDemo, JPG)).decision).toBe('keep')
  await page.keyboard.press(UNDO)
  await expect(toast(page)).toContainText('Undone. DEMO0009 is undecided again.')
  expect(await focusedId(page)).toBe(JPG)
  await page.keyboard.press(UNDO)
  await expect(toast(page)).toContainText('Undone. DEMO0009 has no edits again.')
  expect((await shotOf(freshDemo, JPG)).edit.document.turn).toBe(0)

  await page.keyboard.press(REDO)
  await expect(toast(page)).toContainText('Redone. DEMO0009 has its later edits again.')
  expect((await shotOf(freshDemo, JPG)).edit.document.turn).toBe(1)
  await page.keyboard.press(REDO)
  await expect(toast(page)).toContainText('Redone. DEMO0009 is kept again.')
  expect(await focusedId(page)).toBe(second)
  await page.keyboard.press(REDO)
  await expect(toast(page)).toContainText('Moved on from')
  expect(await focusedId(page)).toBe(third)
  await page.keyboard.press(REDO)
  await expect(toast(page)).toContainText('is kept with 3 stars again.')
  expect((await shotOf(freshDemo, third)).rating).toBe(3)
  await page.keyboard.press(REDO)
  await expect(toast(page)).toContainText('Nothing to redo.')
  expect(await kept(page)).toBe(2)
})

test('the toast offers Redo after an undo, with its key, and it passes the checks of access', async ({
  page,
  freshDemo,
}) => {
  await openSheet(page, freshDemo)
  await tile(page, JPG).click()
  await page.keyboard.press('p')
  const undo = toast(page).getByRole('button', { name: /^Undo/ })
  await expect(undo.locator('kbd')).toContainText(/⌘Z|Ctrl Z/)
  await undo.click()
  const redo = toast(page).getByRole('button', { name: /^Redo/ })
  await expect(redo.locator('kbd')).toContainText(/⇧⌘Z|Ctrl ⇧Z/)
  await settled(page)
  expect(await violations(page)).toEqual([])
  await redo.click()
  await expect(toast(page)).toContainText('Redone. DEMO0009 is kept again.')
  expect((await shotOf(freshDemo, JPG)).decision).toBe('keep')

  // After a reload the server still knows what was undone.
  await page.keyboard.press(UNDO)
  await expect(toast(page)).toContainText('Undone.')
  await page.reload()
  await expect(tile(page, JPG)).toBeVisible()
  await page.keyboard.press(REDO)
  await expect(toast(page)).toContainText('Redone. DEMO0009 is kept again.')
})

test('both keys work in the shot view and full screen, and the search field keeps its own ⌘Z', async ({
  page,
  freshDemo,
}) => {
  await page.goto(`${sheetUrl(freshDemo)}/shots/${JPG}`)
  await expect(page.locator('[data-part="detail-photo"] img')).toBeVisible()
  await page.keyboard.press('a')
  await expect(toast(page)).toContainText('exposure of DEMO0009')
  const { exposure } = (await shotOf(freshDemo, JPG)).edit.document
  await page.keyboard.press(UNDO)
  await expect(toast(page)).toContainText('Undone. DEMO0009 has no edits again.')
  expect((await shotOf(freshDemo, JPG)).edit.document.exposure).toBe(0)

  await page.keyboard.press('e')
  await expect(page.locator('[data-part="large-photo"] img')).toBeVisible()
  await page.keyboard.press(REDO)
  await expect(toast(page)).toContainText('Redone. DEMO0009 has its later edits again.')
  expect((await shotOf(freshDemo, JPG)).edit.document.exposure).toBe(exposure)

  await page.keyboard.press('/')
  const field = page.getByRole('combobox')
  await field.fill('demo')
  await page.keyboard.press(UNDO)
  await expect(field).not.toHaveValue('demo')
  expect((await shotOf(freshDemo, JPG)).edit.document.exposure).toBe(exposure)
})

test('in crop mode they are the crop’s own moves, and one step in all after it', async ({
  page,
  freshDemo,
}) => {
  await page.goto(`${sheetUrl(freshDemo)}/shots/${JPG}/edit`)
  const view = page.locator('[data-part="edit-view"]')
  await expect(view).toHaveAttribute('data-drawn', 'ready')
  const crop = page.locator('[data-part="crop"]')
  const bar = page.locator('footer')
  await expect(bar).toContainText('Undo')
  await page.keyboard.press('r')
  await expect(crop).toBeVisible()
  await expect(bar).toContainText('Undo')
  await page.keyboard.press('r')
  await page.keyboard.press('s')
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press(UNDO)
  await page.keyboard.press(UNDO)
  await expect(toast(page)).toHaveCount(0)
  await page.keyboard.press(UNDO)
  await expect(toast(page)).toContainText('Nothing to undo in this crop.')
  await expect(crop).toBeVisible()
  await page.keyboard.press(REDO)
  await page.keyboard.press(REDO)
  await page.keyboard.press('Enter')
  await expect(crop).toHaveCount(0)
  await page.keyboard.press(UNDO)
  await page.keyboard.press(REDO)
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(`${sheetUrl(freshDemo)}/shots/${JPG}`)
  const { turn, straighten: by } = (await shotOf(freshDemo, JPG)).edit.document
  expect(turn).toBe(1)
  expect(by).toBeGreaterThan(0)
})
