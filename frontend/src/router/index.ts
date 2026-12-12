/**
 * The app's addresses. History mode: `image-roll serve` answers every path that is not a file
 * or the API with index.html (docs/api.md), so a reload on any of these works.
 */
import { createRouter, createWebHistory } from 'vue-router'

import * as copy from '@/lib/copy'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: () => import('@/views/HomeView.vue') },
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

router.afterEach((to) => {
  const roll = typeof to.params.name === 'string' ? to.params.name : null
  document.title = roll === null ? copy.app.name : `${roll} · ${copy.app.name}`
})
