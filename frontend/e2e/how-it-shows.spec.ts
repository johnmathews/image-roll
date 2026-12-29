// How the contact sheet shows (docs/frontend.md §5.2, §6.4 and §8): the photo size, one group per row or
// groups side by side, Kept only, the marks of the shots that were left, the blue border of a suggested
// photo, the header at three widths and the Suggestions tooltip. What only a browser can show.
import { join } from 'node:path'
import { DatabaseSync } from 'node:sqlite'

import type { Page } from '@playwright/test'

import type { Demo } from './support/demo.ts'
import {
  type ApiRoll,
  apiRoll,
  crossed,
  expect,
  focusedId,
  focusedShot,
  openSheet,
  readingOrder,
  rejected,
  settled,
  sheetUrl,
  shotOf,
  test,
  tile,
} from './support/fixtures.ts'
import { decide } from './support/pipeline.ts'

interface Box {
  id: number
  x: number
  y: number
  width: number
  height: number
}

/** The tiles on the page with where each is, in reading order. A hidden one is left out. */
const tiles = (page: Page): Promise<Box[]> =>
  page.locator('[data-shot-id]').evaluateAll((all) =>
    all
      .filter((each) => each.checkVisibility())
      .map((each) => {
        const { x, y, width, height } = each.getBoundingClientRect()
        return { id: Number(each.getAttribute('data-shot-id')), x, y, width, height }
      }),
  )

/** The tiles in the rows an eye sees: those whose tops are within half a photo of each other. */
function rowsOf(boxes: readonly Box[]): Box[][] {
  const rows: Box[][] = []
  for (const box of [...boxes].sort((a, b) => a.y - b.y)) {
    const row = rows.at(-1)
    if (row && box.y - row[0]!.y < box.width / 3) row.push(box)
    else rows.push([box])
  }
  return rows
}
/** The tile an eye finds under or over another: in the next row, the one nearest in x. */
function beside(boxes: readonly Box[], id: number, step: 1 | -1): number {
  const rows = rowsOf(boxes)
  const at = rows.findIndex((row) => row.some((each) => each.id === id))
  const from = rows[at]!.find((each) => each.id === id)!
  const next = rows[at + step]
  if (!next) return id
  return next.reduce((best, each) =>
    Math.abs(each.x - from.x) < Math.abs(best.x - from.x) - 1 ? each : best,
  ).id
}

/** Every group's section on the page, with the ids and the tops of its tiles. */
const groups = (page: Page) =>
  page.locator('section.shot-group').evaluateAll((all) =>
    all
      .filter((each) => each.checkVisibility())
      .map((each) => {
        const { x, y, width, height } = each.getBoundingClientRect()
        return { x, y, width, height }
      }),
  )

const smaller = (page: Page) => page.locator('#photos-smaller')
const larger = (page: Page) => page.locator('#photos-larger')
const rowsToggle = (page: Page) => page.locator('#group-rows')
const keptOnly = (page: Page) => page.locator('#kept-only')
const width = async (page: Page, id: number): Promise<number> =>
  (await tile(page, id).boundingBox())!.width

/** Keeps some shots before the page opens: enough of them for two rows in Kept only. */
async function withKeepers(demo: Demo, every = 3): Promise<number[]> {
  const ids = readingOrder(await apiRoll(demo))
    .filter((_, at) => at % every === 0)
    .map((shot) => shot.id)
  await decide(demo, ids, 'keep')
  return ids
}

test('one group per row, or groups side by side, and a reload keeps the choice', async ({
  page,
  demo,
}) => {
  const sizes = (await apiRoll(demo)).groups.map((group) => group.shots.length)
  await openSheet(page, demo)
  await expect(rowsToggle(page)).toHaveAttribute('aria-pressed', 'true')
  const alone = await groups(page)
  for (const [at, group] of alone.entries()) {
    if (at > 0) expect(group.y).toBeGreaterThanOrEqual(alone[at - 1]!.y + alone[at - 1]!.height)
    expect(group.width).toBeCloseTo(alone[0]!.width, 0)
  }

  await page.keyboard.press('v')
  await expect(rowsToggle(page)).toHaveAttribute('aria-pressed', 'false')
  const boxes = await groups(page)
  const shared = boxes.filter((box) => boxes.some((other) => other !== box && other.y === box.y))
  expect(shared.length, 'groups that share a row').toBeGreaterThan(1)
  // Each group keeps its shots together, and a small group takes a small box.
  const one = boxes[sizes.indexOf(1)]!
  expect(one.width).toBeLessThan(alone[0]!.width / 2)
  await page.reload()
  await expect(tile(page, readingOrder(await apiRoll(demo))[0]!.id)).toBeVisible()
  await expect(rowsToggle(page)).toHaveAttribute('aria-pressed', 'false')
})

test('− and + step through six sizes, the ends are off, and a reload keeps the size', async ({
  page,
  demo,
}) => {
  const [first] = readingOrder(await apiRoll(demo))
  await openSheet(page, demo)
  const widths = [await width(page, first!.id)]
  while (await larger(page).isEnabled()) {
    await page.keyboard.press('=')
    widths.push(await width(page, first!.id))
  }
  expect(widths).toHaveLength(4) // 220, 270, 330 and 420
  expect(widths).toEqual([...widths].sort((a, b) => a - b))
  expect(widths[3]).toBeGreaterThanOrEqual(420)
  await page.keyboard.press('=') // the last size: nothing more
  expect(await width(page, first!.id)).toBe(widths[3])
  for (let press = 0; press < 5; press += 1) await page.keyboard.press('-')
  await expect(smaller(page)).toBeDisabled()
  const least = await width(page, first!.id)
  expect(least).toBeGreaterThanOrEqual(150)
  expect(least).toBeLessThan(widths[0]!)
  await page.reload()
  await expect(tile(page, first!.id)).toBeVisible()
  expect(await width(page, first!.id)).toBe(least)
})

for (const layout of ['rows', 'boxes', 'kept only'] as const) {
  test(`J and K go to the tile below and above in ${layout}, at every size`, async ({
    page,
    freshDemo: demo,
  }) => {
    if (layout === 'kept only') await withKeepers(demo, 2)
    await openSheet(page, demo)
    if (layout === 'boxes') await page.keyboard.press('v')
    if (layout === 'kept only') await page.keyboard.press('f')
    for (let press = 0; press < 2; press += 1) await page.keyboard.press('-')
    for (let size = 0; size < 6; size += 1) {
      const boxes = await tiles(page)
      const rows = rowsOf(boxes)
      // From the last tile of the first row, where a shorter group is most often below.
      await tile(page, rows[0]!.toSorted((a, b) => b.x - a.x)[0]!.id).focus()
      await page.keyboard.press('h')
      const seen = [await focusedId(page)]
      for (let step = 1; step < rows.length; step += 1) {
        const expected = beside(boxes, seen.at(-1)!, 1)
        await page.keyboard.press('j')
        seen.push(await focusedId(page))
        expect(seen.at(-1), `size ${size}, row ${step + 1}`).toBe(expected)
      }
      expect(new Set(seen).size).toBe(rows.length)
      await page.keyboard.press('j') // the last row: J stays
      expect(await focusedId(page)).toBe(seen.at(-1))
      const last = seen.at(-1)!
      await page.keyboard.press('k')
      expect(await focusedId(page)).toBe(beside(boxes, last, -1))
      for (let step = 0; step < rows.length; step += 1) await page.keyboard.press('k')
      await page.keyboard.press('=')
    }
  })
}

test('the shot in focus stays in view when the size, the rows or the filter changes', async ({
  page,
  freshDemo: demo,
}) => {
  const kept = await withKeepers(demo)
  await openSheet(page, demo)
  const target = kept.at(-3)!
  while ((await focusedId(page)) !== target) await page.keyboard.press('l')
  await expect(tile(page, target)).toBeInViewport({ ratio: 0.9 })
  for (const key of ['=', '=', 'v', '-', '-', '-', 'f', '=', 'f', 'v']) {
    await page.keyboard.press(key)
    expect(await focusedId(page)).toBe(target)
    await expect(tile(page, target), `after ${key}`).toBeInViewport({ ratio: 0.9 })
  }
})

test('Kept only leaves the kept photos, X takes one out and an undo brings it back', async ({
  page,
  freshDemo: demo,
}) => {
  const kept = await withKeepers(demo)
  await openSheet(page, demo)
  await page.keyboard.press('f')
  await expect(keptOnly(page)).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('main')).toContainText(`Showing the ${kept.length} photos you kept.`)
  expect((await tiles(page)).map((each) => each.id)).toEqual(kept)
  await expect(rowsToggle(page)).toBeDisabled()
  // L walks the kept photos alone, on the sheet and in the shot view.
  expect(await focusedId(page)).toBe(kept[0])
  await page.keyboard.press('l')
  expect(await focusedId(page)).toBe(kept[1])
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1 })).toBeFocused()
  await page.keyboard.press('l')
  await expect(page).toHaveURL(new RegExp(`/shots/${kept[2]}$`))
  await page.keyboard.press('Escape')
  await expect(focusedShot(page)).toBeFocused()

  await page.keyboard.press('x')
  expect(await focusedId(page)).toBe(kept[3])
  expect((await tiles(page)).map((each) => each.id)).toEqual(kept.toSpliced(2, 1))
  await page.keyboard.press('z')
  await expect.poll(() => focusedId(page)).toBe(kept[2]!)
  expect((await tiles(page)).map((each) => each.id)).toEqual(kept)
  await page.keyboard.press('x')
  await page.keyboard.press('f')
  await expect.poll(async () => crossed(page)).toContain(kept[2])
  await expect.poll(async () => crossed(page)).toEqual(rejected(await apiRoll(demo)))
  // The filter belongs to this visit: a reload shows the whole roll.
  await page.keyboard.press('f')
  await page.reload()
  await expect(tile(page, kept[0]!)).toBeVisible()
  await expect(keptOnly(page)).toHaveAttribute('aria-pressed', 'false')
})

const viewedOnServer = async (demo: Demo, id: number): Promise<boolean> =>
  shotOf(await apiRoll(demo), id).viewed

test('a cross stands on the shots that were left and on no other, and a reload keeps it', async ({
  page,
  freshDemo: demo,
}) => {
  const before = await apiRoll(demo)
  await openSheet(page, demo)
  expect(await crossed(page)).toEqual(rejected(before))
  const left: number[] = []
  for (const key of ['l', 'l', 'x', 'j', 'l']) {
    left.push(await focusedId(page))
    await page.keyboard.press(key)
  }
  const now = await focusedId(page)
  const expected = readingOrder(before)
    .map((shot) => shot.id)
    .filter((id) => left.includes(id) || rejected(before).includes(id))
  expect(await crossed(page)).toEqual(expected)
  // Focus alone marks nothing, on the page or on the server.
  expect(await viewedOnServer(demo, now)).toBe(shotOf(before, now).viewed)
  await expect.poll(async () => rejected(await apiRoll(demo))).toEqual(expected)
  await page.reload()
  await expect(tile(page, now)).toBeVisible()
  expect(await crossed(page)).toEqual(expected)
})

test('Next shot in the palette of the shot view marks the shot that is left and no other', async ({
  page,
  freshDemo: demo,
}) => {
  const roll = await apiRoll(demo)
  const order = readingOrder(roll)
  const at = order.findIndex((shot, i) => !shot.viewed && !order[i + 1]!.viewed)
  await openSheet(page, demo)
  await page.goto(`${sheetUrl(demo)}/shots/${order[at]!.id}`)
  await expect(page.getByRole('heading', { level: 1 })).toContainText(order[at]!.name)
  await page.keyboard.press('ControlOrMeta+k')
  await page.getByRole('option', { name: 'Next shot' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toContainText(order[at + 1]!.name)
  await page.keyboard.press('Escape')
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(order[at + 1]!.id))
  expect(new Set(await crossed(page))).toEqual(new Set([...rejected(roll), order[at]!.id]))
})

for (const { width: across, height, called } of [
  { width: 640, height: 400, called: '200% zoom in a window of 1280 by 800' },
  { width: 853, height: 533, called: '150% zoom there' },
  { width: 1280, height: 500, called: 'a wide and low window' },
]) {
  test(`in a low window the header scrolls away and the key bar goes: ${called}`, async ({
    page,
    demo,
  }) => {
    await page.setViewportSize({ width: across, height })
    await openSheet(page, demo)
    const header = page.locator('.sheet-head')
    const bar = page.locator('footer', { hasText: 'Move' })
    await expect(header).toBeInViewport()
    await expect(bar).toBeHidden()
    // J goes down three rows: the focused photo shows whole, and the header is out of the way.
    for (let row = 0; row < 3; row += 1) await page.keyboard.press('j', { delay: 20 })
    await expect(header).not.toBeInViewport()
    const photo = (await focusedShot(page).boundingBox())!
    // Scrolling stops at fractions of a pixel.
    expect(photo.y).toBeGreaterThan(-1)
    expect(photo.y + photo.height).toBeLessThan(height + 1)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(across)
    // Approve roll by its key: its buttons are in view, and so is what they do.
    await page.keyboard.press('Shift+A')
    await expect(page.locator('.sheet-note')).toBeInViewport()
    await expect(page.locator('.sheet-act button').first()).toBeInViewport()
    await page.keyboard.press('Escape')
    // A window that is high enough has both again.
    await page.setViewportSize({ width: across, height: 720 })
    await expect(header).toBeInViewport()
    await expect(bar).toBeVisible()
  })
}

/** How much of the focused photo is out of the window, above or below, in pixels. */
async function outOfView(page: Page, height: number): Promise<number> {
  const box = (await focusedShot(page).boundingBox())!
  return Math.round(Math.max(0, -box.y, box.y + box.height - height))
}

test('the focused photo stays in view as the window gets low, step by step, and back', async ({
  page,
  demo,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 })
  await openSheet(page, demo)
  for (let row = 0; row < 6; row += 1) await page.keyboard.press('j', { delay: 20 })
  const id = await focusedShot(page).getAttribute('data-shot-id')
  // A browser's zoom steps: 125%, 150%, 200%, 100%.
  for (const [width, height] of [
    [1024, 640],
    [853, 533],
    [640, 400],
    [1280, 800],
  ] as const) {
    await page.setViewportSize({ width, height })
    await expect.poll(() => outOfView(page, height), `${width} by ${height}`).toBeLessThan(2)
    await expect(focusedShot(page)).toHaveAttribute('data-shot-id', id!)
  }
  // A reader who scrolled away from it stays where they are.
  await page.mouse.move(800, 500)
  await page.mouse.wheel(0, -20000)
  await expect.poll(() => outOfView(page, 800)).toBeGreaterThan(300)
  await page.setViewportSize({ width: 853, height: 533 })
  await page.waitForTimeout(300)
  expect(await outOfView(page, 533)).toBeGreaterThan(300)
})

test('in a low window Esc goes back to the focused photo, and a press on Cancel moves nothing', async ({
  page,
  demo,
}) => {
  await page.setViewportSize({ width: 1280, height: 500 })
  await openSheet(page, demo)
  for (let row = 0; row < 4; row += 1) await page.keyboard.press('j', { delay: 20 })
  await page.keyboard.press('Shift+A')
  await expect(page.locator('.sheet-act button').first()).toBeFocused()
  await page.keyboard.press('Escape')
  await expect.poll(() => outOfView(page, 500)).toBeLessThan(2)
  await expect(focusedShot(page)).toBeFocused()
  // A double click on Cancel: the second click must not land on a photo. It may open the step again.
  const id = await focusedShot(page).getAttribute('data-shot-id')
  await page.keyboard.press('Shift+A')
  await page.locator('.sheet-act').getByRole('button', { name: 'Cancel' }).dblclick()
  await page.waitForTimeout(300)
  await expect(page.locator('.sheet-act button').first()).toBeInViewport()
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', id!)
  await expect(focusedShot(page)).toContainText('Not viewed')
})

test('in a low window a step that cancels itself keeps its reason in view', async ({
  page,
  freshDemo: demo,
}) => {
  await page.setViewportSize({ width: 1280, height: 500 })
  await openSheet(page, demo)
  for (let row = 0; row < 4; row += 1) await page.keyboard.press('j', { delay: 20 })
  // Another window keeps the focused photo. The mark of this one brings the news.
  await decide(demo, [Number(await focusedShot(page).getAttribute('data-shot-id'))], 'keep')
  await page.keyboard.press('l')
  await page.keyboard.press('Shift+A')
  await expect(page.getByText('Approve roll was cancelled.')).toBeInViewport()
  await page.waitForTimeout(300)
  await expect(page.getByText('Approve roll was cancelled.')).toBeInViewport()
})

test('in a low, wide window the suggestions stay beside the photos', async ({ page, demo }) => {
  await page.setViewportSize({ width: 1280, height: 500 })
  await openSheet(page, demo)
  await page.locator('#weights-toggle').click()
  const panel = page.locator('#weights-panel')
  await expect(panel).toBeInViewport()
  await tile(page, readingOrder(await apiRoll(demo)).at(-1)!.id).scrollIntoViewIfNeeded()
  await expect(page.locator('.sheet-head')).not.toBeInViewport()
  const box = (await panel.boundingBox())!
  expect(box.y).toBeGreaterThan(-1)
  expect(box.y + box.height).toBeLessThan(501)
  // Its last control is reached by scrolling the panel.
  await page.locator('#weights-reset').scrollIntoViewIfNeeded()
  await expect(page.locator('#weights-reset')).toBeInViewport()
})

test('a page that is closed right after a key press still sends its marks', async ({
  page,
  freshDemo: demo,
}) => {
  const [first] = readingOrder(await apiRoll(demo)).filter((shot) => !shot.viewed)
  await openSheet(page, demo)
  await tile(page, first!.id).click()
  await page.keyboard.press('l')
  // Well before the second the marks wait for.
  await page.goto('about:blank')
  await expect.poll(() => viewedOnServer(demo, first!.id)).toBe(true)
})

test('a page that is closed right after a keep still sends it, however slow the marks are', async ({
  page,
  freshDemo: demo,
}) => {
  const [first, second] = readingOrder(await apiRoll(demo))
  expect([first!.viewed, second!.decision]).toEqual([false, 'undecided'])
  await openSheet(page, demo)
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(first!.id))
  // The first try hangs. What the page sends as it goes is let through.
  await page.route('**/viewed', () => undefined, { times: 1 })
  await page.keyboard.press('l')
  await page.keyboard.press('p')
  await expect(tile(page, second!.id)).toContainText('Kept')
  await page.goto('about:blank')
  await expect
    .poll(async () => {
      const shots = readingOrder(await apiRoll(demo))
      return shots.find((shot) => shot.id === second!.id)?.decision
    })
    .toBe('keep')
})

test('a page that is closed right after three keeps sends them all', async ({
  page,
  freshDemo: demo,
}) => {
  const ids = readingOrder(await apiRoll(demo))
    .slice(0, 3)
    .map((shot) => shot.id)
  await openSheet(page, demo)
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(ids[0]))
  // The server is slow: another program holds the catalogue, so the first keep has no answer yet and
  // the others wait for it in the page. Two would prove nothing here: Playwright ends the first
  // request as the page goes, and the second one then goes by itself.
  const catalogue = new DatabaseSync(join(demo.root, '10_cull', 'catalogue.db'))
  try {
    catalogue.exec('BEGIN IMMEDIATE')
    for (const id of ids) {
      await page.keyboard.press('p')
      await expect(tile(page, id)).toContainText('Kept')
    }
    await page.goto('about:blank')
    catalogue.exec('ROLLBACK')
  } finally {
    catalogue.close()
  }
  await expect
    .poll(async () => {
      const roll = await apiRoll(demo)
      return ids.map((id) => shotOf(roll, id).decision)
    })
    .toEqual(['keep', 'keep', 'keep'])
})

test('a switch to another tab keeps the order of the keeps, so undo takes back the last', async ({
  page,
  freshDemo: demo,
}) => {
  const ids = readingOrder(await apiRoll(demo))
    .slice(0, 3)
    .map((shot) => shot.id)
  await openSheet(page, demo)
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(ids[0]))
  const sent: string[] = []
  page.on('request', (request) => {
    if (request.method() === 'PUT') sent.push(new URL(request.url()).pathname)
  })
  const decisions = async (): Promise<string[]> => {
    const roll = await apiRoll(demo)
    return ids.map((id) => shotOf(roll, id).decision)
  }
  const show = (state: 'hidden' | 'visible'): Promise<void> =>
    page.evaluate((value) => {
      Object.defineProperty(document, 'visibilityState', { value, configurable: true })
      document.dispatchEvent(new Event('visibilitychange'))
    }, state)
  const catalogue = new DatabaseSync(join(demo.root, '10_cull', 'catalogue.db'))
  try {
    catalogue.exec('BEGIN IMMEDIATE')
    for (const id of ids) {
      await page.keyboard.press('p')
      await expect(tile(page, id)).toContainText('Kept')
    }
    await show('hidden')
    // Long enough for a request that should not go.
    await page.waitForTimeout(300)
    expect(sent).toEqual([`/api/shots/${ids[0]}/decision`])
    await show('visible')
    catalogue.exec('ROLLBACK')
  } finally {
    catalogue.close()
  }
  await expect.poll(decisions).toEqual(['keep', 'keep', 'keep'])
  await page.keyboard.press('z')
  await expect.poll(decisions).toEqual(['keep', 'keep', 'undecided'])
})

test('a photo that another window kept has no cross for long', async ({
  page,
  freshDemo: demo,
}) => {
  const [first] = readingOrder(await apiRoll(demo))
  expect(first!.viewed).toBe(false)
  await openSheet(page, demo)
  await expect(focusedShot(page)).toHaveAttribute('data-shot-id', String(first!.id))
  await decide(demo, [first!.id], 'keep')
  await page.keyboard.press('l')
  await expect(tile(page, first!.id)).toContainText('Rejected')
  await expect(tile(page, first!.id)).toContainText('Kept')
  expect(await crossed(page)).not.toContain(first!.id)
})

test('Keep suggested photos in Kept only keeps those that it hides too', async ({
  page,
  freshDemo: demo,
}) => {
  const kept = await withKeepers(demo, 12)
  const wanted = readingOrder(await apiRoll(demo))
    .filter((shot) => shot.decision === 'keep' || shot.analysis?.suggestion === 'pick')
    .map((shot) => shot.id)
  expect(wanted.length).toBeGreaterThan(kept.length)
  await openSheet(page, demo)
  await page.keyboard.press('f')
  await expect(page.locator('main')).toContainText(`Showing the ${kept.length} photos you kept.`)
  await page.keyboard.press('ControlOrMeta+k')
  await page.getByRole('option', { name: 'Keep suggested photos' }).click()
  await expect(page.locator('main')).toContainText(`Showing the ${wanted.length} photos you kept.`)
  expect((await tiles(page)).map((each) => each.id)).toEqual(wanted)
})

test('a suggested photo has a blue border until it is left, and nothing moves when it goes', async ({
  page,
  freshDemo: demo,
}) => {
  const roll = await apiRoll(demo)
  await openSheet(page, demo)
  const bordered = (): Promise<number[]> =>
    page
      .locator('[data-shot-id]:has([data-part="suggested-border"])')
      .evaluateAll((all) => all.map((each) => Number(each.getAttribute('data-shot-id'))))
  const wanted = (from: ApiRoll): number[] =>
    from.groups
      .filter((group) => group.shots.length > 1)
      .flatMap((group) => group.shots)
      .filter((shot) => shot.analysis?.suggestion === 'pick' && !shot.viewed)
      .map((shot) => shot.id)
  expect(wanted(roll).length).toBeGreaterThan(1)
  expect(await bordered()).toEqual(wanted(roll))

  const id = wanted(roll)[0]!
  const border = tile(page, id).locator('[data-part="suggested-border"]')
  const photo = tile(page, id).locator('.aspect-3\\/2')
  // Inside the photo's edge: as large as the photo, 5px thick, and as round as the focus ring.
  expect(await border.boundingBox()).toEqual(await photo.boundingBox())
  const css = await border.evaluate((each) => {
    const { borderTopWidth, borderTopColor, borderTopLeftRadius } = getComputedStyle(each)
    const probe = document.createElement('i')
    probe.style.color = 'var(--suggested)'
    probe.style.borderRadius = 'var(--radius-lg)'
    each.append(probe)
    const { color, borderTopLeftRadius: large } = getComputedStyle(probe)
    probe.remove()
    return {
      width: borderTopWidth,
      blue: borderTopColor === color,
      round: borderTopLeftRadius === large && large !== '0px',
    }
  })
  expect(css).toEqual({ width: '5px', blue: true, round: true })

  // The page may scroll for the focus, so each tile is measured from the first.
  const places = async () => {
    const all = await tiles(page)
    return all.map((each) => ({ ...each, y: Math.round(each.y - all[0]!.y) }))
  }
  while ((await focusedId(page)) !== id) await page.keyboard.press('l')
  expect(await bordered()).toContain(id)
  const before = await places()
  await page.keyboard.press('l')
  await expect(border).toHaveCount(0)
  await expect(tile(page, id)).toContainText('Suggested')
  expect(await places()).toEqual(before)
  await page.keyboard.press('h')
  await page.keyboard.press('p')
  await expect(border).toHaveCount(0)
})

test('F, V, − and + do nothing in a field, a window or with ⌘ held', async ({ page, demo }) => {
  await openSheet(page, demo)
  const shows = async (): Promise<unknown[]> => [
    await keptOnly(page).getAttribute('aria-pressed'),
    await rowsToggle(page).getAttribute('aria-pressed'),
    (await tiles(page)).map((each) => each.width),
  ]
  const before = await shows()
  for (const [open, field] of [
    ['/', 'the search'],
    ['ControlOrMeta+k', 'the palette'],
    ['?', 'the sheet of shortcuts'],
  ] as const) {
    await page.keyboard.press(open)
    await expect(page.locator('input:focus')).toBeVisible()
    await page.keyboard.type('fv-=')
    await expect(page.locator('input:focus'), field).toHaveValue('fv-=')
    // Esc empties a field before it closes the window.
    await expect(async () => {
      await page.keyboard.press('Escape')
      await expect(focusedShot(page)).toBeFocused({ timeout: 300 })
    }).toPass()
  }
  // ⌘− and ⌘= are the browser's zoom: the app leaves them alone.
  const taken = await page.evaluate(() =>
    ['-', '=', 'f', 'v'].map((key) => {
      const event = new KeyboardEvent('keydown', {
        key,
        metaKey: true,
        bubbles: true,
        cancelable: true,
      })
      document.activeElement!.dispatchEvent(event)
      return event.defaultPrevented
    }),
  )
  expect(taken).toEqual([false, false, false, false])
  expect(await shows()).toEqual(before)
})

test('the key bar of a PC keeps its words in one row at the width its card names', async ({
  page,
  demo,
}) => {
  // The ShortcutBar card: one row from a window of 1538px, with "Enter" and "Shift E" in words, as a
  // Mac measures it. Linux rounds the width of each letter, so the same words get more room there.
  const room = process.platform === 'darwin' ? 1540 : 1620
  await page.addInitScript(() =>
    Object.defineProperty(navigator, 'platform', { get: () => 'Win32' }),
  )
  await page.setViewportSize({ width: 1920, height: 900 })
  await openSheet(page, demo)
  const bar = page.locator('footer').last()
  await expect(bar).toContainText('Shift E')
  const height = async (): Promise<number> => (await bar.boundingBox())!.height
  const oneRow = await height()
  await page.setViewportSize({ width: room, height: 900 })
  expect(await height()).toBe(oneRow)
})

test.describe('the header', () => {
  for (const { at, shown } of [
    { at: 1280, shown: ['photos-smaller', 'photos-larger', 'kept-only', 'group-rows'] },
    { at: 1024, shown: ['photos-smaller', 'photos-larger', 'kept-only', 'group-rows'] },
    { at: 375, shown: ['kept-only'] },
  ]) {
    test(`at ${at}px holds its controls whole and scrolls nothing sideways`, async ({
      page,
      demo,
    }) => {
      await page.setViewportSize({ width: at, height: 800 })
      await openSheet(page, demo)
      const tools = page.locator('[data-part="sheet-tools"] button:visible')
      const ids = await tools.evaluateAll((all) => all.map((each) => each.id))
      expect(ids).toEqual([...shown, 'weights-toggle'])
      for (const button of await tools.all()) {
        const box = (await button.boundingBox())!
        expect(box.x).toBeGreaterThanOrEqual(0)
        expect(box.x + box.width).toBeLessThanOrEqual(at)
        expect(await button.evaluate((each) => each.scrollWidth <= each.clientWidth)).toBe(true)
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        at,
      )
    })
  }

  test('says what Suggestions does on hover and on keyboard focus, and Esc closes the words alone', async ({
    page,
    demo,
  }) => {
    await openSheet(page, demo)
    const tip = page.locator('[data-part="tooltip"]')
    const button = page.locator('#weights-toggle')
    await button.hover()
    await expect(tip).toBeVisible()
    const box = (await tip.boundingBox())!
    expect(box.width).toBeLessThanOrEqual(280)
    expect(box.x + box.width).toBeLessThanOrEqual(1280)
    await page.mouse.move(400, 500)
    await expect(tip).toHaveCount(0)

    await rowsToggle(page).focus()
    await page.keyboard.press('Tab')
    await expect(button).toBeFocused()
    await expect(tip).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(tip).toHaveCount(0)
    await expect(button).toBeFocused()
    await expect(button).toHaveAccessibleDescription(/\w/)
  })
})

test.describe('on a touch screen', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })

  test('a tap on Suggestions opens the panel and leaves no words over it', async ({
    page,
    demo,
  }) => {
    await openSheet(page, demo)
    await page.locator('#weights-toggle').tap()
    await expect(page.getByRole('complementary', { name: 'Suggestions' })).toBeVisible()
    await settled(page)
    await expect(page.locator('[data-part="tooltip"]')).toHaveCount(0)
  })

  test('has two columns, each group on its own rows, whatever another screen chose', async ({
    page,
    demo,
  }) => {
    await page.goto(sheetUrl(demo))
    await page.evaluate(() => {
      localStorage.setItem('image-roll-photo-size', '420')
      localStorage.setItem('image-roll-group-rows', 'off')
    })
    await openSheet(page, demo)
    const [first] = rowsOf(await tiles(page))
    expect(first).toHaveLength(2)
    const all = await groups(page)
    for (const [at, group] of all.entries()) {
      if (at > 0) expect(group.y).toBeGreaterThanOrEqual(all[at - 1]!.y + all[at - 1]!.height)
    }
  })
})
