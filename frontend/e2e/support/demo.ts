/**
 * A real `image-roll serve` for the end-to-end tests and for `npm run demo`: a fresh dataset in
 * a temporary folder, the demo roll (generated pictures, no personal photo), a free port, and
 * the front end as it was last built.
 *
 * This file runs under Playwright and under plain Node (type stripping), so it holds no syntax
 * that needs compiling.
 */
import { type ChildProcess, execFile, spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { chmod, mkdtemp, readdir, rm } from 'node:fs/promises'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { promisify } from 'node:util'

const run = promisify(execFile)

/** The repository root: the folder that holds pyproject.toml. */
export const REPO = resolve(import.meta.dirname, '..', '..', '..')
/** Where `npm run build` writes the app and `image-roll serve` reads it. */
export const BUILT_APP = join(REPO, 'src', 'image_roll', 'web', 'static', 'index.html')
/** The name `image-roll demo-roll` gives its roll (docs/api.md §2). */
export const DEMO_ROLL = '2026-12-11_demo_01'

export interface Demo {
  /** "http://127.0.0.1:<port>" */
  url: string
  /** The dataset folder: IMAGE_ROLL_PHOTOS_ROOT for this server. */
  root: string
  port: number
  /** Stops the server and deletes the dataset. */
  stop: () => Promise<void>
}

export interface DemoOptions {
  /** False leaves the dataset without a catalogue: the API answers 503 dataset_not_ready. */
  init?: boolean
  /** False leaves the dataset empty: the roll list is empty. */
  roll?: boolean
  /** A fixed port. By default the system picks a free one. */
  port?: number
}

function freePort(): Promise<number> {
  return new Promise((done, fail) => {
    const probe = createServer()
    probe.once('error', fail)
    probe.listen(0, '127.0.0.1', () => {
      const address = probe.address()
      probe.close(() =>
        address && typeof address === 'object' ? done(address.port) : fail(new Error('no port')),
      )
    })
  })
}

/**
 * Makes a dataset deletable. Ingest sets a roll's folder in the inbox read-only, which is right
 * for a real roll and stops a temporary one from being removed.
 */
async function unlock(folder: string): Promise<void> {
  await chmod(folder, 0o700)
  for (const entry of await readdir(folder, { withFileTypes: true })) {
    if (entry.isDirectory()) await unlock(join(folder, entry.name))
  }
}

async function answers(url: string, server: ChildProcess, log: () => string): Promise<void> {
  const deadline = Date.now() + 30_000
  while (Date.now() < deadline) {
    if (server.exitCode !== null) {
      throw new Error(`image-roll serve stopped with code ${server.exitCode}.\n${log()}`)
    }
    try {
      if ((await fetch(`${url}/api/health`)).ok) return
    } catch {
      // not listening yet
    }
    await new Promise((wait) => setTimeout(wait, 100))
  }
  throw new Error(`image-roll serve did not answer at ${url} within 30 seconds.\n${log()}`)
}

/**
 * The environment of every command run against a demo dataset: the parent's, without any
 * `IMAGE_ROLL_*` variable, and with the dataset's root. A developer's shell often names a real
 * dataset, a catalogue on local disk (`IMAGE_ROLL_CATALOGUE_DB`) or an Immich key. None of them
 * may reach a demo, which must read and write its own temporary folder only. Everything else
 * the settings read then falls back to its default, which lies under the root.
 */
export function demoEnv(
  root: string,
  parent: Record<string, string | undefined> = process.env,
): Record<string, string | undefined> {
  const inherited = Object.fromEntries(
    Object.entries(parent).filter(([name]) => !name.startsWith('IMAGE_ROLL_')),
  )
  return { ...inherited, IMAGE_ROLL_PHOTOS_ROOT: root }
}

/** Runs one image-roll command against a dataset and returns what it printed. */
export async function imageRoll(root: string, args: string[]): Promise<string> {
  const { stdout } = await run('uv', ['run', '--quiet', 'image-roll', ...args], {
    cwd: REPO,
    env: demoEnv(root),
  })
  return stdout
}

export async function startDemo(options: DemoOptions = {}): Promise<Demo> {
  if (!existsSync(BUILT_APP)) {
    throw new Error(
      `The front end is not built: ${BUILT_APP} is missing. Run "npm run build" in frontend/ first.`,
    )
  }
  const root = await mkdtemp(join(tmpdir(), 'image-roll-demo-'))
  if (options.init !== false) {
    await imageRoll(root, ['init'])
    if (options.roll !== false) await imageRoll(root, ['demo-roll'])
  }
  const port = options.port ?? (await freePort())
  const url = `http://127.0.0.1:${port}`
  let output = ''
  const server = spawn(
    'uv',
    ['run', '--quiet', 'image-roll', 'serve', '--host', '127.0.0.1', '--port', String(port)],
    {
      cwd: REPO,
      env: demoEnv(root),
      stdio: ['ignore', 'pipe', 'pipe'],
    },
  )
  const keep = (chunk: Buffer): void => {
    output = (output + chunk.toString()).slice(-4000)
  }
  server.stdout?.on('data', keep)
  server.stderr?.on('data', keep)

  const stop = async (): Promise<void> => {
    if (server.exitCode === null) {
      const gone = new Promise((done) => server.once('exit', done))
      server.kill('SIGTERM')
      await gone
    }
    await unlock(root)
    await rm(root, { recursive: true, force: true })
  }

  try {
    await answers(url, server, () => output)
  } catch (failure) {
    await stop()
    throw failure
  }
  return { url, root, port, stop }
}

export interface LoggedEvent {
  action: string
  actor: string
  shot_id: number | null
  old: string | null
  new: string | null
}

/**
 * The catalogue's event log for a roll, oldest first, read through `Catalogue` itself. The API
 * has no route for the log, so this is how a test sees what a decision wrote.
 */
export async function eventLog(root: string, roll: string): Promise<LoggedEvent[]> {
  const code = [
    'import json, sys',
    'from image_roll.catalogue.store import Catalogue',
    'from image_roll.config import Settings',
    'with Catalogue.open(Settings.from_env().catalogue_db) as catalogue:',
    '    roll = catalogue.get_roll(sys.argv[1])',
    '    events = catalogue.events(roll_id=roll.id)',
    'json.dump([{"action": e.action, "actor": e.actor, "shot_id": e.shot_id, "old": e.old, "new": e.new} for e in events], sys.stdout)',
  ].join('\n')
  const { stdout } = await run('uv', ['run', '--quiet', 'python', '-c', code, roll], {
    cwd: REPO,
    env: demoEnv(root),
  })
  return JSON.parse(stdout) as LoggedEvent[]
}
