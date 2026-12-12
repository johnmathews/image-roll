<script setup lang="ts">
/**
 * The whole app: the shell, the screen the address names, the command palette, and the one SVG
 * filter every pencil mark shares. The login screen stands alone: no shell and no palette
 * (components/LoginScreen/README.md).
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'

import AppButton from '@/components/AppButton.vue'
import AppShell from '@/components/AppShell.vue'
import CommandPalette from '@/components/CommandPalette.vue'
import InlineError from '@/components/InlineError.vue'
import PencilFilter from '@/components/PencilFilter.vue'
import { sayEditComing } from '@/composables/editComing'
import { onPaletteKey, paletteOpen } from '@/composables/shortcuts'
import { useTheme } from '@/composables/theme'
import { buildCommands } from '@/lib/commands'
import * as copy from '@/lib/copy'
import { serverSays } from '@/lib/failures'
import { useRollsStore } from '@/stores/rolls'
import { useSessionStore } from '@/stores/session'
import { useSheetStore } from '@/stores/sheet'

const route = useRoute()
const router = useRouter()
const rolls = useRollsStore()
const session = useSessionStore()
const sheet = useSheetStore()
const { other, toggle } = useTheme()

/**
 * False until the first address is settled, which waits for the server to say whether this
 * browser is logged in. Until then the app draws neither the shell nor the login screen.
 */
const started = ref(false)
void router.isReady().then(() => (started.value = true))
const onLogin = computed(() => route.name === 'login')
/** True while the shell and its roll list are on screen. */
const inApp = computed(() => started.value && !onLogin.value)

const screen = computed(() =>
  route.name === 'sheet' ? 'sheet' : route.name === 'shot' ? 'detail' : 'other',
)
const currentRoll = computed(() =>
  typeof route.params.name === 'string' ? route.params.name : null,
)
/** True when the roll in the store is the one on screen, loaded. */
const onRoll = computed(
  () => screen.value !== 'other' && sheet.status === 'ready' && sheet.name === currentRoll.value,
)

const suggested = (suggestion: 'pick' | 'reject', decided: 'keep' | 'reject'): number[] =>
  sheet.order
    .filter((shot) => shot.analysis?.suggestion === suggestion && shot.decision !== decided)
    .map((shot) => shot.id)
const picksToKeep = computed(() => (onRoll.value ? suggested('pick', 'keep') : []))
const rejectsToReject = computed(() => (onRoll.value ? suggested('reject', 'reject') : []))

/** Where the focused shot is among the shots the sheet shows, or -1. */
const place = computed(() =>
  onRoll.value ? sheet.order.findIndex((shot) => shot.id === sheet.focusedId) : -1,
)

const toSheet = (name: string) => router.push({ name: 'sheet', params: { name } })

/** Ends the session and shows the login screen. A logout that fails is said above the screen. */
async function logOut(): Promise<void> {
  if (await session.logOut()) await router.push({ name: 'login' })
}
const logoutFailure = computed(() =>
  session.logoutError ? copy.errors.logOut(serverSays(session.logoutError)) : null,
)

const sections = computed(() =>
  buildCommands({
    screen: screen.value,
    hasShot: onRoll.value && sheet.focused !== null,
    canNext: place.value !== -1 && place.value < sheet.order.length - 1,
    canPrevious: place.value > 0,
    reviewable: onRoll.value && sheet.reviewable,
    picksToKeep: picksToKeep.value.length,
    rejectsToReject: rejectsToReject.value.length,
    rolls: rolls.rolls,
    currentRoll: currentRoll.value,
    otherTheme: other(),
    canLogOut: session.canLogOut,
    actions: {
      keep: () => void sheet.decide('keep'),
      reject: () => void sheet.decide('reject'),
      edit: sayEditComing,
      open: () => {
        if (sheet.name !== null && sheet.focusedId !== null) {
          void router.push({ name: 'shot', params: { name: sheet.name, id: sheet.focusedId } })
        }
      },
      next: () => sheet.move(1),
      previous: () => sheet.move(-1),
      back: () => {
        if (currentRoll.value !== null) void toSheet(currentRoll.value)
      },
      undo: () => void sheet.undo(),
      keepPicks: () => void sheet.decide('keep', picksToKeep.value),
      rejectSuggested: () => void sheet.decide('reject', rejectsToReject.value),
      approve: async () => {
        if (screen.value === 'detail' && currentRoll.value !== null)
          await toSheet(currentRoll.value)
        sheet.beginApprove()
      },
      goTo: (name) => void toSheet(name),
      switchTheme: toggle,
      logOut: () => void logOut(),
    },
  }),
)

/**
 * After the palette closes, focus goes back to the shot that had it, unless a command moved it.
 * The dialog is still on the page when it says it is closing, so this waits for it to go.
 */
function restoreFocus(): void {
  setTimeout(() => {
    const active = document.activeElement
    if (active instanceof HTMLElement && active !== document.body) return
    document.querySelector<HTMLElement>('[data-shot-id][tabindex="0"], [data-focus-home]')?.focus()
  }, 0)
}

/** The server changes rolls by itself: an analysis ends, an upload ends. Look again on return. */
function onVisible(): void {
  if (document.visibilityState === 'visible' && inApp.value) void rolls.load()
}

// The rolls are read when the app shows: at the start, and again after each login. The palette
// starts closed on either side: its shortcut does nothing visible on the login screen, and a
// press there must not open it once the reader is in.
watch(
  inApp,
  (shown) => {
    paletteOpen.value = false
    if (shown) void rolls.load()
  },
  { immediate: true },
)

onMounted(() => {
  window.addEventListener('keydown', onPaletteKey)
  document.addEventListener('visibilitychange', onVisible)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onPaletteKey)
  document.removeEventListener('visibilitychange', onVisible)
})
</script>

<template>
  <PencilFilter />
  <p v-if="!started" class="caption text-ink-secondary p-3" role="status">
    {{ copy.app.loading }}
  </p>
  <RouterView v-else-if="onLogin" />
  <template v-else>
    <AppShell
      :rolls="rolls.rolls"
      :current="currentRoll"
      :status="rolls.status"
      @commands="paletteOpen = true"
    >
      <div v-if="logoutFailure" class="flex-none p-3 pb-0">
        <InlineError id="logout-message" :copy="logoutFailure">
          <AppButton @click="logOut()">{{ copy.errors.retryLogOut }}</AppButton>
        </InlineError>
      </div>
      <RouterView />
    </AppShell>
    <CommandPalette v-model:open="paletteOpen" :sections="sections" @closed="restoreFocus" />
  </template>
</template>
