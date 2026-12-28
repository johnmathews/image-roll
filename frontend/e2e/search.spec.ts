// W7 (mockup 261213-search, A): `/` opens the search panel. Shots come from the real demo
// server. The documentation server's states come from Playwright route mocks of image-roll's own
// /api/settings, /api/search/docs and /api/search/ask: no test here reaches a documentation
// server, and every request the page makes is checked to stay on the demo server.
import AxeBuilder from '@axe-core/playwright'
import type { Page, Route } from '@playwright/test'

import type { Demo } from './support/demo.ts'
import { apiRoll, DEMO_ROLL, expect, openSheet, settled, test } from './support/fixtures.ts'

const LINK_BASE = 'https://docs.example.test'

const panel = (page: Page) => page.locator('#search-panel')
const field = (page: Page) => page.locator('#search-field')
const options = (page: Page) => panel(page).getByRole('option')

async function violations(page: Page): Promise<string[]> {
  const found = await new AxeBuilder({ page })
    .include('#search-panel')
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  return found.violations.map(
    (violation) =>
      `${violation.id}: ${violation.nodes.map((node) => node.target.join(' ')).join(', ')}`,
  )
}

/** Axe on the panel in both themes. */
async function cleanInBothThemes(page: Page): Promise<void> {
  for (const theme of ['light', 'dark'] as const) {
    await page.evaluate((to) => document.documentElement.setAttribute('data-theme', to), theme)
    await settled(page)
    expect(await violations(page), theme).toEqual([])
  }
}

/** Every request the page makes, to check none leaves the demo server. */
function recordHosts(page: Page, demo: Demo): string[] {
  const elsewhere: string[] = []
  page.on('request', (request) => {
    const url = request.url()
    if (!url.startsWith(demo.url) && !url.startsWith('data:')) elsewhere.push(url)
  })
  return elsewhere
}

/** The paths of the documentation server's two endpoints the page asked for. */
function recordDocsCalls(page: Page): string[] {
  const asked: string[] = []
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname
    if (path === '/api/search/docs' || path === '/api/search/ask') asked.push(path)
  })
  return asked
}

async function openSearch(page: Page): Promise<void> {
  await page.keyboard.press('/')
  await expect(panel(page)).toBeVisible()
  await expect(field(page)).toBeFocused()
}

test('/ then a file name lists the roll’s shots, and ⏎ opens the shot view', async ({
  page,
  demo,
}) => {
  const elsewhere = recordHosts(page, demo)
  const docsCalls = recordDocsCalls(page)
  await openSheet(page, demo)
  await openSearch(page)
  // No documentation server: the help lists what a shot is found by, and no prefixes.
  await expect(panel(page)).toContainText('Search by')
  await expect(panel(page)).not.toContainText('Search one kind')
  await expect(field(page)).toHaveAttribute('placeholder', 'DSCF4127')
  await cleanInBothThemes(page)

  const asked = page.waitForRequest((request) => request.url().includes('/api/search/shots'))
  await page.keyboard.type('DEMO000')
  expect(new URL((await asked).url()).searchParams.get('roll')).toBe(DEMO_ROLL)
  await expect(panel(page).getByText('Shots in this roll')).toBeVisible()
  await expect(options(page).first()).toContainText('DEMO000')
  await expect(panel(page)).not.toContainText('Docs')
  await cleanInBothThemes(page)

  const name = (await options(page).first().locator('.code').first().textContent()) ?? ''
  await page.keyboard.press('Enter')
  await expect(panel(page)).toBeHidden()
  await expect(page).toHaveURL(new RegExp(`/rolls/${DEMO_ROLL}/shots/\\d+$`))
  await expect(page.locator('main')).toContainText(name.replace(/^\d+\s*/, '').trim())
  expect(elsewhere).toEqual([])
  expect(docsCalls).toEqual([])
})

test('⏎ right after more typing opens the shot the newer words find, never an older one (review M2)', async ({
  page,
  demo,
}) => {
  await openSheet(page, demo)
  await openSearch(page)
  await page.keyboard.type('DEMO00')
  // The older words' results are in. Which shot leads them follows the ranking.
  await expect(options(page).first()).toContainText('DEMO00')
  await expect(options(page)).not.toHaveCount(1)
  await page.keyboard.type('05')
  await page.keyboard.press('Enter')
  // Nothing opens from the older results; ⏎ once the newer words' answer is in opens it.
  await expect(panel(page)).toBeVisible()
  await expect(options(page)).toHaveCount(1)
  await expect(options(page).first()).toContainText('DEMO0005')
  await page.keyboard.press('Enter')
  await expect(panel(page)).toBeHidden()
  await expect(page.locator('main')).toContainText('DEMO0005')
})

test('file: blurry lists only shots, with the reason in ink', async ({ page, demo }) => {
  await openSheet(page, demo)
  await openSearch(page)
  await page.keyboard.type('file: blurry')
  await expect(panel(page).locator('label[for="search-field"]')).toHaveText('Search shots')
  await expect(options(page).first()).toBeVisible()
  const kinds = await options(page).evaluateAll((all) =>
    all.map((option) => option.getAttribute('data-kind')),
  )
  expect(kinds).toContain('shot')
  expect(kinds.filter((kind) => kind === 'doc' || kind === 'ask')).toEqual([])
  await expect(panel(page).locator('[data-part="why"]').first()).toHaveText('Blurry')
})

test('docs: with no documentation server set says so, and Esc closes the panel', async ({
  page,
  demo,
}) => {
  const docsCalls = recordDocsCalls(page)
  await openSheet(page, demo)
  await openSearch(page)
  await page.keyboard.type('docs:')
  await expect(panel(page)).toContainText(
    'No documentation server is set, so there are no docs to search.',
  )
  await cleanInBothThemes(page)
  await page.keyboard.press('Escape')
  await expect(panel(page)).toBeHidden()
  // A question searches shots when no documentation server is set (review L1), and asks no docs.
  await openSearch(page)
  const asked = page.waitForRequest(
    (request) =>
      new URL(request.url()).pathname === '/api/search/shots' &&
      new URL(request.url()).searchParams.get('q') === 'how is a shot scored',
    { timeout: 3_000 },
  )
  await page.keyboard.type('how is a shot scored')
  await asked
  await expect(panel(page)).toContainText('No shot matches “how is a shot scored”.')
  await page.keyboard.press('Escape')
  await expect(panel(page)).toBeHidden()
  expect(docsCalls).toEqual([])
})

test.describe('with a documentation server (route mocks of the image-roll API)', () => {
  /** Says a documentation server is set, and answers the docs search with two passages. */
  async function mockDocs(page: Page): Promise<void> {
    await page.route('**/api/settings', async (route) => {
      const real = await route.fetch()
      const body = await real.json()
      body.docs_server = { set: true, link_base: LINK_BASE, settings: [] }
      await route.fulfill({ response: real, json: body })
    })
    await page.route('**/api/search/docs?**', (route) =>
      route.fulfill({
        json: {
          state: 'ok',
          passages: [
            {
              title: 'Analysis',
              section: '3. Sharpness',
              path: 'docs/analysis.md',
              snippet: 'Sharpness is measured on the preview, with the variance of the Laplacian.',
              link: `${LINK_BASE}/doc/image-roll/docs/analysis.md#3-sharpness`,
            },
            {
              title: 'Shots',
              section: '2. Scoring',
              path: 'docs/shots.md',
              snippet: 'A shot is scored by its sharpest file.',
              link: `${LINK_BASE}/doc/image-roll/docs/shots.md#2-scoring`,
            },
          ],
        },
      }),
    )
  }

  /** Holds the Ask until `release`, then streams the answer as the server would. */
  function mockAsk(page: Page): { release: () => void; questions: string[] } {
    let release = (): void => {}
    const held = new Promise<void>((resolve) => (release = resolve))
    const questions: string[] = []
    void page.route('**/api/search/ask', async (route: Route) => {
      questions.push((route.request().postDataJSON() as { question: string }).question)
      await held
      const answer = {
        answer:
          'A shot is scored by its **sharpest** file.\n\n- Sharpness first\n- Then exposure\n\n<img src=x onerror="window.__ran=1">[x](javascript:alert(1))',
        sources: [
          {
            source: 'image-roll',
            path: 'docs/analysis.md',
            link: `${LINK_BASE}/doc/image-roll/docs/analysis.md`,
          },
        ],
      }
      await route.fulfill({
        status: 200,
        headers: { 'Content-Type': 'text/event-stream' },
        body: [
          ': keep-alive\n\n',
          'event: status\ndata: {"step": "searching"}\n\n',
          `event: answer\ndata: ${JSON.stringify(answer)}\n\n`,
        ].join(''),
      })
    })
    return { release: () => release(), questions }
  }

  test('passages come under Docs, a question puts Ask first, and ⏎ writes the answer', async ({
    page,
    demo,
  }) => {
    const elsewhere = recordHosts(page, demo)
    await mockDocs(page)
    const ask = mockAsk(page)
    await openSheet(page, demo)
    await openSearch(page)
    await expect(panel(page)).toContainText('Search one kind')
    await expect(field(page)).toHaveAttribute('placeholder', 'how is a shot scored')
    await cleanInBothThemes(page)

    // Words: shots, then Docs with its passages, and Ask last.
    await page.keyboard.type('sharpness')
    await expect(panel(page).getByText('Docs', { exact: true })).toBeVisible()
    await expect(panel(page).locator('[data-kind="doc"]').first()).toContainText('Analysis')
    await expect(options(page).last()).toHaveText(/Ask: sharpness/)

    // A question: Ask first, and no shot search.
    await field(page).fill('how is a shot scored')
    await expect(options(page).first()).toContainText('Ask: how is a shot scored')
    await expect(panel(page).locator('[data-kind="shot"]')).toHaveCount(0)
    await expect(panel(page).getByText('Docs', { exact: true })).toBeVisible()
    await cleanInBothThemes(page)
    expect(ask.questions).toEqual([])

    await page.keyboard.press('Enter')
    await expect(page.locator('#search-steps')).toHaveText('Asking the documentation server…')
    await expect(page.locator('#search-stop')).toBeVisible()
    await cleanInBothThemes(page)
    ask.release()

    await expect(panel(page)).toContainText('Answer from the documentation server')
    await expect(panel(page).locator('strong')).toHaveText('sharpest')
    await expect(panel(page).getByText('Sources', { exact: true }).first()).toBeVisible()
    await expect(options(page)).toHaveCount(1)
    await expect(options(page).first()).toContainText('docs/analysis.md')
    // A source is drawn as a link (1A): the path underlined, the ↗ after it.
    const path = options(page).first().locator('[data-part="source-path"]')
    await expect(path).toHaveCSS('text-decoration-line', 'underline')
    await expect(path).toHaveCSS('text-underline-offset', '3px')
    await expect(options(page).first().locator('svg[data-glyph="out"]')).toBeVisible()
    await expect(page.locator('#search-steps')).toHaveCount(0)
    // The hostile part stays text: no image, no script ran, the javascript: link has no link.
    await expect(panel(page).locator('img')).toHaveCount(0)
    await expect(panel(page).locator('a')).toHaveCount(0)
    expect(await page.evaluate(() => (window as { __ran?: number }).__ran)).toBeUndefined()
    expect(ask.questions).toEqual(['how is a shot scored'])
    await cleanInBothThemes(page)

    // Esc goes back to the results, and Esc again closes the panel.
    await page.keyboard.press('Escape')
    await expect(options(page).first()).toContainText('Ask: how is a shot scored')
    await page.keyboard.press('Escape')
    await expect(panel(page)).toBeHidden()
    expect(elsewhere).toEqual([])
  })

  test('while Ask works its steps are listed as they arrive, and the answer takes their place', async ({
    page,
    demo,
  }) => {
    await mockDocs(page)
    // A route answers in one piece, so the page's fetch of the ask stream is replaced by one
    // whose body the test feeds an event at a time, as the server streams them.
    await page.addInitScript(() => {
      const encoder = new TextEncoder()
      let feed: ReadableStreamDefaultController<Uint8Array> | null = null
      const real = window.fetch.bind(window)
      const w = window as unknown as { __askSend: (text: string) => void }
      w.__askSend = (text) => feed?.enqueue(encoder.encode(text))
      window.fetch = (input, init) => {
        const url =
          typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
        if (!url.endsWith('/api/search/ask')) return real(input, init)
        const body = new ReadableStream<Uint8Array>({ start: (c) => void (feed = c) })
        return Promise.resolve(
          new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } }),
        )
      }
    })
    const send = (text: string): Promise<void> =>
      page.evaluate(
        (t) => (window as unknown as { __askSend: (t: string) => void }).__askSend(t),
        text,
      )
    const status = (data: object): Promise<void> =>
      send(`event: status\ndata: ${JSON.stringify(data)}\n\n`)
    const rows = page.locator('#search-steps li')

    await openSheet(page, demo)
    await openSearch(page)
    await page.keyboard.type('would my files be backed up if i use this app?')
    await expect(options(page).first()).toContainText('Ask: would my files be backed up')
    await page.keyboard.press('Enter')
    await expect(rows).toHaveText(['Asking the documentation server…'])

    await status({ step: 'thinking' })
    await status({ step: 'searching', words: 'backup files storage' })
    await expect(rows).toHaveText(['Searching the docs for “backup files storage”…'])
    await status({ step: 'searching', words: 'backup strategy image-roll photos' })
    await status({ step: 'reading', source: 'image-roll', path: 'README.md' })
    await expect(rows).toHaveText([
      'Searched the docs for “backup files storage”',
      'Searched the docs for “backup strategy image-roll photos”',
      'Reading README.md…',
    ])
    await expect(rows.last()).toHaveAttribute('data-now', '')
    await expect(rows.last().locator('.code')).toHaveText('README.md')
    await cleanInBothThemes(page)

    await status({ step: 'thinking' })
    await expect(rows.last()).toHaveText('Writing the answer…')
    const answer = {
      answer: 'Probably not by the app itself.',
      sources: [{ source: 'image-roll', path: 'README.md', link: `${LINK_BASE}/doc/readme` }],
    }
    await send(`event: answer\ndata: ${JSON.stringify(answer)}\n\n`)
    await expect(panel(page)).toContainText('Probably not by the app itself.')
    await expect(page.locator('#search-steps')).toHaveCount(0)
    await expect(options(page)).toHaveText(['1README.md'])
    await cleanInBothThemes(page)
  })

  test('an Ask that fails says the answer didn’t arrive, and ⏎ asks again', async ({
    page,
    demo,
  }) => {
    await mockDocs(page)
    let asked = 0
    await page.route('**/api/search/ask', (route) => {
      asked += 1
      return route.fulfill({
        status: 200,
        headers: { 'Content-Type': 'text/event-stream' },
        body: 'event: error\ndata: {"state": "no_answer"}\n\n',
      })
    })
    await openSheet(page, demo)
    await openSearch(page)
    await page.keyboard.type('docs: scoring')
    await expect(options(page).first()).toContainText('Ask: scoring')
    await page.keyboard.press('Enter')
    await expect(panel(page).locator('[data-part="no-answer"]')).toContainText(
      'The documentation server didn’t finish the answer',
    )
    await cleanInBothThemes(page)
    await page.keyboard.press('Enter')
    await expect.poll(() => asked).toBe(2)
  })
})

test('a found shot with an edit shows the photo with its edit, and one without the plain photo', async ({
  page,
  freshDemo,
}) => {
  const { groups } = await apiRoll(freshDemo)
  const both = groups.flatMap((group) => group.shots).filter((it) => it.shape === 'raw+rendered')
  const { id, name } = both[0]!
  const saved = await freshDemo.fetch(`/api/shots/${id}/edit`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      version: null,
      document: {
        ...{ preset: null, exposure: 0, contrast: 0, shadows: 0, highlights: 0 },
        ...{ darkest: null, lightest: null, points: [], black_point: null, white_point: null },
        ...{ straighten: 0, vertical: 0, horizontal: 0, ratio_turned: false, beyond_camera: false },
        ...{ crop: { left: 0, top: 0, width: 0.4, height: 0.9 }, ratio: 'free', turn: 0 },
      },
    }),
  })
  expect(saved.status, await saved.clone().text()).toBe(200)

  await openSheet(page, freshDemo)
  await openSearch(page)
  await page.keyboard.type(name)
  await expect(options(page)).toHaveCount(1)
  const photo = options(page).first().locator('img')
  // The server makes it when it is first asked for. The plain photo stands in until then.
  await expect(photo).toHaveAttribute(
    'src',
    new RegExp(`/shots/${id}/preview\\?size=thumb&edit=`),
    {
      timeout: 15_000,
    },
  )
  // 40% of the width and 90% of the height: a landscape photo became a portrait one.
  await expect
    .poll(() => photo.evaluate((it: HTMLImageElement) => it.naturalWidth < it.naturalHeight))
    .toBe(true)
  await cleanInBothThemes(page)

  await field(page).fill(both[1]!.name)
  await expect(options(page).first()).toContainText(both[1]!.name)
  await expect(photo).toHaveAttribute('src', `/api/shots/${both[1]!.id}/preview?size=thumb`)
})
