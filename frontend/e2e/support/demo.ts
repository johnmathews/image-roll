/**
 * A real `image-roll serve` for the end-to-end tests and for `npm run demo`: a fresh dataset in
 * a temporary folder, the demo roll (generated pictures, no personal photo), a free port, and
 * the front end as it was last built. The server asks for the demo login (docs/api.md §1.2),
 * and `startDemo` logs in once, so a test has a session to send without typing into the form.
 *
 * Building the demo roll takes seconds, so a Playwright run builds it once (global-setup.ts)
 * and each demo copies that dataset. The commands come from the project's `.venv`, which
 * `uv sync` makes: `uv run` would check the environment again before every one of them.
 *
 * This file runs under Playwright and under plain Node (type stripping), so it holds no syntax
 * that needs compiling.
 */
import { type ChildProcess, execFile, spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { chmod, constants, cp, mkdtemp, readdir, readFile, rm } from 'node:fs/promises'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { basename, join, resolve } from 'node:path'
import { promisify } from 'node:util'

const run = promisify(execFile)

/** The repository root: the folder that holds pyproject.toml. */
export const REPO = resolve(import.meta.dirname, '..', '..', '..')
/** Where `npm run build` writes the app and `image-roll serve` reads it. */
export const BUILT_APP = join(REPO, 'src', 'image_roll', 'web', 'static', 'index.html')
/** The name `image-roll demo-roll` gives its roll (docs/api.md §2). */
export const DEMO_ROLL = '2026-12-11_demo_01'
/**
 * Names the dataset the run built once (global-setup.ts). Every demo with a roll starts as a
 * copy of it. Unset outside Playwright: `npm run demo` builds its own dataset.
 */
export const TEMPLATE_ENV = 'IMAGE_ROLL_DEMO_TEMPLATE'
/** The standard demo login, which `image-roll serve --demo-login` asks for. Local only. */
export const DEMO_LOGIN = { username: 'demo', password: 'demo-password' } as const
/** The name of the session cookie (docs/api.md §1.2). It goes with requests under /api only. */
export const SESSION_COOKIE = 'image_roll_session'

export interface Demo {
  /** "http://127.0.0.1:<port>" */
  url: string
  /** The dataset folder: IMAGE_ROLL_PHOTOS_ROOT for this server. */
  root: string
  port: number
  /**
   * The value of the session cookie of a login made when the server started. Null on a server
   * with no login.
   */
  session: string | null
  /**
   * `fetch` for a path of this server, as the logged-in demo user. Node's `fetch` keeps no
   * cookies, so this sends the session with every request.
   */
  fetch: (path: string, init?: RequestInit) => Promise<Response>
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
  /** False starts the server with no login: it answers every request without one. */
  login?: boolean
  /** When the server's disks sleep, such as "00:00-09:00". Never, by default. */
  quietHours?: string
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
 *
 * `IMAGE_ROLL_DEBUG` is set: a server with a login serves `/api/openapi.json` only with it, and
 * api-contract.spec.ts reads that document. It also serves `/api/docs`, which is acceptable on
 * a server that answers to this machine's own names only.
 *
 * `IMAGE_ROLL_QUIET_HOURS` is `none`, or a test that sees a photo wait would depend on the time of
 * day. A demo that shows the quiet hours names its own.
 */
export function demoEnv(
  root: string,
  parent: Record<string, string | undefined> = process.env,
  quietHours = 'none',
): Record<string, string | undefined> {
  const inherited = Object.fromEntries(
    Object.entries(parent).filter(([name]) => !name.startsWith('IMAGE_ROLL_')),
  )
  return {
    ...inherited,
    IMAGE_ROLL_PHOTOS_ROOT: root,
    IMAGE_ROLL_DEBUG: '1',
    IMAGE_ROLL_QUIET_HOURS: quietHours,
  }
}

/** A command of the project's own environment, the one `uv sync` installs into `.venv`. */
function venv(command: 'image-roll' | 'python'): string {
  const path = join(REPO, '.venv', 'bin', command)
  if (!existsSync(path)) {
    throw new Error(
      `The Python environment is not installed: ${path} is missing. Run "uv sync" in ${REPO} first.`,
    )
  }
  return path
}

/** Runs one image-roll command against a dataset and returns what it printed. */
export async function imageRoll(root: string, args: string[]): Promise<string> {
  const { stdout } = await run(venv('image-roll'), args, { cwd: REPO, env: demoEnv(root) })
  return stdout
}

/**
 * Starts one image-roll command against a dataset and leaves it running, its output on this
 * terminal. `npm run demo` plays the demo card copy this way. The caller stops it.
 */
export function startImageRoll(root: string, args: string[]): ChildProcess {
  return spawn(venv('image-roll'), args, { cwd: REPO, env: demoEnv(root), stdio: 'inherit' })
}

/** Runs Python code against a dataset, with image_roll importable, and returns what it printed. */
async function python(root: string, code: string, args: string[]): Promise<string> {
  const { stdout } = await run(venv('python'), ['-c', code, ...args], {
    cwd: REPO,
    env: demoEnv(root),
  })
  return stdout
}

/** Deletes a dataset, read-only inbox roll included. */
export async function removeDataset(root: string): Promise<void> {
  if (!existsSync(root)) return
  await unlock(root)
  await rm(root, { recursive: true, force: true })
}

/**
 * Removes what only a new preset check reads: the made-up exports and RAW copies, and their
 * renders. That is most of the dataset, and every demo would copy it. The app reads what the
 * check wrote, in `10_cull/preset-check/`.
 */
async function dropPresetShoot(root: string): Promise<void> {
  await rm(join(root, 'presets'), { recursive: true })
  await rm(join(root, '10_cull', 'previews', 'renders-v1', 'outside'), { recursive: true })
}

/**
 * Builds the dataset every demo of a run is copied from: the catalogue and the analysed demo
 * roll, in a temporary folder. The caller deletes it with `removeDataset`.
 *
 * A copy is only the same dataset somewhere else while nothing in it names where it was built.
 * The catalogue holds paths relative to the roll and the settings derive every folder from the
 * root, so that is true today. A catalogue that starts to hold its own folder stops the run
 * here, before any test reads a copy that points back at the template.
 */
export async function buildTemplate(): Promise<string> {
  const root = await mkdtemp(join(tmpdir(), 'image-roll-template-'))
  try {
    await imageRoll(root, ['init'])
    await imageRoll(root, ['demo-roll'])
    await dropPresetShoot(root)
    const catalogue = await readFile(join(root, '10_cull', 'catalogue.db'))
    // The folder's own name, so the check holds whichever way the path to it was spelt.
    if (catalogue.includes(basename(root))) {
      throw new Error(
        `The demo catalogue holds the path of the folder it was built in (${root}), so a copy ` +
          'of it would still point there. Rewrite that path in each copy, in startDemo.',
      )
    }
  } catch (failure) {
    await removeDataset(root)
    throw failure
  }
  return root
}

/** Puts the catalogue and the demo roll into an empty folder: a copy of the run's template, or a build. */
async function demoDataset(root: string): Promise<void> {
  const template = process.env[TEMPLATE_ENV]
  if (template === undefined) {
    await imageRoll(root, ['init'])
    await imageRoll(root, ['demo-roll'])
    return
  }
  if (!existsSync(template)) {
    throw new Error(
      `${TEMPLATE_ENV} names ${template}, which does not exist. Playwright's global setup ` +
        'builds that folder. Outside Playwright, unset the variable.',
    )
  }
  // Modes are copied too, so the inbox roll stays read-only as ingest left it. Where the
  // file system can share blocks, each file is a reference until someone writes to it.
  await cp(template, root, { recursive: true, mode: constants.COPYFILE_FICLONE })
}

/**
 * Logs in to a server as the demo user and returns the session cookie's value. The login goes
 * through the API, not the form: one request of some tens of milliseconds.
 */
export async function logIn(url: string): Promise<string> {
  const answer = await fetch(`${url}/api/session`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(DEMO_LOGIN),
  })
  if (!answer.ok) {
    throw new Error(`The demo login answered ${answer.status}: ${await answer.text()}`)
  }
  const cookie = answer.headers
    .getSetCookie()
    .map((line) => line.split(';')[0] ?? '')
    .find((pair) => pair.startsWith(`${SESSION_COOKIE}=`))
  if (cookie === undefined) {
    throw new Error(`The demo login set no ${SESSION_COOKIE} cookie.`)
  }
  return cookie.slice(SESSION_COOKIE.length + 1)
}

export async function startDemo(options: DemoOptions = {}): Promise<Demo> {
  if (!existsSync(BUILT_APP)) {
    throw new Error(
      `The front end is not built: ${BUILT_APP} is missing. Run "npm run build" in frontend/ first.`,
    )
  }
  const command = venv('image-roll')
  const root = await mkdtemp(join(tmpdir(), 'image-roll-demo-'))
  try {
    if (options.init !== false) {
      if (options.roll === false) await imageRoll(root, ['init'])
      else await demoDataset(root)
    }
  } catch (failure) {
    await removeDataset(root)
    throw failure
  }
  const port = options.port ?? (await freePort())
  const url = `http://127.0.0.1:${port}`
  let output = ''
  const withLogin = options.login !== false
  const serve = ['serve', '--host', '127.0.0.1', '--port', String(port)]
  const server = spawn(command, withLogin ? [...serve, '--demo-login'] : serve, {
    cwd: REPO,
    env: demoEnv(root, process.env, options.quietHours),
    stdio: ['ignore', 'pipe', 'pipe'],
  })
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
    await removeDataset(root)
  }

  let session: string | null = null
  try {
    await answers(url, server, () => output)
    if (withLogin) session = await logIn(url)
  } catch (failure) {
    await stop()
    throw failure
  }
  const asDemo = (path: string, init: RequestInit = {}): Promise<Response> => {
    const headers = new Headers(init.headers)
    if (session !== null) headers.set('Cookie', `${SESSION_COOKIE}=${session}`)
    return fetch(`${url}${path}`, { ...init, headers })
  }
  return { url, root, port, session, fetch: asDemo, stop }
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
  return JSON.parse(await python(root, code, [roll])) as LoggedEvent[]
}

/** When the catalogue says the roll was created. A roll built again gets a new time. */
export async function rollCreatedAt(root: string, roll: string): Promise<string> {
  const code = [
    'import sys',
    'from image_roll.catalogue.store import Catalogue',
    'from image_roll.config import Settings',
    'with Catalogue.open(Settings.from_env().catalogue_db) as catalogue:',
    '    print(catalogue.get_roll(sys.argv[1]).created_at.isoformat())',
  ].join('\n')
  return (await python(root, code, [roll])).trim()
}
