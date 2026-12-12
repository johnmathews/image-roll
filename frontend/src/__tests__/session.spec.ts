import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import { useSessionStore } from '@/stores/session'

const fake = vi.hoisted(() => ({
  getSession: vi.fn(),
  logIn: vi.fn(),
  logOut: vi.fn(),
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
