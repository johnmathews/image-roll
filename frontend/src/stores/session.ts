/**
 * Who is logged in, and whether this server asks for a login at all (docs/api.md §1.2).
 *
 * The session itself is an HttpOnly cookie that only the server can read. This store holds
 * what the server last said about it:
 *
 * 1. `in`: the app may call the API. Either someone is logged in, or the server has no login.
 * 2. `out`: the server asks for a login and this browser has none. The router shows the login
 *    screen (router/index.ts).
 * 3. `unknown`: the server has not said yet, or did not answer. The app goes on, and its
 *    screens say that the server did not answer.
 *
 * It also holds the wait the server puts on logins after failures in a row ({@link LoginHold}).
 * The server gives the seconds with each refused login, and this store counts them down. The
 * count is only what the screen shows: the server refuses a login sent early, whatever is here.
 * A wrong current password on the Profile page counts toward the same wait (docs/api.md §4.12),
 * so a password change goes through this store too.
 */
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import {
  type ApiError,
  LOGIN_HELD,
  type LoginWait,
  api,
  asApiError,
  isLoginRequired,
} from '@/api/client'
import type { Account, PasswordChange, Session } from '@/api/types'

export type SessionStatus = 'unknown' | 'in' | 'out'

/** What a password change came to: the account the server sent back, or why it failed. */
export type PasswordResult = { account: Account } | { error: ApiError }

/** The server takes no login for a while (docs/api.md §1.2). Every figure is the server's. */
export interface LoginHold {
  /** The whole seconds the server gave. It stays as given while the hold runs. */
  seconds: number
  /** The whole seconds left now, rounded up: from `seconds` down to 1. */
  secondsLeft: number
  /** How many failed logins in a row start a wait on this server. */
  afterFailures: number
  /** True when the server checked the login and it was wrong. False when it did not check it. */
  checked: boolean
}

/** How often the count is worked out again. Short, so a second never shows late by much. */
const TICK_MS = 250

export const useSessionStore = defineStore('session', () => {
  const status = ref<SessionStatus>('unknown')
  const username = ref<string | null>(null)
  /** Whether the server asks for a login. Null until it has said. */
  const loginRequired = ref<boolean | null>(null)
  /** Why the last logout did not work. The reader is then still logged in. */
  const logoutError = ref<ApiError | null>(null)

  /** The server's hold on logins, counted down. Null when it takes a login now. */
  const loginHold = ref<LoginHold | null>(null)
  /** When the hold ends, on the steady clock and on the wall clock. */
  let holdEnds = { steady: 0, wall: 0 }
  let holdTimer: ReturnType<typeof setInterval> | undefined

  /**
   * The seconds left of the hold, rounded up. The steady clock does not jump when the wall
   * clock is set, and on some machines it stops while the machine sleeps. The wall clock
   * runs through a sleep. The lesser of the two is never more than is really left, and a
   * login sent too soon costs nothing: the server refuses it with the true figure.
   */
  function secondsLeft(): number {
    const ms = Math.min(holdEnds.steady - performance.now(), holdEnds.wall - Date.now())
    return Math.max(0, Math.ceil(ms / 1000))
  }

  function endHold(): void {
    clearInterval(holdTimer)
    holdTimer = undefined
    document.removeEventListener('visibilitychange', countDown)
    loginHold.value = null
  }

  function countDown(): void {
    const hold = loginHold.value
    if (hold === null) return
    const left = secondsLeft()
    if (left === 0) endHold()
    else if (left !== hold.secondsLeft) loginHold.value = { ...hold, secondsLeft: left }
  }

  /** Starts counting down a wait the server just gave. A wait of 0 ends any hold. */
  function hold(wait: LoginWait, checked: boolean): void {
    endHold()
    if (wait.seconds <= 0) return
    holdEnds = {
      steady: performance.now() + wait.seconds * 1000,
      wall: Date.now() + wait.seconds * 1000,
    }
    loginHold.value = {
      seconds: wait.seconds,
      secondsLeft: wait.seconds,
      afterFailures: wait.afterFailures,
      checked,
    }
    holdTimer = setInterval(countDown, TICK_MS)
    // A page shown again after a sleep or a spell in the background counts at once.
    document.addEventListener('visibilitychange', countDown)
  }

  /** True when there is a session to end: a server with no login has no Log out. */
  const canLogOut = computed(() => status.value === 'in' && loginRequired.value === true)

  /** The one question in flight, so several screens share its answer. */
  let asking: Promise<void> | null = null

  function take(session: Session): void {
    loginRequired.value = session.login_required
    username.value = session.username
    // A server with a login answers this way only for a session it holds.
    status.value = session.login_required && session.username === null ? 'out' : 'in'
  }

  function out(): void {
    status.value = 'out'
    username.value = null
    loginRequired.value = true
  }

  /** Asks the server who is logged in. */
  async function check(): Promise<void> {
    try {
      take(await api.getSession())
    } catch (failure) {
      if (isLoginRequired(failure)) out()
      else status.value = 'unknown'
    }
  }

  /** Settles once the server has said who is logged in, or has been asked and did not say. */
  function ready(): Promise<void> {
    if (status.value !== 'unknown') return Promise.resolve()
    asking ??= check().finally(() => {
      asking = null
    })
    return asking
  }

  /** Logs in. Answers null when it worked, and the failure when it did not. */
  async function logIn(name: string, password: string): Promise<ApiError | null> {
    try {
      take(await api.logIn(name, password))
      logoutError.value = null
      endHold()
      return null
    } catch (failure) {
      const error = asApiError(failure)
      // Only the server's own figure starts a count. An answer without one starts none.
      if (error.loginWait !== null) hold(error.loginWait, error.code !== LOGIN_HELD)
      if (error.code === 'login_not_set_up') {
        // The server has no login, so there is nothing to log in to.
        take({ username: null, login_required: false })
        return null
      }
      return error
    }
  }

  /**
   * Logs out. True when the session has ended. False when the server did not confirm it: the
   * reader is then still logged in, and `logoutError` says why.
   */
  async function logOut(): Promise<boolean> {
    try {
      const session = await api.logOut()
      logoutError.value = null
      if (session.login_required) out()
      else take(session)
      return session.login_required
    } catch (failure) {
      if (isLoginRequired(failure)) {
        // The session had already ended.
        logoutError.value = null
        out()
        return true
      }
      logoutError.value = asApiError(failure)
      return false
    }
  }

  /**
   * Changes the password. The server sets a new cookie for this browser, so the session goes on
   * here and ends everywhere else. A wrong current password, or one sent during the wait, starts
   * or keeps the login's count, as a refused login does.
   */
  async function changePassword(change: PasswordChange): Promise<PasswordResult> {
    try {
      const account = await api.changePassword(change)
      endHold()
      return { account }
    } catch (failure) {
      const error = asApiError(failure)
      if (error.loginWait !== null) hold(error.loginWait, error.code !== LOGIN_HELD)
      return { error }
    }
  }

  /** Another request was refused for want of a login: the session has ended. */
  function ended(): void {
    out()
  }

  return {
    status,
    username,
    loginRequired,
    logoutError,
    loginHold,
    canLogOut,
    check,
    ready,
    logIn,
    logOut,
    changePassword,
    ended,
  }
})
