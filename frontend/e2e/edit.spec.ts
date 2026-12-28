// The Edit view (components/EditView/README.md, docs/frontend.md §18) on the demo roll. The demo's
// RAW files are stand-ins that `image-roll demo-raws` prepares (docs/api.md §2.3): paler and flatter
// than the JPG, so a picture tells which file it was drawn from. Everything here is done from the
// keyboard but the tests that say so.
import type { ChildProcess } from 'node:child_process'
import { rename } from 'node:fs/promises'
import { join } from 'node:path'

import type { Locator, Page } from '@playwright/test'

import { violations } from './support/axe.ts'
import { DEMO_LOGIN, type Demo, imageRoll, startImageRoll } from './support/demo.ts'
import {
  apiRoll,
  test as base,
  expect,
  focusedId,
  openSheet,
  settled,
  sheetUrl,
  signIn,
  signOut,
  tile,
} from './support/fixtures.ts'
import { approve, decide } from './support/pipeline.ts'

/** A RAW and a JPG; a JPG alone; a RAW alone; a video. */
const PAIR = 1
const JPG = 9
const RAW = 8
const VIDEO = 18

/** `prepare` starts what answers the requests for a RAW file, and the test's end stops it. */
const test = base.extend<{ prepare: (demo: Demo, how?: 'ready' | 'unplaced' | 'failed') => void }>({
  prepare: async ({}, use) => {
    const running: ChildProcess[] = []
    await use((demo, how = 'ready') => {
      running.push(startImageRoll(demo.root, ['demo-raws', how, '--watch', '--seconds', '0']))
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

const editUrl = (demo: Demo, id: number): string => `${sheetUrl(demo)}/shots/${id}/edit`
const view = (page: Page): Locator => page.locator('[data-part="edit-view"]')
const panel = (page: Page): Locator => page.locator('[data-part="edit-panel"]')
const toast = (page: Page): Locator => page.locator('[data-part="toast"]')
const unsaved = (page: Page): Locator => page.locator('[data-part="unsaved-changes"]')
const slider = (page: Page, name: string): Locator =>
  page.getByRole('slider', { name, exact: true })
const canvas = (page: Page): Locator => page.locator('[data-part="edit-photo"] canvas')
const rawReady = (page: Page): Promise<void> =>
  expect(view(page)).toHaveAttribute('data-raw', 'ready', { timeout: 15_000 })

async function openEdit(page: Page, demo: Demo, id: number): Promise<void> {
  await signIn(page.context(), demo)
  await page.goto(editUrl(demo, id))
  await expect(view(page)).toHaveAttribute('data-drawn', /ready|partial/)
  await settled(page)
}
/** The app keeps its own theme, whatever the system's is. */
async function setTheme(page: Page, theme: 'light' | 'dark'): Promise<void> {
  await page.evaluate((to) => document.documentElement.setAttribute('data-theme', to), theme)
}
async function press(page: Page, ...keys: string[]): Promise<void> {
  for (const key of keys) await page.keyboard.press(key)
}

/** The mean colour of what an element shows, from 0 to 255 a channel. */
async function colour(page: Page, of: Locator): Promise<[number, number, number]> {
  const shot = await of.screenshot()
  return page.evaluate(
    async (url) => {
      const bitmap = await createImageBitmap(await (await fetch(url)).blob())
      const drawn = new OffscreenCanvas(bitmap.width, bitmap.height).getContext('2d')!
      drawn.drawImage(bitmap, 0, 0)
      const dots = drawn.getImageData(0, 0, bitmap.width, bitmap.height).data
      const sum: [number, number, number] = [0, 0, 0]
      for (let i = 0; i < dots.length; i += 4) {
        for (const channel of [0, 1, 2] as const) sum[channel] += dots[i + channel]!
      }
      return sum.map((each) => each / (dots.length / 4)) as [number, number, number]
    },
    `data:image/png;base64,${shot.toString('base64')}`,
  )
}
const light = async (page: Page, of: Locator): Promise<number> => {
  const [red, green, blue] = await colour(page, of)
  return (red + green + blue) / 3
}
const spread = async (page: Page, of: Locator): Promise<number> => {
  const channels = await colour(page, of)
  return Math.max(...channels) - Math.min(...channels)
}
/** Holds the saves of a photo's edit back until the test lets them go, to the server or to a failure. */
async function holdSave(page: Page, id: number, fails?: { status: number; code: string }) {
  let go = (): void => {}
  const held = new Promise<void>((done) => (go = done))
  await page.route(`**/api/shots/${id}/edit`, async (route) => {
    await held
    if (fails === undefined) return route.continue()
    const error = { code: fails.code, message: 'The disk is full.', hint: '' }
    return route.fulfill({ status: fails.status, json: { error } })
  })
  return async (): Promise<void> => {
    const answered = page.waitForResponse(`**/api/shots/${id}/edit`)
    go()
    await answered
    await page.unroute(`**/api/shots/${id}/edit`)
  }
}
/** Pictures of one photo are compared once a change has been painted. */
const painted = (page: Page): Promise<unknown> =>
  page.evaluate(
    () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
  )

/**
 * How far what an element shows is from the server's picture of the photo, in tones, for each way up
 * that the picture can have: as it is, and turned on by one, two and three quarters. The element has
 * the picture whole, or the middle of it.
 */
async function offFrom(page: Page, of: Locator, url: string): Promise<number[]> {
  const shot = await of.screenshot()
  return page.evaluate(
    async ([shown, picture]) => {
      const load = async (from: string) => createImageBitmap(await (await fetch(from)).blob())
      const [ours, theirs] = [await load(shown), await load(picture)]
      const SIDE = 12
      const small = (draw: (on: OffscreenCanvasRenderingContext2D) => void): Uint8ClampedArray => {
        const on = new OffscreenCanvas(SIDE, SIDE).getContext('2d')!
        on.imageSmoothingQuality = 'high'
        draw(on)
        return on.getImageData(0, 0, SIDE, SIDE).data
      }
      const seen = small((on) => on.drawImage(ours, 0, 0, SIDE, SIDE))
      return [0, 1, 2, 3].map((quarters) => {
        const wanted = small((on) => {
          const [w, h] = quarters % 2 ? [ours.height, ours.width] : [ours.width, ours.height]
          const scale = Math.min(theirs.width / w, theirs.height / h)
          const [across, down] = [w * scale, h * scale]
          on.translate(SIDE / 2, SIDE / 2)
          on.rotate((quarters * Math.PI) / 2)
          const [x, y] = [(theirs.width - across) / 2, (theirs.height - down) / 2]
          on.drawImage(theirs, x, y, across, down, -SIDE / 2, -SIDE / 2, SIDE, SIDE)
        })
        return seen.reduce((sum, tone, i) => sum + Math.abs(tone - wanted[i]!), 0) / seen.length
      })
    },
    [`data:image/png;base64,${shot.toString('base64')}`, url] as const,
  )
}

test.describe('at 1280px', () => {
  test.use({ viewport: { width: 1280, height: 720 } })

  test('a preset, a slider, a curve point and a turned crop are saved, stay and are undone', async ({
    page,
    freshDemo,
    prepare,
  }) => {
    await openSheet(page, freshDemo)
    await tile(page, PAIR).click()
    prepare(freshDemo)
    await press(page, 'Shift+E')
    await expect(page).toHaveURL(editUrl(freshDemo, PAIR))
    await expect(view(page)).toBeFocused()
    await expect(view(page)).toHaveAttribute('data-drawn', 'ready')
    await expect(unsaved(page)).toHaveText('No changes')
    await rawReady(page)
    // The RAW is there, and the photo stays the camera's own until something asks for the other.
    await expect(panel(page)).toContainText('DEMO0001.JPG')
    const camera = await colour(page, canvas(page))

    await press(page, 'ArrowDown', 'ArrowDown', 'ArrowDown')
    await expect(page.getByRole('radio', { name: 'Soft mono' })).toBeChecked()
    await expect(panel(page)).toContainText('DEMO0001.DNG')
    await expect
      .poll(async () => {
        const [red, green, blue] = await colour(page, canvas(page))
        return Math.max(red, green, blue) - Math.min(red, green, blue)
      })
      .toBeLessThan(2)
    expect(Math.max(...camera) - Math.min(...camera)).toBeGreaterThan(10)

    await press(page, 't')
    const before = await light(page, canvas(page))
    await press(page, 'Shift+ArrowRight', 'Shift+ArrowRight')
    await expect(slider(page, 'Exposure')).toHaveAttribute('aria-valuetext', /\+1\.0 EV/)
    await painted(page)
    expect(await light(page, canvas(page))).toBeGreaterThan(before + 15)

    await press(page, 't')
    await page.getByRole('button', { name: 'Add point' }).press('Enter')
    await expect(unsaved(page)).toHaveText('3 changes not saved')
    await view(page).focus()

    await press(page, 'r')
    const crop = page.getByRole('group', { name: /^Crop/ })
    await expect(crop).toBeFocused()
    const whole = (await crop.boundingBox())!
    await press(page, 's', 'Shift+ArrowRight', 'Shift+ArrowRight', 'Enter')
    await expect(unsaved(page)).toHaveText('4 changes not saved')
    await expect(panel(page)).toContainText('+1.0°')
    expect(whole.width).toBeGreaterThan(400)

    await press(page, 'Enter')
    await expect(page).toHaveURL(sheetUrl(freshDemo))
    await expect(toast(page)).toContainText('Saved the edits on DEMO0001.')
    expect(await focusedId(page)).toBe(PAIR)
    await expect(tile(page, PAIR).locator('[data-tag="edited"]')).toHaveText('Edited')
    // The server makes the picture with the edit on it. The plain photo stands in until then.
    await expect(tile(page, PAIR).locator('img')).toHaveAttribute('src', /edit=/, {
      timeout: 15_000,
    })

    await press(page, 'Enter')
    const list = page.locator('[data-part="detail-edits"]')
    await expect(list.locator('dt')).toHaveText(['Preset', 'Exposure', 'Curve', 'Crop'])
    await expect(list.locator('dd').first()).toHaveText('Soft mono')
    await page.reload()
    await expect(list.locator('dt')).toHaveCount(4)

    await press(page, 'Shift+E')
    await expect(view(page)).toHaveAttribute('data-drawn', 'ready')
    await expect(unsaved(page)).toHaveText('No changes')
    await expect(page.getByRole('radio', { name: 'Soft mono' })).toBeChecked()
    await press(page, 'Escape')
    await expect(page).toHaveURL(`${sheetUrl(freshDemo)}/shots/${PAIR}`)

    // The save was the roll's last action, so Z on the photo takes it back.
    await press(page, 'z')
    await expect(toast(page)).toContainText('Undone. DEMO0001 has no edits again.')
    await expect(list).toHaveCount(0)
    await expect(page.locator('[data-tag="edited"]')).toHaveCount(0)
  })

  test('Esc discards, Undo in the toast opens the view with the changes, and a reload keeps them', async ({
    page,
    demo,
  }) => {
    await openSheet(page, demo)
    await tile(page, JPG).click()
    await press(page, 'Shift+E')
    await expect(view(page)).toBeFocused()
    await press(page, 't', 'ArrowRight', 'ArrowDown', 'ArrowRight')
    await expect(unsaved(page)).toHaveText('2 changes not saved')
    await press(page, 'Escape')
    await expect(page).toHaveURL(sheetUrl(demo))
    await expect(toast(page)).toContainText('Discarded 2 changes on DEMO0009.')
    await press(page, 'z')
    await expect(page).toHaveURL(editUrl(demo, JPG))
    await expect(unsaved(page)).toHaveText('2 changes not saved')

    await page.reload()
    await expect(unsaved(page)).toHaveText('2 changes not saved')
    // The browser's own Back is Cancel, too.
    await page.goBack()
    await expect(toast(page)).toContainText('Discarded 2 changes on DEMO0009.')
  })

  test('a crop dragged back to the whole photo is no change, and saving it leaves an earlier keep alone', async ({
    page,
    freshDemo: demo,
  }) => {
    await decide(demo, [JPG], 'keep')
    await openEdit(page, demo, JPG)
    await press(page, 'r')
    const corner = page.locator('[data-part="crop-handle"][data-handle="se"]')
    await corner.focus()
    await press(page, 'Shift+ArrowLeft')
    await expect(unsaved(page).first()).toHaveText('1 change not saved')
    await press(page, 'Shift+ArrowRight', 'Shift+ArrowRight')
    await expect(unsaved(page).first()).toHaveText('No changes')

    await press(page, 'Enter', 'Enter')
    await expect(view(page)).toHaveCount(0)
    await expect(toast(page)).toHaveCount(0)
    const { groups } = await apiRoll(demo)
    const shot = groups.flatMap((group) => group.shots).find(({ id }) => id === JPG)
    expect(shot).toMatchObject({ decision: 'keep', edited: false })
  })

  test('another tab’s save is not written over in silence', async ({
    page,
    context,
    freshDemo,
  }) => {
    await openEdit(page, freshDemo, JPG)
    const other = await context.newPage()
    await openEdit(other, freshDemo, JPG)
    await press(other, 't', 'ArrowRight', 'Enter')
    await expect(other).toHaveURL(sheetUrl(freshDemo))
    await other.close()

    await press(page, 't', 'ArrowDown', 'Shift+ArrowRight', 'Enter')
    const notice = panel(page).locator('[data-part="panel-notice"]')
    await expect(notice).toContainText('The edits on DEMO0009 weren’t saved.')
    await expect(slider(page, 'Contrast')).toHaveValue('5')
    await expect(view(page)).toBeFocused()
    await press(page, 'Enter')
    await expect(page).toHaveURL(sheetUrl(freshDemo))
    await tile(page, JPG).click()
    await press(page, 'Enter')
    await expect(page.locator('[data-part="detail-edits"] dt')).toHaveText(['Contrast'])
  })

  test('every key of crop mode does what the card says', async ({ page, demo }) => {
    await openEdit(page, demo, JPG)
    await press(page, 'r')
    const crop = page.getByRole('group', { name: /^Crop/ })
    const box = async () => (await crop.boundingBox())!
    await expect(crop).toBeFocused()
    // From the original's own 3:2 past "3:2" to 4:3, which leaves room at the sides to move in.
    await press(page, 'a', 'a')
    await expect(page.getByRole('radio', { name: '4:3' })).toBeChecked()
    const middle = await box()
    await press(page, 'ArrowLeft', 'Shift+ArrowLeft')
    const moved = await box()
    expect(moved.x).toBeLessThan(middle.x - 3)
    expect(moved.width).toBeCloseTo(middle.width, 0)
    await press(page, 'o')
    expect((await box()).height).toBeGreaterThan((await box()).width)

    for (const [key, name] of [
      ['v', 'Vertical'],
      ['h', 'Horizontal'],
      ['s', 'Straighten'],
    ] as const) {
      await press(page, key)
      await expect(slider(page, name)).toBeFocused()
      await press(page, 'ArrowRight')
      await expect(slider(page, name)).toHaveValue('1')
      await press(page, 'Backspace')
      await expect(slider(page, name)).toHaveValue('0')
    }
    // Esc takes the whole visit back.
    await press(page, 'Escape')
    await expect(crop).toHaveCount(0)
    await expect(unsaved(page)).toHaveText('No changes')
    await expect(view(page)).toBeFocused()

    await press(page, 'r', 'a', 'Enter')
    await expect(unsaved(page)).toHaveText('1 change not saved')
    await press(page, 'r', 'Backspace', 'Enter')
    await expect(unsaved(page)).toHaveText('No changes')
  })

  test('the keys of the view, and the review’s own keys rest', async ({ page, demo }) => {
    await openEdit(page, demo, JPG)
    await press(page, 'c')
    await expect(page.locator('[data-part="edit-showing"]')).toHaveText('Showing what is clipped')
    await press(page, '\\')
    await expect(page.locator('[data-part="edit-showing"]')).toHaveText('Showing the original')
    await press(page, '\\', 't', 'l', 'j', 'Shift+L')
    await expect(unsaved(page)).toHaveText('2 changes not saved')
    await press(page, 'Backspace')
    await expect(unsaved(page)).toHaveText('1 change not saved')
    await press(page, 'Shift+R')
    await expect(unsaved(page)).toHaveText('No changes')
    await expect(toast(page).getByRole('button', { name: 'Undo' })).toBeVisible()
    await press(page, 'z')
    await expect(unsaved(page)).toHaveText('1 change not saved')

    // None of these keeps, rates, opens or goes anywhere.
    await press(page, 'u', 'x', '3', 'e', 'g', 'Shift+A', 'Shift+J')
    await expect(page).toHaveURL(editUrl(demo, JPG))
    await expect(unsaved(page)).toHaveText('1 change not saved')

    await press(page, '?')
    await expect(page.getByRole('dialog')).toContainText('Cropping')
    await press(page, 'Escape')
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await press(page, 'Control+k')
    await expect(page.getByRole('option').first()).toContainText('Save edits')
    await page.keyboard.type('reset')
    await press(page, 'Enter')
    await expect(unsaved(page)).toHaveText('No changes')
  })

  test('a slider in focus goes from the keyboard, and a click gives the view its keys back', async ({
    page,
    demo,
  }) => {
    await openEdit(page, demo, JPG)
    await page.getByRole('tab', { name: 'Light' }).click()
    await expect(view(page)).toBeFocused()
    await slider(page, 'Shadows').focus()
    await press(page, 'Shift+ArrowLeft')
    await expect(slider(page, 'Shadows')).toHaveValue('-5')
    await press(page, 'ArrowDown')
    await expect(slider(page, 'Highlights')).toBeFocused()
    await press(page, 'ArrowLeft')
    await expect(slider(page, 'Highlights')).toHaveValue('-1')
    await expect(slider(page, 'Shadows')).toHaveValue('-5')
  })

  test('a saved edit is on the sheet, the photo page and the large view as the server drew it', async ({
    page,
    freshDemo,
    prepare,
  }) => {
    prepare(freshDemo)
    await openSheet(page, freshDemo)
    const small = tile(page, PAIR).locator('img')
    await expect.poll(() => spread(page, small)).toBeGreaterThan(10)
    await tile(page, PAIR).click()
    await press(page, 'Shift+E')
    await rawReady(page)
    await press(page, 'ArrowDown', 'ArrowDown', 'ArrowDown', 'Enter')
    await expect(page).toHaveURL(sheetUrl(freshDemo))
    /** "Soft mono" has no colour, so a picture tells whether it has the edit. */
    const showsEdit = async (picture: Locator): Promise<void> => {
      await expect(picture).toHaveAttribute('src', /edit=/, { timeout: 15_000 })
      await expect.poll(() => spread(page, picture)).toBeLessThan(2)
    }
    await showsEdit(small)
    await press(page, 'e')
    await showsEdit(page.locator('[data-part="large-photo"] img'))
    await press(page, 'Escape', 'Enter')
    await showsEdit(page.locator('[data-part="detail-photo"] img'))
  })

  test('a saved preset that is gone is said on the tile, in a search and in the large view', async ({
    page,
    freshDemo,
    prepare,
  }) => {
    prepare(freshDemo)
    await openSheet(page, freshDemo)
    await tile(page, PAIR).click()
    await press(page, 'Shift+E')
    await rawReady(page)
    await press(page, 'ArrowDown', 'Enter')
    await expect(page).toHaveURL(sheetUrl(freshDemo))
    const check = join(freshDemo.root, '10_cull', 'preset-check')
    await rename(check, `${check}-gone`)
    await page.reload()
    const why =
      /DEMO0001 is shown without its edit: its preset .* doesn't fit this photo any more\./
    await expect(tile(page, PAIR)).toHaveAttribute('aria-label', why)
    const tag = tile(page, PAIR).locator('[data-tag="edited"]')
    await expect(tag).toHaveText('Edit not shown')
    // While a picture has no address yet, the browser would draw a white frame in its place.
    await expect(tile(page, PAIR).locator('img')).toHaveAttribute('src', /preview/)
    const waiting = await tile(page, PAIR)
      .locator('img')
      .evaluate((it: HTMLImageElement) => {
        const copy = it.cloneNode() as HTMLImageElement
        copy.removeAttribute('src')
        it.after(copy)
        const seen = [it, copy].map((each) => getComputedStyle(each).visibility)
        copy.remove()
        return seen
      })
    expect(waiting).toEqual(['visible', 'hidden'])
    // On the narrowest tiles both tags stay on the photo, one above the other.
    for (const width of [1000, 320, 1280]) {
      await page.setViewportSize({ width, height: 800 })
      const photo = (await tile(page, PAIR).locator('img').boundingBox())!
      const edit = (await tag.boundingBox())!
      const formats = (await tile(page, PAIR).getByText('RAW+JPG').boundingBox())!
      expect(edit.x + edit.width, `${width}`).toBeLessThanOrEqual(photo.x + photo.width)
      expect(formats.y + formats.height, `${width}`).toBeLessThanOrEqual(photo.y + photo.height)
      const apart = edit.y + edit.height <= formats.y || formats.x + formats.width <= edit.x
      expect(apart, `${width}`).toBe(true)
    }
    // A preview that fails keeps its button free, on the narrowest tiles of a computer too.
    const failing = '**/api/shots/*/preview?size=thumb*'
    await page.route(failing, (route) => route.abort())
    await page.setViewportSize({ width: 1000, height: 800 })
    await page.reload()
    const retry = tile(page, PAIR).getByRole('button', { name: 'Retry preview' })
    await expect(retry).toBeVisible()
    await page.unroute(failing)
    await retry.click()
    await expect(tile(page, PAIR).locator('img')).toBeVisible()
    await expect(tag).toHaveText('Edit not shown')
    await page.setViewportSize({ width: 1280, height: 800 })
    await press(page, '/')
    await page.keyboard.type('DEMO0001')
    const row = page.locator('#search-panel').getByRole('option').first()
    await expect(row).toContainText(' · Edit not shown')
    await press(page, 'Escape')
    await tile(page, PAIR).click()
    await press(page, 'e')
    const bar = page.locator('[data-part="large-bar"]')
    await expect(bar).toContainText(why)
    await expect(bar).toContainText('Choose another preset')
    await expect(bar.locator('[data-part="edited"]')).toHaveText('Edit not shown')
    expect(await violations(page)).toEqual([])
    await page.setViewportSize({ width: 375, height: 812 })
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375)
    await expect(bar).toContainText(why)
    await press(page, 'Escape', 'Enter')
    await expect(page.locator('[data-part="edit-problem"]')).toContainText(why)
  })

  test('a save that fails after Esc says so on another photo, and leads back to its edits', async ({
    page,
    freshDemo,
  }) => {
    await openSheet(page, freshDemo)
    const answer = await holdSave(page, JPG, { status: 500, code: 'operation_failed' })
    await tile(page, JPG).click()
    await press(page, 'Shift+E')
    await expect(view(page)).toHaveAttribute('data-drawn', 'ready')
    await press(page, 't', 'Shift+ArrowRight', 'Enter')
    await expect(page.locator('[data-act="save"]')).toHaveText('Saving…')
    await press(page, 'Escape')
    await expect(page).toHaveURL(sheetUrl(freshDemo))

    // The next photo has nothing to do with it.
    await tile(page, PAIR).click()
    await press(page, 'Shift+E')
    await expect(page).toHaveURL(editUrl(freshDemo, PAIR))
    await expect(page.locator('[data-act="save"]')).toContainText('Save edits')
    await press(page, 'r', 's', 'Shift+ArrowRight', 'Enter')
    await expect(unsaved(page)).toHaveText('1 change not saved')

    await answer()
    await expect(toast(page)).toContainText(
      'The edits on DEMO0009 weren’t saved. The disk is full.',
    )
    await expect(unsaved(page)).toHaveText('1 change not saved')
    await toast(page).getByRole('button', { name: 'Open edits' }).press('Enter')
    await expect(page).toHaveURL(editUrl(freshDemo, JPG))
    await expect(unsaved(page)).toHaveText('1 change not saved')
    await expect(slider(page, 'Exposure')).toHaveValue('5')
    await expect(panel(page)).toContainText('The edits on DEMO0009 weren’t saved.')
    // What the other photo had is offered back, as after any other way out.
    await expect(toast(page)).toContainText('Discarded 1 change on DEMO0001.')

    await view(page).focus()
    await press(page, 'Enter')
    await expect(page.locator('[data-tag="edited"]')).toHaveCount(1)
  })

  test('a save that ends in a login says so after it, and keeps the edits', async ({
    page,
    freshDemo,
  }) => {
    await openSheet(page, freshDemo)
    const answer = await holdSave(page, JPG)
    await tile(page, JPG).click()
    await press(page, 'Shift+E')
    await expect(view(page)).toHaveAttribute('data-drawn', 'ready')
    await press(page, 't', 'Shift+ArrowRight', 'Enter', 'Escape')
    await expect(page).toHaveURL(sheetUrl(freshDemo))
    await signOut(page.context())
    await answer()
    await expect(page).toHaveURL(/\/login\?next=/)
    await page.getByLabel('User name').fill(DEMO_LOGIN.username)
    await page.getByLabel('Password').fill(DEMO_LOGIN.password)
    await page.getByRole('button', { name: 'Log in' }).click()
    await expect(page).toHaveURL(sheetUrl(freshDemo))
    await expect(toast(page)).toContainText(
      'The edits on DEMO0009 weren’t saved. You were logged out.',
    )
    await toast(page).getByRole('button', { name: 'Open edits' }).click()
    await expect(unsaved(page)).toHaveText('1 change not saved')
  })

  test('an old save ends while its photo is open again: the view stays, with what is saved', async ({
    page,
    freshDemo,
  }) => {
    await openSheet(page, freshDemo)
    const answer = await holdSave(page, JPG)
    await tile(page, JPG).click()
    await press(page, 'Shift+E')
    await expect(view(page)).toHaveAttribute('data-drawn', 'ready')
    // From crop mode: Esc leaves the view then, and the crop is the save's.
    await press(page, 'r', 's', 'Shift+ArrowRight')
    await page.locator('[data-act="save"]').press('Enter')
    await press(page, 'Escape')
    await expect(page).toHaveURL(sheetUrl(freshDemo))
    await press(page, 'Shift+E')
    await expect(page).toHaveURL(editUrl(freshDemo, JPG))
    await expect(view(page)).toContainText('Loading')
    await answer()
    await expect(view(page)).toHaveAttribute('data-drawn', 'ready')
    await expect(unsaved(page)).toHaveText('No changes')
    await expect(panel(page)).toContainText('+0.5°')
    await expect(page).toHaveURL(editUrl(freshDemo, JPG))
  })

  test('the browser asks before the tab closes, while there are changes and only then', async ({
    page,
    demo,
  }) => {
    await openEdit(page, demo, JPG)
    const asked: string[] = []
    page.on('dialog', async (dialog) => {
      asked.push(dialog.type())
      await dialog.dismiss()
    })
    await press(page, 't', 'ArrowRight')
    await expect(unsaved(page)).toHaveText('1 change not saved')
    await page.close({ runBeforeUnload: true })
    await expect.poll(() => asked).toEqual(['beforeunload'])
    await press(page, 'z')
    await expect(unsaved(page)).toHaveText('No changes')
    const closed = page.waitForEvent('close')
    await page.close({ runBeforeUnload: true })
    await closed
    expect(asked).toHaveLength(1)
  })

  test('Reset edits from the palette in crop mode is undone there', async ({ page, demo }) => {
    await openEdit(page, demo, JPG)
    await press(page, 't', 'Shift+ArrowRight', 'r', 's', 'Shift+ArrowRight')
    const palette = async (row: string): Promise<void> => {
      await press(page, 'ControlOrMeta+k')
      await page.getByRole('option', { name: row }).click()
      await expect(page.locator('[data-part="palette"]')).toHaveCount(0)
    }
    await palette('Reset edits')
    await expect(unsaved(page)).toHaveText('No changes')
    await toast(page).getByRole('button', { name: 'Undo' }).press('Enter')
    await expect(unsaved(page)).toHaveText('2 changes not saved')
    await expect(page.getByRole('group', { name: /^Crop/ })).toBeVisible()

    await palette('Reset edits')
    await palette('Undo last change')
    await expect(unsaved(page)).toHaveText('2 changes not saved')
  })

  test('a server that is busy for a moment does not end the wait for the RAW file', async ({
    page,
    freshDemo,
    prepare,
  }) => {
    let busy = 0
    await page.route('**/api/shots/1/raw', (route) => {
      busy += 1
      if (busy !== 2) return route.continue()
      const error = { code: 'catalogue_busy', message: 'Busy.', hint: '' }
      return route.fulfill({ status: 503, json: { error } })
    })
    await openEdit(page, freshDemo, PAIR)
    await expect.poll(() => busy).toBeGreaterThan(2)
    await expect(panel(page)).toContainText('Preparing the RAW file')
    prepare(freshDemo)
    await rawReady(page)
  })

  test('a server error that stays is said with its reason, and the notice goes by itself', async ({
    page,
    freshDemo,
    prepare,
  }) => {
    prepare(freshDemo)
    let fails: 'error' | 'silent' | null = 'error'
    let asked = 0
    await page.route('**/api/shots/1/raw', (route) => {
      asked += 1
      if (fails === null) return route.continue()
      if (fails === 'silent') return route.abort()
      const error = { code: 'dataset_not_ready', message: 'The disk is gone.', hint: 'Mount it.' }
      return route.fulfill({ status: 503, json: { error } })
    })
    await openEdit(page, freshDemo, PAIR)
    const notice = panel(page).locator('[data-part="panel-notice"]')
    await expect(notice).toContainText('Preparing the RAW file')
    await expect(notice).toContainText('The RAW file couldn’t be prepared.')
    await expect(notice).toContainText('The disk is gone. Mount it.')
    expect(asked).toBe(3)
    await expect.poll(() => asked).toBeGreaterThan(3)
    await expect(notice).toContainText('The disk is gone. Mount it.')

    fails = 'silent'
    await expect(notice).toContainText('The server didn’t answer.')
    await notice.getByRole('button', { name: 'Retry RAW file' }).focus()
    fails = null
    await rawReady(page)
    await expect(notice).toHaveCount(0)
    await expect(view(page)).toBeFocused()
  })

  test('without a graphics card the camera’s JPG is on the stage, and the edits still save', async ({
    page,
    freshDemo,
  }) => {
    await page.addInitScript(() => {
      const real = HTMLCanvasElement.prototype.getContext
      HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, kind: string) {
        return kind === 'webgl2' ? null : Reflect.apply(real, this, [kind])
      } as typeof real
    })
    await openSheet(page, freshDemo)
    await tile(page, JPG).click()
    await press(page, 'Shift+E')
    await expect(panel(page)).toContainText('The edits on DEMO0009 can’t be shown.')
    const camera = page.getByRole('img', { name: 'DEMO0009' })
    await expect(camera).toBeVisible()
    expect(await spread(page, camera)).toBeGreaterThan(5)
    await expect(page.locator('[data-part="edit-showing"]')).toHaveText(
      'Showing the original, the camera’s JPG',
    )
    expect(await violations(page)).toEqual([])
    await press(page, 'r', 'a', 'a', 'Enter')
    await expect(camera).toBeVisible()
    await expect(unsaved(page)).toHaveText('1 change not saved')
    await press(page, 'Enter')
    await expect(toast(page)).toContainText('Saved the edits on DEMO0009.')
  })

  test('a photo that was turned is drawn as the server draws it, in crop mode too', async ({
    page,
    freshDemo,
    prepare,
  }) => {
    prepare(freshDemo)
    await signIn(page.context(), freshDemo)
    /** What the server shows of the photo after one more quarter. */
    const turned = async (id: number): Promise<string> => {
      const url = `${freshDemo.url}/api/shots/${id}/edit/turn`
      const answer = await page.request.post(url, { data: {} })
      expect(answer.status()).toBe(200)
      return (await answer.json()).edited_pictures.preview_url
    }
    const isAs = async (shown: Locator, picture: string): Promise<void> => {
      await expect
        .poll(
          async () => {
            // The server makes one picture at a time, and this one again once the RAW is ready. It
            // answers 503 for one that takes long.
            const there = await page.request.get(freshDemo.url + picture)
            if (!there.ok()) return `${there.status()}`
            const [right, ...wrong] = await offFrom(page, shown, picture)
            return right! < 6 && Math.min(...wrong) > 2 * right! ? 'the same' : 'another'
          },
          { timeout: 15_000 },
        )
        .toBe('the same')
    }

    const jpg = await turned(JPG)
    await openEdit(page, freshDemo, JPG)
    const lying = async (): Promise<number> => {
      const { width, height } = (await canvas(page).boundingBox())!
      return width / height
    }
    expect(await lying()).toBeLessThan(1)
    await isAs(canvas(page), jpg)
    await expect(unsaved(page)).toHaveText('No changes')
    await press(page, 'r')
    expect(await lying()).toBeLessThan(1)
    await isAs(canvas(page), jpg)
    // Its ratio lies as the turned photo does, and the way there and back is no change.
    await press(page, 'a', 'Backspace', 'Enter')
    await expect(unsaved(page)).toHaveText('No changes')

    await turned(PAIR)
    await turned(PAIR)
    const pair = await turned(PAIR)
    await openEdit(page, freshDemo, PAIR)
    await rawReady(page)
    await isAs(canvas(page), pair)
    // "No preset" is the camera's own small picture, which the browser turns.
    await isAs(page.locator('[data-preset=""] [data-part="preset-photo"]'), pair)
  })

  test('the original keeps its proportions when they are not the RAW file’s', async ({
    page,
    freshDemo,
    prepare,
  }) => {
    prepare(freshDemo, 'unplaced')
    await openSheet(page, freshDemo)
    // A camera set to 16:9 cuts its JPG out of the middle of what the RAW file has.
    const wide = await page.evaluate(async () => {
      const whole = await createImageBitmap(await (await fetch('/api/shots/1/preview')).blob())
      const height = Math.round((whole.width * 9) / 16)
      const cut = new OffscreenCanvas(whole.width, height)
      cut.getContext('2d')!.drawImage(whole, 0, (height - whole.height) / 2)
      const bytes = new Uint8Array(await (await cut.convertToBlob()).arrayBuffer())
      return btoa(Array.from(bytes, (byte) => String.fromCharCode(byte)).join(''))
    })
    await page.route('**/api/shots/1/preview*', (route) =>
      route.fulfill({ contentType: 'image/png', body: Buffer.from(wide, 'base64') }),
    )
    await tile(page, PAIR).click()
    await press(page, 'Shift+E')
    await rawReady(page)
    await press(page, 'ArrowDown')
    await expect(panel(page)).toContainText('Check the crop')
    await expect(panel(page)).toContainText('DEMO0001.DNG')
    await press(page, '\\')
    const camera = page.locator('[data-part="camera-picture"]')
    await expect(camera).toBeVisible()
    await expect
      .poll(async () => {
        const { width, height } = (await camera.boundingBox())!
        return width / height
      })
      .toBeCloseTo(16 / 9, 1)
    // Nothing of the RAW file shows above and below it.
    await expect(canvas(page)).toBeHidden()
    await press(page, '\\')
    await expect(camera).toHaveCount(0)
    await expect(canvas(page)).toBeVisible()
  })

  test('a RAW file that fails says so, crops all the same and is asked for again', async ({
    page,
    freshDemo,
  }) => {
    await page.clock.install()
    await openEdit(page, freshDemo, PAIR)
    const notice = panel(page).locator('[data-part="panel-notice"]')
    await expect(notice).toContainText('Preparing the RAW file')
    await expect(page.getByRole('radio', { name: 'Soft mono' })).toBeDisabled()
    await imageRoll(freshDemo.root, ['demo-raws', 'failed'])
    await expect(notice).toContainText('The RAW file couldn’t be prepared.')
    // The wait is over: nothing asks the server any more.
    let asked = 0
    page.on('request', (request) => (asked += request.url().endsWith('/raw') ? 1 : 0))
    await page.clock.runFor(10_000)
    expect(asked).toBe(0)

    await notice.getByRole('button', { name: 'Retry RAW file' }).press('Enter')
    await expect(notice).toContainText('Preparing the RAW file')
    await imageRoll(freshDemo.root, ['demo-raws', 'ready'])
    await rawReady(page)
    await expect(notice).toHaveCount(0)
    await expect(page.locator('[data-part="heard"]')).toHaveText('The RAW file is ready.')
  })

  test('a LUT that does not come says so, and Try again asks the server what holds now', async ({
    page,
    freshDemo,
    prepare,
  }) => {
    prepare(freshDemo)
    let gone = true
    let asked = 0
    page.on('request', (request) => (asked += request.url().endsWith('/raw') ? 1 : 0))
    await page.route(/\/lut/, (route) =>
      gone
        ? route.fulfill({
            status: 404,
            json: { error: { code: 'no_lut', message: 'The LUT is gone.', hint: '' } },
          })
        : route.continue(),
    )
    await openEdit(page, freshDemo, PAIR)
    await rawReady(page)
    await press(page, 'ArrowDown')
    const notice = panel(page).locator('[data-part="panel-notice"]')
    await expect(notice).toContainText('The edits on DEMO0001 can’t be shown.')
    gone = false
    const before = asked
    await notice.getByRole('button', { name: 'Try again' }).press('Enter')
    await expect(notice).toHaveCount(0)
    await expect(view(page)).toHaveAttribute('data-drawn', 'ready')
    expect(asked).toBe(before + 1)
  })

  test('two files that can’t be lined up ask to check the crop', async ({
    page,
    freshDemo,
    prepare,
  }) => {
    prepare(freshDemo, 'unplaced')
    await openEdit(page, freshDemo, PAIR)
    await rawReady(page)
    await expect(panel(page)).not.toContainText('Check the crop')
    await press(page, 'ArrowDown')
    await expect(panel(page)).toContainText('Check the crop')
    await press(page, 'r')
    await expect(panel(page)).toContainText('Check the crop')
  })

  test('a RAW file alone, a JPG alone and a video each say what they can', async ({
    page,
    freshDemo,
    prepare,
  }) => {
    prepare(freshDemo)
    await signIn(page.context(), freshDemo)
    await page.goto(editUrl(freshDemo, RAW))
    await rawReady(page)
    await expect(view(page)).toHaveAttribute('data-drawn', 'ready')
    await expect(panel(page)).toContainText('DEMO0008.DNG')

    await page.goto(editUrl(freshDemo, JPG))
    await expect(panel(page)).toContainText('Presets need a RAW file')

    await page.goto(editUrl(freshDemo, VIDEO))
    await expect(page).toHaveURL(`${sheetUrl(freshDemo)}/shots/${VIDEO}`)
    await expect(toast(page)).toContainText('Videos aren’t edited.')
    await expect(page.getByRole('button', { name: /Edit shot/ })).toHaveCount(0)
    await press(page, 'Shift+E')
    await expect(page).toHaveURL(`${sheetUrl(freshDemo)}/shots/${VIDEO}`)
  })

  test('a roll past review has no way in', async ({ page, freshDemo }) => {
    await decide(freshDemo, [PAIR], 'keep')
    await approve(freshDemo)
    await openSheet(page, freshDemo)
    await tile(page, PAIR).click()
    await press(page, 'Shift+E')
    await expect(page).toHaveURL(sheetUrl(freshDemo))
    await page.goto(editUrl(freshDemo, PAIR))
    await expect(page).toHaveURL(`${sheetUrl(freshDemo)}/shots/${PAIR}`)
  })

  for (const theme of ['light', 'dark'] as const) {
    test(`axe finds nothing on any part, ${theme}`, async ({ page, freshDemo, prepare }) => {
      await openEdit(page, freshDemo, PAIR)
      await setTheme(page, theme)
      const found: string[] = []
      const check = async (where: string) => {
        await settled(page)
        found.push(...(await violations(page)).map((each) => `${where}: ${each}`))
      }
      await check('preparing')
      prepare(freshDemo)
      await rawReady(page)
      await press(page, 'ArrowDown')
      await check('preset')
      await press(page, 't')
      await check('light')
      await press(page, 't')
      await check('curve')
      await press(page, 'r')
      await check('crop')
      expect(found).toEqual([])
    })
  }
})

test.describe('on a phone', () => {
  test.use({ viewport: { width: 375, height: 812 }, hasTouch: true })

  /** Nothing is wider than the screen, and nothing but the panel scrolls. */
  const overflow = (page: Page): Promise<string[]> =>
    page.evaluate(() =>
      [
        ...document.querySelectorAll<HTMLElement>(
          '[data-part="edit-view"], [data-part="edit-view"] *',
        ),
      ]
        .filter((each) => {
          // The row of presets scrolls sideways by itself, and the drawing is cut by its box.
          if (each.closest('.sr-only, [data-part="edit-photo"]')) return false
          if (each.parentElement?.closest('[data-part="presets"]')) return false
          const { left, right, width } = each.getBoundingClientRect()
          return width > 0 && (left < -1 || right > innerWidth + 1)
        })
        .map((each) => `${each.tagName} ${each.dataset.part ?? each.className}`),
    )

  test('by touch: a preset, a slider and a crop are saved', async ({
    page,
    freshDemo,
    prepare,
  }) => {
    prepare(freshDemo)
    await openSheet(page, freshDemo)
    await tile(page, PAIR).tap()
    await page.getByRole('button', { name: 'Edit shot' }).tap()
    await rawReady(page)
    const tab = (name: string) => page.getByRole('tab', { name, exact: true })
    await expect(page.locator('footer')).toBeHidden()

    await page.getByRole('radio', { name: 'Clean sky' }).tap()
    await expect(unsaved(page)).toHaveText('1 change not saved')
    for (const name of ['Preset', 'Light', 'Curve', 'Clipping', 'Crop']) {
      await tab(name).tap()
      await settled(page)
      expect(await overflow(page), name).toEqual([])
      const size = (await tab(name).boundingBox())!
      expect(Math.round(size.height)).toBe(36)
      const photo = (await page.locator('[data-part="edit-stage"]').boundingBox())!
      expect(photo.height, name).toBeGreaterThanOrEqual(200)
    }
    // The Crop tab is crop mode, and another tab applies it.
    await expect(page.getByRole('button', { name: 'Apply crop' })).toHaveCount(0)
    await page.getByRole('radio', { name: '1:1' }).tap()
    await tab('Light').tap()
    await expect(unsaved(page)).toHaveText('2 changes not saved')
    await slider(page, 'Exposure').fill('5')
    await page.getByRole('button', { name: 'Save edits' }).tap()
    await expect(page).toHaveURL(sheetUrl(freshDemo))
    await expect(tile(page, PAIR).locator('[data-tag="edited"]')).toBeVisible()
  })

  test('Cancel in the Crop tab leaves the view, and Undo brings the crop back', async ({
    page,
    demo,
  }) => {
    await openSheet(page, demo)
    await openEdit(page, demo, JPG)
    await page.getByRole('tab', { name: 'Crop', exact: true }).tap()
    await page.getByRole('radio', { name: '1:1' }).tap()
    await page.getByRole('button', { name: 'Cancel' }).tap()
    await expect(page).toHaveURL(sheetUrl(demo))
    await toast(page).getByRole('button', { name: 'Undo' }).tap()
    await expect(unsaved(page)).toHaveText('1 change not saved')
  })

  test('a drawing that fails stays failed, though its notice makes the stage smaller', async ({
    page,
    freshDemo,
    prepare,
  }) => {
    prepare(freshDemo)
    let asked = 0
    await page.route(/\/lut/, (route) => {
      asked += 1
      const error = { code: 'no_lut', message: 'The LUT is gone.', hint: '' }
      return route.fulfill({ status: 404, json: { error } })
    })
    await openEdit(page, freshDemo, PAIR)
    await rawReady(page)
    await page.getByRole('radio', { name: 'Soft mono' }).tap()
    await expect(panel(page)).toContainText('The edits on DEMO0001 can’t be shown.')
    // The view's own answer to the failure is on the page after a few frames.
    for (let frame = 0; frame < 20; frame += 1) await painted(page)
    const before = asked
    for (let frame = 0; frame < 20; frame += 1) await painted(page)
    expect(asked).toBe(before)
    await expect(panel(page)).toContainText('The edits on DEMO0001 can’t be shown.')
    const camera = (await page.locator('[data-part="camera-picture"]').boundingBox())!
    const stage = (await page.locator('[data-part="edit-stage"]').boundingBox())!
    expect(camera.y + camera.height).toBeLessThanOrEqual(stage.y + stage.height)
  })

  test('Reset in the Crop tab is undone by touch', async ({ page, demo }) => {
    await openEdit(page, demo, JPG)
    await page.getByRole('tab', { name: 'Crop', exact: true }).tap()
    await page.getByRole('radio', { name: '1:1' }).tap()
    await page.locator('[data-act="reset"]').tap()
    await expect(unsaved(page)).toHaveText('No changes')
    await toast(page).getByRole('button', { name: 'Undo' }).tap()
    await expect(unsaved(page)).toHaveText('1 change not saved')
    await expect(page.getByRole('radio', { name: '1:1' })).toBeChecked()
  })

  test('a mouse on a tab gives the view its keys back, though the tabs move under it', async ({
    page,
    demo,
  }) => {
    await openEdit(page, demo, JPG)
    await page.getByRole('tab', { name: 'Light', exact: true }).click()
    await expect(view(page)).toBeFocused()
    await press(page, 'ArrowRight')
    await expect(slider(page, 'Exposure')).toHaveValue('1')
  })

  for (const theme of ['light', 'dark'] as const) {
    test(`axe finds nothing on any tab, ${theme}`, async ({ page, demo }) => {
      await openEdit(page, demo, JPG)
      await setTheme(page, theme)
      const found: string[] = []
      for (const name of ['Preset', 'Light', 'Curve', 'Clipping', 'Crop']) {
        await page.getByRole('tab', { name, exact: true }).tap()
        await settled(page)
        found.push(...(await violations(page)).map((each) => `${name}: ${each}`))
      }
      expect(found).toEqual([])
    })
  }
})
