// The view that defines a preset (mockup 261225-preset-sliders, option B; ADR-0039), on the demo's
// made-up preset check and its real catalogue: the sliders move the pictures, stay when they are
// saved, and come back by Undo when they were not. What saves uses a server of its own.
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

    await page.getByRole('button', { name: 'Save sliders' }).click()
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
    await expect(toast(page)).toContainText('Left Warm evening’s sliders unsaved.')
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
    await page.getByRole('button', { name: 'Save sliders' }).click()
    await expect(said(page)).toHaveText('Saved for every photo with Warm evening.')
    await other.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
    await expect(slider(other, 'Shadows')).toHaveValue('30')
    await expect(said(other)).toHaveText('Saved.')
    await expect(other.getByRole('button', { name: 'Save sliders' })).toBeDisabled()
    await other.close()

    await moveBy(page, 'Highlights', 1)
    await page.getByRole('button', { name: 'Log out' }).click()
    await expect(page).toHaveURL(/\/login$/)
    const kept = await page.evaluate(() => Object.keys(sessionStorage))
    expect(kept.filter((key) => key.startsWith('image-roll-sliders'))).toEqual([])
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
    await expect(page.getByRole('button', { name: 'Save sliders' })).toBeInViewport({ ratio: 1 })
    expect(new URL(page.url()).pathname).toBe('/presets/made-up-5/define')
  })

  test('a session that ends keeps the sliders for the login that follows', async ({
    page,
    freshDemo,
  }) => {
    await openDefine(page, freshDemo)
    await moveBy(page, 'Shadows', 2)
    await signOut(page.context())
    await page.getByRole('button', { name: 'Save sliders' }).click()
    await expect(page).toHaveURL(/\/login\?next=/)
    await page.getByLabel('User name').fill('demo')
    await page.getByLabel('Password').fill('demo-password')
    await page.getByRole('button', { name: 'Log in' }).click()
    await expect(slider(page, 'Shadows')).toHaveValue('40')
    await expect(said(page)).toHaveText('Not saved yet.')
    await page.getByRole('button', { name: 'Save sliders' }).click()
    await expect(said(page)).toHaveText('Saved for every photo with Warm evening.')
  })

  test('a save refused by a session’s end, after leaving, is offered after the login', async ({
    page,
    freshDemo,
  }) => {
    await openDefine(page, freshDemo)
    let answer!: () => void
    const answered = new Promise<void>((done) => (answer = done))
    await page.route('**/api/presets/*/sliders', async (route) => {
      await answered
      await route.fulfill({
        status: 401,
        json: { error: { code: 'login_required', message: 'Log in first.', hint: 'Log in.' } },
      })
    })
    await moveBy(page, 'Shadows', 2)
    await page.getByRole('button', { name: 'Save sliders' }).click()
    await page.keyboard.press('Escape')
    await expect(page).toHaveURL(`${freshDemo.url}/presets`)
    await expect(toast(page)).toHaveCount(0)
    await signOut(page.context())
    answer()
    await expect(page).toHaveURL(/\/login\?next=/)
    await page.getByLabel('User name').fill('demo')
    await page.getByLabel('Password').fill('demo-password')
    await page.getByRole('button', { name: 'Log in' }).click()
    await expect(toast(page)).toContainText('Left Warm evening’s sliders unsaved.')
    await toast(page).getByRole('button', { name: 'Undo' }).click()
    await expect(slider(page, 'Shadows')).toHaveValue('40')
  })

  test('a save that the server turns down keeps the sliders and says why', async ({
    page,
    freshDemo,
  }) => {
    // A real server refuses only what the app never sends: the refusal is made here.
    await openDefine(page, freshDemo)
    await page.route('**/api/presets/*/sliders', (route) =>
      route.fulfill({
        status: 503,
        json: { error: { code: 'catalogue_busy', message: 'It is busy.', hint: 'Try again.' } },
      }),
    )
    await moveBy(page, 'Shadows', 2)
    await page.getByRole('button', { name: 'Save sliders' }).click()
    await expect(page.locator('[data-part="sliders"] [data-part="error"]')).toContainText(
      'The sliders weren’t saved.',
    )
    await expect(slider(page, 'Shadows')).toHaveValue('40')
    await expect(page.getByRole('button', { name: 'Save sliders' })).toBeEnabled()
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
    await expect(toast(page)).toContainText('Left Warm evening’s sliders unsaved.')
    await expect(page.getByRole('link', { name: 'Define preset' })).toBeFocused()
  })

  test('on its side the panel gives the photos their room', async ({ page, demo }) => {
    await page.setViewportSize({ width: 600, height: 390 })
    await answerFifteen(page)
    await page.goto(`${demo.url}/presets/made-up-5/define`)
    await expect(pairs(page)).toHaveCount(15)
    await expect(page.locator('[data-part="sliders"]')).toHaveCSS('position', 'static')
  })
})
