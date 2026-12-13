/**
 * `npm run demo`: the built app on a real API with a fresh demo roll, until Ctrl+C.
 *
 * `CARD=live npm run demo` also plays a card copy in the band at the top of every screen, and
 * `CARD=<state>` shows one state of it (docs/frontend.md §1, docs/api.md §2.1).
 */
import type { ChildProcess } from 'node:child_process'

import { DEMO_LOGIN, DEMO_ROLL, startDemo, startImageRoll } from './demo.ts'

const port = process.env.PORT ? Number(process.env.PORT) : undefined
const demo = await startDemo({ port })
console.log(`image-roll is running at ${demo.url}/rolls/${DEMO_ROLL}`)
console.log(`Log in as ${DEMO_LOGIN.username} with the password ${DEMO_LOGIN.password}.`)
console.log(`Its dataset is ${demo.root}. Ctrl+C stops the server and deletes it.`)

const state = process.env.CARD
let player: ChildProcess | null = null
if (state) player = startImageRoll(demo.root, ['demo-card', state])

let stopping = false
for (const signal of ['SIGINT', 'SIGTERM'] as const) {
  process.on(signal, () => {
    if (stopping) return
    stopping = true
    const played = player
    const done =
      played === null || played.exitCode !== null
        ? Promise.resolve()
        : new Promise<void>((resolve) => {
            played.once('exit', () => resolve())
            played.kill('SIGINT')
          })
    void done.then(() => demo.stop()).then(() => process.exit(0))
  })
}
