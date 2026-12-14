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
 *
 * On a server with a login, a request without a session is answered `401 login_required`
 * (docs/api.md §1.2). The client then tells whoever listens ({@link onLoginRequired}), which is
 * how the app gets to its login screen from any call, and fails the call as it would any other.
 * The browser sends the session cookie by itself: requests go to the page's own origin.
 */
import type {
  Account,
  ApproveResult,
  Decision,
  DecisionResult,
  ErrorBody,
  PasswordChange,
  ProgressRun,
  RollDetail,
  RollSummary,
  ServerSettings,
  Session,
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
  { method: 'GET', path: '/api/session' },
  { method: 'POST', path: '/api/session' },
  { method: 'DELETE', path: '/api/session' },
  { method: 'GET', path: '/api/progress' },
  { method: 'GET', path: '/api/account' },
  { method: 'POST', path: '/api/account/password' },
  { method: 'GET', path: '/api/settings' },
] as const

type Method = (typeof ENDPOINTS)[number]['method']

/**
 * How long a request may take, in milliseconds, before it is given up. An approval copies the
 * roll's files to the outbox before it answers, so it gets the longest. A login is a write like
 * any other: the server answers a login it holds back at once, with the wait (docs/api.md §1.2).
 */
export const TIMEOUTS_MS = {
  read: 15_000,
  write: 30_000,
  approve: 120_000,
} as const

/** The API's code for a request that carries no session, on a server with a login. */
export const LOGIN_REQUIRED = 'login_required'

/** The API's code for a login refused unchecked, because the server takes none for a while. */
export const LOGIN_HELD = 'login_held'

const loginListeners = new Set<() => void>()

/**
 * Calls `listener` whenever the server refuses a request for want of a login. Returns the
 * function that stops it.
 */
export function onLoginRequired(listener: () => void): () => void {
  loginListeners.add(listener)
  return () => {
    loginListeners.delete(listener)
  }
}

/** Tells every listener that the server asked for a login. */
export function notifyLoginRequired(): void {
  for (const listener of [...loginListeners]) listener()
}

/**
 * What a refused login says about the server's hold on logins (docs/api.md §4.10). Both figures
 * are the server's own. The app shows no wait that did not come from here.
 */
export interface LoginWait {
  /** Whole seconds until the server takes the next login. 0 when it takes one now. */
  seconds: number
  /** How many failed logins in a row start a wait. */
  afterFailures: number
}

/** A request the API refused or never answered. */
export class ApiError extends Error {
  /** The HTTP status, or 0 when the server did not answer. */
  readonly status: number
  /** The API's error code (docs/api.md §3), or `unreachable`, `timeout` or `bad_response`. */
  readonly code: string
  /** What to do, in the server's words, when it said. */
  readonly hint: string | null
  /** The wait a refused login carries. Null on every other failure. */
  readonly loginWait: LoginWait | null

  constructor(
    status: number,
    code: string,
    message: string,
    hint: string | null = null,
    loginWait: LoginWait | null = null,
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.hint = hint
    this.loginWait = loginWait
  }
}

const isCount = (value: unknown): value is number =>
  typeof value === 'number' && Number.isSafeInteger(value) && value >= 0

/** The wait in an error body, when it carries both figures as whole numbers. Else null. */
function loginWaitOf(error: ErrorBody['error']): LoginWait | null {
  const { retry_after_seconds: seconds, failures_before_wait: afterFailures } = error
  return isCount(seconds) && isCount(afterFailures) ? { seconds, afterFailures } : null
}

/** True when the server did not answer within the request's time limit. */
export const isTimeout = (error: unknown): boolean =>
  error instanceof ApiError && error.code === 'timeout'

/** True when the server did not answer at all, or not in time. */
export const isUnreachable = (error: unknown): boolean =>
  error instanceof ApiError && (error.code === 'unreachable' || error.code === 'timeout')

/** True when the server refused the request because it carries no session. */
export const isLoginRequired = (error: unknown): boolean =>
  error instanceof ApiError && error.status === 401 && error.code === LOGIN_REQUIRED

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
  /** `keepNothing` confirms that no shot of the roll is kept (docs/api.md §4.9). */
  approve(roll: string, options?: { keepNothing?: boolean }): Promise<ApproveResult>
  /** Who is logged in. Fails with `login_required` when nobody is, on a server with a login. */
  getSession(): Promise<Session>
  logIn(username: string, password: string): Promise<Session>
  logOut(): Promise<Session>
  /** The card copies and analyses that run, or that ended in the last 10 minutes. */
  getProgress(): Promise<ProgressRun[]>
  /** Who is logged in and where the password comes from (docs/api.md §4.12). */
  getAccount(): Promise<Account>
  /**
   * Changes the password. A wrong current password fails with `current_password_wrong`, which
   * counts toward the login's wait and carries it as a refused login does.
   */
  changePassword(change: PasswordChange): Promise<Account>
  /** The server's settings, each with the setting that changes it (docs/api.md §4.13). */
  getSettings(): Promise<ServerSettings>
}

const SESSION_PATH = '/api/session'

/**
 * `loginRequired` is called when the server refuses a request for want of a login. The three
 * session calls never call it: whoever asks who is logged in, logs in or logs out deals with
 * that answer itself.
 */
export function createClient(
  fetcher: Fetcher = (input, init) => fetch(input, init),
  loginRequired: () => void = notifyLoginRequired,
): Client {
  /**
   * A password change ends every session but the one it is sent with, and sets a new cookie for
   * that one (ADR-0016). A request that left with the old cookie can then be refused for want
   * of a login although this browser is still logged in. So a `login_required` is stale, and
   * tells no listener, when a change was on its way as it was answered, or a change has
   * succeeded since the request left. The next request finds out the truth.
   */
  let changing = 0
  let changes = 0

  /** Sends one request and reads its answer. `signal` gives the request up when it aborts. */
  async function send<T>(
    method: Method,
    path: string,
    body: unknown,
    signal: AbortSignal,
  ): Promise<T> {
    const leftAfter = changes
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
        const error = new ApiError(
          response.status,
          code,
          message,
          hint ?? null,
          loginWaitOf(parsed.error),
        )
        const stale = changing > 0 || changes !== leftAfter
        if (isLoginRequired(error) && path !== SESSION_PATH && !stale) loginRequired()
        throw error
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
    const timeUp = new Promise<never>((_resolve, fail) => {
      controller.signal.addEventListener('abort', () =>
        fail(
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
    approve: (name, options) =>
      request<ApproveResult>(
        'POST',
        `${roll(name)}/approve`,
        options?.keepNothing ? { keep_nothing: true } : {},
        TIMEOUTS_MS.approve,
      ),
    getSession: () => request<Session>('GET', SESSION_PATH),
    logIn: (username, password) => request<Session>('POST', SESSION_PATH, { username, password }),
    logOut: () => request<Session>('DELETE', SESSION_PATH),
    getProgress: async () => (await request<{ runs: ProgressRun[] }>('GET', '/api/progress')).runs,
    getAccount: () => request<Account>('GET', '/api/account'),
    changePassword: async (change) => {
      changing += 1
      try {
        const account = await request<Account>('POST', '/api/account/password', {
          current: change.current,
          new: change.new,
          again: change.again,
        })
        changes += 1
        return account
      } finally {
        changing -= 1
      }
    },
    getSettings: () => request<ServerSettings>('GET', '/api/settings'),
  }
}

/** The client the app uses. Tests build their own with a fake fetcher. */
export const api: Client = createClient()
