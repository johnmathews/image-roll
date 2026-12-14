<script setup lang="ts">
/**
 * What every screen sits in (components/AppShell/README.md): the roll list and the account's
 * three rows beside the sheet at 1000px and wider, and a top bar below that, with the roll list
 * and the commands one press away; the rows then sit at the foot of the Rolls screen. The shell
 * fills the window. Below 640px each control of the top bar takes presses over the bar's 44px.
 */
import { RouterLink } from 'vue-router'

import type { RollSummary } from '@/api/types'
import type { Figures } from '@/lib/card'
import { paletteKeycap } from '@/composables/shortcuts'
import * as copy from '@/lib/copy'

import AccountRows from './AccountRows.vue'
import AppButton from './AppButton.vue'
import KeyCap from './KeyCap.vue'
import RollList from './RollList.vue'

defineProps<{
  rolls: RollSummary[]
  current: string | null
  status: 'loading' | 'ready' | 'failed'
  /** The figures of each roll whose analysis runs. */
  analysing?: Record<string, Figures>
  /** The account page on screen, if any: its row is marked. */
  page?: 'profile' | 'settings' | null
  /** True on a server that asks for a login: only then is Log out a row. */
  canLogOut?: boolean
}>()
const emit = defineEmits<{ commands: [] }>()

const key = paletteKeycap()
</script>

<template>
  <div
    class="bg-canvas grid h-dvh grid-rows-[auto_minmax(0,1fr)] lg:grid-cols-[208px_minmax(0,1fr)] lg:grid-rows-1"
  >
    <aside
      class="bg-panel border-line flex min-h-0 items-center gap-4 border-b px-3 py-2 lg:flex-col lg:items-stretch lg:border-r lg:border-b-0 lg:px-2 lg:py-3"
    >
      <RouterLink
        :to="{ name: 'home' }"
        class="title-2 text-ink relative rounded-sm no-underline max-sm:after:absolute max-sm:after:inset-x-0 max-sm:after:-inset-y-3 lg:px-2 lg:py-0.5"
      >
        {{ copy.app.name }}
      </RouterLink>
      <RollList
        class="hidden min-h-0 overflow-y-auto lg:block"
        :rolls="rolls"
        :current="current"
        :status="status"
        :analysing="analysing"
      />
      <div class="ml-auto flex gap-1 lg:hidden">
        <AppButton kind="quiet" reach :to="{ name: 'rolls' }">{{ copy.app.rolls }}</AppButton>
        <AppButton kind="quiet" reach @click="emit('commands')">
          {{ copy.app.commands }}
        </AppButton>
      </div>
      <AccountRows
        class="mt-auto hidden lg:block"
        :page="page ?? null"
        :can-log-out="canLogOut ?? false"
      />
      <p class="caption text-ink-secondary hidden items-center gap-2 px-2 lg:flex">
        <KeyCap :k="key.k" :name="key.name" />{{ copy.app.commands }}
      </p>
    </aside>
    <main class="relative flex min-h-0 min-w-0 flex-col">
      <slot />
    </main>
  </div>
</template>
