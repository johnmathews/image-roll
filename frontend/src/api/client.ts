/**
 * The one module that talks to the review API (docs/api.md).
 *
 * Every failure comes out as an {@link ApiError}: the API's own error body when there is one,
 * `unreachable` when the server did not answer, `timeout` when it did not answer in time, and
 * `bad_response` when the answer is not the API's (a proxy's error page, or the plain-text page
 * of a server with no front end).
 *
 * Every request has a time limit ({@link TIMEOUTS_MS}). A request that is never answered would
 * hold every later change to the roll behind it, because the store sends those one at a time.
 *
 * Every write is sent as JSON, with `{}` when there is nothing to say: the API refuses a write
 * that does not declare `Content-Type: application/json` (docs/api.md). Requests go to the
 * page's own origin, which the API also requires of a write.
 */
import type {
  ApproveResult,
  Decision,
  DecisionResult,
  ErrorBody,
  RollDetail,
  RollSummary,
  ShotFull,
  UndoResult,
} from './types'

/** Every endpoint this client calls, as the API's OpenAPI document names it. */
export const ENDPOINTS = [
  { method: 'GET', path: '/api/rolls' },
  { method: 'GET', path: '/api/rolls/{name}' },
  { method: 'GET', path: '/api/shots/{shot_id}' },
  { method: 'GET', path: '/api/shots/{shot_id}/preview' },
  { method: 'PUT', path: '/api/shots/{shot_id}/decision' },
  { method: 'PUT', path: '/api/rolls/{name}/decisions' },
  { method: 'POST', path: '/api/rolls/{name}/undo' },
  { method: 'POST', path: '/api/rolls/{name}/approve' },
] as const

type Method = (typeof ENDPOINTS)[number]['method']

/**
 * How long a request may take, in milliseconds, before it is given up. An approval copies the
 * roll's files to the outbox before it answers, so it gets the longest.
 */
export const TIMEOUTS_MS = { read: 15_000, write: 30_000, approve: 120_000 } as const

/** A request the API refused or never answered. */
export class ApiError extends Error {
  /** The HTTP status, or 0 when the server did not answer. */
  readonly status: number
  /** The API's error code (docs/api.md §3), or `unreachable`, `timeout` or `bad_response`. */
  readonly code: string
  /** What to do, in the server's words, when it said. */
  readonly hint: string | null

  constructor(status: number, code: string, message: string, hint: string | null = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.hint = hint
  }
}

/** True when the server did not answer within the request's time limit. */
export const isTimeout = (error: unknown): boolean =>
  error instanceof ApiError && error.code === 'timeout'

/** True when the server did not answer at all, or not in time. */
export const isUnreachable = (error: unknown): boolean =>
  error instanceof ApiError && (error.code === 'unreachable' || error.code === 'timeout')

/** True when the API answered that the thing asked for does not exist. */
export const isNotFound = (error: unknown): boolean =>
  error instanceof ApiError && error.status === 404

/** The error as an ApiError, whatever was thrown. */
export function asApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error
  return new ApiError(0, 'unexpected', error instanceof Error ? error.message : String(error))
}

function isErrorBody(body: unknown): body is ErrorBody {
  if (typeof body !== 'object' || body === null || !('error' in body)) return false
  const error = (body as { error: unknown }).error
  return (
    typeof error === 'object' &&
    error !== null &&
    typeof (error as { code?: unknown }).code === 'string' &&
    typeof (error as { message?: unknown }).message === 'string'
  )
}

export type Fetcher = (input: string, init?: RequestInit) => Promise<Response>

export interface Client {
  listRolls(): Promise<RollSummary[]>
  getRoll(name: string): Promise<RollDetail>
  getShot(id: number): Promise<ShotFull>
  /** One shot goes to the shot's own route. Several go to the roll's batch route as one action. */
  setDecision(roll: string, shotIds: readonly number[], decision: Decision): Promise<DecisionResult>
  undo(roll: string): Promise<UndoResult>
  approve(roll: string): Promise<ApproveResult>
}

export function createClient(fetcher: Fetcher = (input, init) => fetch(input, init)): Client {
  /** Sends one request and reads its answer. `signal` gives the request up when it aborts. */
  async function send<T>(
    method: Method,
    path: string,
    body: unknown,
    signal: AbortSignal,
  ): Promise<T> {
    let response: Response
    try {
      response = await fetcher(path, {
        method,
        headers:
          body === undefined
            ? { Accept: 'application/json' }
            : { Accept: 'application/json', 'Content-Type': 'application/json' },
        body: body === undefined ? undefined : JSON.stringify(body),
        signal,
      })
    } catch {
      throw new ApiError(0, 'unreachable', `The server did not answer ${method} ${path}.`)
    }
    let parsed: unknown
    try {
      parsed = await response.json()
    } catch {
      throw new ApiError(
        response.status,
        'bad_response',
        `${method} ${path} answered ${response.status} with a body that is not JSON.`,
      )
    }
    if (!response.ok) {
      if (isErrorBody(parsed)) {
        const { code, message, hint } = parsed.error
        throw new ApiError(response.status, code, message, hint ?? null)
      }
      throw new ApiError(
        response.status,
        'bad_response',
        `${method} ${path} answered ${response.status} with a body that is not the API's.`,
      )
    }
    return parsed as T
  }

  /**
   * One request with its time limit, which covers the answer's body too. When the time is up
   * the request is aborted and the failure is a `timeout`, whatever the fetcher then does.
   */
  async function request<T>(
    method: Method,
    path: string,
    body?: unknown,
    limit: number = method === 'GET' ? TIMEOUTS_MS.read : TIMEOUTS_MS.write,
  ): Promise<T> {
    const controller = new AbortController()
    const timeUp = new Promise<never>((_resolve, reject) => {
      controller.signal.addEventListener('abort', () =>
        reject(
          new ApiError(
            0,
            'timeout',
            `The server did not answer ${method} ${path} within ${limit / 1000} seconds.`,
          ),
        ),
      )
    })
    const timer = setTimeout(() => controller.abort(), limit)
    try {
      return await Promise.race([send<T>(method, path, body, controller.signal), timeUp])
    } finally {
      clearTimeout(timer)
    }
  }

  const roll = (name: string): string => `/api/rolls/${encodeURIComponent(name)}`

  return {
    listRolls: async () => (await request<{ rolls: RollSummary[] }>('GET', '/api/rolls')).rolls,
    getRoll: (name) => request<RollDetail>('GET', roll(name)),
    getShot: async (id) => (await request<{ shot: ShotFull }>('GET', `/api/shots/${id}`)).shot,
    setDecision: (name, shotIds, decision) => {
      const [only] = shotIds
      return shotIds.length === 1 && only !== undefined
        ? request<DecisionResult>('PUT', `/api/shots/${only}/decision`, { decision })
        : request<DecisionResult>('PUT', `${roll(name)}/decisions`, {
            decision,
            shot_ids: [...shotIds],
          })
    },
    undo: (name) => request<UndoResult>('POST', `${roll(name)}/undo`, {}),
    approve: (name) =>
      request<ApproveResult>('POST', `${roll(name)}/approve`, {}, TIMEOUTS_MS.approve),
  }
}

/** The client the app uses. Tests build their own with a fake fetcher. */
export const api: Client = createClient()
