<script setup lang="ts">
/**
 * The rows of what is no roll: Presets (mockup 261223-preset-comparison), then the account's
 * Profile, Settings and Log out (components/AppShell/README.md, mockup
 * 261213-account-settings-profile, 1A), drawn as the roll list's rows under a `line`
 * rule. The side column shows them at 1000px and wider, and the Rolls screen at its foot below
 * that, 44px tall under 640px. The page that is open is marked. Log out asks nothing.
 */
import { RouterLink, useRouter } from 'vue-router'

import * as copy from '@/lib/copy'
import { logOut } from '@/router'

withDefaults(
  defineProps<{
    /** The page of these on screen, if any. */
    page: 'presets' | 'profile' | 'settings' | null
    /** False on a server with no login: there is no session to end. */
    canLogOut: boolean
    /** `screen` at the foot of the Rolls screen: 44px rows under 640px. */
    place?: 'side' | 'screen'
  }>(),
  { place: 'side' },
)

const router = useRouter()

/** The side column's rows and the Rolls screen's are both on the page: their ids differ. */
const idOf = (place: 'side' | 'screen', item: string): string =>
  place === 'side' ? `account-${item}` : `rolls-account-${item}`

const ROW =
  'body text-ink hover:bg-tile flex w-full cursor-pointer items-center rounded-sm border-0 px-2 py-1 text-left no-underline min-h-7'
const CURRENT = 'bg-tile shadow-[inset_2px_0_0_var(--accent)]'
</script>

<template>
  <nav :aria-label="copy.account.rows" class="border-line border-t pt-3" data-part="account">
    <ul class="grid gap-0.5">
      <li v-for="item in ['presets', 'profile', 'settings'] as const" :key="item">
        <RouterLink
          :id="idOf(place, item)"
          :to="{ name: item }"
          :class="[ROW, { [CURRENT]: page === item, 'max-sm:min-h-11': place === 'screen' }]"
          :aria-current="page === item ? 'page' : undefined"
        >
          {{ copy.account[item] }}
        </RouterLink>
      </li>
      <li v-if="canLogOut">
        <button
          :id="idOf(place, 'log-out')"
          type="button"
          :class="[ROW, 'bg-transparent', { 'max-sm:min-h-11': place === 'screen' }]"
          @click="logOut(router)"
        >
          {{ copy.actions.logOut }}
        </button>
      </li>
    </ul>
  </nav>
</template>
