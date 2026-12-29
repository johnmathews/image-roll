// W11 (mockup 261217-weight-sliders, A): the Suggestions panel against the real server and
// the demo roll. Moving the sharpness slider moves the sheet's Suggested tags with nothing saved; Save
// writes the tuning file and re-ranks the roll, and a reload shows the same order; Reset sets the
// defaults and saves nothing. axe runs on the open panel in a11y.spec.ts.
import type { Page } from '@playwright/test'

import type { Demo } from './support/demo.ts'
import { type ApiRoll, DEMO_ROLL, apiRoll, expect, openSheet, test } from './support/fixtures.ts'

interface TuningBody {
  tuning: { weights: Record<string, number>; blur_floor: number }
}

const tuningOf = async (demo: Demo): Promise<TuningBody> =>
  (await (await demo.fetch('/api/tuning')).json()) as TuningBody

/** What the server's preview ranks with these weights: each group's pick, by group id. */
async function previewPicks(
  demo: Demo,
  weights: Record<string, number>,
): Promise<Map<number, number | null>> {
  const response = await demo.fetch('/api/tuning/preview', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ tuning: { weights }, roll: DEMO_ROLL }),
  })
  expect(response.status).toBe(200)
  const body = (await response.json()) as ApiRoll
  return picksOf(body)
}

const picksOf = (roll: ApiRoll): Map<number, number | null> =>
  new Map(roll.groups.map((group) => [group.id, group.pick_shot_id]))
/** The tags the sheet shows for them: a shot alone in its group has none (2026-12-29). */
const tagged = (picks: Map<number, number | null>, roll: ApiRoll): Map<number, number | null> =>
  new Map(
    roll.groups.map((group) => [
      group.id,
      group.shots.length === 1 ? null : (picks.get(group.id) ?? null),
    ]),
  )

/** Each group's Pick tag on the sheet, by group id: the shot whose tile carries it. */
async function picksOnSheet(page: Page): Promise<Map<number, number | null>> {
  const found = await page.locator('section.shot-group').evaluateAll((sections) =>
    sections.flatMap((section) => {
      const key = section.getAttribute('aria-labelledby') ?? ''
      if (!key.startsWith('group-')) return []
      const tagged = [...section.querySelectorAll('[data-shot-id]')].find((tile) =>
        [...tile.querySelectorAll('[data-part="tag"]')].some(
          (tag) => tag.textContent?.trim() === 'Suggested',
        ),
      )
      return [[Number(key.slice(6)), tagged ? Number(tagged.getAttribute('data-shot-id')) : null]]
    }),
  )
  return new Map(found as [number, number | null][])
}

/** Each group's shots in the order the sheet shows them. */
const orderOnSheet = (page: Page): Promise<number[][]> =>
  page
    .locator('section.shot-group')
    .evaluateAll((sections) =>
      sections
        .filter((section) => section.getAttribute('aria-labelledby')?.startsWith('group-'))
        .map((section) =>
          [...section.querySelectorAll('[data-shot-id]')].map((tile) =>
            Number(tile.getAttribute('data-shot-id')),
          ),
        ),
    )

const message = (page: Page) => page.locator('[data-part="weights-message"] [data-part="heading"]')

async function openPanel(page: Page, demo: Demo): Promise<void> {
  await openSheet(page, demo)
  const toggle = page.locator('#weights-toggle')
  await expect(toggle).toHaveAttribute('aria-expanded', 'false')
  await toggle.click()
  await expect(toggle).toHaveAttribute('aria-expanded', 'true')
  await expect(page.getByRole('complementary', { name: 'Suggestions' })).toBeVisible()
  await expect(message(page)).toHaveText('No change to the suggestions')
}

test('moving sharpness moves the suggestions with no save; Save keeps them after a reload', async ({
  page,
  freshDemo: demo,
}) => {
  const before = await tuningOf(demo)
  const roll = await apiRoll(demo)
  const saved = picksOf(roll)
  const expected = await previewPicks(demo, { sharpness: 0 })
  // A shot alone in its group shows no suggestion, so the panel leaves its group out.
  const choices = new Set(
    roll.groups.filter((group) => group.shots.length > 1).map((group) => group.id),
  )
  const moved = [...expected].filter(([id, pick]) => choices.has(id) && saved.get(id) !== pick)
  expect(moved.length, 'the demo roll has picks that sharpness decides').toBeGreaterThan(0)

  await openPanel(page, demo)
  expect(await picksOnSheet(page)).toEqual(tagged(saved, roll))
  const order = await orderOnSheet(page)

  // The keyboard alone: Home takes the slider to 0.
  await page.locator('#weight-sharpness').focus()
  await page.keyboard.press('Home')
  await expect(
    page.locator('[data-weight="weight-sharpness"] [data-part="weight-value"]'),
  ).toHaveText(/^0\.00\s*· was 0\.80$/)
  await expect(message(page)).toHaveText(
    `Suggestions change in ${moved.length} of ${choices.size} groups`,
  )
  await expect.poll(() => picksOnSheet(page)).toEqual(tagged(expected, roll))
  // The tiles keep their places while the tags move, and each moved group says so.
  expect(await orderOnSheet(page)).toEqual(order)
  await expect(page.locator('[data-part="pick-move"]')).toHaveCount(moved.length)
  await expect(page.locator('[data-part="pick-move"]').first()).toHaveText(
    /^(The suggestion moves from shot \d+ to shot \d+|Shot \d+ becomes the suggestion|Shot \d+ is no longer the suggestion)$/,
  )
  await page.locator('[data-part="weights-groups"] summary').click()
  await expect(page.locator('[data-part="weights-groups"] li')).toHaveCount(moved.length)
  // Nothing was written: the tuning file and the roll's ranking are as they were.
  expect(await tuningOf(demo)).toEqual(before)
  expect(picksOf(await apiRoll(demo))).toEqual(saved)

  await page.locator('#weights-save').click()
  await expect(message(page)).toHaveText('Saved')
  await expect(page.locator('#weights-save')).toBeDisabled()
  expect((await tuningOf(demo)).tuning.weights.sharpness).toBe(0)
  const ranked = await apiRoll(demo)
  expect(picksOf(ranked)).toEqual(expected)
  // The sheet now shows the server's new order, and the pick lines are gone.
  const newOrder = ranked.groups.map((group) => group.shots.map((shot) => shot.id))
  await expect.poll(() => orderOnSheet(page)).toEqual(newOrder)
  await expect(page.locator('[data-part="pick-move"]')).toHaveCount(0)

  await page.reload()
  await expect(page.locator('[data-shot-id]').first()).toBeVisible()
  // The panel stays open in this browser, with the saved values.
  await expect(page.locator('#weight-sharpness')).toHaveValue('0')
  await expect(message(page)).toHaveText('No change to the suggestions')
  expect(await orderOnSheet(page)).toEqual(newOrder)
  expect(await picksOnSheet(page)).toEqual(tagged(expected, roll))
})

test('Keep suggested photos keeps the photos with the blue border, also before a save', async ({
  page,
  freshDemo: demo,
}) => {
  const before = await apiRoll(demo)
  const kept = (roll: ApiRoll): number[] =>
    roll.groups
      .flatMap((group) => group.shots)
      .filter((shot) => shot.decision === 'keep')
      .map((shot) => shot.id)
  const already = new Set(kept(before))
  const expected = [...(await previewPicks(demo, { sharpness: 0 })).values()].filter(
    (id): id is number => id !== null,
  )
  await openPanel(page, demo)
  await page.locator('#weight-sharpness').focus()
  await page.keyboard.press('Home')
  await expect(message(page)).toHaveText(/^Suggestions change in/)
  await page.keyboard.press('Control+k')
  await page.keyboard.type('Keep suggested')
  await expect(page.getByRole('dialog').getByRole('option')).toHaveText(['Keep suggested photos'])
  await page.keyboard.press('Enter')
  await expect
    .poll(async () => new Set(kept(await apiRoll(demo))))
    .toEqual(new Set([...already, ...expected]))
})

test('Reset to defaults sets the sliders and saves nothing', async ({ page, freshDemo: demo }) => {
  await openPanel(page, demo)
  const reset = page.locator('#weights-reset')
  await expect(reset).toBeDisabled()
  await page.locator('#weight-exposure').focus()
  await page.keyboard.press('End')
  await expect(page.locator('#weight-exposure')).toHaveValue('3')
  await expect(message(page)).not.toHaveText('No change to the suggestions')
  await reset.click()
  await expect(page.locator('#weight-exposure')).toHaveValue('0.2')
  await expect(message(page)).toHaveText('No change to the suggestions')
  // Reset switched itself off, so focus went to the first slider rather than the page.
  await expect(page.locator('#weight-sharpness')).toBeFocused()
  expect((await tuningOf(demo)).tuning.weights.exposure).toBe(0.2)
})

test('closing the panel puts the saved suggestions back on the sheet', async ({ page, demo }) => {
  const saved = picksOf(await apiRoll(demo))
  await openPanel(page, demo)
  await page.locator('#weight-sharpness').focus()
  await page.keyboard.press('Home')
  await expect(page.locator('[data-part="pick-move"]').first()).toBeVisible()
  await page.locator('#weights-toggle').click()
  await expect(page.locator('#weights-panel')).toHaveCount(0)
  await expect(page.locator('[data-part="pick-move"]')).toHaveCount(0)
  await expect.poll(() => picksOnSheet(page)).toEqual(tagged(saved, await apiRoll(demo)))
})

test('the slider keeps the sheet’s keys to itself', async ({ page, demo }) => {
  await openPanel(page, demo)
  const focused = await page
    .locator('[data-shot-id][aria-current="true"]')
    .getAttribute('data-shot-id')
  await page.locator('#weight-exposure').focus()
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('p')
  await expect(page.locator('#weight-exposure')).toHaveValue('0.25')
  await expect(page.locator('#weight-exposure')).toBeFocused()
  // Neither the arrow nor P reached the sheet: focus did not move and nothing was kept.
  await expect(page.locator('[data-shot-id][aria-current="true"]')).toHaveAttribute(
    'data-shot-id',
    focused ?? '',
  )
  await expect(page.locator('svg.pencil[data-state="keep"]')).toHaveCount(0)
})

test.describe('at 1280px', () => {
  test.use({ viewport: { width: 1280, height: 900 } })

  test('the panel sits beside the sheet and the sheet takes the columns that still fit', async ({
    page,
    demo,
  }) => {
    await openPanel(page, demo)
    const panel = await page.locator('#weights-panel').boundingBox()
    const sheet = await page.locator('.sheet-grid').boundingBox()
    expect(panel!.width).toBe(340)
    expect(panel!.x).toBeGreaterThanOrEqual(sheet!.x + sheet!.width - 1)
    const columns = await page
      .locator('.sheet-grid')
      .evaluate((grid) => getComputedStyle(grid).gridTemplateColumns.split(' ').length)
    // Photos of 220px or more: two columns fit in what the panel leaves.
    expect(columns).toBe(2)
  })
})

test.describe('at 390px', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('the panel sits above the sheet and fits the width', async ({ page, demo }) => {
    await openPanel(page, demo)
    const panel = await page.locator('#weights-panel').boundingBox()
    const grid = await page.locator('.sheet-grid').boundingBox()
    expect(panel!.y + panel!.height).toBeLessThanOrEqual(grid!.y + 1)
    expect(panel!.width).toBeLessThanOrEqual(390)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
    // A thumb gets 44px of slider.
    const slider = await page.locator('#weight-sharpness').boundingBox()
    expect(slider!.height).toBeGreaterThanOrEqual(44)
  })
})
