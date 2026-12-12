import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, ENDPOINTS, type Fetcher, createClient, isUnreachable } from '@/api/client'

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

afterEach(() => vi.restoreAllMocks())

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
