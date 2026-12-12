import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  ApiError,
  ENDPOINTS,
  type Fetcher,
  TIMEOUTS_MS,
  createClient,
  isTimeout,
  isUnreachable,
} from '@/api/client'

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

    await api.setDecision('2026-12-11_demo_01', [4], 'reject')
    await api.setDecision('2026-12-11_demo_01', [4, 5, 6], 'keep')

    expect(fetcher.mock.calls[0]).toEqual([
      '/api/shots/4/decision',
      expect.objectContaining({ method: 'PUT', body: JSON.stringify({ decision: 'reject' }) }),
    ])
    expect(fetcher.mock.calls[1]).toEqual([
      '/api/rolls/2026-12-11_demo_01/decisions',
      expect.objectContaining({
        method: 'PUT',
        body: JSON.stringify({ decision: 'keep', shot_ids: [4, 5, 6] }),
      }),
    ])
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
    await api.approve('2026-12-11_demo_01')
    await api.setDecision('2026-12-11_demo_01', [4], 'keep')
    await api.setDecision('2026-12-11_demo_01', [4, 5], 'keep')

    expect(fetcher.mock.calls.map((call) => [call[0], call[1]?.method, call[1]?.body])).toEqual([
      ['/api/rolls/2026-12-11_demo_01/undo', 'POST', '{}'],
      ['/api/rolls/2026-12-11_demo_01/approve', 'POST', '{}'],
      ['/api/shots/4/decision', 'PUT', '{"decision":"keep"}'],
      ['/api/rolls/2026-12-11_demo_01/decisions', 'PUT', '{"decision":"keep","shot_ids":[4,5]}'],
    ])
    // The API refuses a write that is not declared as JSON.
    for (const call of fetcher.mock.calls) {
      expect(new Headers(call[1]?.headers).get('Content-Type')).toBe('application/json')
    }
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
      'PUT /api/shots/{shot_id}/decision',
      'PUT /api/rolls/{name}/decisions',
      'POST /api/rolls/{name}/undo',
      'POST /api/rolls/{name}/approve',
    ])
  })
})
