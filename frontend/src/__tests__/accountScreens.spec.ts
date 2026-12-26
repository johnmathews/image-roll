// W5 (mockup 261213-account-settings-profile, 1A and 2A): the account's three rows, the Profile
// page with its password form, and the Settings page. These tests mount the real components.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent } from 'vue'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'

import { ApiError } from '@/api/client'
import type { Account, ServerSettings } from '@/api/types'
import AccountRows from '@/components/AccountRows.vue'
import { setTheme } from '@/composables/theme'
import { localDay } from '@/lib/format'
import { lastRoll } from '@/router'
import { usePreferencesStore } from '@/stores/preferences'
import { useSessionStore } from '@/stores/session'
import ProfileView from '@/views/ProfileView.vue'
import SettingsView from '@/views/SettingsView.vue'

const fake = vi.hoisted(() => ({
  getSession: vi.fn(),
  logOut: vi.fn(),
  getAccount: vi.fn(),
  changePassword: vi.fn(),
  getSettings: vi.fn(),
  getPreferences: vi.fn(),
  savePreferences: vi.fn(),
  listRolls: vi.fn(),
}))

vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const ROLL = '2026-12-11_demo_01'
const NEW = 'a new pass phrase'

const account = (overrides: Partial<Account> = {}): Account => ({
  username: 'demo',
  login_required: true,
  password: { source: 'settings_file', changed_at: null, changed_by: null },
  password_rules: { min_characters: 15, max_characters: 1024 },
  ...overrides,
})

const CHECKED_AT = '2026-12-13T13:02:00.123456+00:00'
/** The clock time a reader in this test's zone sees for CHECKED_AT. */
const clockAt = (iso: string): string => {
  const at = new Date(iso)
  return `${String(at.getHours()).padStart(2, '0')}:${String(at.getMinutes()).padStart(2, '0')}`
}

const settings = (overrides: Partial<ServerSettings> = {}): ServerSettings => ({
  version: '0.1.0',
  photos_root: { value: '/mnt/photos', setting: 'IMAGE_ROLL_PHOTOS_ROOT' },
  immich_server: {
    value: 'https://photos.example.org',
    setting: 'IMAGE_ROLL_IMMICH_SERVER',
    answered: true,
    checked_at: CHECKED_AT,
  },
  immich_api_key: { set: true, setting: 'IMAGE_ROLL_IMMICH_API_KEY' },
  login_user: { value: 'demo', setting: 'IMAGE_ROLL_LOGIN_USER' },
  session: { idle_days: 7, lifetime_days: 30, setting: null },
  retention: { days: 14, setting: null },
  docs_server: {
    set: false,
    link_base: null,
    settings: ['IMAGE_ROLL_DOCS_SERVER', 'IMAGE_ROLL_DOCS_TOKEN', 'IMAGE_ROLL_DOCS_LINK_BASE'],
  },
  ...overrides,
})

const Blank = defineComponent({ template: '<div />' })
const mounted: { unmount: () => void }[] = []

function makeRouter(): Router {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'home', component: Blank },
      { path: '/login', name: 'login', component: Blank },
      { path: '/rolls/:name', name: 'sheet', component: Blank },
      { path: '/presets', name: 'presets', component: Blank },
      { path: '/profile', name: 'profile', component: Blank },
      { path: '/settings', name: 'settings', component: Blank },
    ],
  })
}

async function open(view: typeof ProfileView | typeof SettingsView, path: string) {
  const router = makeRouter()
  await router.push(path)
  const wrapper = mount(view, { global: { plugins: [router] }, attachTo: document.body })
  mounted.push(wrapper)
  await flushPromises()
  return { wrapper, router }
}

const byId = <T extends HTMLElement = HTMLElement>(id: string): T =>
  document.getElementById(id) as T

async function type(id: string, text: string): Promise<void> {
  const field = byId<HTMLInputElement>(id)
  field.value = text
  field.dispatchEvent(new Event('input'))
  await flushPromises()
}

async function fill(current: string, next: string, again: string): Promise<void> {
  await type('password-current', current)
  await type('password-new', next)
  await type('password-again', again)
}

async function send(): Promise<void> {
  byId<HTMLFormElement>('password-form').dispatchEvent(new Event('submit', { cancelable: true }))
  await flushPromises()
}

async function press(key: string): Promise<void> {
  const target = document.activeElement ?? document.body
  target.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))
  await flushPromises()
}

/**
 * The words of an element as a reader meets them: a space between its parts, none around a
 * setting's name or a path set in `code` inside a sentence.
 */
function text(element: Element | null): string {
  const words = (node: Node): string =>
    node instanceof Element
      ? node.tagName === 'CODE'
        ? (node.textContent ?? '')
        : ` ${[...node.childNodes].map(words).join('')} `
      : node.nodeType === Node.TEXT_NODE
        ? (node.textContent ?? '')
        : ''
  return element === null ? '' : words(element).replace(/\s+/g, ' ').trim()
}

beforeEach(() => {
  setActivePinia(createPinia())
  for (const call of Object.values(fake)) call.mockReset()
  const session = useSessionStore()
  session.$patch({ status: 'in', username: 'demo', loginRequired: true })
  lastRoll.value = null
})

afterEach(() => {
  for (const each of mounted.splice(0)) each.unmount()
  document.body.innerHTML = ''
  vi.useRealTimers()
})

describe('the account’s rows', () => {
  async function rows(props: {
    page: 'presets' | 'profile' | 'settings' | null
    canLogOut: boolean
  }) {
    const router = makeRouter()
    await router.push(`/rolls/${ROLL}`)
    const wrapper = mount(AccountRows, { props, global: { plugins: [router] } })
    mounted.push(wrapper)
    await flushPromises()
    return { wrapper, router }
  }

  it('lists Presets, Profile, Settings and Log out in a navigation named Account', async () => {
    const { wrapper } = await rows({ page: null, canLogOut: true })
    expect(wrapper.find('nav').attributes('aria-label')).toBe('Account')
    expect(wrapper.findAll('li').map((item) => item.text())).toEqual([
      'Presets',
      'Profile',
      'Settings',
      'Log out',
    ])
    expect(wrapper.find('a[href="/presets"]').exists()).toBe(true)
    expect(wrapper.find('a[href="/profile"]').exists()).toBe(true)
    expect(wrapper.find('a[href="/settings"]').exists()).toBe(true)
    expect(wrapper.find('[aria-current]').exists()).toBe(false)
  })

  it('marks the page that is open as the current page', async () => {
    const { wrapper } = await rows({ page: 'settings', canLogOut: true })
    expect(wrapper.find('[aria-current="page"]').text()).toBe('Settings')
    // The fill of the row on screen: nothing else on the row may take it away.
    expect(wrapper.find('[aria-current="page"]').classes()).toContain('bg-tile')
    expect(wrapper.find('[aria-current="page"]').classes()).not.toContain('bg-transparent')
  })

  it('has no Log out on a server with no login', async () => {
    const { wrapper } = await rows({ page: null, canLogOut: false })
    expect(wrapper.findAll('li').map((item) => item.text())).toEqual([
      'Presets',
      'Profile',
      'Settings',
    ])
  })

  it('logs out at once, with no question, and shows the login screen', async () => {
    fake.logOut.mockResolvedValue({ username: null, login_required: true })
    const { wrapper, router } = await rows({ page: null, canLogOut: true })
    await wrapper.find('#account-log-out').trigger('click')
    await flushPromises()
    expect(fake.logOut).toHaveBeenCalledOnce()
    expect(router.currentRoute.value.name).toBe('login')
  })
})

describe('the Profile page', () => {
  it('opens with its title focused, the user name and where the password came from', async () => {
    fake.getAccount.mockResolvedValue(account())
    await open(ProfileView, '/profile')

    expect(document.activeElement).toBe(byId('profile-title'))
    expect(text(byId('profile-title'))).toBe('demo')
    expect(text(byId('profile-facts'))).toContain(
      'User name demo Change it in the settings file: IMAGE_ROLL_LOGIN_USER',
    )
    expect(text(byId('profile-facts'))).toContain(
      'Password The one set in the settings file Change it below. The catalogue then holds it.',
    )
    expect(byId('password-new').getAttribute('aria-describedby')).toBe('password-new-hint')
    expect(text(byId('password-new-hint'))).toBe('At least 15 characters.')
  })

  it('checks the length before sending, and says it as the mockup does', async () => {
    fake.getAccount.mockResolvedValue(account())
    await open(ProfileView, '/profile')
    await fill('demo-password', 'nine char', 'nine char')
    await send()

    expect(fake.changePassword).not.toHaveBeenCalled()
    const alert = document.querySelector('[role="alert"]')
    expect(text(alert)).toBe(
      'The password wasn’t changed. The new password has 9 characters. It needs at least 15.',
    )
    expect(byId<HTMLInputElement>('password-new').value).toBe('')
    expect(byId<HTMLInputElement>('password-again').value).toBe('')
    expect(byId<HTMLInputElement>('password-current').value).toBe('demo-password')
    expect(document.activeElement).toBe(byId('password-new'))
  })

  it('changes the password, says what that did as a list, and empties the form', async () => {
    fake.getAccount.mockResolvedValue(account())
    fake.changePassword.mockResolvedValue(
      account({ password: { source: 'catalogue', changed_at: CHECKED_AT, changed_by: 'web' } }),
    )
    await open(ProfileView, '/profile')
    await fill('demo-password', NEW, NEW)
    await send()

    expect(fake.changePassword).toHaveBeenCalledWith({
      current: 'demo-password',
      new: NEW,
      again: NEW,
    })
    const result = document.querySelector('[role="status"][data-part="result"]')
    expect(result?.querySelector('[data-part="heading"]')?.textContent).toBe('Password changed.')
    expect([...(result?.querySelectorAll('li') ?? [])].map((item) => text(item))).toEqual([
      'This browser stays logged in.',
      'Every other browser and device is logged out.',
      'Each of them logs in again with the new password.',
    ])
    expect(document.querySelector('[role="alert"]')).toBeNull()
    for (const id of ['password-current', 'password-new', 'password-again']) {
      expect(byId<HTMLInputElement>(id).value).toBe('')
    }
    expect(text(byId('profile-facts'))).toContain(
      `Changed here on ${localDay(CHECKED_AT)} at ${clockAt(CHECKED_AT)}`,
    )
    expect(text(byId('profile-facts'))).toContain(
      'The catalogue holds it now. The settings file’s password no longer logs in.',
    )
  })

  it('says “Changing…” while the change is sent, and sends it once', async () => {
    fake.getAccount.mockResolvedValue(account())
    let answer: (value: Account) => void = () => {}
    fake.changePassword.mockReturnValue(new Promise<Account>((done) => (answer = done)))
    await open(ProfileView, '/profile')
    await fill('demo-password', NEW, NEW)
    await send()
    await send()

    expect(text(byId('password-submit'))).toBe('Changing…')
    expect(byId('password-submit').getAttribute('aria-busy')).toBe('true')
    expect(fake.changePassword).toHaveBeenCalledOnce()
    answer(account())
    await flushPromises()
    expect(text(byId('password-submit'))).toBe('Change password')
  })

  it('empties the current password and puts focus there when the server says it is wrong', async () => {
    fake.getAccount.mockResolvedValue(account())
    fake.changePassword.mockRejectedValue(
      new ApiError(401, 'current_password_wrong', 'Wrong.', null, { seconds: 0, afterFailures: 5 }),
    )
    await open(ProfileView, '/profile')
    await fill('not-the-password', NEW, NEW)
    await send()

    expect(text(document.querySelector('[role="alert"]'))).toBe(
      'The password wasn’t changed. The current password is wrong. Type it again, then change the password.',
    )
    expect(byId<HTMLInputElement>('password-current').value).toBe('')
    expect(byId<HTMLInputElement>('password-new').value).toBe(NEW)
    expect(document.activeElement).toBe(byId('password-current'))
  })

  it('counts down a change the server holds back, with the button off', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date', 'performance'] })
    fake.getAccount.mockResolvedValue(account())
    fake.changePassword.mockRejectedValue(
      new ApiError(401, 'current_password_wrong', 'Wrong.', null, { seconds: 4, afterFailures: 5 }),
    )
    await open(ProfileView, '/profile')
    await fill('not-the-password', NEW, NEW)
    await send()

    const alert = text(document.querySelector('[role="alert"]'))
    expect(alert).toContain('The password change is paused.')
    expect(alert).toContain('After 5 failed logins in a row, the server makes the next one wait.')
    expect(text(byId('password-countdown'))).toBe('4 seconds left')
    expect(byId<HTMLButtonElement>('password-submit').disabled).toBe(true)
  })

  it('puts focus in the emptied current password when the wait starts, not on the button it turns off', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date', 'performance'] })
    fake.getAccount.mockResolvedValue(account())
    fake.changePassword.mockRejectedValue(
      new ApiError(401, 'current_password_wrong', 'Wrong.', null, { seconds: 4, afterFailures: 5 }),
    )
    await open(ProfileView, '/profile')
    await fill('not-the-password', NEW, NEW)
    byId('password-submit').focus()
    await send()

    expect(byId<HTMLButtonElement>('password-submit').disabled).toBe(true)
    expect(byId<HTMLInputElement>('password-current').value).toBe('')
    expect(document.activeElement).toBe(byId('password-current'))
  })

  it('has no form and no password on a server with no login', async () => {
    useSessionStore().$patch({ username: null, loginRequired: false })
    fake.getAccount.mockResolvedValue(
      account({ username: null, login_required: false, password: null }),
    )
    await open(ProfileView, '/profile')

    expect(text(byId('profile-title'))).toBe('No login')
    expect(byId('password-form')).toBeNull()
    expect(text(byId('profile-facts'))).toContain(
      'User name None. This server asks for no login. Set one in the settings file: IMAGE_ROLL_LOGIN_USER',
    )
  })

  it('goes back to the roll that was open on Esc, and to the opening page when none was', async () => {
    fake.getAccount.mockResolvedValue(account())
    lastRoll.value = ROLL
    const { router } = await open(ProfileView, '/profile')
    await press('Escape')
    expect(router.currentRoute.value.fullPath).toBe(`/rolls/${ROLL}`)

    // One page at a time: the first one's Esc would be handled before the second's.
    for (const each of mounted.splice(0)) each.unmount()
    lastRoll.value = null
    const second = await open(ProfileView, '/profile')
    await press('Escape')
    expect(second.router.currentRoute.value.name).toBe('home')
  })

  it('keeps a form with typed passwords: Esc goes back only once every field is empty', async () => {
    fake.getAccount.mockResolvedValue(account())
    lastRoll.value = ROLL
    const { router } = await open(ProfileView, '/profile')
    await type('password-new', NEW)
    byId('profile-title').focus()
    await press('Escape')
    expect(router.currentRoute.value.name).toBe('profile')
    expect(byId<HTMLInputElement>('password-new').value).toBe(NEW)

    await type('password-new', '')
    byId('profile-title').focus()
    await press('Escape')
    expect(router.currentRoute.value.fullPath).toBe(`/rolls/${ROLL}`)
  })

  it('leaves Esc alone while a field has focus', async () => {
    fake.getAccount.mockResolvedValue(account())
    lastRoll.value = ROLL
    const { router } = await open(ProfileView, '/profile')
    byId('password-current').focus()
    await press('Escape')
    expect(router.currentRoute.value.name).toBe('profile')
  })
})

describe('the Settings page', () => {
  it('draws what the server sends as text only, and shows no secret it might send', async () => {
    const HOSTILE = '<img src=x onerror="window.__hit = 1">'
    const KEY = 'sk-live-0123456789abcdef'
    fake.getSettings.mockResolvedValue({
      ...settings(),
      photos_root: { value: HOSTILE, setting: 'IMAGE_ROLL_PHOTOS_ROOT' },
      immich_server: { ...settings().immich_server, value: `https://x.example/${HOSTILE}` },
      // A field the page does not expect, as a server that leaked its key would send it.
      immich_api_key: { set: true, setting: 'IMAGE_ROLL_IMMICH_API_KEY', value: KEY },
      docs_server: { ...settings().docs_server, set: true, link_base: HOSTILE, token: KEY },
    })
    await open(SettingsView, '/settings')

    const facts = text(byId('settings-server'))
    expect(facts).toContain(`Photos ${HOSTILE} Change it in the settings file`)
    expect(facts).toContain(`Passages link to ${HOSTILE}.`)
    expect(document.querySelector('[data-part="settings"] img')).toBeNull()
    expect(document.body.innerHTML).not.toContain(KEY)
    expect(document.body.textContent).not.toContain(KEY)
    expect((window as { __hit?: number }).__hit).toBeUndefined()
  })

  it('lists each fact with the setting that changes it, and no secret', async () => {
    fake.getSettings.mockResolvedValue(settings())
    await open(SettingsView, '/settings')

    expect(document.activeElement).toBe(byId('settings-title'))
    expect(text(byId('settings-title'))).toBe('image-roll 0.1.0')
    const facts = text(byId('settings-server'))
    for (const line of [
      'Photos /mnt/photos Change it in the settings file: IMAGE_ROLL_PHOTOS_ROOT',
      `Immich server https://photos.example.org Answered at ${clockAt(CHECKED_AT)}. Change it in the settings file: IMAGE_ROLL_IMMICH_SERVER`,
      'Immich API key Set. It is never shown. Change it in the settings file: IMAGE_ROLL_IMMICH_API_KEY',
      'Documentation server Not set. The search finds shots only. Change them in the settings file: IMAGE_ROLL_DOCS_SERVER, IMAGE_ROLL_DOCS_TOKEN, IMAGE_ROLL_DOCS_LINK_BASE',
      'Rejected shots Deleted 14 days after the upload finishes Fixed in image-roll. No setting changes it.',
      'Sessions End after 7 days unused, and 30 days after the login Fixed in image-roll.',
    ]) {
      expect(facts).toContain(line)
    }
    expect(text(byId('settings-note'))).toBe(
      'Set on the server, not here image-roll reads them from its settings file, /etc/image-roll/image-roll.env. To change one, edit that file on the server, then restart image-roll: sudo systemctl restart image-roll-web.service',
    )
  })

  it('says when Immich did not answer, and what that means', async () => {
    fake.getSettings.mockResolvedValue(
      settings({
        immich_server: { ...settings().immich_server, answered: false },
        docs_server: {
          ...settings().docs_server,
          set: true,
          link_base: 'https://documentation.itsa-pizza.com',
        },
      }),
    )
    await open(SettingsView, '/settings')

    const down = document.querySelector('[data-part="immich-down"]')
    expect(text(down)).toBe(`Didn’t answer at ${clockAt(CHECKED_AT)}.`)
    expect(text(byId('settings-server'))).toContain(
      'An upload started now would fail. Approved shots wait in the outbox.',
    )
    expect(text(byId('settings-server'))).toContain(
      'Documentation server Set. Passages link to https://documentation.itsa-pizza.com.',
    )
  })

  it('switches the theme of this browser', async () => {
    setTheme('dark')
    fake.getSettings.mockResolvedValue(settings())
    await open(SettingsView, '/settings')

    expect(text(byId('settings-theme'))).toContain('Theme Dark Switch to light theme')
    byId('settings-theme-switch').click()
    await flushPromises()
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(text(byId('settings-theme'))).toContain('Theme Light Switch to dark theme')
  })

  // W16 and W17 (#81, mockup 261218-overlay-depth-fill, 3a): the depth colours are the account's.
  it('shows the depth colours under Your account, above This browser, with their chips', async () => {
    fake.getSettings.mockResolvedValue(settings())
    await open(SettingsView, '/settings')

    const headings = [...document.querySelectorAll('[data-part="settings"] h2')].map((h) => text(h))
    expect(headings).toEqual(['Your account', 'This browser', 'The server'])
    expect(text(byId('settings-account'))).toBe(
      'Depth colours Three hues Use pale-to-deep colours Kept for your account, on every browser. Pale to deep is easier to tell apart with red-green colour blindness.',
    )
    const now = document.querySelector<HTMLElement>('[data-part="depth-colours"]')!
    expect(now.dataset.depthColours).toBe('hues')
    expect(
      [...now.querySelectorAll('.band-chip')].map((chip) => chip.getAttribute('data-band')),
    ).toEqual(['background', 'middle', 'foreground'])
    expect(now.querySelector('[aria-hidden="true"]')?.querySelectorAll('.band-chip')).toHaveLength(
      3,
    )
    // The theme's row no longer says it is the one thing changed here: its own words stay.
    expect(text(byId('settings-theme'))).toContain('Kept in this browser only.')
  })

  it('keeps the other set for the account, and the row shows it once the server says so', async () => {
    fake.getSettings.mockResolvedValue(settings())
    let answer!: (value: { depth_colours: 'hues' | 'ramp' }) => void
    fake.savePreferences.mockImplementation(() => new Promise((done) => (answer = done)))
    await open(SettingsView, '/settings')

    const button = byId<HTMLButtonElement>('settings-depth-colours')
    button.click()
    await flushPromises()
    expect(fake.savePreferences).toHaveBeenCalledExactlyOnceWith({ depth_colours: 'ramp' })
    // Pending: the label says so at full colour, and a second press sends nothing.
    expect(text(button)).toBe('Saving…')
    expect(button.getAttribute('aria-busy')).toBe('true')
    expect(text(byId('settings-account'))).toContain('Three hues')
    button.click()
    await flushPromises()
    expect(fake.savePreferences).toHaveBeenCalledTimes(1)

    answer({ depth_colours: 'ramp' })
    await flushPromises()
    expect(usePreferencesStore().depthColours).toBe('ramp')
    expect(text(byId('settings-account'))).toContain(
      'Depth colours Pale to deep: far to near Use three hues',
    )
    expect(
      document.querySelector<HTMLElement>('[data-part="depth-colours"]')!.dataset.depthColours,
    ).toBe('ramp')
    expect(button.getAttribute('aria-busy')).toBeNull()
  })

  it('says the depth colours were not changed when the server turns them down', async () => {
    fake.getSettings.mockResolvedValue(settings())
    fake.savePreferences.mockRejectedValueOnce(
      new ApiError(422, 'preference_invalid', 'No such colours.', 'Use hues or ramp.'),
    )
    await open(SettingsView, '/settings')

    byId('settings-depth-colours').click()
    await flushPromises()
    const alert = byId('settings-account').querySelector('[role="alert"]')
    expect(text(alert)).toContain('The depth colours weren’t changed.')
    expect(text(alert)).toContain('The overlay keeps the colours it had.')
    expect(text(alert)).toContain('No such colours. Use hues or ramp.')
    expect(usePreferencesStore().depthColours).toBe('hues')
    expect(text(byId('settings-depth-colours'))).toBe('Use pale-to-deep colours')

    fake.savePreferences.mockResolvedValueOnce({ depth_colours: 'ramp' })
    byId('settings-depth-colours').click()
    await flushPromises()
    expect(byId('settings-account').querySelector('[role="alert"]')).toBeNull()
    expect(usePreferencesStore().depthColours).toBe('ramp')
  })

  it('reads the preferences again when the read after the login failed', async () => {
    fake.getSettings.mockResolvedValue(settings())
    fake.getPreferences.mockRejectedValueOnce(new ApiError(0, 'unreachable', 'Silent.'))
    const preferences = usePreferencesStore()
    await preferences.load()
    expect(preferences.status).toBe('failed')

    fake.getPreferences.mockResolvedValueOnce({ depth_colours: 'ramp' })
    await open(SettingsView, '/settings')
    expect(fake.getPreferences).toHaveBeenCalledTimes(2)
    expect(text(byId('settings-account'))).toContain('Pale to deep: far to near')
  })

  it('says the settings did not load, offers Retry settings, and keeps the theme', async () => {
    fake.getSettings.mockRejectedValueOnce(new ApiError(0, 'unreachable', 'Silent.'))
    await open(SettingsView, '/settings')

    expect(text(document.querySelector('[role="alert"]'))).toContain('The settings didn’t load.')
    expect(byId('settings-theme')).not.toBeNull()
    fake.getSettings.mockResolvedValue(settings())
    byId('settings-retry').click()
    await flushPromises()
    expect(document.querySelector('[role="alert"]')).toBeNull()
    expect(text(byId('settings-server'))).toContain('/mnt/photos')
  })

  it('goes back to the roll that was open on Esc', async () => {
    fake.getSettings.mockResolvedValue(settings())
    lastRoll.value = ROLL
    const { router } = await open(SettingsView, '/settings')
    await press('Escape')
    expect(router.currentRoute.value.fullPath).toBe(`/rolls/${ROLL}`)
  })
})
