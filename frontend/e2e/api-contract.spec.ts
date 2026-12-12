// The typed client against the server it talks to. The API's OpenAPI document types its request
// bodies and leaves every response as free JSON, so the response shapes in src/api/types.ts are
// checked here against real answers: every field the app reads is there, with a value the types
// allow.
import { ENDPOINTS } from '../src/api/client.ts'
import { DEMO_ROLL, apiRoll, expect, readingOrder, test } from './support/fixtures.ts'

const DECISIONS = ['keep', 'reject', 'undecided']
const STATES = ['ingested', 'analysed', 'approved', 'uploaded']
const UPLOADS = ['none', 'ready', 'uploading', 'failed']
const KINDS = ['burst', 'similar', 'single']
const SUGGESTIONS = ['pick', 'reject', 'none']
const SHAPES = ['raw+rendered', 'raw', 'rendered', 'live_photo', 'video', 'other']
const FILE_KINDS = ['raw', 'rendered', 'video', 'sidecar', 'other']

const get = async (url: string): Promise<Record<string, unknown>> =>
  (await (await fetch(url)).json()) as Record<string, unknown>

test('every endpoint the client calls is in the API’s OpenAPI document', async ({ demo }) => {
  const document = (await get(`${demo.url}/api/openapi.json`)) as {
    paths: Record<string, Record<string, unknown>>
  }
  for (const { method, path } of ENDPOINTS) {
    expect(document.paths[path], `${path} is not in the document`).toBeDefined()
    expect(Object.keys(document.paths[path]!), `${method} ${path}`).toContain(method.toLowerCase())
  }
})

test('the roll list has the fields the app reads', async ({ demo }) => {
  const { rolls } = (await get(`${demo.url}/api/rolls`)) as { rolls: Record<string, unknown>[] }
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
      ]),
    )
    expect(STATES).toContain(roll.state)
    expect(Object.keys(roll.counts as object).sort()).toEqual([
      'kept',
      'rejected',
      'shots',
      'undecided',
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
  const { shot } = (await get(`${demo.url}/api/shots/${scored.id}`)) as {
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

test('an error has the one shape the client reads', async ({ demo }) => {
  const answer = await fetch(`${demo.url}/api/rolls/2020-01-01_nothing_01`)
  expect(answer.status).toBe(404)
  const body = (await answer.json()) as {
    error: { code: string; message: string; hint: string | null }
  }
  expect(body.error.code).toBe('unknown_roll')
  expect(typeof body.error.message).toBe('string')
  expect('hint' in body.error).toBe(true)
})
