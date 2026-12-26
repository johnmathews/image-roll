/**
 * `npm run demo`: the built app on a real API with a fresh demo roll, until Ctrl+C.
 *
 * `CARD=live npm run demo` also plays a card copy in the band at the top of every screen, and
 * `CARD=<state>` shows one state of it (docs/frontend.md §1, docs/api.md §2.1). `UPLOAD=one`,
 * `many` or `none` takes the demo roll past review with that many files not in Immich
 * (docs/api.md §2.2). `FINISHED=preset-gone`, `preset-damaged`, `making`, `failed`, `stuck` or
 * `done` edits four photos and shows how their finished ones are (docs/frontend.md §12.1). `RAW=failed` or `unplaced` decides how the RAW files end that the Edit view
 * asks for (docs/api.md §2.3): without it each is ready after 4 seconds. The kept photos are
 * prepared the same way, one after another, and `RAW=program` holds them up. `QUIET=00:00-23:59`
 * shows the quiet hours.
 */
import type { ChildProcess } from 'node:child_process'

import { DEMO_LOGIN, DEMO_ROLL, imageRoll, startDemo, startImageRoll } from './demo.ts'

const port = process.env.PORT ? Number(process.env.PORT) : undefined
const demo = await startDemo({ port, quietHours: process.env.QUIET })
const { UPLOAD: upload, FINISHED: finished } = process.env
/** `making` goes on until it is stopped. The others end. */
const making = finished === 'making'
const first = finished ? ['demo-finished', finished] : ['demo-upload', upload ?? '']
if (upload || (finished && !making)) {
  try {
    console.log(await imageRoll(demo.root, first))
  } catch (failure) {
    // The command's own message: an unknown value, or a roll it could not take past review.
    const { stderr } = failure as { stderr?: string }
    console.error(stderr || String(failure))
    await demo.stop()
    process.exit(1)
  }
}
console.log(`image-roll is running at ${demo.url}/rolls/${DEMO_ROLL}`)
console.log(`Log in as ${DEMO_LOGIN.username} with the password ${DEMO_LOGIN.password}.`)
console.log(`Its dataset is ${demo.root}. Ctrl+C stops the server and deletes it.`)

const state = process.env.CARD
const helpers: ChildProcess[] = [
  // `--kept` prepares the kept photos too, so the count in the header goes up.
  startImageRoll(demo.root, [
    'demo-raws',
    process.env.RAW || 'ready',
    '--kept',
    '--watch',
    '--seconds',
    '4',
  ]),
]
if (making) helpers.push(startImageRoll(demo.root, first))
if (state) helpers.push(startImageRoll(demo.root, ['demo-card', state]))

let stopping = false
for (const signal of ['SIGINT', 'SIGTERM'] as const) {
  process.on(signal, () => {
    if (stopping) return
    stopping = true
    const gone = helpers
      .filter((helper) => helper.exitCode === null)
      .map(
        (helper) =>
          new Promise<void>((resolve) => {
            helper.once('exit', () => resolve())
            helper.kill('SIGINT')
          }),
      )
    void Promise.all(gone)
      .then(() => demo.stop())
      .then(() => process.exit(0))
  })
}
