// W16 and W17 (#81, mockup 261218-overlay-depth-fill, D36 and D38): the reviewer's preferences,
// kept for the account on the server and read once after each login. A read that fails leaves
// the defaults and says nothing; a change the server refuses leaves the colours as they were.
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import type { Preferences } from '@/api/types'
import { DEFAULT_DEPTH_COLOURS, usePreferencesStore } from '@/stores/preferences'

const fake = vi.hoisted(() => ({
  getPreferences: vi.fn(),
  savePreferences: vi.fn(),
}))

vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const SILENT = new ApiError(0, 'unreachable', 'The server did not answer.')

/** A request the test answers when it says. */
function held<T>(): {
  promise: Promise<T>
  answer: (value: T) => void
  fail: (e: unknown) => void
} {
  let answer!: (value: T) => void
  let fail!: (e: unknown) => void
  const promise = new Promise<T>((done, failed) => {
    answer = done
    fail = failed
  })
  return { promise, answer, fail }
}

beforeEach(() => {
  setActivePinia(createPinia())
  fake.getPreferences.mockReset()
  fake.savePreferences.mockReset()
})

describe('the preferences store', () => {
  it('starts at three hues, the default', () => {
    const store = usePreferencesStore()
    expect(DEFAULT_DEPTH_COLOURS).toBe('hues')
    expect(store.depthColours).toBe('hues')
    expect(store.status).toBe('idle')
  })

  it('reads the account’s colours', async () => {
    fake.getPreferences.mockResolvedValue({ depth_colours: 'ramp' })
    const store = usePreferencesStore()
    await store.load()
    expect(store.depthColours).toBe('ramp')
    expect(store.status).toBe('ready')
  })

  it('keeps the default and says nothing when the read fails', async () => {
    fake.getPreferences.mockRejectedValue(SILENT)
    const store = usePreferencesStore()
    await store.load()
    expect(store.depthColours).toBe('hues')
    expect(store.status).toBe('failed')
    expect(store.saveError).toBeNull()
  })

  it('takes the default for a value it does not know', async () => {
    fake.getPreferences.mockResolvedValue({ depth_colours: 'sepia' } as unknown as Preferences)
    const store = usePreferencesStore()
    await store.load()
    expect(store.depthColours).toBe('hues')
  })

  it('drops an older read that answers after a change', async () => {
    const read = held<Preferences>()
    fake.getPreferences.mockReturnValueOnce(read.promise)
    fake.savePreferences.mockResolvedValue({ depth_colours: 'ramp' })
    const store = usePreferencesStore()
    const loading = store.load()
    await store.setDepthColours('ramp')
    read.answer({ depth_colours: 'hues' })
    await loading
    expect(store.depthColours).toBe('ramp')
  })

  it('changes the colours once the server says it kept them, one change at a time', async () => {
    const put = held<Preferences>()
    fake.savePreferences.mockReturnValueOnce(put.promise)
    const store = usePreferencesStore()
    const first = store.setDepthColours('ramp')
    expect(store.saving).toBe(true)
    expect(store.depthColours).toBe('hues')
    expect(await store.setDepthColours('ramp')).toBe(false)
    expect(fake.savePreferences).toHaveBeenCalledExactlyOnceWith({ depth_colours: 'ramp' })

    put.answer({ depth_colours: 'ramp' })
    expect(await first).toBe(true)
    expect(store.saving).toBe(false)
    expect(store.depthColours).toBe('ramp')
  })

  it('keeps the colours and the refusal when the server turns the change down', async () => {
    fake.savePreferences.mockRejectedValue(
      new ApiError(422, 'preference_invalid', 'No such colours.'),
    )
    const store = usePreferencesStore()
    expect(await store.setDepthColours('ramp')).toBe(false)
    expect(store.depthColours).toBe('hues')
    expect(store.saveError?.code).toBe('preference_invalid')
    expect(fake.getPreferences).not.toHaveBeenCalled()
  })

  it('reads again after a change with no answer, and finds it kept', async () => {
    fake.savePreferences.mockRejectedValue(new ApiError(0, 'timeout', 'Too slow.'))
    fake.getPreferences.mockResolvedValue({ depth_colours: 'ramp' })
    const store = usePreferencesStore()
    expect(await store.setDepthColours('ramp')).toBe(true)
    expect(store.depthColours).toBe('ramp')
    expect(store.saveError).toBeNull()
  })

  it('reads again after a change with no answer, and finds it not kept', async () => {
    fake.savePreferences.mockRejectedValue(SILENT)
    fake.getPreferences.mockResolvedValue({ depth_colours: 'hues' })
    const store = usePreferencesStore()
    expect(await store.setDepthColours('ramp')).toBe(false)
    expect(store.depthColours).toBe('hues')
    expect(store.saveError?.code).toBe('unreachable')
  })

  it('drops a change still on its way when the reviewer logs out', async () => {
    const put = held<Preferences>()
    fake.savePreferences.mockReturnValueOnce(put.promise)
    fake.getPreferences.mockRejectedValue(SILENT)
    const store = usePreferencesStore()
    const saving = store.setDepthColours('ramp')
    store.reset()
    expect(store.saving).toBe(false)
    put.answer({ depth_colours: 'ramp' })
    expect(await saving).toBe(false)
    // The next reviewer, whose read fails, keeps the defaults, not the last one's colours.
    expect(store.depthColours).toBe('hues')
    expect(store.status).toBe('idle')
    await store.load()
    expect(store.depthColours).toBe('hues')
    expect(store.status).toBe('failed')
  })

  it('drops a refusal that comes after the reviewer logged out', async () => {
    const put = held<Preferences>()
    fake.savePreferences.mockReturnValueOnce(put.promise)
    const store = usePreferencesStore()
    const saving = store.setDepthColours('ramp')
    store.reset()
    put.fail(new ApiError(500, 'internal', 'Broken.'))
    expect(await saving).toBe(false)
    expect(store.saveError).toBeNull()
    expect(store.saving).toBe(false)
  })

  it('reads again when a change that dropped the login read is refused', async () => {
    const read = held<Preferences>()
    fake.getPreferences
      .mockReturnValueOnce(read.promise)
      .mockResolvedValueOnce({ depth_colours: 'ramp' })
    fake.savePreferences.mockRejectedValue(new ApiError(500, 'internal', 'Broken.'))
    const store = usePreferencesStore()
    const loading = store.load()
    expect(await store.setDepthColours('hues')).toBe(false)
    read.answer({ depth_colours: 'hues' })
    await loading
    // Not stuck at loading with the defaults: the account's own colours, read again.
    expect(fake.getPreferences).toHaveBeenCalledTimes(2)
    expect(store.status).toBe('ready')
    expect(store.depthColours).toBe('ramp')
    expect(store.saveError?.code).toBe('internal')
  })

  it('goes back to the defaults when the reviewer logs out', async () => {
    fake.getPreferences.mockResolvedValue({ depth_colours: 'ramp' })
    const store = usePreferencesStore()
    await store.load()
    store.reset()
    expect(store.depthColours).toBe('hues')
    expect(store.status).toBe('idle')
  })
})
