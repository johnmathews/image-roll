// W11 criterion 4: axe finds no violation on each screen in dark and light, and no screen
// scrolls sideways at 375px.
//
// Adapted from the design-system skill's templates/a11y.spec.ts. Its two lessons are kept:
// - Measuring right after a theme switch or a focus change can read a half-way value, so every
//   check waits for fonts and for every animation to finish (`settled`).
// - The theme is flipped directly on <html>, the way the app does it.
//
// DARK matches the selector tokens.css was generated with: [data-theme="dark"]. If the two
// disagreed, the flip would change nothing and every "dark" audit would quietly re-run light.
// The first test below exists to fail in exactly that case.
import type { Page } from '@playwright/test'

import { violations } from './support/axe.ts'
import { type Demo, imageRoll, startDemo } from './support/demo.ts'
import {
  apiRoll,
  DEMO_ROLL,
  expect,
  openSheet,
  picturesArrived,
  readingOrder,
  settled,
  sheetUrl,
  showing,
  signIn,
  signOut,
  test,
} from './support/fixtures.ts'
import { approve, close, decide, keepAllBut, uploadedNotClosed } from './support/pipeline.ts'

const DARK = { attribute: 'data-theme' } as const
const THEMES = ['light', 'dark'] as const

async function setTheme(page: Page, theme: 'light' | 'dark'): Promise<void> {
  await page.evaluate(({ dark, to }) => document.documentElement.setAttribute(dark.attribute, to), {
    dark: DARK,
    to: theme,
  })
  await settled(page)
}

/**
 * True when neither the page nor any box that scrolls inside it scrolls sideways. The Presets
 * page's row of photos is the one box that is made to (components/PhotoRow/README.md).
 */
const fitsItsWidth = (page: Page): Promise<boolean> =>
  page.evaluate(
    () =>
      document.documentElement.scrollWidth <= window.innerWidth &&
      [...document.querySelectorAll('body *')].every((element) => {
        if (element.matches('[data-part="photo-row"]')) return true
        const scrolls = ['auto', 'scroll'].includes(getComputedStyle(element).overflowX)
        return !scrolls || element.scrollWidth <= element.clientWidth + 1
      }),
  )

/** Each screen of the app, and how to get it on the page. */
/**
 * Opens the scoring weights' panel and moves the sharpness slider to 0, so the panel shows a
 * preview, its list of groups and the sheet's moved picks (mockup 261217-weight-sliders, A).
 */
async function openWeights(page: Page, demo: Demo): Promise<void> {
  await openSheet(page, demo)
  await page.locator('#weights-toggle').click()
  await page.locator('#weight-sharpness').focus()
  await page.keyboard.press('Home')
  await expect(page.locator('[data-part="weights-message"] [data-part="heading"]')).toHaveText(
    /^Suggestions change in \d+ of \d+ groups$/,
  )
  await page.locator('[data-part="weights-groups"] summary').click()
  await expect(page.locator('[data-part="pick-move"]').first()).toBeVisible()
}

const openPresets = async (page: Page, demo: Demo): Promise<void> => {
  await page.goto(`${demo.url}/presets`)
  await expect(page.locator('[data-part="photo-title"]')).toHaveText(
    showing('Faded green', 'DSCF4103'),
  )
  await picturesArrived(page)
}

const SCREENS: { name: string; open: (page: Page, demo: Demo) => Promise<void> }[] = [
  {
    name: 'the contact sheet with the scoring weights beside it and a preview',
    open: openWeights,
  },
  {
    name: 'the contact sheet, with two kept shots and the toast',
    open: async (page, demo) => {
      await openSheet(page, demo)
      // P keeps and moves on.
      await page.keyboard.press('p')
      await page.keyboard.press('p')
      await expect(page.locator('[data-part="toast"]')).toBeVisible()
      await expect(page.locator('svg.pencil[data-state="keep"]')).toHaveCount(2)
    },
  },
  {
    name: 'the contact sheet after a keep is cleared, with its toast',
    open: async (page, demo) => {
      await openSheet(page, demo)
      await page.keyboard.press('p')
      await page.keyboard.press('h') // P moved on: back to the kept shot
      await page.keyboard.press('u')
      await expect(page.locator('[data-part="toast"]')).toContainText('Cleared the keep')
      await expect(page.locator('svg.pencil[data-state="keep"]')).toHaveCount(0)
    },
  },
  {
    name: 'the contact sheet with the groups side by side and the largest photos',
    open: async (page, demo) => {
      await openSheet(page, demo)
      await page.keyboard.press('v')
      for (let press = 0; press < 3; press += 1) await page.keyboard.press('=')
      await expect(page.locator('[data-shot-id]').first()).toBeVisible()
    },
  },
  {
    name: 'Kept only, with the photos that were kept',
    open: async (page, demo) => {
      const order = readingOrder(await apiRoll(demo))
      await decide(demo, [order[0]!.id, order[4]!.id], 'keep')
      await openSheet(page, demo)
      await page.locator('#kept-only').click()
      await expect(page.locator('[data-shot-id]:visible')).toHaveCount(2)
    },
  },
  {
    name: 'Kept only with nothing kept',
    open: async (page, demo) => {
      await openSheet(page, demo)
      await page.locator('#kept-only').click()
      await expect(page.locator('[data-shot-id]:visible')).toHaveCount(0)
    },
  },
  {
    name: 'the contact sheet at its end, with the videos and the shots with no preview',
    open: async (page, demo) => {
      await openSheet(page, demo)
      await page.keyboard.press('h')
      for (let press = 0; press < 60; press += 1) await page.keyboard.press('l')
      await expect(page.locator('section.shot-group').last()).toBeInViewport()
    },
  },
  {
    name: 'the second step of Approve roll, with three shots kept',
    open: async (page, demo) => {
      const order = readingOrder(await apiRoll(demo))
      await decide(demo, [order[0]!.id, order[2]!.id, order[5]!.id], 'keep')
      await openSheet(page, demo)
      await page.getByRole('button', { name: 'Approve roll' }).click()
      await expect(page.getByRole('button', { name: 'Approve 3 shots' })).toBeVisible()
      await expect(page.getByRole('button', { name: 'Show discarded' })).toBeVisible()
      await expect(page.getByRole('button', { name: 'Cancel' })).toBeFocused()
    },
  },
  {
    name: 'the second step of Approve roll, with no shot kept',
    open: async (page, demo) => {
      await openSheet(page, demo)
      await page.getByRole('button', { name: 'Approve roll' }).click()
      await expect(page.getByRole('button', { name: 'Approve and upload nothing' })).toBeVisible()
      await expect(page.getByRole('button', { name: 'Cancel' })).toBeFocused()
    },
  },
  {
    name: 'the second step of Approve roll, showing only the discarded shots',
    open: async (page, demo) => {
      const order = readingOrder(await apiRoll(demo))
      await keepAllBut(demo, order, [order[0]!.id, order[1]!.id])
      await openSheet(page, demo)
      await expect(page.locator('[data-count="kept"] b')).toHaveText(String(order.length - 2))
      await page.getByRole('button', { name: 'Approve roll' }).click()
      await page.getByRole('button', { name: 'Show discarded' }).click()
      await expect(page.locator('[data-part="showing"]')).toBeVisible()
      await expect(page.locator('[data-shot-id]')).toHaveCount(2)
    },
  },
  {
    name: 'the second confirmation of a roll with no shot kept',
    open: async (page, demo) => {
      await openSheet(page, demo)
      await page.getByRole('button', { name: 'Approve roll' }).click()
      await page.getByRole('button', { name: 'Approve and upload nothing' }).click()
      await expect(page.getByRole('button', { name: 'Approve and keep nothing' })).toBeVisible()
      await expect(page.getByRole('button', { name: 'Cancel' })).toBeFocused()
    },
  },
  {
    name: 'two decisions that were not saved, with Approve roll off',
    open: async (page, demo) => {
      await openSheet(page, demo)
      await page.route('**/api/shots/*/decision', (route) =>
        route.fulfill({
          status: 503,
          json: {
            error: {
              code: 'catalogue_busy',
              message: 'Another process holds the catalogue.',
              hint: 'Try again.',
            },
          },
        }),
      )
      await page.keyboard.press('p')
      await page.keyboard.press('p')
      await expect(page.getByRole('alert')).toHaveCount(2)
      await expect(page.locator('[data-part="refused"]')).toHaveCount(2)
      await expect(page.getByRole('button', { name: 'Approve roll' })).toBeDisabled()
    },
  },
  {
    name: 'the shot detail view',
    open: async (page, demo) => {
      await openSheet(page, demo)
      await page.keyboard.press('Enter')
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
      await expect(page.getByText('Sharpness')).toBeVisible()
    },
  },
  {
    name: 'the shot detail view of a video',
    open: async (page, demo) => {
      await openSheet(page, demo)
      await page.keyboard.press('h')
      for (let press = 0; press < 60; press += 1) await page.keyboard.press('l')
      await page.keyboard.press('Enter')
      await expect(page.getByText('Videos are not scored.')).toBeVisible()
    },
  },
  {
    name: 'the command palette',
    open: async (page, demo) => {
      await openSheet(page, demo)
      await page.keyboard.press('Control+k')
      await expect(page.getByRole('dialog')).toBeVisible()
    },
  },
  {
    name: 'the command palette with nothing found',
    open: async (page, demo) => {
      await openSheet(page, demo)
      await page.keyboard.press('Control+k')
      await page.keyboard.type('aprove')
      await expect(page.getByRole('dialog')).toContainText('No command or roll matches')
    },
  },
  {
    name: 'the roll list as a screen of its own',
    open: async (page, demo) => {
      await page.goto(`${demo.url}/rolls`)
      // The one roll. Below 1000px the account's rows follow it, in a navigation of their own.
      await expect(
        page.getByRole('main').getByRole('navigation', { name: 'Rolls' }).getByRole('link'),
      ).toHaveCount(1)
    },
  },
  {
    name: 'the Profile page',
    open: async (page, demo) => {
      await page.goto(`${demo.url}/profile`)
      await expect(page.locator('#profile-title')).toBeFocused()
      await expect(page.locator('#profile-facts')).toContainText('The one set in the settings file')
    },
  },
  {
    name: 'the Profile page after a change the browser turned down',
    open: async (page, demo) => {
      await page.goto(`${demo.url}/profile`)
      await page.getByLabel('Current password', { exact: true }).fill('demo-password')
      await page.getByLabel('New password', { exact: true }).fill('nine char')
      await page.getByLabel('New password again', { exact: true }).fill('nine char')
      await page.getByRole('button', { name: 'Change password' }).click()
      await expect(page.getByRole('alert')).toContainText('The password wasn’t changed.')
    },
  },
  {
    name: 'the Profile page after a change',
    open: async (page, demo) => {
      await page.goto(`${demo.url}/profile`)
      await page.getByLabel('Current password', { exact: true }).fill('demo-password')
      await page.getByLabel('New password', { exact: true }).fill('a long new pass phrase')
      await page.getByLabel('New password again', { exact: true }).fill('a long new pass phrase')
      await page.getByRole('button', { name: 'Change password' }).click()
      await expect(page.locator('#password-result')).toContainText('Password changed.')
    },
  },
  {
    name: 'the Settings page',
    open: async (page, demo) => {
      await page.goto(`${demo.url}/settings`)
      await expect(page.locator('#settings-server')).toContainText('IMAGE_ROLL_PHOTOS_ROOT')
    },
  },
  {
    name: 'the Presets page on a photo that fails',
    open: openPresets,
  },
  {
    name: 'the Presets page with the difference map, zoomed to the worst spot',
    open: async (page, demo) => {
      await openPresets(page, demo)
      await page.keyboard.press('d')
      await page.keyboard.press('w')
      await expect(page.locator('[data-part="map-legend"]')).toBeVisible()
      await expect(page.locator('[data-part="zoom"]')).toHaveText('4×')
    },
  },
  {
    name: 'the Presets page with the split line',
    open: async (page, demo) => {
      await openPresets(page, demo)
      await page.keyboard.press('s')
      await expect(page.getByRole('slider')).toBeVisible()
    },
  },
  {
    name: 'the Presets page on a photo that can’t be compared',
    open: async (page, demo) => {
      await openPresets(page, demo)
      await page.keyboard.press('j')
      await page.keyboard.press('l')
      await expect(page.locator('[data-part="why"]')).toContainText('do not show the same photo')
    },
  },
  {
    name: 'the view that defines a preset, with a slider moved',
    open: async (page, demo) => {
      await openPresets(page, demo)
      await page.keyboard.press('a')
      await page.getByRole('slider', { name: 'Shadows' }).fill('30')
      await expect(page.locator('[data-part="sliders-said"]')).toHaveText('Not saved yet.')
    },
  },
  {
    name: 'the view that defines a preset, on its Curve tab with a point and a toast',
    open: async (page, demo) => {
      await openPresets(page, demo)
      await page.keyboard.press('a')
      await page.getByRole('slider', { name: 'Shadows' }).fill('30')
      await page.getByRole('tab', { name: 'Curve' }).click()
      await page.getByRole('button', { name: 'Add point' }).click()
      await page.getByRole('button', { name: 'Add point' }).click()
      await page.getByRole('button', { name: 'Remove point' }).click()
      await expect(page.locator('[data-part="tones-before"]')).toHaveAttribute('d', /L/)
      await expect(page.locator('[data-part="toast"]')).toBeVisible()
    },
  },
  {
    name: 'the view that defines a preset, with a black point and the clipped tones',
    open: async (page, demo) => {
      await openPresets(page, demo)
      await page.keyboard.press('a')
      // On a phone the points have a tab of their own.
      const phone = page.viewportSize()!.width < 640
      await page.getByRole('tab', { name: phone ? 'Clipping' : 'Curve' }).click()
      await page.getByRole('slider', { name: 'Black point' }).fill('40')
      await page.getByRole('button', { name: 'Show clipping' }).click()
      await expect(page.locator('[data-part="define-view"] filter[id*="-b40-"]')).not.toHaveCount(0)
    },
  },
  {
    name: 'the view that defines a preset, with a photo open',
    open: async (page, demo) => {
      await openPresets(page, demo)
      await page.keyboard.press('a')
      await page.locator('[data-part="pair"]').first().click()
      await page.getByRole('slider', { name: 'Shadows' }).fill('30')
      await picturesArrived(page)
    },
  },
  {
    name: 'the Presets page before the first check',
    open: async (page, demo) => {
      await page.route('**/api/presets', async (route) => {
        const answer = await route.fetch()
        const check = (await answer.json()) as Record<string, unknown>
        await route.fulfill({ json: { ...check, finished_at: null, presets: [] } })
      })
      await page.goto(`${demo.url}/presets`)
      await expect(page.getByRole('heading', { name: 'No results yet' })).toBeVisible()
    },
  },
  {
    name: 'the Presets page while the server does not answer',
    open: async (page, demo) => {
      await page.route('**/api/presets', (route) => route.abort())
      await page.goto(`${demo.url}/presets`)
      await expect(page.getByRole('alert')).toBeVisible()
    },
  },
  {
    name: 'a roll that does not exist',
    open: async (page, demo) => {
      await page.goto(`${demo.url}/rolls/2020-01-01_nothing_01`)
      await expect(page.getByRole('alert')).toBeVisible()
    },
  },
  {
    name: 'a decision that was not saved',
    open: async (page, demo) => {
      await openSheet(page, demo)
      await page.route('**/api/shots/*/decision', (route) => route.abort())
      await page.keyboard.press('h')
      await page.keyboard.press('p')
      await expect(page.getByRole('alert')).toBeVisible()
    },
  },
  {
    name: 'the server not answering',
    open: async (page, demo) => {
      await page.route('**/api/**', (route) => route.abort())
      await page.goto(demo.url)
      await expect(page.getByRole('alert')).toBeVisible()
    },
  },
  {
    name: 'the login screen',
    open: async (page, demo) => {
      await signOut(page.context())
      await page.goto(demo.url)
      await expect(page.getByLabel('User name')).toBeFocused()
    },
  },
  {
    name: 'the login screen after a failed login',
    open: async (page, demo) => {
      await signOut(page.context())
      await page.goto(demo.url)
      await page.getByLabel('User name').fill('demo')
      await page.getByLabel('Password').fill('not-the-password')
      await page.getByRole('button', { name: 'Log in' }).click()
      await expect(page.getByRole('alert')).toContainText('The login didn’t work.')
      await expect(page.getByLabel('Password')).toBeFocused()
    },
  },
  {
    name: 'the login screen while the server holds logins back',
    open: async (page, demo) => {
      await signOut(page.context())
      await page.goto(demo.url)
      // The server's own refusal of a held login (docs/api.md §4.10), with a wait long enough
      // to look at. login.spec.ts counts a real hold down against the real server.
      await page.route('**/api/session', (route) =>
        route.request().method() === 'POST'
          ? route.fulfill({
              status: 429,
              headers: { 'Retry-After': '30' },
              json: {
                error: {
                  code: 'login_held',
                  message: 'Couldn’t log in: the server takes no login for another 30 seconds.',
                  hint: 'Wait 30 seconds, then try again.',
                  retry_after_seconds: 30,
                  failures_before_wait: 5,
                },
              },
            })
          : route.continue(),
      )
      await page.getByLabel('User name').fill('demo')
      await page.getByLabel('Password').fill('demo-password')
      await page.getByLabel('Password').press('Enter')
      await expect(page.getByRole('alert')).toContainText('The login is paused.')
      await expect(page.locator('#login-countdown')).toContainText('seconds left')
      await expect(page.getByRole('button', { name: 'Log in' })).toBeDisabled()
    },
  },
]

test('switching to dark changes the page (DARK matches tokens.css)', async ({ page, demo }) => {
  await page.goto(sheetUrl(demo))
  // The token itself, not a painted colour: an app may put its background on <html> or <body>.
  const canvas = () =>
    page.evaluate(() =>
      getComputedStyle(document.documentElement).getPropertyValue('--canvas').trim(),
    )
  await setTheme(page, 'light')
  const light = await canvas()
  await setTheme(page, 'dark')
  expect(await canvas(), '--canvas is identical in both themes').not.toBe(light)
})

for (const screen of SCREENS) {
  for (const theme of THEMES) {
    test(`${screen.name}: no WCAG A or AA violation in ${theme}`, async ({ page, freshDemo }) => {
      await screen.open(page, freshDemo)
      await setTheme(page, theme)
      expect(await violations(page)).toEqual([])
    })
  }

  test(`${screen.name}: does not scroll sideways at 375px`, async ({ page, freshDemo }) => {
    await page.setViewportSize({ width: 375, height: 760 })
    await screen.open(page, freshDemo)
    await settled(page)
    expect(await fitsItsWidth(page)).toBe(true)
  })
}

// The phone's own controls exist only below 640px: the bar with "Open shot", and next and
// previous under the photo. The screens above are audited at a desktop's width.
test.describe('at 390px', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  const screens: { name: string; open: (page: Page, demo: Demo) => Promise<void> }[] = [
    {
      name: 'the contact sheet with the phone’s bar',
      open: async (page, demo) => {
        await openSheet(page, demo)
        await expect(page.getByRole('button', { name: 'Open shot' })).toBeVisible()
      },
    },
    {
      name: 'the scoring weights above the contact sheet',
      open: openWeights,
    },
    {
      name: 'the Rolls screen with the account’s rows at its foot',
      open: async (page, demo) => {
        await page.goto(`${demo.url}/rolls`)
        await expect(
          page.getByRole('main').getByRole('navigation', { name: 'Account' }),
        ).toBeVisible()
      },
    },
    {
      name: 'the Profile page',
      open: async (page, demo) => {
        await page.goto(`${demo.url}/profile`)
        await expect(page.locator('#profile-title')).toBeFocused()
      },
    },
    {
      name: 'the Settings page',
      open: async (page, demo) => {
        await page.goto(`${demo.url}/settings`)
        await expect(page.locator('#settings-server')).toBeVisible()
      },
    },
    {
      name: 'the Presets page',
      open: openPresets,
    },
    {
      name: 'the shot detail view with next and previous under the photo',
      open: async (page, demo) => {
        await openSheet(page, demo)
        await page.keyboard.press('Enter')
        await expect(page.getByRole('button', { name: 'Previous shot' })).toBeDisabled()
        await expect(page.getByRole('button', { name: 'Next shot' })).toBeEnabled()
        await expect(page.getByText('Sharpness')).toBeVisible()
      },
    },
  ]
  for (const screen of screens) {
    for (const theme of THEMES) {
      test(`${screen.name}: no WCAG A or AA violation in ${theme}`, async ({ page, demo }) => {
        await screen.open(page, demo)
        await setTheme(page, theme)
        expect(await violations(page)).toEqual([])
      })
    }

    test(`${screen.name}: does not scroll sideways at 375px`, async ({ page, demo }) => {
      await page.setViewportSize({ width: 375, height: 760 })
      await screen.open(page, demo)
      await settled(page)
      expect(await fitsItsWidth(page)).toBe(true)
    })
  }
})

/** Every link and button of the top bar, the sheet's header and the shot view's head. */
const HEADER_CONTROLS = 'aside a, aside button, main header a, main header button'

/**
 * The controls whose press target is under 44px tall (or `least`), one "label, width x height" each: empty
 * when every one is tall enough. The height is measured, not read from a style: it is how far
 * above and below its middle the control is what a press lands on. A control may look smaller
 * than its target (components/Button/README.md).
 */
const smallTargets = (page: Page, selector: string, least = 44): Promise<string[]> =>
  page.evaluate(
    ([selector, least]) => {
      const found: string[] = []
      for (const control of document.querySelectorAll<HTMLElement>(selector)) {
        const box = control.getBoundingClientRect()
        if (box.width === 0 || box.height === 0) continue
        const x = box.left + box.width / 2
        const middle = box.top + box.height / 2
        const takes = (y: number): boolean => {
          const hit = document.elementFromPoint(x, y)
          return hit !== null && control.contains(hit)
        }
        let above = 0
        while (above < 60 && takes(middle - above - 1)) above += 1
        let below = 0
        while (below < 60 && takes(middle + below)) below += 1
        if (above + below < least) {
          found.push(`${control.textContent.trim()}, ${Math.round(box.width)} x ${above + below}`)
        }
      }
      return found
    },
    [selector, least] as const,
  )

test.describe('touch targets at 390px', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('the scoring weights’ buttons take a press over 44px of height or more', async ({
    page,
    freshDemo,
  }) => {
    await openWeights(page, freshDemo)
    await expect(page.locator('#weights-panel button')).toHaveText([
      'Reset to defaults',
      'Save weights',
    ])
    expect(await smallTargets(page, '#weights-panel button'), 'the weights panel').toEqual([])
  })

  test('every header control takes a press over 44px of height or more', async ({
    page,
    freshDemo,
  }) => {
    await openSheet(page, freshDemo)
    await expect(page.locator(HEADER_CONTROLS).filter({ visible: true })).toHaveText([
      'image-roll',
      'Rolls',
      'Search',
      'Commands',
      /^Kept only/,
      'Suggestions',
      'Approve roll',
    ])
    expect(await smallTargets(page, HEADER_CONTROLS), 'the contact sheet').toEqual([])

    // The confirm step has the most buttons a header holds, on two rows.
    await page.keyboard.press('p')
    await expect(page.locator('[data-count="kept"] b')).toHaveText('1')
    await page.getByRole('button', { name: 'Approve roll' }).click()
    await expect(page.locator('[data-part="approve-confirm"]').getByRole('button')).toHaveCount(3)
    expect(await smallTargets(page, HEADER_CONTROLS), 'the confirm step').toEqual([])
    await page.getByRole('button', { name: 'Cancel' }).click()

    await page.locator('[data-shot-id][aria-current="true"]').click()
    await expect(page.getByRole('button', { name: 'Back to contact sheet' })).toBeVisible()
    expect(await smallTargets(page, HEADER_CONTROLS), 'the shot detail view').toEqual([])
  })

  test('no two header controls share a press: each target is its own', async ({
    page,
    freshDemo,
  }) => {
    await openSheet(page, freshDemo)
    await page.keyboard.press('p')
    await page.getByRole('button', { name: 'Approve roll' }).click()
    const buttons = page.locator('[data-part="approve-confirm"]').getByRole('button')
    await expect(buttons).toHaveCount(3)
    // A press 21px above or below a button's middle still lands on that button.
    for (const button of await buttons.all()) {
      const box = (await button.boundingBox())!
      for (const dy of [-21, 21]) {
        const hit = await page.evaluate(
          ([x, y]) => document.elementFromPoint(x!, y!)?.closest('button')?.id ?? null,
          [box.x + box.width / 2, box.y + box.height / 2 + dy],
        )
        expect(hit).toBe(await button.getAttribute('id'))
      }
    }
  })

  test('the phone’s own buttons take a press over 48px in the bar’s two rows, and over 52px alone', async ({
    page,
    demo,
  }) => {
    await openSheet(page, demo)
    expect(await smallTargets(page, '[data-part="phone-bar"] button', 48)).toEqual([])
    await page.keyboard.press('Enter')
    await expect(page.getByRole('button', { name: 'Next shot' })).toBeVisible()
    expect(
      await smallTargets(page, '[data-part="phone-bar"] button:not([role="radio"])', 48),
    ).toEqual([])
    expect(await smallTargets(page, '[data-part="shot-nav"] button', 52)).toEqual([])
    // The star row above them: five 44px targets (mockup 261216-star-ratings, P2).
    await expect(page.locator('#phone-stars [role="radio"]')).toHaveCount(5)
    expect(await smallTargets(page, '#phone-stars [role="radio"]', 44)).toEqual([])
  })

  test('the large view’s keys take a press over 44px of height, each its own', async ({
    page,
    demo,
  }) => {
    await openSheet(page, demo)
    // A phone has no E: the palette is its way into the large view.
    await page.getByRole('button', { name: 'Commands' }).click()
    await page.getByRole('option', { name: 'View full screen' }).click()
    // The stars are hidden below 640px: a phone rates under the shot detail.
    await expect(page.locator('#large-stars')).toBeHidden()
    const keys = page.locator('[data-part="large-bar"] button:visible')
    // Next, Previous, Keep, Clear, Turn, Auto exposure, Edit and Back.
    await expect(keys).toHaveCount(8)
    await settled(page)
    expect(await smallTargets(page, '[data-part="large-bar"] button')).toEqual([])
    // A press 21px above or below a key's middle still lands on that key.
    for (const key of await keys.all()) {
      const box = (await key.boundingBox())!
      for (const dy of [-21, 21]) {
        const hit = await page.evaluate(
          ([x, y]) => document.elementFromPoint(x!, y!)?.closest('button')?.id ?? null,
          [box.x + box.width / 2, box.y + box.height / 2 + dy],
        )
        expect(hit).toBe(await key.getAttribute('id'))
      }
    }
  })

  // The check itself: it must fail when a control is too small, or it proves nothing.
  test('the check names a header control whose target is under 44px', async ({ page, demo }) => {
    await openSheet(page, demo)
    await page.addStyleTag({ content: 'aside a[href="/rolls"]::after { display: none }' })
    // The width is the text's, and differs by a pixel between machines. The height is the fault.
    const named = await smallTargets(page, HEADER_CONTROLS)
    expect(named).toHaveLength(1)
    expect(named[0]).toMatch(/^Rolls, \d+ x 28$/)
  })
})

test.describe('an approved roll', () => {
  let approved: Demo

  test.beforeAll(async () => {
    approved = await startDemo()
    const order = readingOrder(await apiRoll(approved))
    await decide(approved, [order[0]!.id, order[2]!.id], 'keep')
    const answer = await approved.fetch(`/api/rolls/${DEMO_ROLL}/approve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
    })
    if (!answer.ok) throw new Error(`approve answered ${answer.status}: ${await answer.text()}`)
  })
  test.afterAll(async () => {
    await approved.stop()
  })

  for (const theme of THEMES) {
    test(`no WCAG A or AA violation in ${theme}`, async ({ page }) => {
      await openSheet(page, approved)
      await expect(page.locator('[data-part="approve-result"]')).toBeVisible()
      await setTheme(page, theme)
      expect(await violations(page)).toEqual([])
    })
  }

  test('does not scroll sideways at 375px', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 760 })
    await openSheet(page, approved)
    expect(await fitsItsWidth(page)).toBe(true)
  })

  // W1: a screen reader reads the result as a heading and a list of facts, each one whole.
  test('reads the header’s result as a list of facts', async ({ page }) => {
    await openSheet(page, approved)
    const result = page.locator('[data-part="approve-result"]')
    await expect(result.getByRole('list')).toHaveCount(1)
    await expect(result.getByRole('listitem')).toHaveText([
      /^\d+ shots? (is|are) queued for upload to Immich\.$/,
      /^\d+ shots? (is|are) rejected\.$/,
      /^(Rejected shots are|The rejected shot is) deleted 14 days after the upload finishes\.$/,
      'Decisions on this roll can no longer change.',
    ])
  })
})

test.describe('a closed roll', () => {
  let closed: Demo
  let setAside: number

  test.beforeAll(async () => {
    closed = await startDemo()
    const order = readingOrder(await apiRoll(closed))
    setAside = order[1]!.id
    await keepAllBut(closed, order, [setAside])
    await approve(closed)
    await uploadedNotClosed(closed)
    await close(closed)
  })
  test.afterAll(async () => {
    await closed.stop()
  })

  const screens = [
    {
      name: 'the sheet',
      open: async (page: Page) => {
        await openSheet(page, closed)
        await expect(page.locator('[data-part="set-aside-path"]')).toBeVisible()
        await expect(page.locator('[data-shot-id] [data-part="set-aside"]')).toHaveCount(1)
      },
    },
    {
      name: 'a shot that was set aside',
      open: async (page: Page) => {
        await signIn(page.context(), closed)
        await page.goto(`${closed.url}/rolls/${DEMO_ROLL}/shots/${setAside}`)
        await expect(page.locator('[data-part="detail"] [data-part="set-aside"]')).toBeVisible()
      },
    },
  ]
  for (const screen of screens) {
    for (const theme of THEMES) {
      test(`${screen.name}: no WCAG A or AA violation in ${theme}`, async ({ page }) => {
        await screen.open(page)
        await setTheme(page, theme)
        expect(await violations(page)).toEqual([])
      })
    }

    test(`${screen.name}: does not scroll sideways at 375px`, async ({ page }) => {
      await page.setViewportSize({ width: 375, height: 760 })
      await screen.open(page)
      await settled(page)
      expect(await fitsItsWidth(page)).toBe(true)
    })
  }
})

// W31: the note that names the files immich-go left out, on a closed roll that
// `image-roll demo-upload` took past review with one file and with 14 left out.
test.describe('files not in Immich', () => {
  const rolls = { one: null as Demo | null, many: null as Demo | null }

  test.beforeAll(async () => {
    for (const leftOut of ['one', 'many'] as const) {
      const demo = await startDemo()
      await imageRoll(demo.root, ['demo-upload', leftOut])
      rolls[leftOut] = demo
    }
  })
  test.afterAll(async () => {
    await rolls.one?.stop()
    await rolls.many?.stop()
  })

  const openWith = async (page: Page, leftOut: 'one' | 'many'): Promise<void> => {
    await openSheet(page, rolls[leftOut]!)
    await expect(page.locator('#not-in-immich [data-part="not-in-immich-file"]')).toHaveCount(
      leftOut === 'one' ? 1 : 10,
    )
  }
  for (const leftOut of ['one', 'many'] as const) {
    for (const theme of THEMES) {
      test(`the note, ${leftOut}: no WCAG A or AA violation in ${theme}`, async ({ page }) => {
        await openWith(page, leftOut)
        await setTheme(page, theme)
        expect(await violations(page)).toEqual([])
      })
    }

    test(`the note, ${leftOut}: does not scroll sideways at 375px`, async ({ page }) => {
      await page.setViewportSize({ width: 375, height: 760 })
      await openWith(page, leftOut)
      await settled(page)
      expect(await fitsItsWidth(page)).toBe(true)
    })
  }

  test('the note with every file shown: no violation in either theme', async ({ page }) => {
    await openWith(page, 'many')
    await page.getByRole('button', { name: 'Show all 14 files' }).click()
    for (const theme of THEMES) {
      await setTheme(page, theme)
      expect(await violations(page), theme).toEqual([])
    }
  })

  test('“Show all 14 files” takes a press over 44px of height on a phone', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await openWith(page, 'many')
    // The note's facts are a list now (W1), so on a phone its button sits below the fold, and
    // the phone's bar would cover it at the bottom edge: it is measured in the middle.
    await page
      .getByRole('button', { name: 'Show all 14 files' })
      .evaluate((button) => button.scrollIntoView({ block: 'center' }))
    expect(await smallTargets(page, '#not-in-immich button')).toEqual([])
  })
})

test.describe('a card copy in progress', () => {
  let copying: Demo

  test.beforeAll(async () => {
    copying = await startDemo()
  })
  test.afterAll(async () => {
    await copying.stop()
  })

  // Each test writes its state just before it opens the page: a running state written once
  // reads as stalled 60 seconds later.
  const states = ['copying', 'removable', 'ready', 'stalled', 'failed'] as const
  const openWith = async (page: Page, state: (typeof states)[number]): Promise<void> => {
    await imageRoll(copying.root, ['demo-card', state, '--once'])
    await openSheet(page, copying)
    const shown = state === 'removable' ? 'analysing' : state === 'stalled' ? 'copying' : state
    await expect(page.locator('#card-progress')).toHaveAttribute('data-state', shown)
  }
  for (const state of states) {
    for (const theme of THEMES) {
      test(`the band, ${state}: no WCAG A or AA violation in ${theme}`, async ({ page }) => {
        await openWith(page, state)
        await setTheme(page, theme)
        expect(await violations(page)).toEqual([])
      })
    }

    test(`the band, ${state}: does not scroll sideways at 375px`, async ({ page }) => {
      await page.setViewportSize({ width: 375, height: 760 })
      await openWith(page, state)
      await settled(page)
      expect(await fitsItsWidth(page)).toBe(true)
    })
  }

  test('the band’s buttons take a press over 44px of height on a phone', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await openWith(page, 'ready')
    expect(await smallTargets(page, '#card-progress button')).toEqual([])
  })
})

test.describe('before the first roll', () => {
  let empty: Demo

  test.beforeAll(async () => {
    empty = await startDemo({ roll: false })
  })
  test.afterAll(async () => {
    await empty.stop()
  })

  for (const theme of THEMES) {
    test(`no WCAG A or AA violation in ${theme}`, async ({ page }) => {
      await signIn(page.context(), empty)
      await page.goto(empty.url)
      await expect(page.getByRole('main')).toContainText('No rolls yet.')
      await setTheme(page, theme)
      expect(await violations(page)).toEqual([])
    })
  }

  test('does not scroll sideways at 375px', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 760 })
    await signIn(page.context(), empty)
    await page.goto(empty.url)
    await expect(page.getByRole('main')).toContainText('No rolls yet.')
    expect(await fitsItsWidth(page)).toBe(true)
  })
})

test('the focus ring is a solid outline at a 2px offset: 2px on a control, 4px on the current shot', async ({
  page,
  demo,
}) => {
  await openSheet(page, demo)
  // Back from the focused shot through every control before it, then forward to the shot again.
  for (const key of ['Shift+Tab', 'Shift+Tab', 'Shift+Tab', 'Tab', 'Tab', 'Tab']) {
    await page.keyboard.press(key)
    await settled(page)
    const ring = await page.evaluate(() => {
      const active = document.activeElement
      if (active === null || active === document.body) return 'focus is on nothing'
      const style = getComputedStyle(active)
      const what = active.hasAttribute('data-shot-id') ? 'shot' : 'control'
      return `${what}: ${style.outlineStyle} ${style.outlineWidth} ${style.outlineOffset}`
    })
    expect(ring, `after ${key}`).toMatch(/^(control: solid 2px 2px|shot: solid 4px 2px)$/)
  }
  await expect(page.locator('[data-shot-id][aria-current="true"]')).toBeFocused()
})

// W16 and W17 (#81, mockup 261218-overlay-depth-fill, 3a): the Settings page with the depth
// colours switched to pale to deep, and with a change the server turned down, in both themes, at
// a desktop's width and at 390px. The row's button takes presses over 44px on a phone.
test.describe('the depth colours on the Settings page', () => {
  for (const viewport of [
    { name: 'desktop', width: 1000, height: 800 },
    { name: 'phone', width: 390, height: 844 },
  ]) {
    test.describe(`at ${viewport.width}px`, () => {
      test.use({ viewport: { width: viewport.width, height: viewport.height } })

      for (const theme of THEMES) {
        test(`switched to pale to deep: no WCAG A or AA violation in ${theme}`, async ({
          page,
          freshDemo,
        }) => {
          await page.goto(`${freshDemo.url}/settings`)
          await page.locator('#settings-depth-colours').click()
          await expect(page.locator('#settings-account')).toContainText('Pale to deep')
          await setTheme(page, theme)
          expect(await violations(page)).toEqual([])
          expect(await fitsItsWidth(page)).toBe(true)
        })

        test(`a change turned down: no WCAG A or AA violation in ${theme}`, async ({
          page,
          demo,
        }) => {
          // A real server refuses only a value the app never sends: the refusal is made here.
          await page.route('**/api/preferences', async (route) => {
            if (route.request().method() !== 'PUT') return route.continue()
            await route.fulfill({
              status: 422,
              json: { error: { code: 'preference_invalid', message: 'No.', hint: null } },
            })
          })
          await page.goto(`${demo.url}/settings`)
          await page.locator('#settings-depth-colours').click()
          await expect(page.locator('#settings-account [role="alert"]')).toBeVisible()
          await setTheme(page, theme)
          expect(await violations(page)).toEqual([])
          expect(await fitsItsWidth(page)).toBe(true)
        })
      }
    })
  }

  test('the button takes presses over 44px at 390px', async ({ page, demo }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto(`${demo.url}/settings`)
    const reach = await page.locator('#settings-depth-colours').evaluate((element) => {
      const after = getComputedStyle(element, '::after')
      return (
        element.getBoundingClientRect().height - parseFloat(after.top) - parseFloat(after.bottom)
      )
    })
    expect(reach).toBeGreaterThanOrEqual(44)
  })
})

// The view that defines a preset, where the panel lies over the photos on a phone, and its primary
// button under the pointer. That one is measured as the browser paints it. At 88% the label and
// the fill each take in some of what is behind, once. axe takes the 88% off the label twice there
// and reports 4.19 for the 4.80 on screen.
const contrast = (one: number[], other: number[]): number => {
  const light = (colour: number[]): number => {
    const [r, g, b] = colour.map((value) => {
      const part = value / 255
      return part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4
    })
    return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!
  }
  const [dark, bright] = [light(one), light(other)].sort((a, b) => a - b)
  return (bright! + 0.05) / (dark! + 0.05)
}
/** The colour of one point of the screen, from 0 to 255. */
async function painted(page: Page, x: number, y: number): Promise<number[]> {
  const shot = await page.screenshot({ clip: { x, y, width: 1, height: 1 } })
  return page.evaluate(
    async (data) => {
      const picture = await createImageBitmap(await (await fetch(data)).blob())
      const context = new OffscreenCanvas(1, 1).getContext('2d')!
      context.drawImage(picture, 0, 0)
      return [...context.getImageData(0, 0, 1, 1).data].slice(0, 3)
    },
    `data:image/png;base64,${shot.toString('base64')}`,
  )
}

test.describe('the view that defines a preset', () => {
  const moved = async (page: Page, demo: Demo): Promise<void> => {
    await openPresets(page, demo)
    await page.getByRole('link', { name: 'Define preset' }).click()
    await page.getByRole('slider', { name: 'Shadows' }).fill('30')
    await expect(page.locator('[data-part="sliders-said"]')).toHaveText('Not saved yet.')
  }

  for (const theme of THEMES) {
    test.describe(`in ${theme}`, () => {
      test('at 390px: no WCAG A or AA violation', async ({ page, demo }) => {
        await page.setViewportSize({ width: 390, height: 844 })
        await moved(page, demo)
        await setTheme(page, theme)
        expect(await violations(page)).toEqual([])
        expect(await fitsItsWidth(page)).toBe(true)

        await page.getByRole('tab', { name: 'Curve' }).click()
        await page.getByRole('button', { name: 'Add point' }).click()
        expect(await violations(page)).toEqual([])
        expect(await fitsItsWidth(page)).toBe(true)

        await page.getByRole('tab', { name: 'Clipping' }).click()
        await page.getByRole('slider', { name: 'White point' }).fill('20')
        await page.getByRole('button', { name: 'Show clipping' }).click()
        expect(await violations(page)).toEqual([])
        expect(await fitsItsWidth(page)).toBe(true)

        await page.locator('[data-part="pair"]').first().click()
        await picturesArrived(page)
        expect(await violations(page)).toEqual([])
        expect(await fitsItsWidth(page)).toBe(true)
      })

      test('with the pointer on Save: its label is painted at 4.5:1 or more', async ({
        page,
        demo,
      }) => {
        await moved(page, demo)
        await setTheme(page, theme)
        const save = page.getByRole('button', { name: 'Save changes' })
        await save.hover()
        await expect(save).toHaveCSS('opacity', '0.88')
        // A block of the label's colour stands for the inside of a letter, which is smoothed.
        await save.evaluate((button) => {
          const block = document.createElement('span')
          block.style.cssText = 'width: 12px; height: 12px; background: currentColor'
          button.append(block)
        })
        const block = (await save.locator('span').last().boundingBox())!
        const button = (await save.boundingBox())!
        const label = await painted(page, block.x + 5, block.y + 5)
        const fill = await painted(page, button.x + 4, button.y + 4)
        expect(contrast(label, fill)).toBeGreaterThanOrEqual(4.5)
      })
    })
  }
})
