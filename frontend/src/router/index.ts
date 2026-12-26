/**
 * The app's addresses. History mode: `image-roll serve` answers every path that is not a file
 * or the API with index.html (docs/api.md), so a reload on any of these works.
 *
 * On a server that asks for a login (docs/api.md §1.2), every address but `/login` needs a
 * session. A reader without one is sent to `/login?next=<where they were going>`, and after
 * the login to that address. The same happens when any request is refused for want of a login
 * while the app is open. A server with no login never shows `/login`.
 */
import { ref } from 'vue'
import {
  createRouter,
  createWebHistory,
  type RouteLocationNormalizedLoaded,
  type RouteLocationRaw,
  type Router,
} from 'vue-router'

import { onLoginRequired } from '@/api/client'
import * as copy from '@/lib/copy'
import { useEditStore } from '@/stores/edit'
import { useSessionStore } from '@/stores/session'
import { useSlidersStore } from '@/stores/sliders'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: () => import('@/views/HomeView.vue') },
    { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue') },
    { path: '/rolls', name: 'rolls', component: () => import('@/views/RollsView.vue') },
    {
      path: '/rolls/:name',
      name: 'sheet',
      component: () => import('@/views/SheetView.vue'),
      props: true,
    },
    {
      path: '/rolls/:name/shots/:id',
      name: 'shot',
      component: () => import('@/views/ShotView.vue'),
      props: true,
    },
    {
      path: '/rolls/:name/shots/:id/edit',
      name: 'edit',
      component: () => import('@/views/EditView.vue'),
      props: true,
    },
    // No preset or photo is named in the address: a name may hold a dot or a slash.
    { path: '/presets', name: 'presets', component: () => import('@/views/PresetsView.vue') },
    // The preset's id is made by the server from its folder's name (docs/api.md §4.19).
    {
      path: '/presets/:id/define',
      name: 'define',
      component: () => import('@/views/DefineView.vue'),
      props: true,
    },
    { path: '/profile', name: 'profile', component: () => import('@/views/ProfileView.vue') },
    { path: '/settings', name: 'settings', component: () => import('@/views/SettingsView.vue') },
    { path: '/:path(.*)*', name: 'missing', component: () => import('@/views/NotFoundView.vue') },
  ],
})

const HOME = '/'
const LOGIN = '/login'

/**
 * Where a login leads: the address in `next` when it is one of the app's own, else the opening
 * page. Anything that could name another site is refused, and so is the login screen itself.
 */
export function safeNext(next: unknown): string {
  if (typeof next !== 'string') return HOME
  if (!next.startsWith('/') || next.startsWith('//') || next.includes('\\')) return HOME
  if (next === LOGIN || next.startsWith(`${LOGIN}?`) || next.startsWith(`${LOGIN}/`)) return HOME
  return next
}

/** Where the app opens after a login made on this address. */
export const afterLogin = (route: RouteLocationNormalizedLoaded): string =>
  safeNext(route.query.next)

/** The login screen, remembering the address the reader was on or going to. */
export function loginAddress(from: string): RouteLocationRaw {
  const next = safeNext(from)
  return next === HOME ? { name: 'login' } : { name: 'login', query: { next } }
}

router.beforeEach(async (to) => {
  const session = useSessionStore()
  await session.ready()
  if (to.name === 'login') {
    // Only a reader the server has turned away sees the login screen.
    return session.status === 'out' ? true : safeNext(to.query.next)
  }
  return session.status === 'out' ? loginAddress(to.fullPath) : true
})

// Any request refused for want of a login: the session ended while the app was open.
onLoginRequired(() => {
  useSessionStore().ended()
  const current = router.currentRoute.value
  if (current.name === 'login') return
  void router.replace(loginAddress(current.fullPath))
})

/**
 * The roll last open in this tab: where G then C goes, and where Esc and "Back to contact
 * sheet" lead from Profile and Settings (components/ProfileScreen/README.md).
 */
export const lastRoll = ref<string | null>(null)

/** The contact sheet of the roll last open, or the opening page when none was. */
export function backToWork(): RouteLocationRaw {
  return lastRoll.value === null
    ? { name: 'home' }
    : { name: 'sheet', params: { name: lastRoll.value } }
}

/**
 * True while the page on screen holds typing that leaving would lose: a password typed on
 * Profile. Esc and the app's keys that go elsewhere (G places, ⇧J, ⇧K) then do nothing, so a
 * stray key never throws the typing away. The sidebar, the palette and the browser still leave.
 */
export const typingKept = ref(false)

/**
 * Ends the session and shows the login screen, with no question (call 73). A logout the server
 * did not confirm leaves the reader where they are, and the session store says why.
 */
export async function logOut(on: Router = router): Promise<void> {
  if (!(await useSessionStore().logOut())) return
  useSlidersStore().forgetAll()
  useEditStore().forgetAll()
  await on.push({ name: 'login' })
}

const PAGE_TITLES: Partial<Record<string, string>> = {
  presets: copy.presets.title,
  define: copy.presets.define.open,
  profile: copy.account.profile,
  settings: copy.account.settings,
}

router.afterEach((to, _from, failure) => {
  // A cancelled or repeated navigation went nowhere: the roll and the title stay as they were.
  if (failure) return
  const roll = typeof to.params.name === 'string' ? to.params.name : null
  if (roll !== null) lastRoll.value = roll
  const page = roll ?? PAGE_TITLES[String(to.name)] ?? null
  document.title = page === null ? copy.app.name : `${page} · ${copy.app.name}`
})
