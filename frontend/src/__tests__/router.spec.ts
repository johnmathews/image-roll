import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import { afterLogin, router, safeNext } from '@/router'
import { useSessionStore } from '@/stores/session'

const fake = vi.hoisted(() => ({
  getSession: vi.fn(),
  logIn: vi.fn(),
  logOut: vi.fn(),
  listRolls: vi.fn(),
  getRoll: vi.fn(),
}))

vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const loginRequired = (): ApiError =>
  new ApiError(401, 'login_required', 'The request was not answered: it carries no login.')

const ROLL = '/rolls/2026-12-11_demo_01'

beforeEach(async () => {
  setActivePinia(createPinia())
  for (const call of Object.values(fake)) call.mockReset()
  fake.listRolls.mockResolvedValue([])
  fake.getRoll.mockRejectedValue(new ApiError(404, 'unknown_roll', 'No such roll.'))
})

/** Goes to an address and answers where the app ended up. */
async function go(path: string): Promise<string> {
  await router.push(path)
  return router.currentRoute.value.fullPath
}

describe('where a login leads back to', () => {
  it('takes an address of the app', () => {
    expect(safeNext('/rolls/2026-12-11_demo_01/shots/4')).toBe('/rolls/2026-12-11_demo_01/shots/4')
    expect(safeNext('/rolls?x=1')).toBe('/rolls?x=1')
  })

  it('falls back to the opening page for anything else', () => {
    expect(safeNext(undefined)).toBe('/')
    expect(safeNext(['/rolls', '/x'])).toBe('/')
    expect(safeNext('')).toBe('/')
    expect(safeNext('https://example.com/')).toBe('/')
    expect(safeNext('//example.com/')).toBe('/')
    expect(safeNext('/\\example.com')).toBe('/')
    expect(safeNext('rolls')).toBe('/')
  })

  it('never leads back to the login screen itself', () => {
    expect(safeNext('/login')).toBe('/')
    expect(safeNext('/login?next=/rolls')).toBe('/')
  })
})

describe('the addresses on a server that asks for a login', () => {
  it('sends a logged-out reader to the login screen, and remembers where they were going', async () => {
    fake.getSession.mockRejectedValue(loginRequired())

    expect(await go(ROLL)).toBe(`/login?next=${ROLL}`)
    expect(router.currentRoute.value.name).toBe('login')
    expect(afterLogin(router.currentRoute.value)).toBe(ROLL)
  })

  it('sends a logged-out reader of the opening page to a plain login address', async () => {
    fake.getSession.mockRejectedValue(loginRequired())

    expect(await go('/')).toBe('/login')
    expect(afterLogin(router.currentRoute.value)).toBe('/')
  })

  it('lets a logged-in reader through', async () => {
    fake.getSession.mockResolvedValue({ username: 'demo', login_required: true })

    expect(await go(ROLL)).toBe(ROLL)
  })

  it('sends a logged-in reader away from the login screen, to where they were going', async () => {
    fake.getSession.mockResolvedValue({ username: 'demo', login_required: true })

    expect(await go(`/login?next=${ROLL}`)).toBe(ROLL)
    expect(await go('/login')).not.toMatch(/^\/login/)
  })

  it('sends the reader to the login screen when a request is refused for want of a login', async () => {
    fake.getSession.mockResolvedValue({ username: 'demo', login_required: true })
    await go(ROLL)
    const session = useSessionStore()

    // What the API client does when any answer is 401 login_required.
    const { notifyLoginRequired } = await import('@/api/client')
    notifyLoginRequired()
    await vi.waitFor(() => expect(router.currentRoute.value.name).toBe('login'))

    expect(session.status).toBe('out')
    expect(router.currentRoute.value.fullPath).toBe(`/login?next=${ROLL}`)
  })
})

describe('the addresses on a server with no login', () => {
  it('never shows the login screen', async () => {
    fake.getSession.mockResolvedValue({ username: null, login_required: false })

    expect(await go(ROLL)).toBe(ROLL)
    expect(await go('/login')).not.toMatch(/^\/login/)
  })
})

describe('the addresses when the server does not say who is logged in', () => {
  it('lets the reader through, so the screen can say that the server did not answer', async () => {
    fake.getSession.mockRejectedValue(new ApiError(0, 'unreachable', 'The server did not answer.'))

    expect(await go(ROLL)).toBe(ROLL)
  })
})
