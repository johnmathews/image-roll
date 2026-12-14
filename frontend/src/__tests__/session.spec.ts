import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import { useSessionStore } from '@/stores/session'

const fake = vi.hoisted(() => ({
  getSession: vi.fn(),
  logIn: vi.fn(),
  logOut: vi.fn(),
  changePassword: vi.fn(),
}))

vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const loginRequired = (): ApiError =>
  new ApiError(401, 'login_required', 'The request was not answered: it carries no login.')
const unreachable = (): ApiError => new ApiError(0, 'unreachable', 'The server did not answer.')

beforeEach(() => {
  setActivePinia(createPinia())
  for (const call of Object.values(fake)) call.mockReset()
})

describe('what the session store knows before it has asked', () => {
  it('knows nothing, and offers no Log out', () => {
    const session = useSessionStore()
    expect(session.status).toBe('unknown')
    expect(session.username).toBeNull()
    expect(session.canLogOut).toBe(false)
  })
})

describe('asking the server who is logged in', () => {
  it('is logged in, and can log out, when the server names the user', async () => {
    fake.getSession.mockResolvedValue({ username: 'demo', login_required: true })
    const session = useSessionStore()

    await session.check()

    expect(session.status).toBe('in')
    expect(session.username).toBe('demo')
    expect(session.canLogOut).toBe(true)
  })

  it('is in with nothing to log out of on a server with no login', async () => {
    fake.getSession.mockResolvedValue({ username: null, login_required: false })
    const session = useSessionStore()

    await session.check()

    expect(session.status).toBe('in')
    expect(session.username).toBeNull()
    expect(session.canLogOut).toBe(false)
  })

  it('is logged out when the server asks for a login', async () => {
    fake.getSession.mockRejectedValue(loginRequired())
    const session = useSessionStore()

    await session.check()

    expect(session.status).toBe('out')
    expect(session.canLogOut).toBe(false)
  })

  it('still knows nothing when the server did not answer', async () => {
    fake.getSession.mockRejectedValue(unreachable())
    const session = useSessionStore()

    await session.check()

    expect(session.status).toBe('unknown')
  })
})

describe('being ready for a screen', () => {
  it('asks once, however many screens wait for the answer', async () => {
    fake.getSession.mockResolvedValue({ username: 'demo', login_required: true })
    const session = useSessionStore()

    await Promise.all([session.ready(), session.ready()])
    await session.ready()

    expect(fake.getSession).toHaveBeenCalledTimes(1)
  })

  it('asks again while the server has not said', async () => {
    fake.getSession.mockRejectedValueOnce(unreachable())
    fake.getSession.mockResolvedValue({ username: 'demo', login_required: true })
    const session = useSessionStore()

    await session.ready()
    expect(session.status).toBe('unknown')
    await session.ready()

    expect(session.status).toBe('in')
    expect(fake.getSession).toHaveBeenCalledTimes(2)
  })
})

describe('logging in', () => {
  it('is logged in after the server takes the user name and the password', async () => {
    fake.getSession.mockRejectedValue(loginRequired())
    fake.logIn.mockResolvedValue({ username: 'demo', login_required: true })
    const session = useSessionStore()
    await session.check()

    const failed = await session.logIn('demo', 'demo-password')

    expect(failed).toBeNull()
    expect(fake.logIn).toHaveBeenCalledWith('demo', 'demo-password')
    expect(session.status).toBe('in')
    expect(session.username).toBe('demo')
    expect(session.canLogOut).toBe(true)
  })

  it('stays logged out and hands back the failure when the server refuses', async () => {
    const refused = new ApiError(401, 'login_failed', 'Couldn’t log in.')
    fake.getSession.mockRejectedValue(loginRequired())
    fake.logIn.mockRejectedValue(refused)
    const session = useSessionStore()
    await session.check()

    expect(await session.logIn('demo', 'wrong')).toBe(refused)

    expect(session.status).toBe('out')
    expect(session.username).toBeNull()
  })

  it('counts a server with no login as nothing to log in to', async () => {
    fake.logIn.mockRejectedValue(
      new ApiError(409, 'login_not_set_up', 'Couldn’t log in: this server has no login set up.'),
    )
    const session = useSessionStore()

    expect(await session.logIn('demo', 'demo-password')).toBeNull()

    expect(session.status).toBe('in')
    expect(session.canLogOut).toBe(false)
  })
})

describe('logging out', () => {
  async function loggedIn() {
    fake.getSession.mockResolvedValue({ username: 'demo', login_required: true })
    const session = useSessionStore()
    await session.check()
    return session
  }

  it('is logged out once the server has ended the session', async () => {
    fake.logOut.mockResolvedValue({ username: null, login_required: true })
    const session = await loggedIn()

    expect(await session.logOut()).toBe(true)

    expect(session.status).toBe('out')
    expect(session.username).toBeNull()
    expect(session.canLogOut).toBe(false)
    expect(session.logoutError).toBeNull()
  })

  it('counts a session that had already ended as logged out', async () => {
    fake.logOut.mockRejectedValue(loginRequired())
    const session = await loggedIn()

    expect(await session.logOut()).toBe(true)

    expect(session.status).toBe('out')
    expect(session.logoutError).toBeNull()
  })

  it('stays logged in and keeps the failure when the server did not answer', async () => {
    const silent = unreachable()
    fake.logOut.mockRejectedValue(silent)
    const session = await loggedIn()

    expect(await session.logOut()).toBe(false)

    expect(session.status).toBe('in')
    expect(session.username).toBe('demo')
    expect(session.logoutError).toBe(silent)
  })

  it('clears the failure when a second try works', async () => {
    fake.logOut.mockRejectedValueOnce(unreachable())
    fake.logOut.mockResolvedValue({ username: null, login_required: true })
    const session = await loggedIn()
    await session.logOut()

    await session.logOut()

    expect(session.logoutError).toBeNull()
    expect(session.status).toBe('out')
  })
})

describe('a session that ends while the app is open', () => {
  it('is logged out when another request was refused for want of a login', async () => {
    fake.getSession.mockResolvedValue({ username: 'demo', login_required: true })
    const session = useSessionStore()
    await session.check()

    session.ended()

    expect(session.status).toBe('out')
    expect(session.username).toBeNull()
    expect(session.canLogOut).toBe(false)
  })
})

describe('a login the server holds back', () => {
  /** The server's refusal: a checked failure, or `login_held` for a login it did not check. */
  const refusal = (code: 'login_failed' | 'login_held', seconds: number): ApiError =>
    new ApiError(code === 'login_failed' ? 401 : 429, code, 'Couldn’t log in.', null, {
      seconds,
      afterFailures: 5,
    })

  beforeEach(() => {
    vi.useFakeTimers({
      toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date', 'performance'],
    })
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('holds nothing back before a login, and after a failure that earned no wait', async () => {
    fake.logIn.mockRejectedValue(refusal('login_failed', 0))
    const session = useSessionStore()
    expect(session.loginHold).toBeNull()

    await session.logIn('demo', 'wrong')

    expect(session.loginHold).toBeNull()
  })

  it('counts the server’s seconds down, one each second, and ends at zero', async () => {
    fake.logIn.mockRejectedValue(refusal('login_failed', 4))
    const session = useSessionStore()

    await session.logIn('demo', 'wrong')

    expect(session.loginHold).toEqual({
      seconds: 4,
      secondsLeft: 4,
      afterFailures: 5,
      checked: true,
    })
    const seen: (number | null)[] = []
    for (let second = 0; second < 4; second += 1) {
      await vi.advanceTimersByTimeAsync(999)
      seen.push(session.loginHold?.secondsLeft ?? null)
      await vi.advanceTimersByTimeAsync(1)
      seen.push(session.loginHold?.secondsLeft ?? null)
    }
    // A second is shown until it is over. The count never reaches the screen as 0 or less.
    expect(seen).toEqual([4, 3, 3, 2, 2, 1, 1, null])
    // Nothing goes on ticking once the hold is over.
    expect(vi.getTimerCount()).toBe(0)
  })

  it('says whether the server checked the login it refused', async () => {
    fake.logIn.mockRejectedValue(refusal('login_held', 30))
    const session = useSessionStore()

    await session.logIn('demo', 'demo-password')

    expect(session.loginHold).toEqual({
      seconds: 30,
      secondsLeft: 30,
      afterFailures: 5,
      checked: false,
    })
  })

  it('takes the server’s newer figure over its own count', async () => {
    fake.logIn.mockRejectedValueOnce(refusal('login_failed', 8))
    fake.logIn.mockRejectedValueOnce(refusal('login_held', 2))
    const session = useSessionStore()
    await session.logIn('demo', 'wrong')
    await vi.advanceTimersByTimeAsync(3000)
    expect(session.loginHold?.secondsLeft).toBe(5)

    await session.logIn('demo', 'wrong')

    expect(session.loginHold).toMatchObject({ seconds: 2, secondsLeft: 2, checked: false })
    await vi.advanceTimersByTimeAsync(2000)
    expect(session.loginHold).toBeNull()
  })

  it('makes up no count when the answer carries none', async () => {
    fake.logIn.mockRejectedValue(new ApiError(401, 'login_failed', 'Couldn’t log in.'))
    const session = useSessionStore()

    await session.logIn('demo', 'wrong')

    expect(session.loginHold).toBeNull()
    expect(vi.getTimerCount()).toBe(0)
  })

  it('ends the hold when a login works', async () => {
    fake.logIn.mockRejectedValueOnce(refusal('login_failed', 30))
    fake.logIn.mockResolvedValue({ username: 'demo', login_required: true })
    const session = useSessionStore()
    await session.logIn('demo', 'wrong')

    await session.logIn('demo', 'demo-password')

    expect(session.loginHold).toBeNull()
    expect(vi.getTimerCount()).toBe(0)
  })

  it('shows no stale and no negative count after the machine slept', async () => {
    fake.logIn.mockRejectedValue(refusal('login_failed', 30))
    const session = useSessionStore()
    await session.logIn('demo', 'wrong')
    await vi.advanceTimersByTimeAsync(5000)
    expect(session.loginHold?.secondsLeft).toBe(25)

    // Ten minutes pass with the lid shut: the wall clock moves on, and no timer ran.
    vi.setSystemTime(Date.now() + 10 * 60 * 1000)
    // The page is shown again.
    document.dispatchEvent(new Event('visibilitychange'))

    expect(session.loginHold).toBeNull()
    expect(vi.getTimerCount()).toBe(0)
  })

  it('counts on by the steady clock when the wall clock is set back', async () => {
    fake.logIn.mockRejectedValue(refusal('login_failed', 4))
    const session = useSessionStore()
    await session.logIn('demo', 'wrong')

    vi.setSystemTime(Date.now() - 60 * 60 * 1000)
    await vi.advanceTimersByTimeAsync(2000)
    expect(session.loginHold?.secondsLeft).toBe(2)
    await vi.advanceTimersByTimeAsync(2000)

    expect(session.loginHold).toBeNull()
  })
})

describe('changing the password (docs/api.md §4.12)', () => {
  const fields = { current: 'demo-password', new: 'a new pass phrase', again: 'a new pass phrase' }
  const account = {
    username: 'demo',
    login_required: true,
    password: { source: 'catalogue', changed_at: '2026-12-13T13:02:00+00:00', changed_by: 'web' },
    password_rules: { min_characters: 15, max_characters: 1024 },
  }
  const wrong = (seconds: number): ApiError =>
    new ApiError(401, 'current_password_wrong', 'The current password is wrong.', null, {
      seconds,
      afterFailures: 5,
    })

  afterEach(() => vi.useRealTimers())

  it('sends the three fields and answers the account the server sends back', async () => {
    fake.changePassword.mockResolvedValue(account)
    const session = useSessionStore()

    expect(await session.changePassword(fields)).toEqual({ account })
    expect(fake.changePassword).toHaveBeenCalledWith(fields)
    expect(session.loginHold).toBeNull()
  })

  it('answers the failure, and starts no wait for one of the first four', async () => {
    fake.changePassword.mockRejectedValue(wrong(0))
    const session = useSessionStore()

    const result = await session.changePassword(fields)
    expect('error' in result && result.error.code).toBe('current_password_wrong')
    expect(session.loginHold).toBeNull()
  })

  it('counts down the wait the server puts on the next try, as after a failed login', async () => {
    vi.useFakeTimers()
    fake.changePassword.mockRejectedValue(wrong(4))
    const session = useSessionStore()

    await session.changePassword(fields)
    expect(session.loginHold).toMatchObject({ seconds: 4, secondsLeft: 4, checked: true })
  })

  it('marks a change refused unchecked during the wait', async () => {
    vi.useFakeTimers()
    fake.changePassword.mockRejectedValue(
      new ApiError(429, 'login_held', 'Held.', null, { seconds: 3, afterFailures: 5 }),
    )
    const session = useSessionStore()

    await session.changePassword(fields)
    expect(session.loginHold).toMatchObject({ seconds: 3, checked: false })
  })
})
