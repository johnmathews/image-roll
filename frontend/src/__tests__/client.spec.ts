import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  ApiError,
  ENDPOINTS,
  type Fetcher,
  TIMEOUTS_MS,
  api,
  createClient,
  isLoginRequired,
  isTimeout,
  isUnreachable,
  onLoginRequired,
} from '@/api/client'
import type { PresetLook } from '@/api/types'

function answer(status: number, body: unknown, contentType = 'application/json'): Response {
  const text = typeof body === 'string' ? body : JSON.stringify(body)
  return new Response(text, { status, headers: { 'Content-Type': contentType } })
}

async function failure(call: Promise<unknown>): Promise<ApiError> {
  try {
    await call
  } catch (error) {
    if (error instanceof ApiError) return error
    throw error
  }
  throw new Error('the call did not fail')
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.useRealTimers()
})

/** Watches a call: `error` is null until the call has failed. */
function outcome(call: Promise<unknown>): { error: ApiError | null } {
  const seen: { error: ApiError | null } = { error: null }
  call.catch((error: unknown) => {
    seen.error = error instanceof ApiError ? error : new ApiError(0, 'not_an_api_error', '')
  })
  return seen
}

/** A server that never answers. A real fetch gives up when its signal aborts, so this does too. */
function silent(): { fetcher: Fetcher; signals: AbortSignal[] } {
  const signals: AbortSignal[] = []
  const fetcher: Fetcher = (_input, init) =>
    new Promise((_resolve, reject) => {
      const signal = init?.signal
      if (!signal) return
      signals.push(signal)
      signal.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')))
    })
  return { fetcher, signals }
}

describe('the API client', () => {
  it('asks for the roll list and returns its rolls', async () => {
    const fetcher = vi.fn<Fetcher>(async () =>
      answer(200, { rolls: [{ name: '2026-12-11_demo_01' }] }),
    )
    const api = createClient(fetcher)

    const rolls = await api.listRolls()

    expect(rolls).toEqual([{ name: '2026-12-11_demo_01' }])
    expect(fetcher).toHaveBeenCalledWith('/api/rolls', expect.objectContaining({ method: 'GET' }))
  })

  it('escapes a roll name in the path', async () => {
    const fetcher = vi.fn<Fetcher>(async () =>
      answer(200, { roll: {}, groups: [], not_scored: [] }),
    )
    await createClient(fetcher).getRoll('a roll/with?odd#name')
    expect(fetcher.mock.calls[0]?.[0]).toBe('/api/rolls/a%20roll%2Fwith%3Fodd%23name')
  })

  it('sends one decision to the shot route and several to the batch route', async () => {
    const fetcher = vi.fn<Fetcher>(async () =>
      answer(200, { changed: [], unchanged: [], counts: {} }),
    )
    const api = createClient(fetcher)

    await api.setDecision('2026-12-11_demo_01', [4], 'undecided')
    await api.setDecision('2026-12-11_demo_01', [4, 5, 6], 'keep')

    expect(fetcher.mock.calls[0]).toEqual([
      '/api/shots/4/decision',
      expect.objectContaining({ method: 'PUT', body: JSON.stringify({ decision: 'undecided' }) }),
    ])
    expect(fetcher.mock.calls[1]).toEqual([
      '/api/rolls/2026-12-11_demo_01/decisions',
      expect.objectContaining({
        method: 'PUT',
        body: JSON.stringify({ decision: 'keep', shot_ids: [4, 5, 6] }),
      }),
    ])
  })

  it('lets a decision on one shot outlive the page', async () => {
    const fetcher = vi.fn<Fetcher>(async () => answer(200, { counts: {} }))
    const api = createClient(fetcher)
    await api.setDecision('r', [3], 'keep')
    await api.setDecision('r', [3], 'keep', { rating: 4 })
    await api.setDecision('r', [3, 4], 'keep')
    expect(fetcher.mock.calls.map((call) => call[1]?.keepalive ?? false)).toEqual([
      true,
      true,
      true,
    ])
  })

  it('sends marks to the roll’s route, and lets them outlive the page when asked to', async () => {
    const fetcher = vi.fn<Fetcher>(async () => answer(200, { counts: {} }))
    const api = createClient(fetcher)

    await api.setViewed('2026-12-11_demo_01', [3, 4], true)
    await api.setViewed('2026-12-11_demo_01', [3], false, { keepalive: true })

    expect(fetcher.mock.calls.map((call) => [call[0], call[1]?.method, call[1]?.body])).toEqual([
      ['/api/rolls/2026-12-11_demo_01/viewed', 'POST', '{"shot_ids":[3,4],"viewed":true}'],
      ['/api/rolls/2026-12-11_demo_01/viewed', 'POST', '{"shot_ids":[3],"viewed":false}'],
    ])
    expect(fetcher.mock.calls.map((call) => call[1]?.keepalive ?? false)).toEqual([false, true])
    // The most the browser lets a request of a closing page carry is 64 KB.
    const most = Array.from({ length: 500 }, (_, index) => 9_000_000 + index)
    await api.setViewed('r', most, true, { keepalive: true })
    expect(String(fetcher.mock.lastCall?.[1]?.body).length).toBeLessThan(16_000)
  })

  it('sends a rating with the keep to the shot route, and null to clear the stars (W13, #7)', async () => {
    const fetcher = vi.fn<Fetcher>(async () =>
      answer(200, { changed: [], unchanged: [], counts: {} }),
    )
    const api = createClient(fetcher)

    await api.setDecision('2026-12-11_demo_01', [3], 'keep', { rating: 3 })
    await api.setDecision('2026-12-11_demo_01', [4], 'keep', { rating: null })
    await api.setDecision('2026-12-11_demo_01', [4], 'keep')

    expect(fetcher.mock.calls.map((call) => [call[0], call[1]?.method, call[1]?.body])).toEqual([
      ['/api/shots/3/decision', 'PUT', '{"decision":"keep","rating":3}'],
      ['/api/shots/4/decision', 'PUT', '{"decision":"keep","rating":null}'],
      // No rating key: the server leaves the stars as they are.
      ['/api/shots/4/decision', 'PUT', '{"decision":"keep"}'],
    ])
  })

  it('never sends a rating to the batch route, which takes none', async () => {
    const fetcher = vi.fn<Fetcher>(async () => answer(200, {}))
    const api = createClient(fetcher)

    await expect(api.setDecision('r', [4, 5], 'keep', { rating: 3 })).rejects.toThrow()
    expect(fetcher).not.toHaveBeenCalled()
  })

  it("turns the API's error body into an ApiError with its code, message and hint", async () => {
    const fetcher = async () =>
      answer(409, {
        error: {
          code: 'roll_not_reviewable',
          message: "Couldn't set the decision: the roll is approved.",
          hint: 'Decisions are fixed once a roll is approved.',
        },
      })

    const error = await failure(createClient(fetcher).setDecision('r', [1], 'keep'))

    expect(error.status).toBe(409)
    expect(error.code).toBe('roll_not_reviewable')
    expect(error.message).toBe("Couldn't set the decision: the roll is approved.")
    expect(error.hint).toBe('Decisions are fixed once a roll is approved.')
    expect(isUnreachable(error)).toBe(false)
  })

  it('reports a server that does not answer as unreachable', async () => {
    const fetcher = async (): Promise<Response> => {
      throw new TypeError('Failed to fetch')
    }

    const error = await failure(createClient(fetcher).listRolls())

    expect(error.code).toBe('unreachable')
    expect(error.status).toBe(0)
    expect(isUnreachable(error)).toBe(true)
  })

  it('reports an error that is not in the API shape, such as a proxy page, by its status', async () => {
    const fetcher = async () => answer(502, '<html>Bad gateway</html>', 'text/html')

    const error = await failure(createClient(fetcher).listRolls())

    expect(error.status).toBe(502)
    expect(error.code).toBe('bad_response')
    expect(error.message).not.toContain('<html>')
  })

  it('reports a 200 that is not JSON as a bad response', async () => {
    const fetcher = async () => answer(200, 'image-roll review API. The front end is not built')

    const error = await failure(createClient(fetcher).listRolls())

    expect(error.code).toBe('bad_response')
  })

  it('keeps the dataset-not-ready code and hint', async () => {
    const fetcher = async () =>
      answer(503, {
        error: { code: 'dataset_not_ready', message: 'no catalogue', hint: 'image-roll init' },
      })

    const error = await failure(createClient(fetcher).listRolls())

    expect(error.code).toBe('dataset_not_ready')
    expect(error.hint).toBe('image-roll init')
  })

  it('sends every write as JSON, with an empty object when there is nothing to say', async () => {
    const fetcher = vi.fn<Fetcher>(async () => answer(200, {}))
    const api = createClient(fetcher)

    await api.undo('2026-12-11_demo_01')
    await api.redo('2026-12-11_demo_01')
    await api.approve('2026-12-11_demo_01')
    await api.setDecision('2026-12-11_demo_01', [4], 'keep')
    await api.setDecision('2026-12-11_demo_01', [4, 5], 'keep')

    expect(fetcher.mock.calls.map((call) => [call[0], call[1]?.method, call[1]?.body])).toEqual([
      ['/api/rolls/2026-12-11_demo_01/undo', 'POST', '{}'],
      ['/api/rolls/2026-12-11_demo_01/redo', 'POST', '{}'],
      ['/api/rolls/2026-12-11_demo_01/approve', 'POST', '{}'],
      ['/api/shots/4/decision', 'PUT', '{"decision":"keep"}'],
      ['/api/rolls/2026-12-11_demo_01/decisions', 'PUT', '{"decision":"keep","shot_ids":[4,5]}'],
    ])
    // The API refuses a write that is not declared as JSON.
    for (const call of fetcher.mock.calls) {
      expect(new Headers(call[1]?.headers).get('Content-Type')).toBe('application/json')
    }
  })

  it('confirms a roll with no shot kept with keep_nothing, and only when asked', async () => {
    const fetcher = vi.fn<Fetcher>(async () => answer(200, {}))
    const api = createClient(fetcher)

    await api.approve('2026-12-11_demo_01', { keepNothing: true })
    await api.approve('2026-12-11_demo_01', { keepNothing: false })
    await api.approve('2026-12-11_demo_01', {})

    expect(fetcher.mock.calls.map((call) => call[1]?.body)).toEqual([
      '{"keep_nothing":true}',
      '{}',
      '{}',
    ])
  })

  it('sends no body and no content type with a read', async () => {
    const fetcher = vi.fn<Fetcher>(async () => answer(200, { rolls: [] }))
    await createClient(fetcher).listRolls()
    expect(fetcher.mock.calls[0]?.[1]?.body).toBeUndefined()
    expect(new Headers(fetcher.mock.calls[0]?.[1]?.headers).get('Content-Type')).toBeNull()
  })

  it('keeps the time limits in one place: 15 s to read, 30 s to write, 120 s to approve', () => {
    expect(TIMEOUTS_MS).toEqual({ read: 15_000, write: 30_000, approve: 120_000 })
  })

  it('gives up on a read the server never answers, and says the server did not answer', async () => {
    vi.useFakeTimers()
    const { fetcher, signals } = silent()
    const reading = outcome(createClient(fetcher).getRoll('2026-12-11_demo_01'))

    await vi.advanceTimersByTimeAsync(14_999)
    expect(reading.error).toBeNull()
    await vi.advanceTimersByTimeAsync(1)

    const error = reading.error
    expect(error?.code).toBe('timeout')
    expect(error?.status).toBe(0)
    expect(error?.message).toBe(
      'The server did not answer GET /api/rolls/2026-12-11_demo_01 within 15 seconds.',
    )
    expect(signals[0]?.aborted).toBe(true) // the request itself is given up, not only waited on
    expect(isTimeout(error)).toBe(true)
    expect(isUnreachable(error)).toBe(true) // a timeout is a server that did not answer
  })

  it('gives a write 30 seconds and an approval 120', async () => {
    vi.useFakeTimers()
    const { fetcher } = silent()
    const api = createClient(fetcher)
    const deciding = outcome(api.setDecision('r', [4], 'keep'))
    const undoing = outcome(api.undo('r'))
    const approving = outcome(api.approve('r'))

    await vi.advanceTimersByTimeAsync(29_999)
    expect([deciding.error, undoing.error, approving.error]).toEqual([null, null, null])
    await vi.advanceTimersByTimeAsync(1)
    expect([deciding.error?.code, undoing.error?.code]).toEqual(['timeout', 'timeout'])
    expect(approving.error).toBeNull()

    await vi.advanceTimersByTimeAsync(89_999)
    expect(approving.error).toBeNull()
    await vi.advanceTimersByTimeAsync(1)
    expect(approving.error?.message).toBe(
      'The server did not answer POST /api/rolls/r/approve within 120 seconds.',
    )
  })

  it('gives up on an answer whose body never ends', async () => {
    vi.useFakeTimers()
    const fetcher: Fetcher = async () =>
      ({ ok: true, status: 200, json: () => new Promise(() => {}) }) as unknown as Response
    const reading = outcome(createClient(fetcher).listRolls())

    await vi.advanceTimersByTimeAsync(15_000)

    expect(reading.error?.code).toBe('timeout')
  })

  it('leaves no timer behind once the server has answered', async () => {
    vi.useFakeTimers()
    const fetcher = vi.fn<Fetcher>(async () => answer(200, { rolls: [] }))

    await createClient(fetcher).listRolls()

    expect(fetcher.mock.calls[0]?.[1]?.signal?.aborted).toBe(false)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('reports a request that fails before its time is up as unreachable, not as a timeout', async () => {
    const fetcher = async (): Promise<Response> => {
      throw new TypeError('Failed to fetch')
    }

    const error = await failure(createClient(fetcher).undo('r'))

    expect(error.code).toBe('unreachable')
    expect(isTimeout(error)).toBe(false)
  })

  it('names every endpoint it calls, for the contract check', () => {
    expect(ENDPOINTS.map((endpoint) => `${endpoint.method} ${endpoint.path}`)).toEqual([
      'GET /api/rolls',
      'GET /api/rolls/{name}',
      'GET /api/shots/{shot_id}',
      'GET /api/shots/{shot_id}/preview',
      'GET /api/shots/{shot_id}/overlay',
      'PUT /api/shots/{shot_id}/decision',
      'PUT /api/shots/{shot_id}/edit',
      'POST /api/shots/{shot_id}/edit/turn',
      'POST /api/shots/{shot_id}/edit/auto-exposure',
      'GET /api/shots/{shot_id}/auto-exposure',
      'GET /api/shots/{shot_id}/raw',
      'POST /api/shots/{shot_id}/raw',
      'PUT /api/rolls/{name}/decisions',
      'POST /api/rolls/{name}/viewed',
      'POST /api/rolls/{name}/undo',
      'POST /api/rolls/{name}/redo',
      'POST /api/rolls/{name}/approve',
      'POST /api/rolls/{name}/finished-photos/retry',
      'GET /api/rolls/{name}/ready-to-edit',
      'GET /api/rolls/{name}/edited-pictures',
      'GET /api/session',
      'POST /api/session',
      'DELETE /api/session',
      'GET /api/progress',
      'GET /api/account',
      'POST /api/account/password',
      'GET /api/settings',
      'GET /api/preferences',
      'PUT /api/preferences',
      'GET /api/presets',
      'GET /api/presets/pictures/{key}/{kind}',
      'PUT /api/presets/{preset_id}/look',
      'GET /api/search/shots',
      'GET /api/search/docs',
      'POST /api/search/ask',
      'GET /api/tuning',
      'PUT /api/tuning',
      'POST /api/tuning/preview',
    ])
  })
})

describe('the overlay call', () => {
  it('reads the overlay of GET /api/shots/{id}/overlay, and null for a shot with none', async () => {
    const overlay = { aspect: 1.5, objects: [], subject: null, depth: null }
    const fetcher = vi
      .fn<Fetcher>()
      .mockResolvedValueOnce(answer(200, { overlay }))
      .mockResolvedValueOnce(answer(200, { overlay: null }))
    const client = createClient(fetcher)

    expect(await client.getOverlay(7)).toEqual(overlay)
    expect(await client.getOverlay(8)).toBeNull()
    expect(fetcher.mock.calls.map(([path]) => path)).toEqual([
      '/api/shots/7/overlay',
      '/api/shots/8/overlay',
    ])
  })
})

describe('the progress call', () => {
  it('reads the runs of GET /api/progress', async () => {
    const run = { run_id: 'r1', kind: 'ingest', phase: 'copying' }
    const fetcher = vi.fn<Fetcher>(async () => answer(200, { runs: [run] }))

    expect(await createClient(fetcher).getProgress()).toEqual([run])
    expect(fetcher.mock.calls[0]![0]).toBe('/api/progress')
    expect(fetcher.mock.calls[0]![1]).toMatchObject({ method: 'GET' })
  })

  it('fails as any read does when the server is silent', async () => {
    const fetcher = vi.fn<Fetcher>(async () => {
      throw new TypeError('network')
    })

    await expect(createClient(fetcher).getProgress()).rejects.toMatchObject({
      code: 'unreachable',
    })
  })
})

describe('the session calls', () => {
  it('asks who is logged in', async () => {
    const fetcher = vi.fn<Fetcher>(async () =>
      answer(200, { username: 'demo', login_required: true }),
    )

    expect(await createClient(fetcher).getSession()).toEqual({
      username: 'demo',
      login_required: true,
    })
    expect(fetcher.mock.calls[0]![0]).toBe('/api/session')
    expect(fetcher.mock.calls[0]![1]).toMatchObject({ method: 'GET' })
  })

  it('logs in with the user name and the password as JSON', async () => {
    const fetcher = vi.fn<Fetcher>(async () =>
      answer(200, { username: 'demo', login_required: true }),
    )

    await createClient(fetcher).logIn('demo', 'demo-password')

    const [path, init] = fetcher.mock.calls[0]!
    expect(path).toBe('/api/session')
    expect(init).toMatchObject({
      method: 'POST',
      headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    })
    expect(JSON.parse(init!.body as string)).toEqual({
      username: 'demo',
      password: 'demo-password',
    })
  })

  it('gives a login the time of any other write: the server answers a held login at once', async () => {
    vi.useFakeTimers()
    const { fetcher } = silent()
    const seen = outcome(createClient(fetcher).logIn('demo', 'wrong'))

    await vi.advanceTimersByTimeAsync(TIMEOUTS_MS.write - 1)
    expect(seen.error).toBeNull()
    await vi.advanceTimersByTimeAsync(1)
    expect(seen.error?.code).toBe('timeout')
  })

  it('reads the wait a refused login carries, and the failures that start one', async () => {
    const refused = (status: number, code: string, seconds: number): Fetcher => {
      return async () =>
        answer(status, {
          error: {
            code,
            message: 'Couldn’t log in.',
            hint: 'Wait, then try again.',
            retry_after_seconds: seconds,
            failures_before_wait: 5,
          },
        })
    }

    const failed = await failure(createClient(refused(401, 'login_failed', 4)).logIn('demo', 'x'))
    expect(failed.code).toBe('login_failed')
    expect(failed.loginWait).toEqual({ seconds: 4, afterFailures: 5 })

    const held = await failure(createClient(refused(429, 'login_held', 30)).logIn('demo', 'x'))
    expect(held.code).toBe('login_held')
    expect(held.loginWait).toEqual({ seconds: 30, afterFailures: 5 })

    const free = await failure(createClient(refused(401, 'login_failed', 0)).logIn('demo', 'x'))
    expect(free.loginWait).toEqual({ seconds: 0, afterFailures: 5 })
  })

  it.each([
    ['no wait at all', {}],
    ['a wait that is not a number', { retry_after_seconds: '4', failures_before_wait: 5 }],
    ['a wait below zero', { retry_after_seconds: -1, failures_before_wait: 5 }],
    ['a wait that is not whole', { retry_after_seconds: 1.5, failures_before_wait: 5 }],
    ['no count of failures', { retry_after_seconds: 4 }],
    ['a count that is not a number', { retry_after_seconds: 4, failures_before_wait: null }],
  ])('makes up no wait from an answer with %s', async (_name, more) => {
    const api = createClient(async () =>
      answer(401, {
        error: { code: 'login_failed', message: 'Couldn’t log in.', hint: null, ...more },
      }),
    )

    expect((await failure(api.logIn('demo', 'x'))).loginWait).toBeNull()
  })

  it('logs out with a DELETE and no body', async () => {
    const fetcher = vi.fn<Fetcher>(async () =>
      answer(200, { username: null, login_required: true }),
    )

    await createClient(fetcher).logOut()

    const [path, init] = fetcher.mock.calls[0]!
    expect(path).toBe('/api/session')
    expect(init).toMatchObject({ method: 'DELETE' })
    expect(init!.body).toBeUndefined()
  })
})

describe('a request the server refuses for want of a login', () => {
  const refused = (): Response =>
    answer(401, {
      error: {
        code: 'login_required',
        message: 'The request GET /api/rolls was not answered: it carries no login.',
        hint: 'Log in on the review app’s login page, then try again.',
      },
    })

  it('tells the listener, and still fails with the server’s words', async () => {
    const loginRequired = vi.fn()
    const api = createClient(async () => refused(), loginRequired)

    const error = await failure(api.listRolls())

    expect(error.status).toBe(401)
    expect(error.code).toBe('login_required')
    expect(isLoginRequired(error)).toBe(true)
    expect(loginRequired).toHaveBeenCalledTimes(1)
  })

  it('tells the listener for a write too', async () => {
    const loginRequired = vi.fn()
    const api = createClient(async () => refused(), loginRequired)

    await failure(api.setDecision('2026-12-11_demo_01', [4], 'undecided'))

    expect(loginRequired).toHaveBeenCalledTimes(1)
  })

  it('does not tell the listener about the session calls, whose callers deal with it', async () => {
    const loginRequired = vi.fn()
    const api = createClient(async () => refused(), loginRequired)

    expect(isLoginRequired(await failure(api.getSession()))).toBe(true)
    await failure(api.logOut())

    expect(loginRequired).not.toHaveBeenCalled()
  })

  it('does not tell the listener about any other failure', async () => {
    const loginRequired = vi.fn()
    const failed = answer(401, {
      error: { code: 'login_failed', message: 'Couldn’t log in.', hint: null },
    })
    const api = createClient(async () => failed.clone(), loginRequired)

    await failure(api.logIn('demo', 'wrong'))
    await failure(api.listRolls())

    expect(loginRequired).not.toHaveBeenCalled()
  })

  it('reaches whoever listens to the app’s own client', async () => {
    const heard = vi.fn()
    const stop = onLoginRequired(heard)
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => refused()),
    )
    try {
      await failure(api.listRolls())
      expect(heard).toHaveBeenCalledTimes(1)
      stop()
      await failure(api.listRolls())
      expect(heard).toHaveBeenCalledTimes(1)
    } finally {
      stop()
      vi.unstubAllGlobals()
    }
  })
})

describe('the account and settings calls (docs/api.md §4.12, §4.13)', () => {
  const account = {
    username: 'demo',
    login_required: true,
    password: { source: 'settings_file', changed_at: null, changed_by: null },
    password_rules: { min_characters: 15, max_characters: 1024 },
  }

  it('reads the account', async () => {
    const fetcher = vi.fn<Fetcher>(async () => answer(200, account))

    expect(await createClient(fetcher).getAccount()).toEqual(account)
    expect(fetcher.mock.calls[0]![0]).toBe('/api/account')
    expect(fetcher.mock.calls[0]![1]).toMatchObject({ method: 'GET' })
  })

  it('sends the current password and the new one twice, as JSON, and reads the account back', async () => {
    const changed = {
      ...account,
      password: { source: 'catalogue', changed_at: 'x', changed_by: 'web' },
    }
    const fetcher = vi.fn<Fetcher>(async () => answer(200, changed))

    expect(
      await createClient(fetcher).changePassword({
        current: 'demo-password',
        new: 'a new pass phrase',
        again: 'a new pass phrase',
      }),
    ).toEqual(changed)
    const [path, init] = fetcher.mock.calls[0]!
    expect(path).toBe('/api/account/password')
    expect(init).toMatchObject({ method: 'POST' })
    expect(JSON.parse(init!.body as string)).toEqual({
      current: 'demo-password',
      new: 'a new pass phrase',
      again: 'a new pass phrase',
    })
  })

  it('keeps the wait a wrong current password carries, and does not take it for a lost session', async () => {
    const loginRequired = vi.fn()
    const fetcher: Fetcher = async () =>
      answer(401, {
        error: {
          code: 'current_password_wrong',
          message: 'The current password is wrong.',
          hint: 'Type it again.',
          retry_after_seconds: 4,
          failures_before_wait: 5,
        },
      })

    const error = await failure(
      createClient(fetcher, loginRequired).changePassword({ current: 'x', new: 'y', again: 'y' }),
    )
    expect(error.code).toBe('current_password_wrong')
    expect(error.loginWait).toEqual({ seconds: 4, afterFailures: 5 })
    expect(loginRequired).not.toHaveBeenCalled()
  })

  it('reads the settings', async () => {
    const settings = { version: '0.1.0' }
    const fetcher = vi.fn<Fetcher>(async () => answer(200, settings))

    expect(await createClient(fetcher).getSettings()).toEqual(settings)
    expect(fetcher.mock.calls[0]![0]).toBe('/api/settings')
  })

  it('reads the preferences, and keeps one with a PUT of that one alone', async () => {
    const fetcher = vi.fn<Fetcher>(async () => answer(200, { depth_colours: 'ramp' }))
    const client = createClient(fetcher)

    expect(await client.getPreferences()).toEqual({ depth_colours: 'ramp' })
    expect(fetcher.mock.calls[0]![0]).toBe('/api/preferences')
    expect(fetcher.mock.calls[0]![1]?.method).toBe('GET')

    expect(await client.savePreferences({ depth_colours: 'ramp' })).toEqual({
      depth_colours: 'ramp',
    })
    const [path, init] = fetcher.mock.calls[1]!
    expect(path).toBe('/api/preferences')
    expect(init?.method).toBe('PUT')
    expect(JSON.parse(String(init?.body))).toEqual({ depth_colours: 'ramp' })
  })

  it('keeps a preset’s look with a PUT of all eight parts', async () => {
    const look: PresetLook = {
      shadows: 20,
      midtone_contrast: 35,
      highlights: -25,
      darkest: 10,
      lightest: null,
      points: [[72, 74]],
      black_point: 40,
      white_point: 5,
    }
    const fetcher = vi.fn<Fetcher>(async () => answer(200, look))

    expect(await createClient(fetcher).savePresetLook('0123456789abcdef', look)).toEqual(look)
    const [path, init] = fetcher.mock.calls[0]!
    expect(path).toBe('/api/presets/0123456789abcdef/look')
    expect(init?.method).toBe('PUT')
    expect(JSON.parse(String(init?.body))).toEqual(look)
  })

  it('saves an edit with the version it was made on, and asks for a RAW with an empty body', async () => {
    const fetcher = vi.fn<Fetcher>(async () => answer(200, { state: 'waiting' }))
    const client = createClient(fetcher)
    await client.saveEdit(4, { version: 'a1', document: null })
    await client.turnPhoto(4)
    await client.setAutoExposure(4)
    await client.getAutoExposure(4)
    await client.getEditedPictures('a roll', [3, 4])
    await client.askRaw(4)
    await client.getRaw(4)
    expect(
      fetcher.mock.calls.map(([path, init]) => [init?.method, path, init?.body ?? null]),
    ).toEqual([
      ['PUT', '/api/shots/4/edit', '{"version":"a1","document":null}'],
      ['POST', '/api/shots/4/edit/turn', '{}'],
      ['POST', '/api/shots/4/edit/auto-exposure', '{}'],
      ['GET', '/api/shots/4/auto-exposure', null],
      ['GET', '/api/rolls/a%20roll/edited-pictures?shots=3,4', null],
      ['POST', '/api/shots/4/raw', '{}'],
      ['GET', '/api/shots/4/raw', null],
    ])
  })

  it('fails with the server’s code when it turns a preference down', async () => {
    const fetcher = vi.fn<Fetcher>(async () =>
      answer(422, {
        error: { code: 'preference_invalid', message: 'No such colours.', hint: 'Use hues.' },
      }),
    )
    const error = await failure(createClient(fetcher).savePreferences({ depth_colours: 'ramp' }))
    expect(error.status).toBe(422)
    expect(error.code).toBe('preference_invalid')
  })
})

describe('a 401 that a password change made stale (ADR-0016)', () => {
  const refused = (): Response =>
    answer(401, {
      error: { code: 'login_required', message: 'No login.', hint: null },
    })
  const account = {
    username: 'demo',
    login_required: true,
    password: { source: 'catalogue', changed_at: 'x', changed_by: 'web' },
    password_rules: { min_characters: 15, max_characters: 1024 },
  }
  const CHANGE = { current: 'demo-password', new: 'a new pass phrase', again: 'a new pass phrase' }

  /** A server whose answers are held until the test lets each one go. */
  function held(): { fetcher: Fetcher; answer: (path: string, response: Response) => void } {
    const waiting = new Map<string, (response: Response) => void>()
    return {
      fetcher: (input) => new Promise((resolve) => waiting.set(String(input), resolve)),
      answer: (path, response) => waiting.get(path)!(response),
    }
  }

  it('does not log out for a poll sent with the old cookie and refused after the change answered', async () => {
    const loginRequired = vi.fn()
    const server = held()
    const api = createClient(server.fetcher, loginRequired)

    const poll = failure(api.getProgress())
    const change = api.changePassword(CHANGE)
    server.answer('/api/account/password', answer(200, account))
    await change
    server.answer('/api/progress', refused())

    expect((await poll).code).toBe('login_required')
    expect(loginRequired).not.toHaveBeenCalled()
  })

  it('does not log out for a request refused while the change is still on its way', async () => {
    const loginRequired = vi.fn()
    const server = held()
    const api = createClient(server.fetcher, loginRequired)

    const change = api.changePassword(CHANGE)
    const poll = failure(api.getProgress())
    server.answer('/api/progress', refused())
    await poll
    expect(loginRequired).not.toHaveBeenCalled()
    server.answer('/api/account/password', answer(200, account))
    await change
  })

  it('logs out as before for a request sent after the change answered', async () => {
    const loginRequired = vi.fn()
    const server = held()
    const api = createClient(server.fetcher, loginRequired)

    const change = api.changePassword(CHANGE)
    server.answer('/api/account/password', answer(200, account))
    await change
    const poll = failure(api.getProgress())
    server.answer('/api/progress', refused())
    await poll

    expect(loginRequired).toHaveBeenCalledTimes(1)
  })

  it('logs out as before when a change that started during the request was refused', async () => {
    const loginRequired = vi.fn()
    const server = held()
    const api = createClient(server.fetcher, loginRequired)

    const poll = failure(api.getProgress())
    const change = failure(api.changePassword(CHANGE))
    server.answer(
      '/api/account/password',
      answer(401, { error: { code: 'current_password_wrong', message: 'Wrong.', hint: null } }),
    )
    await change
    server.answer('/api/progress', refused())
    await poll

    expect(loginRequired).toHaveBeenCalledTimes(1)
  })
})
