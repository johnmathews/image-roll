/** `npm run demo`: the built app on a real API with a fresh demo roll, until Ctrl+C. */
import { DEMO_LOGIN, DEMO_ROLL, startDemo } from './demo.ts'

const port = process.env.PORT ? Number(process.env.PORT) : undefined
const demo = await startDemo({ port })
console.log(`image-roll is running at ${demo.url}/rolls/${DEMO_ROLL}`)
console.log(`Log in as ${DEMO_LOGIN.username} with the password ${DEMO_LOGIN.password}.`)
console.log(`Its dataset is ${demo.root}. Ctrl+C stops the server and deletes it.`)

let stopping = false
for (const signal of ['SIGINT', 'SIGTERM'] as const) {
  process.on(signal, () => {
    if (stopping) return
    stopping = true
    void demo.stop().then(() => process.exit(0))
  })
}
