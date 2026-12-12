/**
 * The app's addresses. History mode: `image-roll serve` answers every path that is not a file
 * or the API with index.html (docs/api.md), so a reload on any of these works.
 *
 * On a server that asks for a login (docs/api.md §1.2), every address but `/login` needs a
 * session. A reader without one is sent to `/login?next=<where they were going>`, and after
 * the login to that address. The same happens when any request is refused for want of a login
 * while the app is open. A server with no login never shows `/login`.
 */
import {
  createRouter,
  createWebHistory,
  type RouteLocationNormalizedLoaded,
  type RouteLocationRaw,
} from 'vue-router'

import { onLoginRequired } from '@/api/client'
import * as copy from '@/lib/copy'
import { useSessionStore } from '@/stores/session'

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

router.afterEach((to) => {
  const roll = typeof to.params.name === 'string' ? to.params.name : null
  document.title = roll === null ? copy.app.name : `${roll} · ${copy.app.name}`
})
