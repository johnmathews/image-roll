// W14 (#81, mockup 261218-composition-overlay, A): the composition overlay on the demo roll. The
// demo's overlays are made up from the shapes its pictures are drawn with (docs/api.md §2 item
// 12); the mountain, IMG_0002, has none, as a shot analysed before the overlay was kept.
//
// W16 and W17 (#81, mockup 261218-overlay-depth-fill): a box's tag names its role alone, a tag
// never covers another, and the depth bands are shaded areas in the colours kept for the account
// (D36 to D39).
import AxeBuilder from '@axe-core/playwright'
import type { Browser, Page } from '@playwright/test'

import type { Demo } from './support/demo.ts'
import {
  DEMO_ROLL,
  apiRoll,
  errorBanners,
  expect,
  readingOrder,
  settled,
  signIn,
  test,
} from './support/fixtures.ts'

/** The café's sharp frame: a diner, a table, an umbrella and a second diner. */
const CAFE = 'DEMO0032'
/** The forest: an upright photo whose trunk runs from the top edge to the bottom. */
const FOREST = 'DEMO0019'
/** The mountain, a HEIC: no overlay. */
const MOUNTAIN = 'IMG_0002'

async function shotId(demo: Demo, name: string): Promise<number> {
  const found = readingOrder(await apiRoll(demo)).find((shot) => shot.name === name)
  if (!found) throw new Error(`The demo roll has no ${name}.`)
  return found.id
}

/** Opens a shot's detail view and waits for its photo. */
async function openShot(page: Page, demo: Demo, name: string): Promise<void> {
  await page.goto(`${demo.url}/rolls/${DEMO_ROLL}/shots/${await shotId(demo, name)}`)
  await expect(page.locator('[data-part="detail-photo"] img')).toBeVisible()
  await settled(page)
  // A layer shows once the shot's overlay has loaded, which its row of buttons shows: wait for
  // the row on a shot that has one, so a check after a key sees the layer drawn.
  if (name !== MOUNTAIN) await expect(row(page)).toBeVisible()
}

const row = (page: Page) => page.getByRole('group', { name: 'Overlay' })
const layerButton = (page: Page, name: string) => row(page).getByRole('button', { name })
const drawn = (page: Page) => page.locator('[data-part="detail-photo"] [data-part="overlay"]')
const largeDrawn = (page: Page) => page.locator('[data-part="large-photo"] [data-part="overlay"]')
const tags = (page: Page) => drawn(page).locator('[data-part="overlay-tag"]')
const legend = (page: Page) => page.locator('[data-part="overlay-legend"]')
const fills = (page: Page) => drawn(page).locator('[data-part="overlay-fills"] path')

/** The colours of the depth layer's three areas, far to near, as the browser paints them. */
const fillColours = (page: Page): Promise<string[]> =>
  fills(page).evaluateAll((paths) => paths.map((path) => getComputedStyle(path).fill))

/** The two sets, as `rgb()`: the tokens' values (tokens.json, band-hues-* and band-ramp-*). */
const COLOURS = {
  hues: ['rgb(42, 166, 192)', 'rgb(122, 92, 242)', 'rgb(196, 69, 154)'],
  ramp: ['rgb(134, 203, 230)', 'rgb(63, 123, 224)', 'rgb(90, 42, 156)'],
} as const

/** Keeps the depth colours for the demo's account, as Settings does. */
async function keepColours(demo: Demo, colours: 'hues' | 'ramp'): Promise<void> {
  const answer = await demo.fetch('/api/preferences', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ depth_colours: colours }),
  })
  expect(answer.status).toBe(200)
}

/**
 * Every tag on the photo and the formats tag, in pixels: none covers another, and each overlay
 * tag stays 4px inside the photo.
 */
async function tagsApart(page: Page): Promise<void> {
  const photo = (await drawn(page).boundingBox())!
  const boxes = await tags(page).evaluateAll((all) =>
    all.map((tag) => {
      const box = tag.getBoundingClientRect()
      return {
        x: box.x,
        y: box.y,
        w: box.width,
        h: box.height,
        text: tag.textContent ?? '',
        fits: tag.scrollWidth <= tag.clientWidth && tag.scrollHeight <= tag.clientHeight,
      }
    }),
  )
  const formats = await page
    .locator('[data-part="detail-photo"] > [data-part="tag"]')
    .evaluateAll((all) =>
      all.map((tag) => {
        const box = tag.getBoundingClientRect()
        return { x: box.x, y: box.y, w: box.width, h: box.height }
      }),
    )
  for (const box of boxes) {
    // The words stay on the tag's own canvas: a narrow tag wraps them, never lets them run out.
    expect(box.fits, `${box.text} runs out of its tag`).toBe(true)
    expect(box.x).toBeGreaterThanOrEqual(photo.x + 4 - 1)
    expect(box.y).toBeGreaterThanOrEqual(photo.y + 4 - 1)
    expect(box.x + box.w).toBeLessThanOrEqual(photo.x + photo.width - 4 + 1)
    expect(box.y + box.h).toBeLessThanOrEqual(photo.y + photo.height - 4 + 1)
  }
  const all = [...boxes, ...formats]
  for (const [index, a] of all.entries()) {
    for (const b of all.slice(index + 1)) {
      const apart = a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y
      expect(apart, `${JSON.stringify(a)} and ${JSON.stringify(b)} overlap`).toBe(true)
    }
  }
}

async function setTheme(page: Page, theme: 'light' | 'dark'): Promise<void> {
  await page.evaluate((to) => document.documentElement.setAttribute('data-theme', to), theme)
  await settled(page)
}

async function violations(page: Page): Promise<string[]> {
  const found = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  return found.violations.map(
    (violation) =>
      `${violation.id}: ${violation.nodes.map((node) => node.target.join(' ')).join(', ')}`,
  )
}

test('each layer draws on a photo with an overlay, and O, S and D switch it by keyboard', async ({
  page,
  demo,
}) => {
  await openShot(page, demo, CAFE)
  await expect(drawn(page)).toHaveCount(0)
  await expect(row(page).getByRole('button')).toHaveText(['ObjectsO', 'Subject maskS', 'DepthD'])

  await page.keyboard.press('o')
  await expect(drawn(page)).toHaveAttribute('data-layer', 'objects')
  await expect(layerButton(page, 'Objects')).toHaveAttribute('aria-pressed', 'true')
  // The role alone: the detector's class names misled (D33).
  await expect(tags(page)).toHaveText(['Subject', 'Supports', 'Competes', 'Competes'])
  await expect(drawn(page).locator('path.ink.solid')).toHaveCount(1)
  await expect(drawn(page).locator('path.ink.supports')).toHaveCount(1)
  await expect(drawn(page).locator('path.ink.competes')).toHaveCount(2)
  await expect(legend(page)).toContainText('2 objects compete with the subject.')
  await expect(legend(page)).toContainText('Only what the detector knows has a box.')

  await page.keyboard.press('s')
  await expect(drawn(page)).toHaveAttribute('data-layer', 'mask')
  await expect(layerButton(page, 'Objects')).toHaveAttribute('aria-pressed', 'false')
  await expect(tags(page)).toHaveText(['Subject'])
  await expect(drawn(page).locator('path.ink')).toHaveCount(1)

  await page.keyboard.press('d')
  await expect(drawn(page)).toHaveAttribute('data-layer', 'depth')
  // Three hues by default: a shaded area per band and no line between them.
  await expect(fills(page)).toHaveCount(3)
  await expect(drawn(page).locator('path.ink')).toHaveCount(0)
  await expect(tags(page)).toHaveText([
    /^Background \d+%$/,
    /^Middle \d+% · subject$/,
    /^Foreground \d+%$/,
  ])
  await expect(legend(page)).toContainText('The subject is in the middle band.')
  await expect(legend(page)).toContainText('Colours: three hues. Change them in Settings.')

  await page.keyboard.press('d')
  await expect(drawn(page)).toHaveCount(0)
  await expect(legend(page)).toHaveCount(0)
  await expect(errorBanners(page)).toHaveCount(0)
})

test('a photo with a preview shows no placeholder over it, with or without a layer', async ({
  page,
  demo,
}) => {
  // Review of W14: the overlay sat between the photo and its placeholder, so the
  // placeholder's v-else paired with the overlay and drew "No preview" over every photo.
  await openShot(page, demo, CAFE)
  await expect(page.locator('[data-part="no-preview"]')).toHaveCount(0)
  await page.keyboard.press('o')
  await expect(page.locator('[data-part="no-preview"]')).toHaveCount(0)
  await page.keyboard.press('o')
  await openShot(page, demo, MOUNTAIN)
  await expect(page.locator('[data-part="no-preview"]')).toHaveCount(0)
  await page.keyboard.press('e')
  await expect(page.locator('[data-part="large-photo"]')).toBeVisible()
  await expect(page.locator('[data-part="large-no-photo"]')).toHaveCount(0)
})

test('the layer stays on through L and H and the large view, and Esc back to the sheet turns it off', async ({
  page,
  demo,
}) => {
  await openShot(page, demo, CAFE)
  await page.keyboard.press('d')
  await expect(drawn(page)).toHaveAttribute('data-layer', 'depth')

  await page.keyboard.press('l')
  await expect(page).not.toHaveURL(new RegExp(`/shots/${await shotId(demo, CAFE)}$`))
  await expect(drawn(page)).toHaveAttribute('data-layer', 'depth')
  await page.keyboard.press('h')
  await expect(page).toHaveURL(new RegExp(`/shots/${await shotId(demo, CAFE)}$`))
  await expect(drawn(page)).toHaveAttribute('data-layer', 'depth')

  await page.keyboard.press('e')
  await expect(largeDrawn(page)).toHaveAttribute('data-layer', 'depth')
  await page.keyboard.press('s')
  await expect(largeDrawn(page)).toHaveAttribute('data-layer', 'mask')
  await page.keyboard.press('e')
  await expect(largeDrawn(page)).toHaveCount(0)
  await expect(drawn(page)).toHaveAttribute('data-layer', 'mask')

  await page.keyboard.press('Escape')
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))
  await page.keyboard.press('e')
  await expect(page.getByRole('dialog', { name: /, full screen$/ })).toBeVisible()
  await expect(largeDrawn(page)).toHaveCount(0)
})

test('the subject mask meets the edge with a heavier line, and lies on the photo, not its bands', async ({
  page,
  demo,
}) => {
  await openShot(page, demo, FOREST)
  await page.keyboard.press('s')

  await expect(drawn(page).locator('path.ink.edge')).toHaveCount(2)
  await expect(tags(page)).toHaveText(['Subject', 'At the top edge', 'At the bottom edge'])
  await expect(legend(page)).toContainText('The subject meets the edge of the photo.')
  // The upright photo is fitted in a 3:2 frame with bands at its sides: the overlay covers the
  // photo alone.
  const photo = await page.locator('[data-part="detail-photo"] img').evaluate((image) => {
    const box = image.getBoundingClientRect()
    const img = image as HTMLImageElement
    const width = (box.height * img.naturalWidth) / img.naturalHeight
    return { x: box.x + (box.width - width) / 2, width }
  })
  const overlay = (await drawn(page).boundingBox())!
  expect(Math.abs(overlay.x - photo.x)).toBeLessThan(1.5)
  expect(Math.abs(overlay.width - photo.width)).toBeLessThan(1.5)
})

test('a reason the overlay explains is a button to its layer', async ({ page, demo }) => {
  // No demo shot carries a composition reason, so the server's answer is given one here.
  const id = await shotId(demo, CAFE)
  await page.route(`**/api/rolls/${DEMO_ROLL}`, async (route) => {
    const answer = await route.fetch()
    const body = (await answer.json()) as {
      groups: { shots: { id: number; analysis: { reasons: string[] } | null }[] }[]
    }
    for (const shot of body.groups.flatMap((group) => group.shots)) {
      if (shot.id === id && shot.analysis) shot.analysis.reasons = ['Cluttered', 'Flat depth']
    }
    await route.fulfill({ response: answer, json: body })
  })
  await openShot(page, demo, CAFE)

  const cluttered = page.getByRole('button', { name: 'Cluttered, show the objects' })
  await expect(cluttered).toBeVisible()
  await cluttered.click()
  await expect(drawn(page)).toHaveAttribute('data-layer', 'objects')
  await expect(page.getByRole('button', { name: 'Cluttered, hide the objects' })).toBeVisible()
  await page.getByRole('button', { name: 'Flat depth, show the depth' }).click()
  await expect(drawn(page)).toHaveAttribute('data-layer', 'depth')
})

test('a photo with no overlay shows no row, takes no key and shows no error', async ({
  page,
  demo,
}) => {
  const failures: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error') failures.push(message.text())
  })
  const asked = page.waitForResponse((response) => response.url().endsWith('/overlay'))
  await openShot(page, demo, MOUNTAIN)
  // The server answers a shot with no overlay with null, not an error.
  const answer = await asked
  expect(answer.status()).toBe(200)
  expect(await answer.json()).toEqual({ overlay: null })

  await expect(row(page)).toHaveCount(0)
  await page.keyboard.press('o')
  await page.keyboard.press('e')
  await page.keyboard.press('s')
  await expect(page.locator('[data-part="overlay"]')).toHaveCount(0)
  await expect(errorBanners(page)).toHaveCount(0)
  expect(failures).toEqual([])
})

for (const viewport of [
  { name: 'desktop', width: 1280, height: 800 },
  { name: 'phone', width: 390, height: 844 },
]) {
  test.describe(`on a ${viewport.name}, ${viewport.width}px`, () => {
    test.use({ viewport: { width: viewport.width, height: viewport.height } })

    for (const theme of ['light', 'dark'] as const) {
      test(`each layer and its legend: no WCAG A or AA violation in ${theme}`, async ({
        page,
        demo,
      }) => {
        await openShot(page, demo, CAFE)
        await setTheme(page, theme)
        for (const layer of ['Objects', 'Subject mask', 'Depth']) {
          await layerButton(page, layer).click()
          await expect(legend(page)).toBeVisible()
          await settled(page)
          expect(await violations(page), layer).toEqual([])
        }
      })
    }

    for (const theme of ['light', 'dark'] as const) {
      test(`the depth layer in pale-to-deep colours: no WCAG A or AA violation in ${theme}`, async ({
        page,
        freshDemo,
      }) => {
        await keepColours(freshDemo, 'ramp')
        await openShot(page, freshDemo, CAFE)
        await setTheme(page, theme)
        await layerButton(page, 'Depth').click()
        await expect(drawn(page)).toHaveAttribute('data-depth-colours', 'ramp')
        await settled(page)
        expect(await violations(page)).toEqual([])
      })
    }

    test('no tag covers another or the formats tag, and each stays on the photo', async ({
      page,
      demo,
    }) => {
      // The forest carries "Subject cut off" here, so its edge tags take their longest words,
      // "Cut off at the top edge": wider than the upright photo on a phone, so they wrap.
      const forest = await shotId(demo, FOREST)
      await page.route(`**/api/rolls/${DEMO_ROLL}`, async (route) => {
        const answer = await route.fetch()
        const body = (await answer.json()) as {
          groups: { shots: { id: number; analysis: { reasons: string[] } | null }[] }[]
        }
        for (const shot of body.groups.flatMap((group) => group.shots)) {
          if (shot.id === forest && shot.analysis) shot.analysis.reasons = ['Subject cut off']
        }
        await route.fulfill({ response: answer, json: body })
      })
      // The forest has no subject among the detector's boxes, so its Objects layer has no tag.
      const drawnLayers = {
        [CAFE]: ['Objects', 'Subject mask', 'Depth'],
        [FOREST]: ['Subject mask', 'Depth'],
      }
      for (const [name, layers] of Object.entries(drawnLayers)) {
        await openShot(page, demo, name)
        for (const layer of layers) {
          await layerButton(page, layer).click()
          await expect(legend(page)).toBeVisible()
          await settled(page)
          await expect(tags(page).first()).toBeVisible()
          await tagsApart(page)
        }
      }
    })

    test('the row and the legend do not scroll sideways', async ({ page, demo }) => {
      await openShot(page, demo, FOREST)
      await layerButton(page, 'Subject mask').click()
      await settled(page)
      const fits = await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      )
      expect(fits).toBe(true)
    })
  })
}

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('the row is three buttons that take a press over 52px, with no keycaps', async ({
    page,
    demo,
  }) => {
    await openShot(page, demo, CAFE)
    const buttons = row(page).getByRole('button')
    await expect(buttons).toHaveCount(3)
    for (const button of await buttons.all()) {
      const box = (await button.boundingBox())!
      expect(box.height).toBe(36)
      const reach = await button.evaluate((element) => {
        const after = getComputedStyle(element, '::after')
        return (
          element.getBoundingClientRect().height - parseFloat(after.top) - parseFloat(after.bottom)
        )
      })
      expect(reach).toBeGreaterThanOrEqual(52)
      await expect(button.locator('kbd')).toBeHidden()
    }
  })
})

// W15 (#81): any layer key shows its layer at once, whatever layer is shown, in the shot view and
// in the large view, and the key of the layer shown hides it.
test.describe('a layer key switches straight to its layer', () => {
  const layers = { o: 'objects', s: 'mask', d: 'depth' } as const
  for (const [from, to] of [
    ['d', 'o'],
    ['d', 's'],
    ['o', 'd'],
    ['o', 's'],
    ['s', 'o'],
    ['s', 'd'],
  ] as const) {
    test(`${from.toUpperCase()} then ${to.toUpperCase()}, in the shot view and the large view`, async ({
      page,
      demo,
    }) => {
      await openShot(page, demo, CAFE)
      await page.keyboard.press(from)
      await expect(drawn(page)).toHaveAttribute('data-layer', layers[from])
      await page.keyboard.press(to)
      await expect(drawn(page)).toHaveAttribute('data-layer', layers[to])
      await page.keyboard.press(to)
      await expect(drawn(page)).toHaveCount(0)

      await page.keyboard.press('e')
      await expect(page.locator('[data-part="large-photo"]')).toBeVisible()
      await page.keyboard.press(from)
      await expect(largeDrawn(page)).toHaveAttribute('data-layer', layers[from])
      await page.keyboard.press(to)
      await expect(largeDrawn(page)).toHaveAttribute('data-layer', layers[to])
      await page.keyboard.press(to)
      await expect(largeDrawn(page)).toHaveCount(0)
    })
  }

  test('G then S still goes to Settings from the shot view and the large view', async ({
    page,
    demo,
  }) => {
    for (const large of [false, true]) {
      await openShot(page, demo, CAFE)
      if (large) {
        await page.keyboard.press('e')
        await expect(page.locator('[data-part="large-photo"]')).toBeVisible()
      }
      await page.keyboard.press('g')
      await page.keyboard.press('s')
      await expect(page).toHaveURL(`${demo.url}/settings`)
      await expect(page.locator('[data-part="overlay"]')).toHaveCount(0)
    }
  })

  /** Holds every overlay request back until `release` is called. */
  async function holdOverlays(page: Page): Promise<() => void> {
    let release!: () => void
    const held = new Promise<void>((done) => (release = done))
    await page.route('**/api/shots/*/overlay', async (route) => {
      await held
      await route.continue()
    })
    return release
  }

  // John's report: with Depth on, O pressed on the next shot before its overlay had come did
  // nothing, and Depth came up once it had.
  test('a key pressed while the next shot’s overlay loads takes effect when it comes', async ({
    page,
    demo,
  }) => {
    await openShot(page, demo, CAFE)
    await page.keyboard.press('d')
    await expect(drawn(page)).toHaveAttribute('data-layer', 'depth')
    const release = await holdOverlays(page)

    await page.keyboard.press('l')
    await expect(page).not.toHaveURL(new RegExp(`/shots/${await shotId(demo, CAFE)}$`))
    await expect(row(page)).toHaveCount(0)
    await page.keyboard.press('o')
    release()
    await expect(row(page)).toBeVisible()
    await expect(drawn(page)).toHaveAttribute('data-layer', 'objects')
  })

  test('the same in the large view over the contact sheet', async ({ page, demo }) => {
    await openShot(page, demo, CAFE)
    await page.keyboard.press('Escape')
    await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}$`))
    await page.keyboard.press('e')
    await expect(page.locator('[data-part="large-photo"]')).toBeVisible()
    await page.keyboard.press('d')
    await expect(largeDrawn(page)).toHaveAttribute('data-layer', 'depth')
    const release = await holdOverlays(page)

    await page.keyboard.press('l')
    await expect(largeDrawn(page)).toHaveCount(0)
    await page.keyboard.press('o')
    release()
    await expect(largeDrawn(page)).toHaveAttribute('data-layer', 'objects')
  })
})

// W16 and W17 (#81, D36 to D39): the depth colours belong to the reviewer's account, not to the
// browser: Settings keeps them on the server, and every browser draws them.
test.describe('the depth colours', () => {
  test('shade each band in three hues by default, and name them in the legend with chips', async ({
    page,
    demo,
  }) => {
    await openShot(page, demo, CAFE)
    await page.keyboard.press('d')
    await expect(drawn(page)).toHaveAttribute('data-depth-colours', 'hues')
    await expect(fills(page)).toHaveCount(3)
    await expect(fills(page).first()).toHaveAttribute('fill-rule', 'evenodd')
    expect(await fillColours(page)).toEqual(COLOURS.hues)
    await expect(drawn(page).locator('path.ink')).toHaveCount(0)
    // The tags and the legend carry the chips, in their ink rings.
    await expect(tags(page).locator('.band-chip')).toHaveCount(3)
    await expect(legend(page).locator('[data-part="overlay-band"] .band-chip')).toHaveCount(3)
    const fillOpacity = await drawn(page)
      .locator('[data-part="overlay-fills"]')
      .evaluate((group) => getComputedStyle(group).opacity)
    expect(fillOpacity).toBe('0.4')
  })

  for (const colours of ['hues', 'ramp'] as const) {
    test(`leave no seam of the photo where two bands meet, in ${colours}`, async ({
      page,
      freshDemo,
    }) => {
      if (colours === 'ramp') await keepColours(freshDemo, 'ramp')
      await openShot(page, freshDemo, CAFE)
      await page.keyboard.press('d')
      await expect(drawn(page)).toHaveAttribute('data-depth-colours', colours)
      // Opaque areas in one group that carries the opacity, so overlaps never double up; each
      // area stroked in its own hue, so neighbours overlap across the hairline between them.
      const group = drawn(page).locator('[data-part="overlay-fills"]')
      expect(await group.evaluate((g) => getComputedStyle(g).opacity)).toBe(
        colours === 'hues' ? '0.4' : '0.35',
      )
      const styles = await fills(page).evaluateAll((paths) =>
        paths.map((path) => {
          const style = getComputedStyle(path)
          return {
            band: path.getAttribute('data-band'),
            opaque: style.opacity === '1' && style.fillOpacity === '1',
            strokedInItsHue: style.stroke === style.fill,
            width: style.strokeWidth,
            scales: style.vectorEffect !== 'non-scaling-stroke',
            joins: style.strokeLinejoin,
          }
        }),
      )
      expect(styles.map((style) => style.band)).toEqual(['background', 'middle', 'foreground'])
      for (const style of styles) {
        expect(style).toMatchObject({
          opaque: true,
          strokedInItsHue: true,
          width: '1.5px',
          scales: false,
          joins: 'round',
        })
      }
      // Measured: the areas drawn opaque over two page colours. A pixel that changes with the
      // colour under it is one no area covers.
      await page.addStyleTag({
        content: `[data-part="detail-photo"] img { visibility: hidden !important }
          [data-part="overlay-tag"], [data-part="detail-photo"] > [data-part="tag"] { display: none !important }
          .overlay-lines .bands { opacity: 1 !important }
          .overlay-lines .halo, .overlay-lines .ink { display: none !important }`,
      })
      const box = (await drawn(page).boundingBox())!
      const clip = {
        x: Math.ceil(box.x) + 1,
        y: Math.ceil(box.y) + 1,
        width: Math.floor(box.width) - 3,
        height: Math.floor(box.height) - 3,
      }
      const under = async (colour: string): Promise<string> => {
        await drawn(page).evaluate((root, c) => {
          ;(root as HTMLElement).style.setProperty('background', c, 'important')
        }, colour)
        return (await page.screenshot({ clip })).toString('base64')
      }
      const [green, magenta] = [await under('rgb(0, 255, 0)'), await under('rgb(255, 0, 255)')]
      const uncovered = await page.evaluate(
        async ([a, b]) => {
          const read = async (png: string): Promise<Uint8ClampedArray> => {
            const image = new Image()
            image.src = `data:image/png;base64,${png}`
            await image.decode()
            const canvas = document.createElement('canvas')
            canvas.width = image.width
            canvas.height = image.height
            const context = canvas.getContext('2d')!
            context.drawImage(image, 0, 0)
            return context.getImageData(0, 0, canvas.width, canvas.height).data
          }
          const [x, y] = [await read(a!), await read(b!)]
          let count = 0
          for (let i = 0; i < x.length; i += 4) {
            if (Math.abs(x[i]! - y[i]!) + Math.abs(x[i + 1]! - y[i + 1]!) > 12) count++
          }
          return count
        },
        [green, magenta],
      )
      expect(uncovered).toBe(0)
    })
  }

  /** Opens Settings and switches the depth colours with the row's one button. */
  async function switchInSettings(page: Page, demo: Demo, to: 'hues' | 'ramp'): Promise<void> {
    await page.goto(`${demo.url}/settings`)
    const button = page.locator('#settings-depth-colours')
    const words = { hues: 'Use three hues', ramp: 'Use pale-to-deep colours' }
    const name = { hues: 'Three hues', ramp: 'Pale to deep: far to near' }
    await expect(button).toHaveText(words[to])
    await button.click()
    await expect(page.locator('#settings-account')).toContainText(name[to])
    await expect(button).toHaveText(words[to === 'hues' ? 'ramp' : 'hues'])
  }

  async function seesColours(page: Page, demo: Demo, colours: 'hues' | 'ramp'): Promise<void> {
    await openShot(page, demo, CAFE)
    await page.keyboard.press('d')
    await expect(drawn(page)).toHaveAttribute('data-depth-colours', colours)
    await expect(fills(page)).toHaveCount(3)
    expect(await fillColours(page)).toEqual(COLOURS[colours])
    // The line where two bands meet comes with pale to deep only.
    if (colours === 'ramp') {
      await expect(drawn(page).locator('path.ink.band')).not.toHaveCount(0)
    } else await expect(drawn(page).locator('path.ink')).toHaveCount(0)
    await expect(legend(page)).toContainText(
      colours === 'ramp'
        ? 'Colours: pale to deep. Change them in Settings.'
        : 'Colours: three hues. Change them in Settings.',
    )
  }

  async function freshBrowser(browser: Browser, demo: Demo): Promise<Page> {
    const context = await browser.newContext()
    await signIn(context, demo)
    return context.newPage()
  }

  test('switched in Settings, show on the overlay, after a reload, and in another browser', async ({
    page,
    browser,
    freshDemo,
  }) => {
    await seesColours(page, freshDemo, 'hues')

    await switchInSettings(page, freshDemo, 'ramp')
    // The server keeps it for the account.
    expect(await (await freshDemo.fetch('/api/preferences')).json()).toEqual({
      depth_colours: 'ramp',
    })
    await seesColours(page, freshDemo, 'ramp')

    await page.reload()
    await expect(row(page)).toBeVisible()
    await page.keyboard.press('d')
    await expect(drawn(page)).toHaveAttribute('data-depth-colours', 'ramp')

    // A browser that never opened Settings, with nothing in its storage: the account's colours.
    const other = await freshBrowser(browser, freshDemo)
    await seesColours(other, freshDemo, 'ramp')
    // Nothing in this browser's storage carries the colours: they came from the account.
    expect(
      await other.evaluate(() => Object.keys(localStorage).filter((key) => /depth/i.test(key))),
    ).toEqual([])
    await other.goto(`${freshDemo.url}/settings`)
    await expect(other.locator('#settings-account')).toContainText('Pale to deep: far to near')
    await other.context().close()

    // And back.
    await switchInSettings(page, freshDemo, 'hues')
    await seesColours(page, freshDemo, 'hues')
  })

  test('stay as they were, with a message, when the server turns the change down', async ({
    page,
    freshDemo,
  }) => {
    // A real server refuses only a value the app never sends, so the refusal is made here.
    await page.route('**/api/preferences', async (route) => {
      if (route.request().method() !== 'PUT') return route.continue()
      await route.fulfill({
        status: 422,
        json: {
          error: { code: 'preference_invalid', message: 'No such colours.', hint: 'Use hues.' },
        },
      })
    })
    await page.goto(`${freshDemo.url}/settings`)
    await page.locator('#settings-depth-colours').click()
    const alert = page.locator('#settings-account [role="alert"]')
    await expect(alert).toContainText('The depth colours weren’t changed.')
    await expect(alert).toContainText('No such colours. Use hues.')
    await expect(page.locator('#settings-account')).toContainText('Three hues')
    expect(await (await freshDemo.fetch('/api/preferences')).json()).toEqual({
      depth_colours: 'hues',
    })
  })

  test('fall back to three hues and say nothing when the preferences do not load', async ({
    page,
    demo,
  }) => {
    await page.route('**/api/preferences', (route) => route.abort())
    await openShot(page, demo, CAFE)
    await page.keyboard.press('d')
    await expect(drawn(page)).toHaveAttribute('data-depth-colours', 'hues')
    await expect(errorBanners(page)).toHaveCount(0)
  })
})
