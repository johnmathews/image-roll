// The run builds the demo dataset once (global-setup.ts) and every demo starts as a copy of it.
// A copy must be the same roll, must be the test's own, and must leave the template as it was.
import { accessSync, constants, existsSync } from 'node:fs'
import { stat } from 'node:fs/promises'
import { join } from 'node:path'

import { DEMO_ROLL, eventLog, rollCreatedAt, startDemo, TEMPLATE_ENV } from './demo.ts'
import { apiRoll, expect, focusedId, openSheet, shotOf, test } from './fixtures.ts'

/** The dataset global setup built. */
function template(): string {
  const root = process.env[TEMPLATE_ENV]
  expect(root, `global setup names the dataset it built in ${TEMPLATE_ENV}`).toBeTruthy()
  return root as string
}

test('every demo starts as a copy of the one dataset the run built', async () => {
  // A roll built again gets a new creation time, so an equal time means the same build.
  const built = await rollCreatedAt(template(), DEMO_ROLL)
  const first = await startDemo()
  const second = await startDemo()
  try {
    expect(first.root).not.toBe(template())
    expect(second.root).not.toBe(first.root)
    expect(await rollCreatedAt(first.root, DEMO_ROLL)).toBe(built)
    expect(await rollCreatedAt(second.root, DEMO_ROLL)).toBe(built)
  } finally {
    await first.stop()
    await second.stop()
  }
})

test('a decision in one copy reaches no other copy and not the template', async ({
  page,
  freshDemo,
}) => {
  const other = await startDemo()
  try {
    const logged = (await eventLog(template(), DEMO_ROLL)).length
    await openSheet(page, freshDemo)
    const id = await focusedId(page)

    await page.keyboard.press('x')

    await expect.poll(async () => shotOf(await apiRoll(freshDemo), id).decision).toBe('reject')
    expect(shotOf(await apiRoll(other), id).decision).toBe('undecided')
    expect((await apiRoll(other)).roll.counts.rejected).toBe(0)
    expect(await eventLog(other.root, DEMO_ROLL)).toHaveLength(logged)
    expect(await eventLog(template(), DEMO_ROLL)).toHaveLength(logged)
  } finally {
    await other.stop()
  }
})

test('a copy keeps its inbox roll read-only, and stopping it leaves the template', async () => {
  const demo = await startDemo()
  const roll = join(demo.root, '00_inbox', DEMO_ROLL)
  try {
    for (const path of [
      roll,
      join(roll, 'DCIM', '100DEMO'),
      join(roll, 'DCIM', '100DEMO', 'DEMO0001.JPG'),
    ]) {
      expect((await stat(path)).mode & 0o222, `${path} is not writable`).toBe(0)
    }
    accessSync(join(demo.root, '10_cull', 'catalogue.db'), constants.W_OK)
  } finally {
    await demo.stop()
  }
  expect(existsSync(demo.root)).toBe(false)
  expect(existsSync(join(template(), '00_inbox', DEMO_ROLL))).toBe(true)
})
