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
  Counts,
  Account,
  ApproveResult,
  AskAnswer,
  AskSource,
  AskStep,
  AutoExposure,
  AutoExposureResult,
  Decision,
  DecisionResult,
  DocsSearch,
  EditResult,
  EditSave,
  EditedPicturesNow,
  ErrorBody,
  FinishedPhotosRetried,
  Overlay,
  PasswordChange,
  Preferences,
  PresetCheck,
  PresetLook,
  ProgressRun,
  RawFile,
  ReadyToEdit,
  RollDetail,
  RollSummary,
  ServerSettings,
  Session,
  ShotFull,
  ShotSearch,
  TuningResult,
  TuningState,
  UndoResult,
  WeightValues,
} from './types'

/** Every endpoint this client calls, as the API's OpenAPI document names it. */
export const ENDPOINTS = [
  { method: 'GET', path: '/api/rolls' },
  { method: 'GET', path: '/api/rolls/{name}' },
  { method: 'GET', path: '/api/shots/{shot_id}' },
  { method: 'GET', path: '/api/shots/{shot_id}/preview' },
  { method: 'GET', path: '/api/shots/{shot_id}/overlay' },
  { method: 'PUT', path: '/api/shots/{shot_id}/decision' },
  { method: 'PUT', path: '/api/shots/{shot_id}/edit' },
  { method: 'POST', path: '/api/shots/{shot_id}/edit/turn' },
  { method: 'POST', path: '/api/shots/{shot_id}/edit/auto-exposure' },
  { method: 'GET', path: '/api/shots/{shot_id}/auto-exposure' },
  { method: 'GET', path: '/api/shots/{shot_id}/raw' },
  { method: 'POST', path: '/api/shots/{shot_id}/raw' },
  { method: 'PUT', path: '/api/rolls/{name}/decisions' },
  { method: 'POST', path: '/api/rolls/{name}/viewed' },
  { method: 'POST', path: '/api/rolls/{name}/undo' },
  { method: 'POST', path: '/api/rolls/{name}/redo' },
  { method: 'POST', path: '/api/rolls/{name}/approve' },
  { method: 'POST', path: '/api/rolls/{name}/finished-photos/retry' },
  { method: 'GET', path: '/api/rolls/{name}/ready-to-edit' },
  { method: 'GET', path: '/api/rolls/{name}/edited-pictures' },
  { method: 'GET', path: '/api/session' },
  { method: 'POST', path: '/api/session' },
  { method: 'DELETE', path: '/api/session' },
  { method: 'GET', path: '/api/progress' },
  { method: 'GET', path: '/api/account' },
  { method: 'POST', path: '/api/account/password' },
  { method: 'GET', path: '/api/settings' },
  { method: 'GET', path: '/api/preferences' },
  { method: 'PUT', path: '/api/preferences' },
  { method: 'GET', path: '/api/presets' },
  { method: 'GET', path: '/api/presets/pictures/{key}/{kind}' },
  { method: 'PUT', path: '/api/presets/{preset_id}/look' },
  { method: 'GET', path: '/api/search/shots' },
  { method: 'GET', path: '/api/search/docs' },
  { method: 'POST', path: '/api/search/ask' },
  { method: 'GET', path: '/api/tuning' },
  { method: 'PUT', path: '/api/tuning' },
  { method: 'POST', path: '/api/tuning/preview' },
] as const

type Method = (typeof ENDPOINTS)[number]['method']

/**
 * The most shots of a decision that is sent to outlive its page: the browser takes 64 KB for all such
 * requests together.
 */
const MOST_TO_OUTLIVE = 2000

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

/**
 * The limits on an answer from the documentation server (docs/api.md §4.16): the whole answer,
 * a silence (the server passes a keep-alive on every 15 seconds while the chat works), and the
 * size of the stream. The server gives up at 180 seconds itself.
 */
export const ASK_LIMITS = {
  wholeMs: 190_000,
  silenceMs: 60_000,
  bytes: 512 * 1024,
} as const

/** The code of a call given up because its caller aborted it: nothing to show. */
export const ABORTED = 'aborted'

/** The code of an Ask that ended with no answer, whatever the cause (docs/api.md §4.16). */
export const NO_ANSWER = 'no_answer'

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
  /** What the shot's composition overlay draws, or null when it has none (§4.17). */
  getOverlay(id: number): Promise<Overlay | null>
  /**
   * One shot goes to the shot's own route. Several go to the roll's batch route as one action.
   * `rating` goes with a keep of one shot only (§4.6): 1 to 5 keeps the shot with that many stars,
   * null keeps it and clears its stars. Left out, the server leaves the stars as they are.
   */
  setDecision(
    roll: string,
    shotIds: readonly number[],
    decision: Decision,
    options?: { rating?: number | null },
  ): Promise<DecisionResult>
  /**
   * Marks shots of a roll as viewed, or takes the mark away: 1 to 500 of them (§4.27). It is no action,
   * so an undo passes over it. With `keepalive` the request outlives the page that sent it.
   */
  setViewed(
    roll: string,
    shotIds: readonly number[],
    viewed: boolean,
    options?: { keepalive: true },
  ): Promise<{ counts: Counts }>
  /** Keeps the edit of one photo, whole. Fails with `edit_conflict` when another tab saved first (§4.20). */
  saveEdit(id: number, save: EditSave): Promise<EditResult>
  /** Turns the photo a quarter clockwise, on top of its edit as it is stored then (§4.26). */
  turnPhoto(id: number): Promise<EditResult>
  /** Sets the exposure that the server works out for the photo, on top of its edit (§4.24). */
  setAutoExposure(id: number): Promise<AutoExposureResult>
  /** That exposure alone. Nothing is saved. */
  getAutoExposure(id: number): Promise<AutoExposure>
  /** How far the shot's RAW file is (§4.21). */
  getRaw(id: number, signal?: AbortSignal): Promise<RawFile>
  /** Asks the server to prepare it, also again after a failure. One that is ready stays as it is. */
  askRaw(id: number, signal?: AbortSignal): Promise<RawFile>
  /** Takes back the roll's last action (§4.7). */
  undo(roll: string): Promise<UndoResult>
  /** Brings back the action that was undone last. */
  redo(roll: string): Promise<UndoResult>
  /** Puts the roll's failed finished photos back, but for those it can't help. Safe to send twice (§4.22). */
  retryFinishedPhotos(roll: string): Promise<FinishedPhotosRetried>
  /** How many kept photos Edit opens at once. Null when there is nothing to say (§4.23). */
  getReadyToEdit(roll: string): Promise<ReadyToEdit | null>
  /** Where the edited pictures of these shots are now, 1 to 500 of them (§4.25). */
  getEditedPictures(roll: string, shotIds: readonly number[]): Promise<EditedPicturesNow>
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
  /** The reviewer's preferences, kept for the account, with the defaults filled in. */
  getPreferences(): Promise<Preferences>
  /**
   * Changes some of the reviewer's preferences and answers the full set. An unknown name or
   * value fails with `422 preference_invalid` and changes nothing.
   */
  savePreferences(change: Partial<Preferences>): Promise<Preferences>
  /** The last preset check: each preset's verdict and what it found per photo (§4.19). */
  getPresets(): Promise<PresetCheck>
  /**
   * Keeps a preset's sliders and its curve, by its id, and answers them (§4.19). No check changes.
   */
  savePresetLook(id: string, look: PresetLook): Promise<PresetLook>
  /** Shots by file name, date, camera, reason or state, in one roll or, with `roll` null, all (§4.14). */
  searchShots(query: string, roll: string | null, signal?: AbortSignal): Promise<ShotSearch>
  /** Passages of image-roll's docs on the documentation server (§4.15). */
  /**
   * `tab` is the panel's own id, sent as `X-Search-Tab`: the server supersedes a waiting
   * search only by a newer one with the same id (§4.15 item 7).
   */
  searchDocs(query: string, signal?: AbortSignal, tab?: string): Promise<DocsSearch>
  /**
   * Asks the documentation server's chat, and reads its stream of events to the answer (§4.16).
   * Every way it can end without one fails with `no_answer`; an abort fails with `aborted`.
   * Each step the chat reports goes to `onStep` as it arrives, once read by {@link readStep}.
   */
  ask(question: string, signal?: AbortSignal, onStep?: (step: AskStep) => void): Promise<AskAnswer>
  /** The stored scoring weights, a new dataset's and the signals (§4.8). */
  getTuning(): Promise<TuningState>
  /**
   * Writes the weights and the blur floor to the tuning file, then re-ranks `roll` (§4.8). The
   * server checks the roll first, so a refused roll (`404`, `409`) or value (`422`) writes nothing.
   */
  saveTuning(values: WeightValues, roll: string): Promise<TuningResult>
  /** Ranks `roll` with these values and writes nothing (§4.8), for a slider that moves. */
  previewTuning(values: WeightValues, roll: string, signal?: AbortSignal): Promise<TuningResult>
}

/** One event of a server-sent event stream. */
export interface ServerEvent {
  event: string
  data: string
}

/**
 * Reads a server-sent event stream as it arrives (the HTML standard's event stream format):
 * each call takes the next piece of text and returns the events it completes. Lines end in
 * CRLF, LF or CR; a line that starts with ":" is a comment; a blank line ends an event.
 */
export function readServerEvents(): (text: string) => ServerEvent[] {
  let buffer = ''
  let type = ''
  let data: string[] = []
  /** True when the last piece ended in a CR: an LF that starts the next one is its other half. */
  let afterCr = false
  return (text) => {
    // A piece of bytes can decode to nothing (half a character): it changes nothing, and a CR
    // before it still waits for its LF.
    if (text === '') return []
    buffer += text
    if (afterCr && buffer.startsWith('\n')) buffer = buffer.slice(1)
    afterCr = false
    const events: ServerEvent[] = []
    for (;;) {
      const end = buffer.search(/\r\n|\r|\n/)
      if (end === -1) break
      const line = buffer.slice(0, end)
      const crlf = buffer.startsWith('\r\n', end)
      buffer = buffer.slice(end + (crlf ? 2 : 1))
      // A lone CR that ends what has arrived may be the first half of a CRLF.
      if (!crlf && buffer === '' && text.endsWith('\r')) afterCr = true
      if (line === '') {
        if (data.length > 0) events.push({ event: type || 'message', data: data.join('\n') })
        type = ''
        data = []
        continue
      }
      if (line.startsWith(':')) continue
      const colon = line.indexOf(':')
      const field = colon === -1 ? line : line.slice(0, colon)
      let value = colon === -1 ? '' : line.slice(colon + 1)
      if (value.startsWith(' ')) value = value.slice(1)
      if (field === 'event') type = value
      else if (field === 'data') data.push(value)
    }
    return events
  }
}

const isText = (value: unknown): value is string => typeof value === 'string'

/** The most characters of a search's words: the server cuts them to as many (§4.16 item 3). */
export const MAX_STEP_WORDS = 120
/** The most characters of a doc's path: the server takes doc ids of at most as many. */
export const MAX_STEP_PATH = 1000

/** Text of 1 to `most` characters, counted as the server counts them, by code point. */
const shortText = (value: unknown, most: number): value is string =>
  isText(value) && value.length > 0 && [...value].length <= most

/**
 * A `status` event's data, read against an allowlist, or null for one the panel does not know.
 * The step must be `thinking`, `searching` or `reading`; a search's words are kept only as
 * text within {@link MAX_STEP_WORDS}, else left out; a read needs a path within
 * {@link MAX_STEP_PATH}, else it is dropped. Nothing else is read, and nothing here throws.
 */
export function readStep(data: string): AskStep | null {
  let parsed: unknown
  try {
    parsed = JSON.parse(data)
  } catch {
    return null
  }
  if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) return null
  const { step, words, path } = parsed as { step?: unknown; words?: unknown; path?: unknown }
  switch (step) {
    case 'thinking':
      return { step }
    case 'searching':
      return { step, words: shortText(words, MAX_STEP_WORDS) ? words : null }
    case 'reading':
      return shortText(path, MAX_STEP_PATH) ? { step, path } : null
    default:
      return null
  }
}

/** The answer event's data, when it has the shape §4.16 gives it. Sources of another shape go. */
function readAnswer(data: string): AskAnswer | null {
  let parsed: unknown
  try {
    parsed = JSON.parse(data)
  } catch {
    return null
  }
  if (typeof parsed !== 'object' || parsed === null) return null
  const { answer, sources } = parsed as { answer?: unknown; sources?: unknown }
  // An empty reply is no answer: the chat ran out of tool rounds before it wrote one.
  if (!isText(answer) || answer.trim() === '') return null
  const listed = Array.isArray(sources) ? (sources as unknown[]) : []
  return {
    answer,
    sources: listed.filter(
      (each): each is AskSource =>
        typeof each === 'object' &&
        each !== null &&
        isText((each as AskSource).source) &&
        isText((each as AskSource).path) &&
        isText((each as AskSource).link),
    ),
  }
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
    extra: Record<string, string> = {},
    keepalive = false,
  ): Promise<T> {
    const leftAfter = changes
    let response: Response
    try {
      response = await fetcher(path, {
        method,
        headers:
          body === undefined
            ? { Accept: 'application/json', ...extra }
            : { Accept: 'application/json', 'Content-Type': 'application/json', ...extra },
        body: body === undefined ? undefined : JSON.stringify(body),
        signal,
        ...(keepalive ? { keepalive } : {}),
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
    outer?: AbortSignal,
    extra?: Record<string, string>,
    keepalive?: boolean,
  ): Promise<T> {
    const controller = new AbortController()
    let stopped = false
    const timeUp = new Promise<never>((_resolve, fail) => {
      controller.signal.addEventListener('abort', () =>
        fail(
          stopped
            ? new ApiError(0, ABORTED, `${method} ${path} was given up by its caller.`)
            : new ApiError(
                0,
                'timeout',
                `The server did not answer ${method} ${path} within ${limit / 1000} seconds.`,
              ),
        ),
      )
    })
    const stop = (): void => {
      stopped = true
      controller.abort()
    }
    if (outer?.aborted) stop()
    outer?.addEventListener('abort', stop)
    const timer = setTimeout(() => controller.abort(), limit)
    try {
      return await Promise.race([
        send<T>(method, path, body, controller.signal, extra, keepalive),
        timeUp,
      ])
    } finally {
      clearTimeout(timer)
      outer?.removeEventListener('abort', stop)
    }
  }

  /** A search's query string: the words as typed, and the roll when there is one. */
  const searchQuery = (query: string, roll?: string | null): string => {
    const params = new URLSearchParams({ q: query })
    if (roll) params.set('roll', roll)
    return params.toString()
  }

  /** §4.16: posts the question, then reads events until the answer, an error or a limit. */
  async function ask(
    question: string,
    outer?: AbortSignal,
    onStep?: (step: AskStep) => void,
  ): Promise<AskAnswer> {
    const path = '/api/search/ask'
    const leftAfter = changes
    const controller = new AbortController()
    let stopped = false
    const noAnswer = (why: string): ApiError =>
      stopped
        ? new ApiError(0, ABORTED, 'The question was given up by its caller.')
        : new ApiError(0, NO_ANSWER, `The documentation server gave no answer: ${why}`)
    // Every wait below races this, so a limit or an abort ends the read whatever the body does.
    let giveUp: (error: ApiError) => void = () => {}
    const ended = new Promise<never>((_resolve, fail) => (giveUp = fail))
    ended.catch(() => {})
    const end = (why: string): void => {
      giveUp(noAnswer(why))
      controller.abort()
    }
    const stop = (): void => {
      stopped = true
      end('stopped')
    }
    if (outer?.aborted) stop()
    outer?.addEventListener('abort', stop)
    const whole = setTimeout(() => end('no answer in time'), ASK_LIMITS.wholeMs)
    let silence: ReturnType<typeof setTimeout> | undefined
    const listen = (): void => {
      clearTimeout(silence)
      silence = setTimeout(() => end('silent for too long'), ASK_LIMITS.silenceMs)
    }
    let reader: ReadableStreamDefaultReader<Uint8Array> | null = null
    try {
      listen()
      let response: Response
      try {
        response = await Promise.race([
          fetcher(path, {
            method: 'POST',
            headers: { Accept: 'text/event-stream', 'Content-Type': 'application/json' },
            body: JSON.stringify({ question }),
            signal: controller.signal,
          }),
          ended,
        ])
      } catch (error) {
        if (error instanceof ApiError) throw error
        throw noAnswer('the server did not answer')
      }
      if (!response.ok) {
        let parsed: unknown = null
        try {
          parsed = await Promise.race([response.json(), ended])
        } catch {
          // Not the API's body: a proxy's page, or nothing.
        }
        if (isErrorBody(parsed) && parsed.error.code === LOGIN_REQUIRED) {
          const error = new ApiError(response.status, LOGIN_REQUIRED, parsed.error.message)
          if (changing === 0 && changes === leftAfter) loginRequired()
          throw error
        }
        throw noAnswer(`the answer was ${response.status}`)
      }
      if (!response.body) throw noAnswer('the answer had no body')
      reader = response.body.getReader()
      const decoder = new TextDecoder()
      const read = readServerEvents()
      let size = 0
      for (;;) {
        listen()
        const chunk = await Promise.race([reader.read(), ended])
        if (chunk.done) throw noAnswer('the stream ended without an answer')
        size += chunk.value.byteLength
        if (size > ASK_LIMITS.bytes) throw noAnswer('the stream was too large')
        for (const event of read(decoder.decode(chunk.value, { stream: true }))) {
          if (event.event === 'error') throw noAnswer('the server said so')
          if (event.event === 'status') {
            const step = readStep(event.data)
            if (step) onStep?.(step)
            continue
          }
          if (event.event !== 'answer') continue
          const answer = readAnswer(event.data)
          if (!answer) throw noAnswer('the answer was not the expected shape')
          return answer
        }
      }
    } finally {
      clearTimeout(whole)
      clearTimeout(silence)
      outer?.removeEventListener('abort', stop)
      // Closing the stream tells the server to stop reading the documentation server's.
      reader?.cancel().catch(() => {})
      controller.abort()
    }
  }

  const roll = (name: string): string => `/api/rolls/${encodeURIComponent(name)}`

  return {
    listRolls: async () => (await request<{ rolls: RollSummary[] }>('GET', '/api/rolls')).rolls,
    getRoll: (name) => request<RollDetail>('GET', roll(name)),
    getShot: async (id) => (await request<{ shot: ShotFull }>('GET', `/api/shots/${id}`)).shot,
    getOverlay: async (id) =>
      (await request<{ overlay: Overlay | null }>('GET', `/api/shots/${id}/overlay`)).overlay,
    setDecision: async (name, shotIds, decision, options = {}) => {
      const [only] = shotIds
      const rated = 'rating' in options
      if (rated && (shotIds.length !== 1 || decision !== 'keep')) {
        // The batch route takes no rating, and a rating goes only with a keep (§4.6).
        throw new Error('A rating goes with a keep of one shot.')
      }
      return shotIds.length === 1 && only !== undefined
        ? request<DecisionResult>(
            'PUT',
            `/api/shots/${only}/decision`,
            rated ? { decision, rating: options.rating ?? null } : { decision },
            TIMEOUTS_MS.write,
            undefined,
            undefined,
            true,
          )
        : request<DecisionResult>(
            'PUT',
            `${roll(name)}/decisions`,
            { decision, shot_ids: [...shotIds] },
            TIMEOUTS_MS.write,
            undefined,
            undefined,
            shotIds.length <= MOST_TO_OUTLIVE,
          )
    },
    // A decision waits for this answer, so it gets a read's time and not a write's.
    setViewed: (name, shotIds, viewed, options) =>
      request<{ counts: Counts }>(
        'POST',
        `${roll(name)}/viewed`,
        { shot_ids: [...shotIds], viewed },
        TIMEOUTS_MS.read,
        undefined,
        undefined,
        options?.keepalive,
      ),
    saveEdit: (id, save) => request<EditResult>('PUT', `/api/shots/${id}/edit`, save),
    turnPhoto: (id) => request<EditResult>('POST', `/api/shots/${id}/edit/turn`, {}),
    setAutoExposure: (id) =>
      request<AutoExposureResult>('POST', `/api/shots/${id}/edit/auto-exposure`, {}),
    getAutoExposure: (id) => request<AutoExposure>('GET', `/api/shots/${id}/auto-exposure`),
    getRaw: (id, signal) =>
      request<RawFile>('GET', `/api/shots/${id}/raw`, undefined, TIMEOUTS_MS.read, signal),
    askRaw: (id, signal) =>
      request<RawFile>('POST', `/api/shots/${id}/raw`, {}, TIMEOUTS_MS.write, signal),
    undo: (name) => request<UndoResult>('POST', `${roll(name)}/undo`, {}),
    redo: (name) => request<UndoResult>('POST', `${roll(name)}/redo`, {}),
    getReadyToEdit: (name) => request<ReadyToEdit | null>('GET', `${roll(name)}/ready-to-edit`),
    getEditedPictures: (name, ids) =>
      request<EditedPicturesNow>('GET', `${roll(name)}/edited-pictures?shots=${ids.join()}`),
    retryFinishedPhotos: (name) =>
      request<FinishedPhotosRetried>('POST', `${roll(name)}/finished-photos/retry`, {}),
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
    getPreferences: () => request<Preferences>('GET', '/api/preferences'),
    savePreferences: (change) => request<Preferences>('PUT', '/api/preferences', { ...change }),
    getPresets: () => request<PresetCheck>('GET', '/api/presets'),
    savePresetLook: (id, look) =>
      request<PresetLook>('PUT', `/api/presets/${encodeURIComponent(id)}/look`, { ...look }),
    searchShots: (query, roll, signal) =>
      request<ShotSearch>(
        'GET',
        `/api/search/shots?${searchQuery(query, roll)}`,
        undefined,
        TIMEOUTS_MS.read,
        signal,
      ),
    searchDocs: (query, signal, tab) =>
      request<DocsSearch>(
        'GET',
        `/api/search/docs?${searchQuery(query)}`,
        undefined,
        TIMEOUTS_MS.read,
        signal,
        tab === undefined ? undefined : { 'X-Search-Tab': tab },
      ),
    ask,
    getTuning: () => request<TuningState>('GET', '/api/tuning'),
    saveTuning: (values, name) =>
      request<TuningResult>('PUT', '/api/tuning', { tuning: tuningBody(values), roll: name }),
    previewTuning: (values, name, signal) =>
      request<TuningResult>(
        'POST',
        '/api/tuning/preview',
        { tuning: tuningBody(values), roll: name },
        TIMEOUTS_MS.write,
        signal,
      ),
  }
}

/** The part of the tuning the panel sends: the weights and the blur floor, nothing else (§4.8). */
const tuningBody = (values: WeightValues): WeightValues => ({
  weights: { ...values.weights },
  blur_floor: values.blur_floor,
})

/** The client the app uses. Tests build their own with a fake fetcher. */
export const api: Client = createClient()
