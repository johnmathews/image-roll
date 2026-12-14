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
import CardProgress from '@/components/CardProgress.vue'
import CommandPalette from '@/components/CommandPalette.vue'
import InlineError from '@/components/InlineError.vue'
import PencilFilter from '@/components/PencilFilter.vue'
import { sayEditComing } from '@/composables/editComing'
import { onPaletteKey, paletteOpen } from '@/composables/shortcuts'
import { useTheme } from '@/composables/theme'
import { buildCommands } from '@/lib/commands'
import * as copy from '@/lib/copy'
import { serverSays } from '@/lib/failures'
import { useProgressStore } from '@/stores/progress'
import { useRollsStore } from '@/stores/rolls'
import { useSessionStore } from '@/stores/session'
import { useSheetStore } from '@/stores/sheet'

const route = useRoute()
const router = useRouter()
const rolls = useRollsStore()
const session = useSessionStore()
const sheet = useSheetStore()
const progress = useProgressStore()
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

/** The suggested picks not marked keep yet. A suggested skip needs no command: it is not marked keep. */
const picksToKeep = computed(() =>
  onRoll.value
    ? sheet.order
        .filter((shot) => shot.analysis?.suggestion === 'pick' && shot.decision !== 'keep')
        .map((shot) => shot.id)
    : [],
)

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
    focusedKept: onRoll.value && sheet.focused?.decision === 'keep',
    canNext: place.value !== -1 && place.value < sheet.order.length - 1,
    canPrevious: place.value > 0,
    reviewable: onRoll.value && sheet.reviewable,
    picksToKeep: picksToKeep.value.length,
    rolls: rolls.rolls,
    currentRoll: currentRoll.value,
    otherTheme: other(),
    canLogOut: session.canLogOut,
    large: onRoll.value && sheet.large,
    actions: {
      // As P and U: decide, then focus the next shot (mockup 261213-keyboard-review-flow).
      keep: () => sheet.decideAndMove('keep'),
      clear: () => sheet.decideAndMove('undecided'),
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
      approve: async () => {
        // Approve roll's buttons are on the sheet, under the large view.
        sheet.closeLarge()
        if (screen.value === 'detail' && currentRoll.value !== null)
          await toSheet(currentRoll.value)
        sheet.beginApprove()
      },
      goTo: (name) => void toSheet(name),
      switchTheme: toggle,
      logOut: () => void logOut(),
      viewLarge: () => sheet.openLarge(),
      leaveLarge: () => sheet.closeLarge(),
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
  if (document.visibilityState === 'visible' && inApp.value) {
    void rolls.load()
    void progress.poll()
  }
}

/** The ready roll's shots, from the roll list. */
const readyShots = computed(() => {
  const view = progress.view
  if (view?.state !== 'ready') return null
  return rolls.rolls.find((roll) => roll.name === view.roll)?.counts.shots ?? null
})

/** "Open roll" opens the roll's contact sheet, and the band goes. */
function openCardRoll(roll: string, runId: string): void {
  progress.dismiss(runId)
  void toSheet(roll)
}

/**
 * A card copy changes the roll list: its roll appears once it is saved, and its state changes
 * when its analysis ends. Read the list again at each of those moments.
 */
const rollMoments = computed(() =>
  progress.runs
    .filter((run) => run.roll !== null && (run.phase === 'finished' || run.phase === 'failed'))
    .map((run) => `${run.run_id}:${run.phase}`)
    .join(' '),
)
watch(rollMoments, (now, before) => {
  if (inApp.value && now !== before && now !== '') void rolls.load()
})

// The rolls are read when the app shows: at the start, and again after each login. The palette
// starts closed on either side: its shortcut does nothing visible on the login screen, and a
// press there must not open it once the reader is in.
watch(
  inApp,
  (shown) => {
    paletteOpen.value = false
    if (shown) {
      void rolls.load()
      progress.start()
    } else progress.stop()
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
  progress.stop()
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
      :analysing="progress.analysing"
      @commands="paletteOpen = true"
    >
      <CardProgress
        :view="progress.view"
        :seconds-left="progress.secondsLeft"
        :stalled-minutes="progress.stalledMinutes"
        :shots="readyShots"
        @open="openCardRoll"
        @dismiss="progress.dismiss"
      />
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
