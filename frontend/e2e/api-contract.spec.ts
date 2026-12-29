// The typed client against the server it talks to. The API's OpenAPI document types its request
// bodies and leaves every response as free JSON, so the response shapes in src/api/types.ts are
// checked here against real answers: every field the app reads is there, with a value the types
// allow.
import { ENDPOINTS } from '../src/api/client.ts'
import { PRESET_STATES, PROGRESS_PHASES } from '../src/api/types.ts'
import { DEMO_LOGIN, type Demo, imageRoll, startDemo } from './support/demo.ts'
import { DEMO_ROLL, apiRoll, expect, readingOrder, test } from './support/fixtures.ts'

const DECISIONS = ['keep', 'undecided']
const STATES = ['ingested', 'analysed', 'approved', 'uploaded', 'nothing_kept', 'closed']
const UPLOADS = ['none', 'ready', 'uploading', 'failed']
const KINDS = ['burst', 'similar', 'single']
const SUGGESTIONS = ['pick', 'skip', 'none']
const SHAPES = ['raw+rendered', 'raw', 'rendered', 'live_photo', 'video', 'other']
const FILE_KINDS = ['raw', 'rendered', 'video', 'sidecar', 'other']

const get = async (demo: Demo, path: string): Promise<Record<string, unknown>> =>
  (await (await demo.fetch(path)).json()) as Record<string, unknown>

test('every endpoint the client calls is in the API’s OpenAPI document', async ({ demo }) => {
  const document = (await get(demo, '/api/openapi.json')) as {
    paths: Record<string, Record<string, unknown>>
  }
  for (const { method, path } of ENDPOINTS) {
    expect(document.paths[path], `${path} is not in the document`).toBeDefined()
    expect(Object.keys(document.paths[path]!), `${method} ${path}`).toContain(method.toLowerCase())
  }
})

test('the roll list has the fields the app reads', async ({ demo }) => {
  const { rolls } = (await get(demo, '/api/rolls')) as { rolls: Record<string, unknown>[] }
  expect(rolls.length).toBe(1)
  for (const roll of rolls) {
    expect(Object.keys(roll)).toEqual(
      expect.arrayContaining([
        'name',
        'source',
        'state',
        'reviewable',
        'created_at',
        'counts',
        'upload',
        'closed',
        'retention_days',
        'set_aside',
        'not_in_immich',
      ]),
    )
    expect(STATES).toContain(roll.state)
    // The approve line's days and the closed roll's folder and day come from these.
    expect(roll.closed).toBe(false)
    expect(Number.isInteger(roll.retention_days)).toBe(true)
    expect(roll.set_aside).toBeNull()
    // The note of files not in Immich reads this. Null until the upload is recorded.
    expect(roll.not_in_immich).toBeNull()
    expect(Object.keys(roll.counts as object).sort()).toEqual([
      'deleted',
      'kept',
      'not_kept',
      'not_viewed',
      'shots',
      'videos',
    ])
    expect(UPLOADS).toContain((roll.upload as { status: string }).status)
  }
})

test('a roll has the fields the contact sheet reads', async ({ demo }) => {
  const roll = await apiRoll(demo)
  expect(Object.keys(roll).sort()).toEqual(['groups', 'not_scored', 'roll'])
  expect(typeof roll.roll.undoable).toBe('number')
  for (const group of roll.groups) {
    expect(Object.keys(group)).toEqual(
      expect.arrayContaining(['id', 'position', 'kind', 'capture_time', 'pick_shot_id', 'shots']),
    )
    expect(KINDS).toContain(group.kind)
  }
  for (const shot of readingOrder(roll)) {
    expect(Object.keys(shot)).toEqual(
      expect.arrayContaining([
        'id',
        'key',
        'name',
        'frame',
        'shape',
        'decision',
        'viewed',
        'capture_time',
        'format_label',
        'formats',
        'duration_seconds',
        'analysis',
        'thumb_url',
        'preview_url',
      ]),
    )
    expect(SHAPES).toContain(shot.shape)
    expect(DECISIONS).toContain(shot.decision)
    expect(typeof shot.viewed).toBe('boolean')
    if (shot.analysis !== null) {
      expect(Object.keys(shot.analysis)).toEqual(
        expect.arrayContaining([
          'position',
          'rank',
          'score',
          'reasons',
          'suggestion',
          'suggestion_reason',
          'has_preview',
          'no_preview_reason',
        ]),
      )
      expect(SUGGESTIONS).toContain(shot.analysis.suggestion)
    }
  }
})

test('a shot has the fields the detail view reads', async ({ demo }) => {
  const roll = await apiRoll(demo)
  const scored = readingOrder(roll).find((shot) => shot.analysis?.score != null)!
  const { shot } = (await get(demo, `/api/shots/${scored.id}`)) as {
    shot: {
      roll: string
      files: Record<string, unknown>[]
      analysis: { signals: Record<string, unknown>[] }
    }
  }
  expect(shot.roll).toBe(DEMO_ROLL)
  expect(shot.files.length).toBeGreaterThan(0)
  for (const file of shot.files) {
    expect(Object.keys(file)).toEqual(
      expect.arrayContaining(['id', 'name', 'kind', 'format', 'size']),
    )
    expect(FILE_KINDS).toContain(file.kind)
    expect(typeof file.size).toBe('number')
  }
  expect(shot.analysis.signals.length).toBeGreaterThan(0)
  for (const signal of shot.analysis.signals) {
    expect(Object.keys(signal)).toEqual(
      expect.arrayContaining(['name', 'value', 'score', 'reasons']),
    )
    expect(signal.score as number).toBeGreaterThanOrEqual(0)
    expect(signal.score as number).toBeLessThanOrEqual(1)
  }
})

test('the progress runs have the fields the card copy band reads', async ({ freshDemo }) => {
  const runs: Record<string, unknown>[] = []
  for (const state of ['copying', 'removable', 'failed']) {
    await imageRoll(freshDemo.root, ['demo-card', state, '--once'])
    runs.push(
      ...((await get(freshDemo, '/api/progress')) as { runs: Record<string, unknown>[] }).runs,
    )
  }
  expect(runs.length).toBe(4)
  for (const run of runs) {
    expect(Object.keys(run).sort()).toEqual(
      [
        'run_id',
        'kind',
        'source_label',
        'source_path',
        'roll',
        'started_at',
        'updated_at',
        'ended_at',
        'phase',
        'files_done',
        'files_total',
        'bytes_done',
        'bytes_total',
        'later_files',
        'later_bytes',
        'bytes_per_second',
        'files_per_second',
        'error',
        'stalled',
        'eta_seconds',
        'card_removable',
        'card_unmounts',
      ].sort(),
    )
    expect(['ingest', 'analysis']).toContain(run.kind)
    expect(PROGRESS_PHASES).toContain(run.phase)
    expect(typeof run.stalled).toBe('boolean')
  }
  const failed = runs.find((run) => run.phase === 'failed')!
  expect(Object.keys(failed.error as object).sort()).toEqual(['hint', 'message', 'phase'])
})

test('an error has the one shape the client reads', async ({ demo }) => {
  const answer = await demo.fetch('/api/rolls/2020-01-01_nothing_01')
  expect(answer.status).toBe(404)
  const body = (await answer.json()) as {
    error: { code: string; message: string; hint: string | null }
  }
  expect(body.error.code).toBe('unknown_roll')
  expect(typeof body.error.message).toBe('string')
  expect('hint' in body.error).toBe(true)
})

// W16 and W17 (#81): the depth colours are the account's, kept by the server (D38).
test('the preferences have the shapes the client reads, and a bad value is turned down', async ({
  freshDemo,
}) => {
  expect(await get(freshDemo, '/api/preferences')).toEqual({ depth_colours: 'hues' })

  const put = (body: unknown): Promise<Response> =>
    freshDemo.fetch('/api/preferences', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  const kept = await put({ depth_colours: 'ramp' })
  expect(kept.status).toBe(200)
  expect(await kept.json()).toEqual({ depth_colours: 'ramp' })
  expect(await get(freshDemo, '/api/preferences')).toEqual({ depth_colours: 'ramp' })

  for (const bad of [{ depth_colours: 'sepia' }, { sepia: 'hues' }]) {
    const refused = await put(bad)
    expect(refused.status).toBe(422)
    const { error } = (await refused.json()) as { error: Record<string, unknown> }
    expect(error.code).toBe('preference_invalid')
    expect(typeof error.message).toBe('string')
    expect('hint' in error).toBe(true)
  }
  expect(await get(freshDemo, '/api/preferences')).toEqual({ depth_colours: 'ramp' })

  // Behind the login, as every other endpoint.
  expect((await fetch(`${freshDemo.url}/api/preferences`)).status).toBe(401)
})

test('the overlay’s depth has the shaded areas the app fills', async ({ demo }) => {
  const shot = readingOrder(await apiRoll(demo)).find((each) => each.name === 'DEMO0032')!
  const { overlay } = (await get(demo, `/api/shots/${shot.id}/overlay`)) as {
    overlay: {
      depth: {
        lines: unknown[]
        bands: { band: string }[]
        regions: { band: string; outlines: [number, number][][] }[]
      } | null
    }
  }
  const depth = overlay.depth!
  expect(Array.isArray(depth.lines)).toBe(true)
  const order = ['foreground', 'middle', 'background']
  // One region per band present, near to far.
  expect(depth.regions.map((region) => region.band)).toEqual(
    order.filter((band) => depth.bands.some((each) => each.band === band)),
  )
  for (const region of depth.regions) {
    expect(region.outlines.length).toBeGreaterThan(0)
    for (const outline of region.outlines) {
      expect(outline.length).toBeGreaterThan(2)
      for (const [x, y] of outline) {
        expect(x).toBeGreaterThanOrEqual(0)
        expect(x).toBeLessThanOrEqual(1)
        expect(y).toBeGreaterThanOrEqual(0)
        expect(y).toBeLessThanOrEqual(1)
      }
    }
  }
})

test('the session answers have the shapes the client reads', async ({ demo }) => {
  // Logged in: who, and that this server asks for a login.
  expect(await get(demo, '/api/session')).toEqual({ username: 'demo', login_required: true })

  // Logged out: the one answer that sends the app to its login screen.
  const loggedOut = await fetch(`${demo.url}/api/session`)
  expect(loggedOut.status).toBe(401)
  expect(((await loggedOut.json()) as { error: { code: string } }).error.code).toBe(
    'login_required',
  )
  const refused = await fetch(`${demo.url}/api/rolls`)
  expect(refused.status).toBe(401)
  expect(((await refused.json()) as { error: { code: string } }).error.code).toBe('login_required')
})

test('a failed login and a logout have the shapes the client reads', async ({ freshDemo }) => {
  const send = (method: string, body?: unknown, session?: string): Promise<Response> =>
    fetch(`${freshDemo.url}/api/session`, {
      method,
      headers: {
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
        ...(session === undefined ? {} : { Cookie: session }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    })

  const failed = await send('POST', { username: DEMO_LOGIN.username, password: 'not-the-password' })
  expect(failed.status).toBe(401)
  const { error } = (await failed.json()) as { error: Record<string, unknown> }
  expect(error.code).toBe('login_failed')
  // The answer never says which of the two was wrong.
  expect(error.message).toContain('the user name or the password')
  // It carries the wait the client reads: none after one failure, and 5 failures start one.
  expect(Object.keys(error).sort()).toEqual([
    'code',
    'failures_before_wait',
    'hint',
    'message',
    'retry_after_seconds',
  ])
  expect(error.retry_after_seconds).toBe(0)
  expect(error.failures_before_wait).toBe(5)
  expect(failed.headers.get('Retry-After')).toBeNull()

  const worked = await send('POST', DEMO_LOGIN)
  expect(await worked.json()).toEqual({ username: 'demo', login_required: true })

  const out = await freshDemo.fetch('/api/session', { method: 'DELETE' })
  expect(await out.json()).toEqual({ username: null, login_required: true })
})

test('a login the server holds back has the shape the client counts down from', async ({
  freshDemo,
}) => {
  const logIn = (password: string): Promise<Response> =>
    fetch(`${freshDemo.url}/api/session`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: DEMO_LOGIN.username, password }),
    })
  type Refusal = { error: Record<string, unknown> }

  // Four failures earn no wait. The fifth says 1 second, in the body and in the header.
  for (let attempt = 0; attempt < 4; attempt += 1) {
    const free = ((await (await logIn('not-the-password')).json()) as Refusal).error
    expect(free.retry_after_seconds).toBe(0)
  }
  const fifth = await logIn('not-the-password')
  expect(fifth.status).toBe(401)
  const failed = ((await fifth.json()) as Refusal).error
  expect(failed.code).toBe('login_failed')
  expect(failed.retry_after_seconds).toBe(1)
  expect(failed.failures_before_wait).toBe(5)
  expect(fifth.headers.get('Retry-After')).toBe('1')

  // Sent early, the right password is refused unchecked, with the same two fields.
  const early = await logIn(DEMO_LOGIN.password)
  expect(early.status).toBe(429)
  const held = ((await early.json()) as Refusal).error
  expect(held.code).toBe('login_held')
  expect(Object.keys(held).sort()).toEqual(Object.keys(failed).sort())
  expect(held.retry_after_seconds).toBe(1)
  expect(held.failures_before_wait).toBe(5)
  expect(early.headers.get('Retry-After')).toBe('1')
  expect(early.headers.get('Set-Cookie')).toBeNull()

  // After the second the server gave, and not on trust, the right password works.
  await new Promise((done) => setTimeout(done, 1000))
  const worked = await logIn(DEMO_LOGIN.password)
  expect(await worked.json()).toEqual({ username: 'demo', login_required: true })
})

test('the preset check has the fields the Presets page reads, and serves its five pictures', async ({
  demo,
}) => {
  const check = await get(demo, '/api/presets')
  expect(Object.keys(check).sort()).toEqual([
    'finished_at',
    'folder',
    'limits',
    'presets',
    'running',
    'stopped',
  ])
  expect(check.limits).toEqual({
    typical: 3,
    worst: 8,
    badly: { typical: 6, worst: 16 },
    one_in: 5,
  })
  expect(check.running).toBeNull()
  expect(check.stopped).toBeNull()
  type Photo = { state: string; badly: boolean; result: null | Record<string, unknown> }
  type Counted = { state: string; count: number; not_passing: number; may_fail: number }
  const presets = check.presets as (Counted & {
    name: string | null
    look: unknown
    verdict: string
    photos: Photo[]
  })[]
  const counts = presets.map((each) => [each.count, each.not_passing, each.may_fail])
  expect(presets.map((each) => each.state)).toEqual([
    'passes',
    'passes',
    'fails',
    'passes',
    'passes',
  ])
  expect(presets.map((each) => each.verdict)).toEqual(presets.map((each) => each.state))
  expect(counts).toEqual([
    [6, 0, 1],
    [6, 1, 1],
    [6, 1, 1],
    [6, 1, 1],
    [6, 1, 1],
  ])
  for (const preset of presets) {
    expect(Object.keys(preset).sort()).toEqual([
      'count',
      'hint',
      'id',
      'look',
      'may_fail',
      'name',
      'not_passing',
      'photos',
      'reason',
      'remarks',
      'state',
      'unjudged',
      'verdict',
    ])
    expect(preset.look).toEqual(
      preset.name === null
        ? null
        : {
            shadows: 0,
            midtone_contrast: 0,
            highlights: 0,
            darkest: null,
            lightest: null,
            points: [],
            black_point: 0,
            white_point: 0,
          },
    )
    for (const photo of preset.photos) {
      expect(Object.keys(photo).sort()).toEqual([
        'badly',
        'hint',
        'name',
        'reason',
        'result',
        'state',
      ])
      expect(PRESET_STATES as readonly string[]).toContain(photo.state)
      // Only a verdict has figures, and a photo with none is never a pass.
      expect(photo.result !== null).toBe(['passes', 'fails'].includes(photo.state))
      if (photo.result === null) continue
      expect(Object.keys(photo.result).sort()).toEqual([
        'change',
        'height',
        'judged',
        'key',
        'kinds',
        'over',
        'seen',
        'spot',
        'typical',
        'width',
        'within',
        'worst',
      ])
      expect(Object.keys(photo.result.spot as object).sort()).toEqual([
        'across',
        'down',
        'mean',
        'side',
      ])
      expect(Object.keys(photo.result.change as object).sort()).toEqual(['contrast', 'stops'])
      for (const kind of photo.result.kinds as object[]) {
        expect(Object.keys(kind).sort()).toEqual(['direction', 'name', 'typical'])
      }
    }
  }
  expect(presets[2]!.photos.map((each) => each.badly)).toEqual([
    true,
    false,
    false,
    false,
    false,
    false,
  ])
  const { key } = presets[2]!.photos[0]!.result as { key: string }
  for (const [picture, type] of [
    ['ours', 'image/jpeg'],
    ['lightroom', 'image/jpeg'],
    ['small', 'image/jpeg'],
    ['seen', 'image/png'],
    ['over', 'image/png'],
  ]) {
    const answer = await demo.fetch(`/api/presets/pictures/${key}/${picture}`)
    expect(answer.status).toBe(200)
    expect(answer.headers.get('Content-Type')).toBe(type)
  }
  // Behind the same login as the rest.
  expect((await fetch(`${demo.url}/api/presets`)).status).toBe(401)
  expect((await fetch(`${demo.url}/api/presets/pictures/${key}/ours`)).status).toBe(401)
})

test('a server with no login says so, and answers without a session', async () => {
  const open = await startDemo({ login: false })
  try {
    expect(open.session).toBeNull()
    const session = await fetch(`${open.url}/api/session`)
    expect(await session.json()).toEqual({ username: null, login_required: false })
    expect((await fetch(`${open.url}/api/rolls`)).status).toBe(200)
  } finally {
    await open.stop()
  }
})
