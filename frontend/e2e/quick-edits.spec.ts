// R turns the photo and A sets its exposure, saved at once (docs/frontend.md §18.6; mockup
// 261228-turn-and-auto, 1B and 2A): on the contact sheet, in the shot view, full screen, in Edit and
// on a phone. What the reader sees is sampled at every frame, so a flash cannot hide between checks.
import type { ChildProcess } from 'node:child_process'

import type { Locator, Page } from '@playwright/test'

import { violations } from './support/axe.ts'
import { type Demo, startImageRoll } from './support/demo.ts'
import {
  test as base,
  expect,
  focusedId,
  lines,
  openSheet,
  settled,
  sheetUrl,
  signOut,
  tile,
} from './support/fixtures.ts'

/** A RAW and a JPG; a JPG alone; a video. */
const [PAIR, JPG, VIDEO] = [1, 9, 18]

/** `prepare` makes the RAW pictures from then on, and the test's end stops it. */
const test = base.extend<{ prepare: (demo: Demo) => void }>({
  prepare: async ({}, use) => {
    const running: ChildProcess[] = []
    await use((demo) => {
      const how = ['demo-raws', 'ready', '--kept', '--watch', '--seconds', '0']
      running.push(startImageRoll(demo.root, how))
    })
    await Promise.all(
      running.map(
        (each) =>
          new Promise<void>((done) => {
            if (each.exitCode !== null) return done()
            each.once('exit', () => done())
            each.kill('SIGINT')
          }),
      ),
    )
  },
})

const toast = (page: Page): Locator => page.locator('[data-part="toast"]')
const large = (page: Page): Locator => page.locator('[data-part="large-photo"] img')
const detail = (page: Page): Locator => page.locator('[data-part="detail-photo"] img')
const small = (page: Page, id: number): Locator => tile(page, id).locator('img')
const refusal = (page: Page): Locator => page.locator('#refused-decisions')

interface StoredEdit {
  turn: number
  exposure: number
}
interface Stored<T> {
  version: string | null
  document: T
}
async function editOf<T = StoredEdit>(demo: Demo, id: number): Promise<Stored<T>> {
  const answer = await demo.fetch(`/api/shots/${id}`)
  return ((await answer.json()) as { shot: { edit: Stored<T> } }).shot.edit
}
async function stored(demo: Demo, id: number): Promise<StoredEdit & { version: string | null }> {
  const { version, document } = await editOf(demo, id)
  return { ...document, version }
}
async function save(demo: Demo, id: number, some: object): Promise<void> {
  const { version, document } = await editOf(demo, id)
  const answer = await demo.fetch(`/api/shots/${id}/edit`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ version, document: { ...document, ...some } }),
  })
  expect(answer.status).toBe(200)
}

/**
 * Watches a photo at every frame: how far what it shows is turned from `plain`, 0 to 3, or why
 * nothing can be seen. A picture is taken as the browser has it then, with the turn it is drawn with.
 */
async function watchTurns(
  page: Page,
  photo: Locator,
  plain: string,
): Promise<() => Promise<string[]>> {
  // A new picture comes with an element of its own, so what is watched is the box they stand in.
  const handle = await photo.evaluateHandle((it) => it.closest('.contents')!)
  await page.evaluate(
    async ([box, from]) => {
      const SIDE = 16
      const small = (picture: CanvasImageSource, quarters: number): Uint8ClampedArray => {
        const on = new OffscreenCanvas(SIDE, SIDE).getContext('2d')!
        on.translate(SIDE / 2, SIDE / 2)
        on.rotate((quarters * Math.PI) / 2)
        on.drawImage(picture, -SIDE / 2, -SIDE / 2, SIDE, SIDE)
        return on.getImageData(0, 0, SIDE, SIDE).data
      }
      const source = await createImageBitmap(await (await fetch(from as string)).blob())
      const ways = [0, 1, 2, 3].map((quarters) => small(source, quarters))
      const look = (): string => {
        const it = (box as HTMLElement).querySelector('img')
        if (it === null || !it.complete || it.naturalWidth === 0) return 'blank'
        const now = small(it, Number(it.dataset.turned ?? 0))
        const off = ways.map((way) => way.reduce((sum, dot, i) => sum + Math.abs(dot - now[i]!), 0))
        return String(off.indexOf(Math.min(...off)))
      }
      const seen: string[] = []
      const each = (): void => {
        const now = look()
        if (seen.at(-1) !== now) seen.push(now)
        ;(window as unknown as { watching: number }).watching = requestAnimationFrame(each)
      }
      ;(window as unknown as { seen: string[] }).seen = seen
      each()
    },
    [handle, plain] as const,
  )
  return () =>
    page.evaluate(async () => {
      const on = window as unknown as { seen: string[]; watching: number }
      // What is on the page now has its frame first.
      await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))
      cancelAnimationFrame(on.watching)
      return on.seen
    })
}
const plainOf = (id: number, size: 'thumb' | 'preview'): string =>
  `/api/shots/${id}/preview?size=${size}`
/** The server's own picture shows: nothing is turned by the page any more. */
async function arrived(photo: Locator): Promise<void> {
  await expect(photo).toHaveAttribute('src', /edit=/, { timeout: 15_000 })
  await expect(photo).not.toHaveAttribute('data-turned', /./)
}
/** The size of the place that the photo stands in. */
const boxOf = (photo: Locator): Promise<[number, number]> =>
  photo.evaluate((it) => {
    const { width, height } = it.closest('.aspect-3\\/2')!.getBoundingClientRect()
    return [width, height] as [number, number]
  })
const portrait = (photo: Locator): Promise<boolean> =>
  photo.evaluate((it: HTMLImageElement) => it.naturalHeight > it.naturalWidth)

test('R turns the photo at once on the sheet, in the shot view and full screen, and Z turns it back', async ({
  page,
  freshDemo,
}) => {
  // Whoever asks for a picture again waits for it: a page that does so at the swap shows that.
  const asked = new Set<string>()
  await page.route('**/preview?*', async (route) => {
    const url = route.request().url()
    if (asked.has(url)) await new Promise((wait) => setTimeout(wait, 400))
    asked.add(url)
    await route.continue()
  })
  await openSheet(page, freshDemo)
  await tile(page, JPG).click()
  const places: [string, () => Promise<void>, Locator, 'thumb' | 'preview'][] = [
    ['sheet', async () => {}, small(page, JPG), 'thumb'],
    ['large', () => page.keyboard.press('e'), large(page), 'preview'],
    ['detail', () => page.keyboard.press('Enter'), detail(page), 'preview'],
  ]
  for (const [where, open, photo, size] of places) {
    await open()
    await expect(photo).toBeVisible()
    await expect
      .poll(() => photo.evaluate((it: HTMLImageElement) => it.naturalWidth))
      .toBeGreaterThan(0)
    expect(await portrait(photo), where).toBe(false)
    const before = await boxOf(photo)
    const stop = await watchTurns(page, photo, plainOf(JPG, size))
    await page.keyboard.press('r')
    await expect(toast(page), where).toContainText('Turned DEMO0009 a quarter clockwise.')
    await arrived(photo)
    expect(await portrait(photo), where).toBe(true)
    // Never blank, never unturned again, and never turned twice.
    expect(await stop(), where).toEqual(['0', '1'])
    const after = await boxOf(photo)
    expect(after, where).toEqual(before)
    expect((await stored(freshDemo, JPG)).turn, where).toBe(1)

    const back = await watchTurns(page, photo, plainOf(JPG, size))
    await page.keyboard.press('z')
    await expect(toast(page), where).toContainText('Undone.')
    await expect(photo).toHaveAttribute('src', plainOf(JPG, size))
    await expect.poll(() => portrait(photo)).toBe(false)
    expect(await back(), where).toEqual(['1', '0'])
    expect((await stored(freshDemo, JPG)).version, where).toBeNull()
    if (where === 'large') await page.keyboard.press('Escape')
  }
  await page.keyboard.press('Escape')
  expect(await focusedId(page)).toBe(JPG)
})

test('every quick press counts, on a photo with a crop too, and Z right after R undoes that turn', async ({
  page,
  freshDemo,
}) => {
  await save(freshDemo, JPG, {
    crop: { left: 0.1, top: 0.1, width: 0.6, height: 0.6 },
    ratio: 'free',
  })
  await openSheet(page, freshDemo)
  await tile(page, JPG).click()
  await page.keyboard.press('e')
  await arrived(large(page))
  const cropped = (await large(page).getAttribute('src'))!
  let running = 0
  let most = 0
  await page.route('**/edit/turn', async (route) => {
    most = Math.max(most, (running += 1))
    await new Promise((wait) => setTimeout(wait, 150))
    await route.continue()
  })
  page.on('requestfinished', (request) => {
    if (request.url().endsWith('/edit/turn')) running -= 1
  })
  const stop = await watchTurns(page, large(page), cropped)
  for (let press = 0; press < 3; press += 1) await page.keyboard.press('r')
  await expect.poll(async () => (await stored(freshDemo, JPG)).turn).toBe(3)
  await arrived(large(page))
  await expect.poll(() => portrait(large(page))).toBe(true)
  const seen = await stop()
  expect(most).toBe(1)
  // Up one quarter at a press, and never back, never blank.
  expect(seen).toEqual([...seen].sort())
  expect([seen[0], seen.at(-1)]).toEqual(['0', '3'])

  await page.keyboard.press('r')
  await page.keyboard.press('z')
  await expect(toast(page)).toContainText('Undone.')
  expect((await stored(freshDemo, JPG)).turn).toBe(3)
  await arrived(large(page))
  await expect.poll(() => portrait(large(page))).toBe(true)
})

test('Z before the answer to an A that changes nothing leaves the older decisions', async ({
  page,
  freshDemo,
}) => {
  await openSheet(page, freshDemo)
  // The exposure is set already, so the A of this test has nothing to change.
  await tile(page, PAIR).click()
  await page.keyboard.press('a')
  await expect(toast(page)).toContainText('Set the exposure of DEMO0001')
  await tile(page, JPG).click()
  await page.keyboard.press('p')
  await expect(toast(page)).toContainText('Kept DEMO0009.')
  await tile(page, PAIR).click()
  await page.route('**/edit/auto-exposure', async (route) => {
    await new Promise((wait) => setTimeout(wait, 500))
    await route.continue()
  })
  await page.keyboard.press('a')
  await page.keyboard.press('z')
  await expect(toast(page)).toContainText(
    'Nothing was undone, because the press before it changed nothing.',
  )
  await expect(tile(page, JPG)).toHaveAttribute('aria-label', /, kept/i)
  expect(await focusedId(page)).toBe(PAIR)
  const { shot } = await (await freshDemo.fetch(`/api/shots/${JPG}`)).json()
  expect(shot.decision).toBe('keep')
})

test('R and then the next shot leaves each photo its own turn', async ({ page, freshDemo }) => {
  await openSheet(page, freshDemo)
  await tile(page, JPG).click()
  await page.keyboard.press('e')
  await expect(large(page)).toBeVisible()
  const release = await holdTurns(page)
  await page.keyboard.press('r')
  await expect(large(page)).toHaveAttribute('data-turned', '1')
  await page.keyboard.press('ArrowLeft')
  await expect(large(page)).not.toHaveAttribute('src', plainOf(JPG, 'preview'))
  await expect(large(page)).not.toHaveAttribute('data-turned', /./)
  await release()
  await page.keyboard.press('ArrowRight')
  await arrived(large(page))
  expect((await stored(freshDemo, JPG)).turn).toBe(1)
  await page.keyboard.press('Escape')
  await arrived(small(page, JPG))
  await expect(page.locator('[data-turned]')).toHaveCount(0)
})

/** Holds the turns back until the test lets them go. */
async function holdTurns(page: Page): Promise<() => Promise<void>> {
  let go = (): void => {}
  const held = new Promise<void>((done) => (go = done))
  await page.route('**/edit/turn', async (route) => {
    await held
    await route.continue()
  })
  return async () => {
    const answered = page.waitForResponse('**/edit/turn')
    go()
    await answered
  }
}

test('a refused turn puts the photo back and stays said until Retry turns it', async ({
  page,
  freshDemo,
}) => {
  await openSheet(page, freshDemo)
  await tile(page, JPG).click()
  await page.route('**/edit/turn', (route) =>
    route.fulfill({
      status: 503,
      json: { error: { code: 'catalogue_busy', message: 'The catalogue is busy.', hint: '' } },
    }),
  )
  await page.keyboard.press('r')
  await expect(lines(refusal(page))).toHaveText([
    'The turn of DEMO0009 wasn’t saved.',
    'DEMO0009 shows only the changes that were saved.',
  ])
  await expect(refusal(page)).toContainText('The catalogue is busy.')
  await expect(tile(page, JPG)).toContainText('Turn wasn’t saved')
  await expect(small(page, JPG)).not.toHaveAttribute('data-turned', /./)
  await expect(toast(page)).toHaveCount(0)
  expect(await violations(page)).toEqual([])
  await page.unroute('**/edit/turn')
  await refusal(page).getByRole('button', { name: 'Retry turn' }).click()
  await arrived(small(page, JPG))
  await expect(refusal(page)).toHaveCount(0)
  expect((await stored(freshDemo, JPG)).turn).toBe(1)
})

test('a refused exposure is said until it is set, and a video is not edited', async ({
  page,
  freshDemo,
}) => {
  await openSheet(page, freshDemo)
  await tile(page, PAIR).click()
  await page.route('**/edit/auto-exposure', (route) => route.abort())
  await page.keyboard.press('a')
  await expect(refusal(page)).toContainText('The exposure of DEMO0001 wasn’t set.')
  await expect(tile(page, PAIR)).toContainText('Exposure wasn’t set')
  await page.unroute('**/edit/auto-exposure')
  await refusal(page).getByRole('button', { name: 'Retry auto exposure' }).click()
  await expect(toast(page)).toContainText(/Set the exposure of DEMO0001 to [+−]\d\.\d EV\./)
  await expect(refusal(page)).toHaveCount(0)

  await tile(page, VIDEO).click()
  for (const key of ['r', 'a']) {
    await page.keyboard.press(key)
    await expect(toast(page)).toContainText('Videos aren’t edited.')
  }
})

test('A shows the quick version at once, and the exact picture takes its place without a flash', async ({
  page,
  freshDemo,
  prepare,
}) => {
  await openSheet(page, freshDemo)
  await tile(page, PAIR).click()
  await page.keyboard.press('p')
  await tile(page, PAIR).click()
  await page.keyboard.press('a')
  await expect(toast(page)).toContainText(/Set the exposure of DEMO0001 to [+−]\d\.\d EV\./)
  const tag = tile(page, PAIR).locator('[data-tag="edited"]')
  await expect(tag).toHaveText('Quick version')
  await expect(tile(page, PAIR)).toHaveAttribute('aria-label', /edited, quick version/)
  expect(await focusedId(page)).toBe(PAIR)
  await page.keyboard.press('e')
  const said = page.locator('[data-part="large-bar"] [data-part="edited"]')
  await expect(said).toHaveText('Edited, quick version')
  await arrived(large(page))
  expect(await violations(page)).toEqual([])
  const quick = await large(page).getAttribute('src')
  const box = await large(page).boundingBox()

  const stop = await watchTurns(page, large(page), plainOf(PAIR, 'preview'))
  prepare(freshDemo)
  await expect(said).toHaveText('Edited', { timeout: 30_000 })
  await expect(large(page)).not.toHaveAttribute('src', quick!, { timeout: 15_000 })
  expect(await stop()).toEqual(['0'])
  expect(await large(page).boundingBox()).toEqual(box)
  await page.keyboard.press('Escape')
  await expect(tag).toHaveText('Edited')

  // Nothing is quick any more, so nothing is asked.
  const questions: string[] = []
  page.on('request', (request) => {
    if (request.url().includes('/edited-pictures')) questions.push(request.url())
  })
  await page.reload()
  await expect(tag).toHaveText('Edited')
  await page.waitForTimeout(1500)
  expect(questions).toEqual([])
})

test('a quick version that the page finds as it opens becomes the exact picture too', async ({
  page,
  freshDemo,
  prepare,
}) => {
  await save(freshDemo, PAIR, { exposure: 8 })
  await openSheet(page, freshDemo)
  const tag = tile(page, PAIR).locator('[data-tag="edited"]')
  await expect(tag).toHaveText('Quick version')
  await tile(page, PAIR).click()
  await page.keyboard.press('Enter')
  await expect(page.locator('[data-tag="edited"]')).toHaveText('Edited, quick version')
  prepare(freshDemo)
  await expect(page.locator('[data-tag="edited"]')).toHaveText('Edited', { timeout: 30_000 })
})

test('an edit with a preset has no quick version: it is not shown until its RAW is ready, and then by itself', async ({
  page,
  freshDemo,
  prepare,
}) => {
  await save(freshDemo, PAIR, { preset: 'Warm evening' })
  await openSheet(page, freshDemo)
  const tag = tile(page, PAIR).locator('[data-tag="edited"]')
  await expect(tag).toHaveText('Edit not shown')
  await tile(page, PAIR).click()
  // The turn shows at the press. What the server has then is the photo without its edit, as the tag says.
  const release = await holdTurns(page)
  await page.keyboard.press('r')
  await expect(small(page, PAIR)).toHaveAttribute('data-turned', '1')
  await release()
  await expect.poll(async () => (await stored(freshDemo, PAIR)).turn).toBe(1)
  await expect(tag).toHaveText('Edit not shown')
  expect(await portrait(small(page, PAIR))).toBe(false)
  prepare(freshDemo)
  await expect(tag).toHaveText('Edited', { timeout: 30_000 })
  await expect.poll(() => portrait(small(page, PAIR)), { timeout: 15_000 }).toBe(true)
})

test('in Edit, A moves the slider, R opens the crop and then turns, and Save keeps both', async ({
  page,
  freshDemo,
}) => {
  await openSheet(page, freshDemo)
  await tile(page, JPG).click()
  await page.keyboard.press('Shift+E')
  const view = page.locator('[data-part="edit-view"]')
  await expect(view).toHaveAttribute('data-drawn', /ready|partial/)
  await page.getByRole('tab', { name: 'Light' }).click()
  const exposure = page.getByRole('slider', { name: 'Exposure', exact: true })
  await page.keyboard.press('a')
  await expect(exposure).not.toHaveValue('0')
  const figure = Number(await exposure.inputValue())
  await page.keyboard.press('z')
  await expect(exposure).toHaveValue('0')
  await page.getByRole('button', { name: 'Auto exposure' }).click()
  await expect(exposure).toHaveValue(String(figure))
  expect(await violations(page)).toEqual([])
  expect((await stored(freshDemo, JPG)).version).toBeNull()

  await page.keyboard.press('r')
  await expect(page.getByRole('button', { name: 'Turn photo' })).toBeVisible()
  await page.keyboard.press('r')
  await expect(page.locator('[data-part="heard"]')).toHaveText(/^Turned 90° clockwise\. Crop, \d/)
  await page.keyboard.press('Backspace')
  await page.keyboard.press('Enter')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(sheetUrl(freshDemo))
  expect(await stored(freshDemo, JPG)).toMatchObject({ turn: 1, exposure: figure })
  await arrived(small(page, JPG))
  expect(await portrait(small(page, JPG))).toBe(true)
})

test('in Edit, a corner dragged on a turned photo holds the corner across it, in a ratio too', async ({
  page,
  freshDemo,
}) => {
  await save(freshDemo, JPG, { turn: 1 })
  await openSheet(page, freshDemo)
  await tile(page, JPG).click()
  await page.keyboard.press('Shift+E')
  await expect(page.locator('[data-part="edit-view"]')).toHaveAttribute('data-drawn', /ready/)
  await page.keyboard.press('r')
  await page.getByRole('radio', { name: '1:1' }).click()
  const sides = async (): Promise<number[]> =>
    (await page.locator('[data-part="crop-size"]').innerText()).match(/\d+/g)!.map(Number)
  const [before] = await sides()
  await settled(page)
  const middle = async (handle: string): Promise<[number, number]> => {
    const part = page.locator(`[data-part="crop-handle"][data-handle="${handle}"]`)
    const box = (await part.boundingBox())!
    return [box.x + box.width / 2, box.y + box.height / 2]
  }
  const across = await middle('nw')
  const [x, y] = await middle('se')
  await page.mouse.move(x, y)
  await page.mouse.down()
  await page.mouse.move(x - 80, y - 80, { steps: 4 })
  await page.mouse.up()
  await expect.poll(async () => (await sides())[0]!).toBeLessThan(before! * 0.95)
  const [width, height] = await sides()
  expect(Math.abs(width! - height!)).toBeLessThanOrEqual(1)
  const held = await middle('nw')
  for (const at of [0, 1] as const) expect(Math.abs(held[at] - across[at])).toBeLessThan(1)
})

test('the buttons of the side panel and of full screen turn the photo and set its exposure, and no toast lies on them', async ({
  page,
  freshDemo,
}) => {
  await page.setViewportSize({ width: 1280, height: 720 })
  await openSheet(page, freshDemo)
  await tile(page, JPG).click()
  await page.keyboard.press('Enter')
  const side = page.getByRole('complementary', { name: 'About this shot' })
  await side.getByRole('button', { name: 'Turn photo' }).click()
  await expect(toast(page)).toContainText('Turned DEMO0009 a quarter clockwise.')
  await expect.poll(async () => (await stored(freshDemo, JPG)).turn).toBe(1)
  await settled(page)
  const [said, panel] = [(await toast(page).boundingBox())!, (await side.boundingBox())!]
  expect(said.x + said.width).toBeLessThanOrEqual(panel.x)
  await side.getByRole('button', { name: 'Auto exposure' }).click()
  await expect(toast(page)).toContainText('Set the exposure of DEMO0009 to')
  const { exposure } = await stored(freshDemo, JPG)
  expect(exposure).not.toBe(0)

  await save(freshDemo, JPG, { exposure: 0 })
  await page.keyboard.press('e')
  await expect(large(page)).toBeVisible()
  await page.getByRole('dialog').getByRole('button', { name: 'Auto exposure' }).click()
  await expect.poll(async () => (await stored(freshDemo, JPG)).exposure).toBe(exposure)
  await page.getByRole('dialog').getByRole('button', { name: 'Turn' }).click()
  await expect.poll(async () => (await stored(freshDemo, JPG)).turn).toBe(2)
})

test('nothing acts with ⌘, Ctrl or Alt held', async ({ page, demo }) => {
  await openSheet(page, demo)
  await tile(page, JPG).click()
  // The browser's own ⌘R would reload the page: the events alone show what the app does with them.
  await page.evaluate(() => {
    for (const held of [{ metaKey: true }, { ctrlKey: true }, { altKey: true }]) {
      for (const key of ['r', 'a']) {
        document.activeElement!.dispatchEvent(
          new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...held }),
        )
      }
    }
  })
  await page.waitForTimeout(300)
  await expect(toast(page)).toHaveCount(0)
})

test('signed out, R asks for the login and says that the turn was not saved', async ({
  page,
  freshDemo,
}) => {
  await openSheet(page, freshDemo)
  await tile(page, JPG).click()
  await signOut(page.context())
  await page.keyboard.press('r')
  await expect(page.getByRole('button', { name: /Log in/ })).toBeVisible()
  expect((await stored(freshDemo, JPG)).version).toBeNull()
})

test.describe('on a phone', () => {
  test.use({ viewport: { width: 375, height: 812 } })

  test('the second row of the bar turns the photo and sets its exposure', async ({
    page,
    freshDemo,
  }) => {
    await openSheet(page, freshDemo)
    await tile(page, JPG).click()
    const row = page.locator('[data-part="phone-edits"]')
    await expect(row.getByRole('button')).toHaveText(['Turn photo', 'Auto exposure'])
    await settled(page)
    // The targets of the two rows are 48px high and meet nowhere.
    for (const button of await page.locator('[data-part="phone-bar"] button').all()) {
      const box = (await button.boundingBox())!
      const id = await button.textContent()
      for (const y of [box.y - 3, box.y + box.height + 3]) {
        const hit = await page.evaluate(
          ([x, at]) => document.elementFromPoint(x!, at!)?.closest('button')?.textContent ?? null,
          [box.x + box.width / 2, y],
        )
        expect(hit, `${id}`).toBe(id)
      }
    }
    await row.getByRole('button', { name: 'Turn photo' }).click()
    await arrived(small(page, JPG))
    await row.getByRole('button', { name: 'Auto exposure' }).click()
    await expect(toast(page)).toContainText(/exposure of DEMO0009/)
    expect((await stored(freshDemo, JPG)).turn).toBe(1)
    expect(await violations(page)).toEqual([])
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375)
    await tile(page, VIDEO).click()
    await expect(row).toHaveCount(0)
  })

  test('so does the second row in the shot view', async ({ page, freshDemo }) => {
    await openSheet(page, freshDemo)
    await tile(page, JPG).click()
    await page.keyboard.press('Enter')
    await expect(detail(page)).toBeVisible()
    const row = page.locator('[data-part="phone-edits"]')
    await row.getByRole('button', { name: 'Turn photo' }).click()
    await expect.poll(async () => (await stored(freshDemo, JPG)).turn).toBe(1)
    await arrived(detail(page))
    await row.getByRole('button', { name: 'Auto exposure' }).click()
    await expect.poll(async () => (await stored(freshDemo, JPG)).exposure).not.toBe(0)
  })
})
