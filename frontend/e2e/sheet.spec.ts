// W11 criterion 1, first half: against a demo roll the sheet shows every group and every shot,
// with its score, its reasons and its state.
import {
  apiRoll,
  expect,
  expectCounts,
  openSheet,
  readingOrder,
  rejected,
  stateWord,
  test,
  tile,
} from './support/fixtures.ts'

test('the sheet shows every group and every shot of the roll', async ({ page, demo }) => {
  const roll = await apiRoll(demo)
  await openSheet(page, demo)

  const sections = page.locator('section.shot-group')
  const videos = roll.not_scored.filter((shot) => shot.shape === 'video')
  await expect(sections).toHaveCount(roll.groups.length + (videos.length > 0 ? 1 : 0))

  for (const group of roll.groups) {
    const section = sections.nth(group.position)
    await expect(section.getByRole('heading')).toHaveText(`Group ${group.position + 1}`)
    const ids = await section
      .locator('[data-shot-id]')
      .evaluateAll((tiles) => tiles.map((each) => Number(each.getAttribute('data-shot-id'))))
    expect(ids, `group ${group.position + 1}`).toEqual(group.shots.map((shot) => shot.id))
  }
  await expect(page.locator('[data-shot-id]')).toHaveCount(readingOrder(roll).length)
  expect(readingOrder(roll).length).toBe(roll.roll.counts.shots)
})

test('each shot shows its number, name, score, rank, state and reasons', async ({ page, demo }) => {
  const roll = await apiRoll(demo)
  await openSheet(page, demo)

  for (const group of roll.groups) {
    const ranked = group.shots.filter((shot) => shot.analysis?.rank != null).length
    for (const shot of group.shots) {
      const card = tile(page, shot.id)
      await expect(card).toContainText(`${shot.frame}`)
      await expect(card).toContainText(shot.name)
      await expect(card.locator('[data-part="state"]')).toHaveText(stateWord(shot))
      const analysis = shot.analysis
      if (analysis?.score != null) {
        await expect(card).toContainText(`Score${Math.round(analysis.score)}`)
        await expect(card).toContainText(`${analysis.rank} of ${ranked}`)
      } else {
        await expect(card).toContainText('Not scored')
        await expect(card).not.toContainText('Score')
      }
      for (const reason of analysis?.reasons ?? []) await expect(card).toContainText(reason)
      // A photo alone in its group has no tag: there was nothing to choose it from.
      if (analysis?.suggestion === 'pick' && group.shots.length > 1) {
        await expect(card).toContainText('Suggested')
      } else if (analysis?.suggestion !== 'skip') {
        await expect(card).not.toContainText('Suggested')
      }
      if (analysis?.suggestion === 'skip') {
        await expect(card).toContainText('Suggested skip')
        if (analysis.suggestion_reason) await expect(card).toContainText(analysis.suggestion_reason)
      }
    }
  }
})

test('the demo roll exercises scores, reasons, suggestions and shots with no preview', async ({
  demo,
}) => {
  // If the demo roll ever stops holding these, the test above would pass while checking nothing.
  const shots = readingOrder(await apiRoll(demo))
  expect(shots.some((shot) => (shot.analysis?.reasons.length ?? 0) > 0)).toBe(true)
  expect(shots.some((shot) => shot.analysis?.suggestion === 'pick')).toBe(true)
  expect(shots.some((shot) => shot.analysis?.suggestion === 'skip')).toBe(true)
  expect(shots.some((shot) => shot.analysis !== null && shot.analysis.score === null)).toBe(true)
  expect(shots.some((shot) => shot.shape === 'video')).toBe(true)
})

test('videos sit in a group of their own, with a length and no score', async ({ page, demo }) => {
  const roll = await apiRoll(demo)
  const videos = roll.not_scored.filter((shot) => shot.shape === 'video')
  await openSheet(page, demo)

  const section = page.locator('section.shot-group').last()
  await expect(section.getByRole('heading')).toHaveText('Videos')
  await expect(section).toContainText(`${videos.length} videos · not scored`)
  for (const video of videos) {
    const card = tile(page, video.id)
    await expect(card.locator('[data-part="state"]')).toHaveText(stateWord(video))
    await expect(card).toContainText('Not scored')
    await expect(card).toContainText('0:01')
    await expect(card).not.toContainText('Score')
  }
})

// #8: analysis reads a frame of each video. The demo's first video is a clip PyAV wrote, so it
// has a poster; its second is a stand-in no decoder reads, so it keeps "No preview".
test('a video with a poster shows it under the play disc, tagged with its resolution', async ({
  page,
  demo,
}) => {
  const roll = await apiRoll(demo)
  const [clip, standin] = roll.not_scored.filter((shot) => shot.shape === 'video')
  expect(clip!.thumb_url).not.toBeNull()
  expect(clip!.resolution).toEqual({ width: 1920, height: 1080 })
  expect(standin!.thumb_url).toBeNull()
  await openSheet(page, demo)

  const card = tile(page, clip!.id)
  await card.scrollIntoViewIfNeeded()
  const poster = card.locator('img')
  await expect(poster).toHaveAttribute('src', clip!.thumb_url!)
  // The picture arrived and decoded: 640 pixels wide, the thumbnail of a 1920 by 1080 clip.
  await expect
    .poll(() => poster.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth))
    .toBe(640)
  await expect(card.locator('[data-part="no-photo"]')).toHaveCount(0)
  const disc = (await card.locator('[data-part="play"]').boundingBox())!
  const box = (await poster.boundingBox())!
  // The disc sits over the picture, in its middle.
  expect(Math.abs(disc.x + disc.width / 2 - (box.x + box.width / 2))).toBeLessThan(2)
  expect(Math.abs(disc.y + disc.height / 2 - (box.y + box.height / 2))).toBeLessThan(2)
  await expect(card.locator('[data-part="tag"]')).toHaveText(['MOV 1080p', '0:01'])

  const blank = tile(page, standin!.id)
  await expect(blank.locator('[data-part="no-preview-words"]')).toHaveText('No preview')
  await expect(blank.locator('[data-part="play"]')).toHaveCount(1)
})

test('the header counts are the roll’s, and videos count as shots', async ({ page, demo }) => {
  const { counts } = (await apiRoll(demo)).roll
  await openSheet(page, demo)
  for (const name of ['shots', 'kept', 'videos'] as const) {
    await expect(page.locator(`[data-count="${name}"] b`)).toHaveText(String(counts[name]))
  }
  // The shots with no keep are rejected once they were viewed, and not viewed until then.
  await expectCounts(page, {
    kept: counts.kept,
    rejected: counts.not_kept - counts.not_viewed,
    notViewed: counts.not_viewed,
  })
  await expect(page.locator('[data-count]')).toHaveCount(5)
  expect(counts.kept + counts.not_kept).toBe(counts.shots)
  expect(counts.deleted).toBe(0)
})

test('thumbnails load lazily, and one filter serves every pencil mark', async ({
  page,
  freshDemo,
}) => {
  const roll = await apiRoll(freshDemo)
  await openSheet(page, freshDemo)
  const withThumb = readingOrder(roll).filter((shot) => shot.thumb_url !== null).length
  await expect(page.locator('[data-shot-id] img[loading="lazy"]')).toHaveCount(withThumb)

  await page.keyboard.press('p') // keeps and moves on
  await page.keyboard.press('p')
  await expect(page.locator('svg.pencil[data-state="keep"]')).toHaveCount(2)
  await expect(page.locator('svg.pencil[data-state="reject"]')).toHaveCount(rejected(roll).length)
  await expect(page.locator('filter')).toHaveCount(1)
})

test('the roll list names the roll and its state, and marks it current', async ({ page, demo }) => {
  const roll = await apiRoll(demo)
  await openSheet(page, demo)
  const link = page.getByRole('navigation', { name: 'Rolls' }).getByRole('link')
  await expect(link).toHaveCount(1)
  await expect(link).toHaveAttribute('aria-current', 'page')
  await expect(link).toContainText(roll.roll.name)
  await expect(link).toContainText(`${roll.roll.counts.shots} shots · in review`)
})

test('"/" opens the newest roll in review', async ({ page, demo }) => {
  await page.goto(demo.url)
  await expect(page).toHaveURL(new RegExp(`/rolls/2026-12-11_demo_01$`))
  await expect(page.locator('[data-shot-id]').first()).toBeVisible()
})
