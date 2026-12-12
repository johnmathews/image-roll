/**
 * Takes a demo's roll through the steps that follow Approve, with the real commands: decide,
 * approve, upload, archive and close. Nothing here fakes an API answer.
 *
 * The one stand-in is `immich-go`: the same script the Python upload tests use
 * (`tests/upload/fake_immich_go.py`), which never contacts a server. `image-roll upload` runs
 * it, records the upload, copies the kept files to `library/` and closes the roll.
 *
 * A close refuses a roll whose `_rejected/<roll>/` folder exists already and changes nothing
 * (docs/promote-upload.md §14). `uploadedNotClosed` uses that to stop a roll at `uploaded`, and
 * `close` takes the folder away and finishes.
 */
import { execFile } from 'node:child_process'
import { chmod, mkdir, readFile, rmdir, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { promisify } from 'node:util'

import { DEMO_ROLL, type Demo, demoEnv, REPO } from './demo.ts'

const run = promisify(execFile)

/** The folder a close moves the files a roll did not keep to, under the dataset's root. */
export const setAsidePath = (roll: string = DEMO_ROLL): string => `_rejected/${roll}`

/** Installs the upload stand-in inside the dataset, so `demo.stop()` removes it. */
async function standIn(root: string): Promise<string> {
  const folder = join(root, '.immich-go-stand-in')
  const script = join(folder, 'immich-go')
  await mkdir(folder, { recursive: true })
  const source = await readFile(join(REPO, 'tests', 'upload', 'fake_immich_go.py'), 'utf8')
  await writeFile(script, `#!${join(REPO, '.venv', 'bin', 'python')}\n${source}`)
  await chmod(script, 0o755)
  const behaviour = { exit_code: 0, stderr: '', log: 'clean', log_error: '', file_events: [] }
  await writeFile(join(folder, 'config.json'), JSON.stringify({ default: behaviour, rolls: {} }))
  return script
}

interface Ran {
  ok: boolean
  output: string
}

/** Runs one image-roll command against the demo's dataset, with the upload stand-in. */
async function imageRoll(demo: Demo, args: string[]): Promise<Ran> {
  const env = {
    ...demoEnv(demo.root),
    IMAGE_ROLL_IMMICH_GO: await standIn(demo.root),
    IMAGE_ROLL_IMMICH_SERVER: 'http://immich.test:2283',
    IMAGE_ROLL_IMMICH_API_KEY: 'stand-in-key-0123456789abcdef',
  }
  try {
    const { stdout, stderr } = await run(join(REPO, '.venv', 'bin', 'image-roll'), args, {
      cwd: REPO,
      env,
    })
    return { ok: true, output: stdout + stderr }
  } catch (failure) {
    const { stdout = '', stderr = '' } = failure as { stdout?: string; stderr?: string }
    return { ok: false, output: stdout + stderr }
  }
}

async function send(demo: Demo, method: string, path: string, body: unknown): Promise<Response> {
  return demo.fetch(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

/** Sets one decision on several shots through the API, as one action. */
export async function decide(
  demo: Demo,
  ids: readonly number[],
  decision: 'keep' | 'undecided',
): Promise<void> {
  const answer = await send(demo, 'PUT', `/api/rolls/${DEMO_ROLL}/decisions`, {
    decision,
    shot_ids: ids,
  })
  if (!answer.ok) throw new Error(`the decision answered ${answer.status}: ${await answer.text()}`)
}

/** Marks every shot keep except the ones named, through the API, as one action. */
export async function keepAllBut(
  demo: Demo,
  all: readonly { id: number }[],
  notKept: readonly number[],
): Promise<void> {
  await decide(
    demo,
    all.map((shot) => shot.id).filter((id) => !notKept.includes(id)),
    'keep',
  )
}

/** Approves the roll through the API. `keepNothing` confirms a roll with no shot kept. */
export async function approve(demo: Demo, keepNothing = false): Promise<void> {
  const answer = await send(
    demo,
    'POST',
    `/api/rolls/${DEMO_ROLL}/approve`,
    keepNothing ? { keep_nothing: true } : {},
  )
  if (!answer.ok) throw new Error(`approve answered ${answer.status}: ${await answer.text()}`)
}

/**
 * Uploads an approved roll and stops before the close: the roll ends `uploaded`, its kept files
 * in `library/` and its folder still in the inbox.
 */
export async function uploadedNotClosed(demo: Demo): Promise<void> {
  await mkdir(join(demo.root, setAsidePath()), { recursive: true })
  const ran = await imageRoll(demo, ['upload', DEMO_ROLL])
  if (ran.ok || !ran.output.includes('is not closed yet')) {
    throw new Error(`the upload was expected to stop at the close:\n${ran.output}`)
  }
}

/** Closes a roll that is `uploaded` or `nothing_kept`: the files it did not keep are set aside. */
export async function close(demo: Demo): Promise<void> {
  // The folder `uploadedNotClosed` put in the close's way. Empty, or absent.
  await rmdir(join(demo.root, setAsidePath())).catch(() => undefined)
  const ran = await imageRoll(demo, ['close', DEMO_ROLL])
  if (!ran.ok) throw new Error(`image-roll close failed:\n${ran.output}`)
}
