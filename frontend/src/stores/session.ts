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
 */
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { type ApiError, api, asApiError, isLoginRequired } from '@/api/client'
import type { Session } from '@/api/types'

export type SessionStatus = 'unknown' | 'in' | 'out'

export const useSessionStore = defineStore('session', () => {
  const status = ref<SessionStatus>('unknown')
  const username = ref<string | null>(null)
  /** Whether the server asks for a login. Null until it has said. */
  const loginRequired = ref<boolean | null>(null)
  /** Why the last logout did not work. The reader is then still logged in. */
  const logoutError = ref<ApiError | null>(null)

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
      return null
    } catch (failure) {
      const error = asApiError(failure)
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

  /** Another request was refused for want of a login: the session has ended. */
  function ended(): void {
    out()
  }

  return {
    status,
    username,
    loginRequired,
    logoutError,
    canLogOut,
    check,
    ready,
    logIn,
    logOut,
    ended,
  }
})
