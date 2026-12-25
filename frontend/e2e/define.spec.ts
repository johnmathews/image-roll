// The view that defines a preset (mockups 261225-preset-sliders, B, and 261225-tone-curve, 1B;
// ADR-0039, ADR-0041, ADR-0042), on the demo's made-up preset check and its real catalogue: the
// sliders, the curve and the black and white points move the pictures, stay when they are saved,
// and come back by Undo when they were not. What saves uses a server of its own.
import type { Locator, Page } from '@playwright/test'

import { violations } from './support/axe.ts'
import type { Demo } from './support/demo.ts'
import { answerFifteen } from './support/fifteen.ts'
import { expect, openSheet, settled, showing, signOut, test } from './support/fixtures.ts'

const pairs = (page: Page) => page.locator('[data-part="pair"]')
const pane = (page: Page, kind: 'ours' | 'lightroom') =>
  page.locator('[data-part="pane"]', { has: page.locator(`[data-version="${kind}"]`) })
const slider = (page: Page, name: string) => page.getByRole('slider', { name })
const said = (page: Page) => page.locator('[data-part="sliders-said"]')
const title = (page: Page) => page.locator('[data-part="define-title"]')
const toast = (page: Page) => page.locator('[data-part="toast"]')
const tab = (page: Page, name: string) => page.getByRole('tab', { name })
const point = (page: Page, at: number) => page.locator(`[data-point="${at}"]`)
const graph = (page: Page) => page.locator('[data-part="curve-graph"]')
const hold = (page: Page) => page.getByRole('button', { name: 'Hold to see without' })

/** Every picture in view is drawn. One far below comes only when somebody scrolls to it. */
async function drawn(page: Page): Promise<void> {
  await page.waitForFunction(() => {
    const seen = [...document.querySelectorAll<HTMLImageElement>('[data-part^="pa"] img')].filter(
      (each) => each.getBoundingClientRect().top < window.innerHeight,
    )
    return seen.length > 0 && seen.every((each) => each.complete && each.naturalWidth > 0)
  })
  await settled(page)
}

/** Opens Warm evening from the Presets page, by its button's key. */
async function openDefine(page: Page, demo: Demo): Promise<void> {
  await page.goto(`${demo.url}/presets`)
  await page.locator('[data-part="preset"]', { hasText: 'Warm evening' }).click()
  await page.keyboard.press('a')
  await expect(page).toHaveURL(/\/presets\/[0-9a-f]{16}\/define$/)
  await expect(pairs(page)).toHaveCount(6)
  await drawn(page)
}

/** Moves a slider by the keyboard: a browser goes a tenth of the range, 20, at a time. */
async function moveBy(page: Page, name: string, times: number): Promise<void> {
  await slider(page, name).focus()
  for (let i = 0; i < Math.abs(times); i += 1) {
    await page.keyboard.press(times > 0 ? 'PageUp' : 'PageDown')
  }
}

/** How light a picture is on screen, from 0 to 255, as the browser paints it. */
async function lightness(page: Page, picture: Locator): Promise<number> {
  const shot = await picture.screenshot()
  return page.evaluate(
    async (data) => {
      const bitmap = await createImageBitmap(await (await fetch(data)).blob())
      const canvas = new OffscreenCanvas(bitmap.width, bitmap.height)
      const context = canvas.getContext('2d')!
      context.drawImage(bitmap, 0, 0)
      const dots = context.getImageData(0, 0, bitmap.width, bitmap.height).data
      let sum = 0
      for (let i = 0; i < dots.length; i += 4) sum += dots[i]! + dots[i + 1]! + dots[i + 2]!
      return sum / ((dots.length / 4) * 3)
    },
    `data:image/png;base64,${shot.toString('base64')}`,
  )
}

test.describe('at 1280px', () => {
  test.use({ viewport: { width: 1280, height: 900 } })

  test('the sliders move image-roll’s pictures alone, and stay after a save and a reload', async ({
    page,
    freshDemo,
  }) => {
    await openDefine(page, freshDemo)
    await expect(page).toHaveTitle('Define preset · image-roll')
    await expect(title(page)).toBeFocused()
    await expect(page.getByRole('link', { name: 'Presets', exact: true })).toHaveAttribute(
      'aria-current',
      'page',
    )
    const [lightroom, ours] = await pairs(page).nth(3).locator('[data-part="pair-picture"]').all()
    const before = [await lightness(page, lightroom!), await lightness(page, ours!)]

    await moveBy(page, 'Shadows', 5)
    await expect(slider(page, 'Shadows')).toHaveAttribute('aria-valuetext', '+100, was 0')
    await expect(said(page)).toHaveText('Not saved yet.')
    // The forest is dark: lighter shadows show in the paint, and only below.
    const lifted = await lightness(page, ours!)
    expect(lifted).toBeGreaterThan(before[1]! + 5)
    expect(Math.abs((await lightness(page, lightroom!)) - before[0]!)).toBeLessThan(0.5)

    // Held, the preset is as the check compared it. The space bar and the pointer do the same.
    await hold(page).focus()
    await page.keyboard.down('Space')
    await expect(hold(page)).toHaveAttribute('aria-pressed', 'true')
    expect(Math.abs((await lightness(page, ours!)) - before[1]!)).toBeLessThan(0.5)
    await page.keyboard.up('Space')
    await expect(hold(page)).toHaveAttribute('aria-pressed', 'false')
    expect(Math.abs((await lightness(page, ours!)) - lifted)).toBeLessThan(0.5)
    const at = (await hold(page).boundingBox())!
    await page.mouse.move(at.x + 20, at.y + 10)
    await page.mouse.down()
    await expect(hold(page)).toHaveAttribute('aria-pressed', 'true')
    // Let go somewhere else: it ends all the same.
    await page.mouse.move(400, 400)
    await page.mouse.up()
    await expect(hold(page)).toHaveAttribute('aria-pressed', 'false')

    await page.getByRole('button', { name: 'Save changes' }).click()
    await expect(said(page)).toHaveText('Saved for every photo with Warm evening.')
    await expect(title(page)).toBeFocused()
    await expect(title(page)).toContainText('adjusted')

    await page.reload()
    await expect(slider(page, 'Shadows')).toHaveValue('100')
    await expect(said(page)).toHaveText('Saved.')

    await page.keyboard.press('Escape')
    await expect(page).toHaveURL(`${freshDemo.url}/presets`)
    await expect(toast(page)).toHaveCount(0)
    await expect(page.locator('[data-part="of-preset"]')).toHaveText(/Warm evening .*adjusted/)
    await expect(page.locator('[data-part="adjusted"] li')).toHaveText([
      'Shadows +100',
      'Midtone contrast 0',
      'Highlights 0',
    ])
    await expect(page.locator('[data-version="ours"]')).toHaveCSS('filter', /#tone-100-0-0/)
  })

  test('unsaved sliders go back with a toast, and Z returns to them and their photo', async ({
    page,
    demo,
  }) => {
    await openDefine(page, demo)
    await moveBy(page, 'Highlights', -2)
    await pairs(page).nth(2).click()
    await expect(page).toHaveURL(/\?photo=3$/)
    await page.keyboard.press('Escape')
    await expect(toast(page)).toContainText('Left Warm evening’s changes unsaved.')
    await expect(page.locator('[data-part="photo-title"]')).toHaveText(
      showing('Warm evening', 'DSCF4120'),
    )
    await expect(page.locator('[data-version="ours"]')).toHaveCSS('filter', 'none')
    // It hangs above the bar and covers no key of it.
    const hangs = (await toast(page).boundingBox())!
    const bar = (await page.locator('footer').boundingBox())!
    expect(hangs.y + hangs.height).toBeLessThanOrEqual(bar.y)

    await page.keyboard.press('z')
    await expect(page).toHaveURL(/\?photo=3$/)
    await expect(slider(page, 'Highlights')).toHaveValue('-40')
    await expect(slider(page, 'Shadows')).toBeFocused()
    await expect(toast(page)).toHaveCount(0)
  })

  test('the toast shows on a roll too, and Undo there returns to the sliders', async ({
    page,
    demo,
  }) => {
    await openSheet(page, demo)
    await openDefine(page, demo)
    await moveBy(page, 'Shadows', 1)
    await page.keyboard.press('g')
    await page.keyboard.press('c')
    await expect(page.locator('[data-shot-id]').first()).toBeVisible()
    await toast(page).getByRole('button', { name: 'Undo' }).click()
    await expect(slider(page, 'Shadows')).toHaveValue('20')
  })

  test('a reload keeps unsaved sliders, and a second tab’s save reaches the first', async ({
    page,
    context,
    freshDemo,
  }) => {
    await openDefine(page, freshDemo)
    await moveBy(page, 'Shadows', 2)
    await page.reload()
    await expect(slider(page, 'Shadows')).toHaveValue('40')
    await expect(said(page)).toHaveText('Not saved yet.')

    const other = await context.newPage()
    await other.goto(page.url())
    // The tab's own storage: the other one starts at what is saved.
    await expect(slider(other, 'Shadows')).toHaveValue('0')
    await slider(page, 'Shadows').fill('30')
    await page.getByRole('button', { name: 'Save changes' }).click()
    await expect(said(page)).toHaveText('Saved for every photo with Warm evening.')
    await other.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
    await expect(slider(other, 'Shadows')).toHaveValue('30')
    await expect(said(other)).toHaveText('Saved.')
    await expect(other.getByRole('button', { name: 'Save changes' })).toBeDisabled()
    await other.close()

    await moveBy(page, 'Highlights', 1)
    await page.getByRole('button', { name: 'Log out' }).click()
    await expect(page).toHaveURL(/\/login$/)
    const kept = await page.evaluate(() => Object.keys(sessionStorage))
    expect(kept.filter((key) => key.startsWith('image-roll-look'))).toEqual([])
  })

  test('one photo opens as two pictures, and Back closes it', async ({ page, demo }) => {
    await openDefine(page, demo)
    await moveBy(page, 'Midtone contrast', 2)
    await pairs(page).nth(1).focus()
    await page.keyboard.press('Enter')
    await drawn(page)
    await expect(page.locator('[data-part="open-title"]')).toBeFocused()
    const left = (await pane(page, 'lightroom').boundingBox())!
    const right = (await pane(page, 'ours').boundingBox())!
    expect(right.x).toBeCloseTo(left.x + left.width + 8, 0)
    expect([right.y, right.width, right.height]).toEqual([left.y, left.width, left.height])
    await expect(page.locator('[data-version="ours"]')).toHaveCSS('filter', /#tone-0-40-0/)
    await expect(page.locator('[data-version="lightroom"]')).toHaveCSS('filter', 'none')

    // A drag on one picture moves both.
    await page.keyboard.press('+')
    await page.mouse.move(left.x + 200, left.y + 200)
    await page.mouse.down()
    await page.mouse.move(left.x + 120, left.y + 160)
    await page.mouse.up()
    const moved = await page
      .locator('[data-version]')
      .evaluateAll((all) => all.map((each) => getComputedStyle(each.parentElement!).transform))
    expect(moved[0]).toMatch(/^matrix\(2, 0, 0, 2, -8\d.*, -4\d/)
    expect(moved[1]).toBe(moved[0])
    await page.keyboard.press('0')

    // One picture, larger, that F and a press switch.
    await page.keyboard.press('s')
    const one = (await pane(page, 'ours').boundingBox())!
    expect(one.width).toBeGreaterThan(right.width + 200)
    await expect(page.locator('[data-version="lightroom"]')).toBeHidden()
    await page.mouse.click(one.x + 100, one.y + 100)
    await expect(page.locator('[data-version="lightroom"]')).toBeVisible()
    await page.keyboard.press('s')

    await page.keyboard.press('l')
    await expect(page).toHaveURL(/\?photo=3$/)
    await expect(slider(page, 'Midtone contrast')).toHaveValue('40')
    await page.goBack()
    await expect(pairs(page)).toHaveCount(6)
    await expect(pairs(page).nth(2)).toBeFocused()
    await expect(slider(page, 'Midtone contrast')).toHaveValue('40')
    await page.goBack()
    await expect(page).toHaveURL(`${demo.url}/presets`)
  })

  test('the panel stays in sight while the photos scroll', async ({ page, demo }) => {
    await answerFifteen(page)
    await page.goto(`${demo.url}/presets/made-up-5/define`)
    await expect(pairs(page)).toHaveCount(15)
    await pairs(page).nth(14).focus()
    await expect(pairs(page).nth(14)).toBeInViewport({ ratio: 1 })
    await expect(page.getByRole('button', { name: 'Save changes' })).toBeInViewport({ ratio: 1 })
    expect(new URL(page.url()).pathname).toBe('/presets/made-up-5/define')
  })

  test('a session that ends keeps the sliders for the login that follows', async ({
    page,
    freshDemo,
  }) => {
    await openDefine(page, freshDemo)
    await moveBy(page, 'Shadows', 2)
    await signOut(page.context())
    await page.getByRole('button', { name: 'Save changes' }).click()
    await expect(page).toHaveURL(/\/login\?next=/)
    await page.getByLabel('User name').fill('demo')
    await page.getByLabel('Password').fill('demo-password')
    await page.getByRole('button', { name: 'Log in' }).click()
    await expect(slider(page, 'Shadows')).toHaveValue('40')
    await expect(said(page)).toHaveText('Not saved yet.')
    await page.getByRole('button', { name: 'Save changes' }).click()
    await expect(said(page)).toHaveText('Saved for every photo with Warm evening.')
  })

  test('a save refused by a session’s end, after leaving, is offered after the login', async ({
    page,
    freshDemo,
  }) => {
    await openDefine(page, freshDemo)
    let answer!: () => void
    const answered = new Promise<void>((done) => (answer = done))
    await page.route('**/api/presets/*/look', async (route) => {
      await answered
      await route.fulfill({
        status: 401,
        json: { error: { code: 'login_required', message: 'Log in first.', hint: 'Log in.' } },
      })
    })
    await moveBy(page, 'Shadows', 2)
    await page.getByRole('button', { name: 'Save changes' }).click()
    await page.keyboard.press('Escape')
    await expect(page).toHaveURL(`${freshDemo.url}/presets`)
    await expect(toast(page)).toHaveCount(0)
    await signOut(page.context())
    answer()
    await expect(page).toHaveURL(/\/login\?next=/)
    await page.getByLabel('User name').fill('demo')
    await page.getByLabel('Password').fill('demo-password')
    await page.getByRole('button', { name: 'Log in' }).click()
    await expect(toast(page)).toContainText('Left Warm evening’s changes unsaved.')
    await toast(page).getByRole('button', { name: 'Undo' }).click()
    await expect(slider(page, 'Shadows')).toHaveValue('40')
  })

  test('a save that the server turns down keeps the sliders and says why', async ({
    page,
    freshDemo,
  }) => {
    // A real server refuses only what the app never sends: the refusal is made here.
    await openDefine(page, freshDemo)
    await page.route('**/api/presets/*/look', (route) =>
      route.fulfill({
        status: 503,
        json: { error: { code: 'catalogue_busy', message: 'It is busy.', hint: 'Try again.' } },
      }),
    )
    await moveBy(page, 'Shadows', 2)
    await page.getByRole('button', { name: 'Save changes' }).click()
    await expect(page.locator('[data-part="sliders"] [data-part="error"]')).toContainText(
      'The changes weren’t saved.',
    )
    await expect(slider(page, 'Shadows')).toHaveValue('40')
    await expect(page.getByRole('button', { name: 'Save changes' })).toBeEnabled()
  })

  test('a point pressed onto the curve moves the pictures, and stays after a save and a reload', async ({
    page,
    freshDemo,
  }) => {
    await openDefine(page, freshDemo)
    const [lightroom, ours] = await pairs(page).nth(3).locator('[data-part="pair-picture"]').all()
    const before = [await lightness(page, lightroom!), await lightness(page, ours!)]
    await slider(page, 'Highlights').fill('-10')
    await tab(page, 'Curve').click()
    await expect(page.locator('[data-part="leaves-out"]')).toHaveText(
      'The line leaves out the sliders: Highlights −10.',
    )
    // The histogram is read from the pictures of all six photos.
    await expect(page.locator('[data-part="tones-before"]')).toHaveAttribute('d', /L/)
    await expect(page.locator('[data-part="tones-of"]')).toHaveText('all 6 photos')

    // The same press adds the point and drags it, up by a quarter of the graph.
    const box = (await graph(page).boundingBox())!
    const at = { x: box.x + box.width / 4, y: box.y + box.height * 0.6 }
    await page.mouse.move(at.x, at.y)
    await page.mouse.down()
    await expect(point(page, 1)).toBeFocused()
    await page.mouse.move(at.x, at.y - box.height / 4, { steps: 5 })
    await page.mouse.up()
    await expect(point(page, 1)).toHaveAttribute('aria-valuetext', /^in 6[345], out 12[6-9]$/)
    const set = (await point(page, 1).getAttribute('aria-valuetext'))!
    const lifted = await lightness(page, ours!)
    expect(lifted).toBeGreaterThan(before[1]! + 20)
    expect(Math.abs((await lightness(page, lightroom!)) - before[0]!)).toBeLessThan(0.5)

    await page.getByRole('button', { name: 'Save changes' }).click()
    await expect(said(page)).toHaveText('Saved for every photo with Warm evening.')
    await page.reload()
    await tab(page, 'Curve').click()
    await expect(point(page, 1)).toHaveAttribute('aria-valuetext', set)
    await expect(said(page)).toHaveText('Saved.')
    await drawn(page)
    expect(Math.abs((await lightness(page, ours!)) - lifted)).toBeLessThan(0.5)

    await page.keyboard.press('Escape')
    const [toneIn, toneOut] = set.match(/\d+/g)!
    await expect(page.locator('[data-part="adjusted"] li')).toHaveText([
      'Shadows 0',
      'Midtone contrast 0',
      'Highlights −10',
      `Point 1 of 1, ${toneIn} to ${toneOut}`,
    ])
  })

  test('an unsaved curve goes back with a toast, and Undo returns to its tab', async ({
    page,
    demo,
  }) => {
    await openDefine(page, demo)
    await tab(page, 'Curve').click()
    await page.getByRole('button', { name: 'Add point' }).click()
    await expect(point(page, 1)).toBeFocused()
    await page.keyboard.press('Shift+ArrowUp')
    await page.keyboard.press('Escape')
    await expect(toast(page)).toContainText('Left Warm evening’s changes unsaved.')
    await expect(page.locator('[data-version="ours"]')).toHaveCSS('filter', 'none')
    await toast(page).getByRole('button', { name: 'Undo' }).click()
    await expect(tab(page, 'Curve')).toHaveAttribute('aria-selected', 'true')
    await expect(point(page, 1)).toHaveAttribute('aria-valuetext', 'in 128, out 138')
    await expect(point(page, 1)).toBeFocused()
  })

  test('Z takes back one change at a time, on both tabs', async ({ page, demo }) => {
    await openDefine(page, demo)
    await slider(page, 'Shadows').fill('20')
    await tab(page, 'Curve').click()
    await page.getByRole('button', { name: 'Add point' }).click()
    // A run of one key is one change, and a drag is one.
    for (let i = 0; i < 4; i += 1) await page.keyboard.press('ArrowUp')
    const at = (await point(page, 1).boundingBox())!
    await page.mouse.move(at.x + 6, at.y + 6)
    await page.mouse.down()
    await page.mouse.move(at.x + 30, at.y - 20, { steps: 6 })
    await page.mouse.up()
    await expect(point(page, 1)).not.toHaveAttribute('aria-valuetext', 'in 128, out 132')
    await page.keyboard.press('Backspace')
    await expect(point(page, 2)).toHaveCount(0)
    await expect(toast(page)).toContainText('Removed point 1 of 1.')
    // Clear of the panel, so it covers no button.
    const hangs = (await toast(page).boundingBox())!
    const panel = (await page.locator('[data-part="sliders"]').boundingBox())!
    expect(hangs.x + hangs.width).toBeLessThanOrEqual(panel.x)

    // The button of the toast goes with it, and the point that came back has the focus.
    await toast(page).getByRole('button', { name: 'Undo' }).click()
    await expect(point(page, 2)).toHaveCount(1)
    await expect(toast(page)).toHaveCount(0)
    await expect(point(page, 1)).toBeFocused()
    await page.keyboard.press('z')
    await expect(point(page, 1)).toHaveAttribute('aria-valuetext', 'in 128, out 132')
    // Also from a number field, for no number has a z.
    await page.getByRole('spinbutton', { name: 'Point 1 of 1, out' }).focus()
    await page.keyboard.press('z')
    await expect(point(page, 1)).toHaveAttribute('aria-valuetext', 'in 128, out 128')
    await page.keyboard.press('z')
    await expect(point(page, 2)).toHaveCount(0)
    await page.keyboard.press('z')
    await expect(said(page)).toHaveText('No change yet.')
    await tab(page, 'Sliders').click()
    await expect(slider(page, 'Shadows')).toHaveValue('0')
  })

  test('Z in the middle of a drag ends it, and no other point moves', async ({ page, demo }) => {
    await openDefine(page, demo)
    await tab(page, 'Curve').click()
    const box = (await graph(page).boundingBox())!
    await page.mouse.move(box.x + box.width / 2, box.y + box.height * 0.6)
    await page.mouse.down()
    await page.mouse.move(box.x + box.width / 2, box.y + box.height * 0.4, { steps: 3 })
    await expect(point(page, 2)).toHaveCount(1)
    await page.keyboard.press('z')
    await expect(point(page, 2)).toHaveCount(0)
    await page.mouse.move(box.x + box.width * 0.7, box.y + box.height * 0.8, { steps: 3 })
    await page.mouse.up()
    await expect(point(page, 1)).toHaveAttribute('aria-valuetext', '255')
    await expect(said(page)).toHaveText('No change yet.')
  })

  test('a curve saved in a second tab stays when the first saves its slider', async ({
    page,
    context,
    freshDemo,
  }) => {
    await openDefine(page, freshDemo)
    const other = await context.newPage()
    await other.goto(page.url())
    await slider(page, 'Shadows').fill('30')
    await tab(other, 'Curve').click()
    await other.getByRole('button', { name: 'Add point' }).click()
    await other.keyboard.press('Shift+ArrowUp')
    await other.getByRole('button', { name: 'Save changes' }).click()
    await expect(said(other)).toHaveText('Saved for every photo with Warm evening.')

    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
    await expect(page.locator('#tone-30-0-0-128_138')).toHaveCount(1)
    await page.getByRole('button', { name: 'Save changes' }).click()
    await expect(said(page)).toHaveText('Saved for every photo with Warm evening.')
    await page.reload()
    await expect(slider(page, 'Shadows')).toHaveValue('30')
    await tab(page, 'Curve').click()
    await expect(point(page, 1)).toHaveAttribute('aria-valuetext', 'in 128, out 138')
    await other.close()
  })

  test('in a low window the panel scrolls by itself and its buttons stay', async ({
    page,
    demo,
  }) => {
    await page.setViewportSize({ width: 1280, height: 600 })
    await openDefine(page, demo)
    await tab(page, 'Curve').click()
    const panel = page.locator('[data-part="sliders"]')
    const save = page.getByRole('button', { name: 'Save changes' })
    expect(await panel.evaluate((each) => each.scrollHeight > each.clientHeight)).toBe(true)
    const footer = (await page.locator('footer').boundingBox())!
    for (const down of [0, 1000]) {
      await panel.evaluate((each, top) => each.scrollTo(0, top), down)
      await expect(save).toBeInViewport({ ratio: 1 })
      const box = (await save.boundingBox())!
      expect(box.y + box.height).toBeLessThan(footer.y)
    }
    // A control that takes the focus comes out from under the buttons.
    await page.getByRole('button', { name: 'Add point' }).focus()
    const add = (await page.getByRole('button', { name: 'Add point' }).boundingBox())!
    expect(add.y + add.height).toBeLessThanOrEqual((await hold(page).boundingBox())!.y)
  })

  test('the finer table paints each of the 256 tones as the one of 65 values did', async ({
    page,
    demo,
  }) => {
    await openDefine(page, demo)
    for (const [name, to] of [
      ['Shadows', 45],
      ['Midtone contrast', -60],
      ['Highlights', 80],
    ] as const) {
      await slider(page, name).fill(String(to))
    }
    await expect(page.locator('#tone-45-m60-80')).toHaveCount(1)
    // One picture with a tone in each column, under the app's filter and under the old table.
    await page.evaluate(() => {
      const now = document.getElementById('tone-45-m60-80')!
      const old = now.cloneNode(true) as Element
      old.id = 'old-table'
      for (const each of old.querySelectorAll('[tableValues]')) {
        const values = each.getAttribute('tableValues')!.split(' ')
        const few = values.filter((_, at) => at % 4 === 0).map((y) => Number(y).toFixed(4))
        each.setAttribute('tableValues', few.join(' '))
      }
      now.after(old)
      for (const [row, filter] of [now.id, old.id].entries()) {
        const canvas = document.createElement('canvas')
        canvas.id = `tones-${row}`
        canvas.width = 256
        canvas.height = 4
        canvas.style.cssText = `position:fixed;left:0;top:${row * 8}px;z-index:99;filter:url(#${filter})`
        const context = canvas.getContext('2d')!
        for (let tone = 0; tone < 256; tone += 1) {
          context.fillStyle = `rgb(${tone},${tone},${tone})`
          context.fillRect(tone, 0, 1, 4)
        }
        document.body.append(canvas)
      }
    })
    const row = async (at: number): Promise<number[]> => {
      const shot = await page.screenshot({ clip: { x: 0, y: at * 8 + 1, width: 256, height: 1 } })
      return page.evaluate(
        async (data) => {
          const bitmap = await createImageBitmap(await (await fetch(data)).blob())
          const context = new OffscreenCanvas(256, 1).getContext('2d')!
          context.drawImage(bitmap, 0, 0)
          return [...context.getImageData(0, 0, 256, 1).data].filter((_, i) => i % 4 === 0)
        },
        `data:image/png;base64,${shot.toString('base64')}`,
      )
    }
    const [now, old] = [await row(0), await row(1)]
    expect(new Set(now).size).toBeGreaterThan(150)
    expect(now).not.toEqual(Array.from({ length: 256 }, (_, tone) => tone))
    expect(now).toEqual(old)
  })

  test('the black point moves each photo from its own tones, and stays after a save and a reload', async ({
    page,
    freshDemo,
  }) => {
    await openDefine(page, freshDemo)
    const ours = pairs(page).nth(4).locator('[data-part="pair-picture"]').nth(1)
    const before = await lightness(page, ours)
    await tab(page, 'Curve').click()
    await slider(page, 'Black point').fill('70')
    await expect(slider(page, 'Black point')).toHaveAttribute('aria-valuetext', '70, was off')
    // Each picture has the ends that a count of its own pixels gives.
    const wants = await page.evaluate(async () => {
      const found: string[] = []
      for (const each of document.querySelectorAll<HTMLImageElement>('img[src$="/ours-reduced"]')) {
        const bitmap = await createImageBitmap(await (await fetch(each.src)).blob())
        const context = new OffscreenCanvas(bitmap.width, bitmap.height).getContext('2d')!
        context.drawImage(bitmap, 0, 0)
        const { data } = context.getImageData(0, 0, bitmap.width, bitmap.height)
        const light: number[] = []
        for (let i = 0; i < data.length; i += 4) {
          light.push(Math.round(0.2126 * data[i]! + 0.7152 * data[i + 1]! + 0.0722 * data[i + 2]!))
        }
        light.sort((a, b) => a - b)
        const at = Math.ceil(light.length / 1000) - 1
        found.push(`e${light[at]}_${light[light.length - 1 - at]}`)
      }
      return found
    })
    expect(new Set(wants).size).toBeGreaterThan(1)
    const pictures = page.locator('img[src$="/ours-reduced"]')
    for (const [at, ends] of wants.entries()) {
      await expect(pictures.nth(at)).toHaveCSS('filter', new RegExp(`#tone-0-0-0-b70-w0-${ends}"`))
    }
    const deeper = await lightness(page, ours)
    expect(deeper).toBeLessThan(before - 5)

    await page.getByRole('button', { name: 'Save changes' }).click()
    await expect(said(page)).toHaveText('Saved for every photo with Warm evening.')
    await page.reload()
    await tab(page, 'Curve').click()
    await expect(slider(page, 'Black point')).toHaveValue('70')
    await drawn(page)
    await expect(pictures.nth(4)).toHaveCSS('filter', /b70/)
    expect(Math.abs((await lightness(page, ours)) - deeper)).toBeLessThan(0.5)
    await page.keyboard.press('Escape')
    await expect(page.locator('[data-part="adjusted"] li')).toHaveText([
      'Shadows 0',
      'Midtone contrast 0',
      'Highlights 0',
      'Black point 70',
    ])
    await expect(page.locator('[data-version="ours"]')).toHaveCSS('filter', /#tone-0-0-0-b70-w0-e/)
  })

  test('unsaved points go back with a toast, Undo returns to them, and Z steps back', async ({
    page,
    demo,
  }) => {
    await openDefine(page, demo)
    await tab(page, 'Curve').click()
    await moveBy(page, 'Black point', 3)
    await moveBy(page, 'White point', 1)
    await page.keyboard.press('Escape')
    await expect(toast(page)).toContainText('Left Warm evening’s changes unsaved.')
    await expect(page.locator('[data-version="ours"]')).toHaveCSS('filter', 'none')
    await toast(page).getByRole('button', { name: 'Undo' }).click()
    await expect(slider(page, 'Black point')).toHaveValue('30')
    await expect(slider(page, 'White point')).toHaveValue('10')
    await slider(page, 'White point').fill('25')
    await slider(page, 'Black point').fill('55')
    await page.keyboard.press('z')
    await expect(slider(page, 'Black point')).toHaveValue('30')
    await page.keyboard.press('z')
    await expect(slider(page, 'White point')).toHaveValue('10')
  })

  test('the Presets page says when the photos can’t be read, and calls no picture adjusted', async ({
    page,
    freshDemo,
  }) => {
    await openDefine(page, freshDemo)
    await tab(page, 'Curve').click()
    await slider(page, 'Black point').fill('100')
    await page.getByRole('button', { name: 'Save changes' }).click()
    await expect(said(page)).toHaveText('Saved for every photo with Warm evening.')
    await page.route('**/ours-reduced', (route) => route.abort())
    await page.goto(`${freshDemo.url}/presets`)
    await page.getByRole('button', { name: /^Warm evening/ }).click()
    const facts = page.locator('[data-part="adjusted"]')
    await expect(facts).toContainText('Black point 100')
    await expect(facts).toContainText(/\d photos can’t be read, and get no black or white point\./)
    await expect(page.locator('[data-part="photo-box"]')).not.toContainText('adjusted')
  })

  test('the filters paint a faded black, and pure black and white alone where clipped', async ({
    page,
    demo,
  }) => {
    await openDefine(page, demo)
    await tab(page, 'Curve').click()
    await page.getByRole('spinbutton', { name: 'Darkest tone, out' }).fill('30')
    await slider(page, 'Black point').fill('100')
    await expect(page.locator('filter[id^="tone-0-0-0-d30-b100"]').first()).toBeAttached()
    /** What the page's filter for the first photo makes of all 256 greys, and of three colours. */
    const painted = async (): Promise<{ ends: number[]; greys: number[]; colours: number[] }> => {
      const id = await page
        .locator('img[src$="/ours-reduced"]')
        .first()
        .evaluate((each) => /#([^"]+)"/.exec(getComputedStyle(each).filter)![1]!)
      const ends = /e(\d+)_(\d+)$/.exec(id)!.slice(1).map(Number)
      await page.evaluate(
        ([filter, dark]) => {
          document.getElementById('greys')?.remove()
          const canvas = document.createElement('canvas')
          canvas.id = 'greys'
          canvas.width = 259
          canvas.height = 4
          canvas.style.cssText = `position:fixed;left:0;top:0;z-index:99;filter:url(#${filter})`
          const context = canvas.getContext('2d')!
          for (let tone = 0; tone < 256; tone += 1) {
            context.fillStyle = `rgb(${tone},${tone},${tone})`
            context.fillRect(tone, 0, 1, 4)
          }
          // One colour past the darkest tone, all three at it, and a full colour.
          const past = Number(dark) + 1
          for (const [at, of] of [
            [0, 0, past],
            [dark, 0, dark],
            [255, 40, 0],
          ].entries()) {
            context.fillStyle = `rgb(${of.join(',')})`
            context.fillRect(256 + at, 0, 1, 4)
          }
          document.body.append(canvas)
        },
        [id, ends[0]!] as const,
      )
      const shot = await page.screenshot({ clip: { x: 0, y: 1, width: 259, height: 1 } })
      const row = await page.evaluate(
        async (data) => {
          const bitmap = await createImageBitmap(await (await fetch(data)).blob())
          const context = new OffscreenCanvas(259, 1).getContext('2d')!
          context.drawImage(bitmap, 0, 0)
          return [...context.getImageData(0, 0, 259, 1).data].filter((_, i) => i % 4 === 0)
        },
        `data:image/png;base64,${shot.toString('base64')}`,
      )
      return { ends, greys: row.slice(0, 256), colours: row.slice(256) }
    }
    const photo = await painted()
    const dark = photo.ends[0]!
    expect(dark).toBeGreaterThan(5)
    // The darkest tones of the photo stand at the curve's darkest tone, and nothing is under it.
    expect(photo.greys.slice(0, dark + 1)).toEqual(Array(dark + 1).fill(30))
    expect(photo.greys[dark + 2]).toBeGreaterThan(30)
    expect(photo.greys[255]).toBe(255)

    await page.keyboard.press('c')
    await expect(page.getByRole('button', { name: 'Show clipping' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    const { greys, colours } = await painted()
    expect(greys.slice(0, dark + 1)).toEqual(Array(dark + 1).fill(0))
    expect(greys[255]).toBe(255)
    const between = [...greys.slice(dark + 1, 255), colours[0]!]
    expect(Math.min(...between)).toBeGreaterThanOrEqual(100)
    expect(Math.max(...between)).toBeLessThanOrEqual(140)
    // All three colours at the foot are black, and one at the top is white.
    expect(colours.slice(1)).toEqual([0, 255])
  })

  test('an address with no preset says so', async ({ page, demo }) => {
    await page.goto(`${demo.url}/presets/${'0'.repeat(16)}/define`)
    await expect(page.locator('[data-part="nothing"]')).toContainText(
      'There is no preset to define here',
    )
    expect(await violations(page)).toEqual([])
  })
})

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })

  test('the panel stands at the foot, a finger holds, and an open photo is one picture', async ({
    page,
    demo,
  }) => {
    await page.goto(`${demo.url}/presets`)
    await page.getByRole('button', { name: /^Warm evening/ }).tap()
    await page.getByRole('link', { name: 'Define preset' }).tap()
    await expect(pairs(page)).toHaveCount(6)
    await drawn(page)
    const panel = page.locator('[data-part="sliders"]')
    const foot = (await panel.boundingBox())!
    expect(foot.y + foot.height).toBeCloseTo(844, 0)
    expect([foot.x, foot.width]).toEqual([0, 390])
    const boxes = await Promise.all([0, 1].map((at) => pairs(page).nth(at).boundingBox()))
    expect(boxes[0]!.y).toBe(boxes[1]!.y)

    await slider(page, 'Shadows').fill('40')
    const button = (await hold(page).boundingBox())!
    expect(button.height).toBeGreaterThanOrEqual(36)
    const cdp = await page.context().newCDPSession(page)
    const finger = [{ x: button.x + 60, y: button.y + 15 }]
    for (const end of ['touchEnd', 'touchCancel'] as const) {
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: finger })
      await expect(hold(page)).toHaveAttribute('aria-pressed', 'true')
      await cdp.send('Input.dispatchTouchEvent', { type: end, touchPoints: [] })
      await expect(hold(page)).toHaveAttribute('aria-pressed', 'false')
    }

    // The last pair scrolls clear of the panel.
    await pairs(page).nth(5).focus()
    const last = (await pairs(page).nth(5).boundingBox())!
    expect(last.y + last.height).toBeLessThanOrEqual((await panel.boundingBox())!.y + 1)

    await pairs(page).nth(5).tap()
    await drawn(page)
    await expect(page.getByRole('button', { name: 'Side by side' })).toHaveCount(0)
    await expect(page.locator('[data-version="lightroom"]')).toBeHidden()
    const only = (await pane(page, 'ours').boundingBox())!
    expect(only.width).toBe(366)
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true)
    await page.getByRole('button', { name: 'Back to presets' }).tap()
    await expect(toast(page)).toContainText('Left Warm evening’s changes unsaved.')
    await expect(page.getByRole('link', { name: 'Define preset' })).toBeFocused()
  })

  test('a finger adds a point and drags it, and the page stays where it is', async ({
    page,
    demo,
  }) => {
    await page.goto(`${demo.url}/presets`)
    await page.getByRole('button', { name: /^Warm evening/ }).tap()
    await page.getByRole('link', { name: 'Define preset' }).tap()
    await drawn(page)
    await tab(page, 'Curve').tap()
    const panel = page.locator('[data-part="sliders"]')
    const foot = (await panel.boundingBox())!
    expect(foot.y + foot.height).toBeCloseTo(844, 0)
    const box = (await graph(page).boundingBox())!
    const cdp = await page.context().newCDPSession(page)
    const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', x = 0, y = 0) =>
      cdp.send('Input.dispatchTouchEvent', {
        type,
        touchPoints: type === 'touchEnd' ? [] : [{ x: box.x + x, y: box.y + box.height - y }],
      })
    const scrolled = () =>
      page.evaluate(() =>
        [...document.querySelectorAll('*')].map((each) => each.scrollTop).filter((top) => top > 0),
      )
    const was = await scrolled()
    await touch('touchStart', box.width / 2, box.height / 2)
    for (const up of [10, 20, 30]) await touch('touchMove', box.width / 2, box.height / 2 + up)
    await touch('touchEnd')
    await expect(point(page, 1)).toHaveAttribute('aria-valuetext', /^in 12[78], out 18[4-7]$/)
    expect(await scrolled()).toEqual(was)

    // 18px beside the point still takes it.
    const at = (await point(page, 1).boundingBox())!
    const x = at.x - box.x + at.width / 2 + 18
    const y = box.y + box.height - at.y - at.height / 2
    await touch('touchStart', x, y)
    await touch('touchMove', x, y - 30)
    await touch('touchEnd')
    await expect(point(page, 2)).toHaveAttribute('aria-label', 'Lightest tone')
    await expect(point(page, 1)).toHaveAttribute('aria-valuetext', /^in 12[78], out 12[6-9]$/)

    await page.getByRole('button', { name: 'Remove point' }).tap()
    await expect(toast(page)).toContainText('Removed point 1 of 1.')
    const hangs = (await toast(page).boundingBox())!
    expect(hangs.y + hangs.height).toBeLessThanOrEqual((await panel.boundingBox())!.y)
    for (const name of ['Add point', 'Reset all', 'Save changes']) {
      const button = (await page.getByRole('button', { name }).boundingBox())!
      expect(button.height).toBeGreaterThanOrEqual(36)
    }
    expect((await page.getByRole('spinbutton').first().boundingBox())!.height).toBe(44)
  })

  test('the points have a tab, and two photos stay in sight above it', async ({ page, demo }) => {
    await page.goto(`${demo.url}/presets`)
    await page.getByRole('button', { name: /^Warm evening/ }).tap()
    await page.getByRole('link', { name: 'Define preset' }).tap()
    await drawn(page)
    await tab(page, 'Clipping').tap()
    await slider(page, 'Black point').fill('40')
    await expect(
      page.getByText('Each photo’s darkest tones move towards black, and reach it at 100.'),
    ).toBeVisible()
    await page.getByRole('button', { name: 'Show clipping' }).tap()
    const ours = page.locator('img[src$="/ours-reduced"]')
    await expect(ours.first()).toHaveCSS('filter', /#clipping-tone-0-0-0-b40/)
    const panel = (await page.locator('[data-part="sliders"]').boundingBox())!
    await pairs(page).nth(5).focus()
    const [one, two] = [
      (await pairs(page).nth(4).boundingBox())!,
      (await pairs(page).nth(5).boundingBox())!,
    ]
    const head = (await page.locator('header').first().boundingBox())!
    expect(one.y).toBe(two.y)
    expect(one.y).toBeGreaterThanOrEqual(head.y + head.height)
    expect(one.y + one.height).toBeLessThanOrEqual(panel.y)
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true)
  })

  test('a flick on a zoomed photo leaves the next tap alone', async ({ page, demo }) => {
    await page.goto(`${demo.url}/presets`)
    await page.getByRole('button', { name: /^Warm evening/ }).tap()
    await page.getByRole('link', { name: 'Define preset' }).tap()
    await drawn(page)
    await pairs(page).first().tap()
    await drawn(page)
    await page.getByRole('button', { name: 'Zoom in' }).tap()
    const box = (await pane(page, 'ours').boundingBox())!
    const cdp = await page.context().newCDPSession(page)
    const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', x = 0, y = 0) =>
      cdp.send('Input.dispatchTouchEvent', {
        type,
        touchPoints: type === 'touchEnd' ? [] : [{ x: box.x + x, y: box.y + y }],
      })
    const moved = () =>
      page
        .locator('[data-version="ours"]')
        .evaluate((each) => getComputedStyle(each.parentElement!).transform)
    const was = await moved()
    // The finger lifts while it moves. The photo follows it all the same.
    await touch('touchStart', 200, 120)
    for (const by of [15, 30, 45, 60]) await touch('touchMove', 200 - by, 120 - by / 2)
    await touch('touchEnd')
    expect(await moved()).not.toBe(was)
    // The very next tap counts.
    await page.getByRole('button', { name: 'Zoom out' }).tap()
    await expect(page.locator('[data-part="zoom"]')).toHaveText('1×')
  })

  test('on its side the panel gives the photos their room', async ({ page, demo }) => {
    await page.setViewportSize({ width: 600, height: 390 })
    await answerFifteen(page)
    await page.goto(`${demo.url}/presets/made-up-5/define`)
    await expect(pairs(page)).toHaveCount(15)
    await expect(page.locator('[data-part="sliders"]')).toHaveCSS('position', 'static')
  })
})
