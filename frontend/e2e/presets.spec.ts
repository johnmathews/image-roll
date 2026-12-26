// The Presets page (mockups 261223-preset-comparison, C, and 261225-preset-verdict, B) on the
// demo's made-up preset check: a preset that passes with a photo that fails, one that fails on a
// bad photo, one with an export missing and one with a photo that can't be compared. What needs
// more photos than the demo's 6 gets a made-up answer of 15. No test here clicks but those that
// say so.
import type { Locator, Page } from '@playwright/test'

import { violations } from './support/axe.ts'
import type { Demo } from './support/demo.ts'
import { answerFifteen } from './support/fifteen.ts'
import { expect, openSheet, picturesArrived, settled, showing, test } from './support/fixtures.ts'

const title = (page: Page) => page.locator('[data-part="photo-title"]')
const box = (page: Page) => page.locator('[data-part="photo-box"]')
const reasons = (page: Page) => page.locator('[data-part="reasons"] li')
const presetButton = (page: Page, name: string) =>
  page.locator('[data-part="preset"]', { hasText: name })
const photoButton = (page: Page, name: string) =>
  page.locator('[data-part="photo"]', { hasText: name })
/** Whether a photo's button lies in the row's view, whole. */
const inView = (photo: Locator): Promise<boolean> =>
  photo.evaluate((button) => {
    const at = button.getBoundingClientRect()
    const row = button.parentElement!.getBoundingClientRect()
    return at.left >= row.left - 1 && at.right <= row.right + 1
  })
const zoom = (page: Page) => page.locator('[data-part="zoom"]')

async function open(page: Page, demo: Demo): Promise<void> {
  await page.goto(`${demo.url}/presets`)
  await expect(title(page)).toHaveText(showing('Faded green', 'DSCF4103'))
  await picturesArrived(page)
  await settled(page)
}

/** The colour on screen in the middle of a share of the photo's box, as the browser paints it. */
async function painted(page: Page, across: number, down: number): Promise<number[]> {
  const at = (await box(page).boundingBox())!
  const shot = await page.screenshot({
    clip: { x: at.x + at.width * across, y: at.y + at.height * down, width: 24, height: 24 },
  })
  return page.evaluate(
    async (data) => {
      const picture = await createImageBitmap(await (await fetch(data)).blob())
      const canvas = new OffscreenCanvas(picture.width, picture.height)
      const context = canvas.getContext('2d')!
      context.drawImage(picture, 0, 0)
      const { data: dots } = context.getImageData(0, 0, picture.width, picture.height)
      const sums = [0, 0, 0]
      for (let i = 0; i < dots.length; i += 4) {
        for (const c of [0, 1, 2]) sums[c]! += dots[i + c]!
      }
      return sums.map((sum) => sum / (dots.length / 4))
    },
    `data:image/png;base64,${shot.toString('base64')}`,
  )
}

const apart = (a: number[], b: number[]): number =>
  Math.max(...a.map((value, i) => Math.abs(value - b[i]!)))

test.describe('at 1280px, by keyboard alone', () => {
  test.use({ viewport: { width: 1280, height: 900 } })

  test('opens from the side column, on the failure, and goes through every state', async ({
    page,
    demo,
  }) => {
    await openSheet(page, demo)
    await page.getByRole('link', { name: 'Presets' }).focus()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(`${demo.url}/presets`)
    await expect(page).toHaveTitle('Presets · image-roll')
    await expect(page.locator('#presets-title')).toBeFocused()
    await expect(page.getByRole('link', { name: 'Presets' })).toHaveAttribute(
      'aria-current',
      'page',
    )
    await expect(title(page)).toHaveText(showing('Faded green', 'DSCF4103'))
    await expect(title(page)).toHaveText('Faded green Fails 1 badly DSCF4103 Fails badly')
    await expect(page.locator('[data-part="preset"]')).toHaveText([
      'No preset 6 of 6',
      'Clean sky Passes 5 of 6',
      'Faded green Fails 1 badly',
      'Soft mono Passes 5 of 6',
      'Warm evening Passes 5 of 6',
    ])

    await page.keyboard.press('l')
    await expect(title(page)).toHaveText(showing('Faded green', 'DSCF4112'))
    await expect(title(page)).toBeFocused()
    await expect(title(page)).toHaveText('Faded green Fails 1 badly DSCF4112 Passes')

    await page.keyboard.press('j')
    await expect(title(page)).toHaveText(showing('Soft mono', 'DSCF4112'))
    await expect(title(page)).toHaveText('Soft mono Passes 5 of 6 DSCF4112 Not compared')
    await expect(reasons(page)).toHaveText([
      '1 photo can’t be compared, and counts as failing.',
      'That makes 1. Up to 1 of 6 may.',
      'None fails badly.',
    ])
    await expect(page.locator('[data-part="why"]')).toContainText('do not show the same photo')
    await expect(box(page)).toHaveCount(0)

    await page.keyboard.press('k')
    await page.keyboard.press('k')
    await expect(title(page)).toHaveText('Clean sky Passes 5 of 6 DSCF4112 Passes')
    for (let times = 0; times < 2; times += 1) await page.keyboard.press('l')
    await expect(title(page)).toHaveText('Clean sky Passes 5 of 6 DSCF4131 Export missing')
    await expect(page.locator('[data-part="why"]')).toContainText('has no export with Clean sky')
    await expect(reasons(page).first()).toHaveText('1 photo has no export, and counts as failing.')

    await page.keyboard.press('Escape')
    await expect(page.locator('[data-shot-id]').first()).toBeVisible()
  })

  test('F switches in place: a press stays, and holding it looks and lets go', async ({
    page,
    demo,
  }) => {
    await open(page, demo)
    const before = await box(page).boundingBox()
    await page.keyboard.press('f')
    await expect(box(page)).toHaveAttribute('data-shows', 'lightroom')
    await expect(page.locator('[data-part="lightroom"]')).toBeVisible()
    expect(await box(page).boundingBox()).toEqual(before)
    await page.keyboard.press('f')
    await expect(box(page)).toHaveAttribute('data-shows', 'ours')

    await page.keyboard.down('f')
    await expect(box(page)).toHaveAttribute('data-shows', 'lightroom')
    // Longer than a short press. The rule under test is this time itself.
    await page.waitForTimeout(450)
    await page.keyboard.up('f')
    await expect(box(page)).toHaveAttribute('data-shows', 'ours')
  })

  test('S draws the split at the slider: Lightroom’s colours left of it, image-roll’s right', async ({
    page,
    demo,
  }) => {
    await open(page, demo)
    const left = [0.2, 0.3] as const
    const right = [0.75, 0.3] as const
    const ours = [await painted(page, ...left), await painted(page, ...right)]
    await page.keyboard.press('f')
    const theirs = [await painted(page, ...left), await painted(page, ...right)]
    await page.keyboard.press('f')
    // The two versions can be told apart here, or the rest of the test says nothing.
    expect(Math.max(apart(ours[0]!, theirs[0]!), apart(ours[1]!, theirs[1]!))).toBeGreaterThan(4)

    await page.keyboard.press('s')
    await expect(box(page)).toHaveAttribute('data-shows', 'split')
    expect(apart(await painted(page, ...left), theirs[0]!)).toBeLessThan(1)
    expect(apart(await painted(page, ...right), ours[1]!)).toBeLessThan(1)

    const slider = page.getByRole('slider', { name: /split/i })
    await slider.focus()
    await page.keyboard.press('ArrowRight')
    await expect(slider).toHaveValue('51')
    // The arrow was the slider's, and S still works from it.
    await expect(title(page)).toHaveText(showing('Faded green', 'DSCF4103'))
    await page.keyboard.press('s')
    await expect(slider).toHaveCount(0)
    await expect(page.locator('[data-act="split"]')).toBeFocused()
  })

  test('says when the check was done, and what a preset without photos lacks', async ({
    page,
    demo,
  }) => {
    await page.route('**/api/presets', async (route) => {
      const answer = await route.fetch()
      const check = (await answer.json()) as { presets: { name: string | null }[] }
      const why = { reason: 'The preset’s folder holds no export of a photo.', hint: 'Export 2.' }
      const presets = check.presets.map((each) =>
        each.name === null
          ? each
          : { ...each, ...why, state: 'not_judged', verdict: null, unjudged: 0, photos: [] },
      )
      await route.fulfill({ json: { ...check, presets } })
    })
    await page.goto(`${demo.url}/presets`)
    await expect(page.locator('[data-part="checked"]')).toHaveText(
      /^Checked on \d{1,2} [A-Z][a-z]{2} at \d{2}:\d{2}$/,
    )
    await expect(title(page)).toHaveText('Clean sky Not judged')
    await expect(page.locator('[data-part="preset"]')).toHaveCount(5)
    await expect(page.locator('[data-part="reasons"]')).toContainText('holds no export of a photo')
    await page.keyboard.press('k')
    await expect(title(page)).toHaveText(showing('No preset', 'DSCF4103'))
    await expect(box(page)).toBeVisible()
  })

  test('D draws the map in place of the photo, and W, + and 0 zoom', async ({ page, demo }) => {
    await open(page, demo)
    await page.keyboard.press('d')
    await expect(box(page)).toHaveAttribute('data-shows', 'map')
    await expect(page.locator('[data-part="map-legend"] li')).toHaveText([
      /^3 or less, \d+% of the photo$/,
      /^3 to 8, \d+%$/,
      /^Over 8, \d+%$/,
    ])
    await page.keyboard.press('w')
    await expect(zoom(page)).toHaveText('4×')
    await page.keyboard.press('+')
    await expect(zoom(page)).toHaveText('8×')
    await page.keyboard.press('Shift+ArrowRight')
    await expect(title(page)).toHaveText(showing('Faded green', 'DSCF4103'))
    await page.keyboard.press('0')
    await expect(zoom(page)).toHaveText('1×')
  })

  test('the palette opens the page, and ? lists its keys', async ({ page, demo }) => {
    await openSheet(page, demo)
    await page.keyboard.press('Control+k')
    await page.keyboard.type('presets')
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(`${demo.url}/presets`)
    await expect(title(page)).toHaveText(showing('Faded green', 'DSCF4103'))
    await page.keyboard.press('?')
    const sheet = page.getByRole('dialog', { name: 'Keyboard shortcuts' })
    await expect(sheet.locator('section', { hasText: 'Show or hide the split line' })).toBeVisible()
  })

  test('updates by itself while a check runs, and keeps the photo on screen', async ({
    page,
    demo,
  }) => {
    let running: string | null = 'judging'
    await page.route('**/api/presets', async (route) => {
      const answer = await route.fetch()
      const check = (await answer.json()) as { presets: { name: string; photos: object[] }[] }
      if (running !== null) {
        check.presets = check.presets.filter((each) => each.name !== 'Warm evening')
      }
      await route.fulfill({ json: { ...check, running } })
    })
    await open(page, demo)
    await expect(page.locator('[data-part="said"]')).toContainText('A preset check is running.')
    await expect(page.locator('[data-part="preset"]')).toHaveCount(4)
    await page.keyboard.press('l')
    running = null
    await expect(page.locator('[data-part="preset"]')).toHaveCount(5, { timeout: 10_000 })
    await expect(title(page)).toHaveText(showing('Faded green', 'DSCF4112'))
    await expect(page.locator('[data-part="said"]')).toHaveText('')
  })
})

/** The mockup's five states, on 15 photos a preset: the title and the reasons of each. */
const STATES = [
  {
    preset: 'Warm evening',
    photo: 'DSCF4142',
    pictures: 15,
    title: 'Warm evening Passes 13 of 15 DSCF4142 Fails',
    reasons: [
      '2 photos fail. Up to 3 of 15 may.',
      'None fails badly.',
      'Warm evening uses Clarity, which no LUT can hold.',
    ],
  },
  {
    preset: 'Faded green',
    photo: 'DSCF4155',
    pictures: 15,
    title: 'Faded green Fails 5 of 15 DSCF4155 Fails',
    reasons: ['5 photos fail. Up to 3 of 15 may.', 'None fails badly.'],
  },
  {
    preset: 'Soft mono',
    photo: 'DSCF4121',
    pictures: 15,
    title: 'Soft mono Fails 1 badly DSCF4121 Fails badly',
    reasons: [/^DSCF4121 fails badly: Typical is \d+\.\d, over 6\.$/, 'No photo may fail badly.'],
  },
  {
    preset: 'Clean sky',
    photo: 'DSCF4146',
    pictures: 14,
    title: 'Clean sky Passes 13 of 15 DSCF4146 Not compared',
    reasons: [
      '1 photo fails.',
      '1 photo can’t be compared, and counts as failing.',
      'That makes 2. Up to 3 of 15 may.',
      'None fails badly.',
    ],
  },
  {
    preset: 'Low lamp',
    photo: 'DSCF4150',
    pictures: 9,
    title: 'Low lamp Rendering 9 of 15 DSCF4150 Rendering',
    reasons: [
      '9 of 15 photos are done.',
      '1 photo fails so far. Up to 3 of 15 may.',
      'None fails badly so far.',
    ],
  },
]

for (const [width, height] of [
  [1280, 900],
  [390, 844],
] as const) {
  test.describe(`15 photos a preset, at ${width}px`, () => {
    test.use({ viewport: { width, height } })

    for (const state of STATES) {
      test(`${state.title}: the reasons, the row and nothing for axe`, async ({ page, demo }) => {
        const running = state.preset === 'Low lamp' ? ('judging' as const) : null
        await answerFifteen(page, running ? { running, finished_at: null } : {})
        await page.goto(`${demo.url}/presets`)
        await presetButton(page, state.preset).click()
        await photoButton(page, state.photo).click()
        await expect(title(page)).toHaveText(state.title)
        await expect(reasons(page)).toHaveText(state.reasons)
        await expect(page.locator('[data-part="rule"] li').first()).toHaveText(
          'At most 1 in 5 photos fail: 3 of 15.',
        )

        const photos = page.locator('[data-part="photo"]')
        await expect(photos).toHaveCount(15)
        expect(await inView(photoButton(page, state.photo))).toBe(true)
        const tops = await photos.evaluateAll((all) =>
          all.map((each) => each.getBoundingClientRect().top),
        )
        expect(new Set(tops).size, 'one row').toBe(1)
        // The small pictures arrived, one for each photo with a result.
        const pictures = page.locator('[data-part="small"] img')
        await expect(pictures).toHaveCount(state.pictures)
        await expect
          .poll(() =>
            pictures.evaluateAll((all) =>
              (all as HTMLImageElement[]).map((each) => each.naturalWidth),
            ),
          )
          .toEqual(Array<number>(state.pictures).fill(252))
        for (const theme of ['light', 'dark']) {
          await page.evaluate(
            (to) => document.documentElement.setAttribute('data-theme', to),
            theme,
          )
          await settled(page)
          expect(await violations(page), theme).toEqual([])
        }
      })
    }

    test('a photo that fails out of sight is reached by keyboard, by L and in the row', async ({
      page,
      demo,
    }) => {
      await answerFifteen(page)
      await page.goto(`${demo.url}/presets`)
      await presetButton(page, 'Warm evening').click()
      const first = photoButton(page, 'DSCF4103')
      const failing = photoButton(page, 'DSCF4155')
      await first.click()
      expect(await inView(failing)).toBe(false)

      // By Tab, from the photo that is open.
      for (let times = 0; times < 12; times += 1) {
        await page.keyboard.press('Tab')
        expect(await inView(page.locator('[data-part="photo"]:focus'))).toBe(true)
      }
      await expect(failing).toBeFocused()
      await expect(failing).toHaveAccessibleName('DSCF4155 Fails')
      await page.keyboard.press('Enter')
      await expect(title(page)).toHaveText('Warm evening Passes 13 of 15 DSCF4155 Fails')
      await expect(failing).toBeFocused()
      await expect(failing).toHaveAttribute('aria-pressed', 'true')

      // By the page's own key, from the first photo to the last.
      await first.click()
      expect(await inView(failing)).toBe(false)
      const photos = page.locator('[data-part="photo"]')
      for (let at = 1; at < 15; at += 1) {
        await page.keyboard.press('l')
        await expect(photos.nth(at)).toHaveAttribute('aria-pressed', 'true')
        expect(await inView(photos.nth(at)), `photo ${at + 1}`).toBe(true)
      }
      await expect(title(page)).toBeFocused()
    })

    test('a press on a photo that is cut off at the edge opens it and shows it whole', async ({
      page,
      demo,
    }) => {
      await answerFifteen(page)
      await page.goto(`${demo.url}/presets`)
      await photoButton(page, 'DSCF4103').click()
      const row = (await page.locator('[data-part="photo-row"]').boundingBox())!
      const edge = { x: row.x + row.width - 12, y: row.y + 30 }
      const cut = page.locator('[data-part="photo"]').nth(Math.floor(row.width / 98))
      expect(await inView(cut)).toBe(false)
      await page.mouse.click(edge.x, edge.y)
      await expect(cut).toHaveAttribute('aria-pressed', 'true')
      expect(await inView(cut)).toBe(true)
    })
  })
}

test.describe('on a phone, 390px', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })

  test('nothing that comes and goes moves Next photo', async ({ page, demo }, info) => {
    await open(page, demo)
    const next = page.getByRole('button', { name: 'Next photo' })
    const tap = (name: string) => page.getByRole('button', { name, exact: true }).tap()
    const at: Record<string, number> = {}
    const measure = async (what: string): Promise<void> => {
      await settled(page)
      at[what] = (await next.boundingBox())!.y
    }
    await measure('the photo alone')
    await tap('Difference map')
    await expect(page.locator('[data-part="map-legend"]')).toBeVisible()
    await measure('with the map')
    await tap('Split')
    await expect(page.locator('[data-part="split-at"]')).toBeVisible()
    await measure('with the split')
    await tap('Check for new results')
    await expect(page.locator('[data-part="said"]')).toHaveText('No new results.')
    await measure('after the button, before')
    await next.tap()
    await expect(title(page)).toHaveText(showing('Faded green', 'DSCF4112'))
    await measure('after the button, on the next photo')
    expect(at['after the button, on the next photo']).toBe(at['after the button, before'])

    await page.reload()
    await expect(title(page)).toHaveText(showing('Faded green', 'DSCF4103'))
    await picturesArrived(page)
    await next.tap()
    await measure('a photo that passes')
    await page.locator('[data-part="preset"]', { hasText: 'Soft mono' }).tap()
    await expect(page.locator('[data-part="no-photo"]')).toHaveText('Not compared')
    await page
      .locator('[data-part="presets"] > div')
      .first()
      .evaluate((each) => {
        each.scrollTop = 0
      })
    await measure('a photo not compared')

    info.annotations.push({ type: 'Next photo, y in px', description: JSON.stringify(at) })
    const { 'the photo alone': still, ...others } = at
    for (const what of [
      'with the map',
      'with the split',
      'a photo that passes',
      'a photo not compared',
    ]) {
      expect(others[what], what).toBe(still)
    }
  })

  test('Next photo stays under the thumb through 15 photos of 6 presets, each in view', async ({
    page,
    demo,
  }) => {
    test.slow()
    await answerFifteen(page)
    await page.goto(`${demo.url}/presets`)
    const next = page.getByRole('button', { name: 'Next photo' })
    const photos = page.locator('[data-part="photo"]')
    const tops = new Set<number>()
    for (let preset = 0; preset < 6; preset += 1) {
      await page.locator('[data-part="preset"]').nth(preset).tap()
      await photos.first().tap()
      await page
        .locator('[data-part="presets"] > div')
        .first()
        .evaluate((each) => {
          each.scrollTop = 0
        })
      for (let at = 0; at < 15; at += 1) {
        await expect(photos.nth(at)).toHaveAttribute('aria-pressed', 'true')
        expect(await inView(photos.nth(at)), `preset ${preset}, photo ${at + 1}`).toBe(true)
        tops.add((await next.boundingBox())!.y)
        if (at < 14) await next.tap()
      }
    }
    expect([...tops], 'the y of Next photo').toHaveLength(1)
  })

  test('a long preset name wraps the same with every preset’s word', async ({ page, demo }) => {
    const next = page.getByRole('button', { name: 'Next photo' })
    // Between the lengths at which "Fails 1 badly" and "Not finished 5 of 6" would each wrap.
    const name = 'Faded green, stronger and pale'
    const tops: number[] = []
    for (const change of [
      { state: 'passes', verdict: 'passes', not_passing: 0 },
      { state: 'fails', verdict: 'fails', not_passing: 1, may_fail: 1 },
      { state: 'waiting', verdict: null },
      { state: 'not_judged', verdict: null, reason: 'The chart is off.' },
    ]) {
      await page.route('**/api/presets', async (route) => {
        const check = (await (await route.fetch()).json()) as { presets: { photos: object[] }[] }
        const faded = check.presets[2]!
        const [last] = faded.photos.slice(-1)
        // One photo waits, so the third word has its count: "Not finished 5 of 6".
        const waits = { ...last, state: 'waiting', result: null }
        const photos = change.state === 'waiting' ? [...faded.photos.slice(0, -1), waits] : null
        const preset = { ...faded, name, ...change, photos: photos ?? faded.photos }
        await route.fulfill({ json: { ...check, presets: [preset] } })
      })
      await page.goto(`${demo.url}/presets`)
      await expect(title(page)).toHaveText(showing(name, 'DSCF4103'))
      await settled(page)
      tops.push((await next.boundingBox())!.y)
      await page.unroute('**/api/presets')
    }
    expect(new Set(tops).size, tops.join(', ')).toBe(1)
  })

  test('a long photo name wraps the same with every result', async ({ page, demo }) => {
    // Between the two lengths at which "Fails" and "Export missing" would each wrap.
    const name = 'DSCF4103-Edit-2-for-the-print-A3'
    const next = page.getByRole('button', { name: 'Next photo' })
    const tops: number[] = []
    for (const state of ['passes', 'photo_missing', 'not_judged']) {
      await page.route('**/api/presets', async (route) => {
        const answer = await route.fetch()
        const check = (await answer.json()) as { presets: { name: string; photos: object[] }[] }
        const [first, ...rest] = check.presets.find((each) => each.name === 'Faded green')!.photos
        const judged = state === 'passes' ? {} : { result: null }
        const photos = [{ ...first, name, state, badly: false, ...judged }]
        await route.fulfill({
          json: {
            ...check,
            presets: [{ ...check.presets[2], photos: [...photos, ...rest] }],
          },
        })
      })
      await page.goto(`${demo.url}/presets`)
      await expect(title(page)).toHaveText(showing('Faded green', name))
      await settled(page)
      tops.push((await next.boundingBox())!.y)
      await page.unroute('**/api/presets')
    }
    expect(new Set(tops).size, tops.join(', ')).toBe(1)
  })

  test('opens from the foot of the Rolls screen, photo first, with buttons a thumb can hit', async ({
    page,
    demo,
  }) => {
    await page.goto(`${demo.url}/rolls`)
    await page.locator('main').getByRole('link', { name: 'Presets' }).tap()
    await expect(title(page)).toHaveText(showing('Faded green', 'DSCF4103'))
    await picturesArrived(page)
    const photo = (await box(page).boundingBox())!
    const picker = (await page.locator('[data-part="picker"]').boundingBox())!
    expect(photo.y).toBeLessThan(picker.y)

    await page.getByRole('button', { name: 'Show Lightroom' }).tap()
    await expect(box(page)).toHaveAttribute('data-shows', 'lightroom')
    await page.getByRole('button', { name: 'Next photo' }).tap()
    await expect(title(page)).toHaveText(showing('Faded green', 'DSCF4112'))
    await expect(box(page)).toHaveAttribute('data-shows', 'ours')

    for (const button of await page.locator('[data-part="presets"] button').all()) {
      const at = (await button.boundingBox())!
      const low = await button.evaluate((each) => {
        const { left, width, top, height } = each.getBoundingClientRect()
        const reached = (y: number): boolean => {
          const hit = document.elementFromPoint(left + width / 2, y)
          return hit === null || each.contains(hit)
        }
        return reached(top + height / 2 - 21) && reached(top + height / 2 + 21)
      })
      expect(low, `${await button.textContent()} is ${at.height}px tall`).toBe(true)
    }
  })
})
