<script setup lang="ts">
/**
 * What every screen sits in (components/AppShell/README.md): the roll list beside the sheet at
 * 1000px and wider, and a top bar below that, with the roll list and the commands one press
 * away. The shell fills the window.
 */
import { RouterLink } from 'vue-router'

import type { RollSummary } from '@/api/types'
import { paletteKeycap } from '@/composables/shortcuts'
import * as copy from '@/lib/copy'

import AppButton from './AppButton.vue'
import KeyCap from './KeyCap.vue'
import RollList from './RollList.vue'

defineProps<{
  rolls: RollSummary[]
  current: string | null
  status: 'loading' | 'ready' | 'failed'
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
        class="title-2 text-ink rounded-sm no-underline lg:px-2 lg:py-0.5"
      >
        {{ copy.app.name }}
      </RouterLink>
      <RollList
        class="hidden min-h-0 overflow-y-auto lg:block"
        :rolls="rolls"
        :current="current"
        :status="status"
      />
      <div class="ml-auto flex gap-1 lg:hidden">
        <AppButton kind="quiet" :to="{ name: 'rolls' }">{{ copy.app.rolls }}</AppButton>
        <AppButton kind="quiet" @click="emit('commands')">{{ copy.app.commands }}</AppButton>
      </div>
      <p class="caption text-ink-secondary mt-auto hidden items-center gap-2 px-2 lg:flex">
        <KeyCap :k="key.k" :name="key.name" />{{ copy.app.searchAndCommands }}
      </p>
    </aside>
    <main class="relative flex min-h-0 min-w-0 flex-col">
      <slot />
    </main>
  </div>
</template>
