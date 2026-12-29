<script setup lang="ts">
/**
 * The whole app: the shell, the screen the address names, the command palette, the search
 * panel, the shortcut sheet, the app's own keys, and the one SVG filter every pencil mark shares. The login screen
 * stands alone: no shell, no palette and no sheet (components/LoginScreen/README.md). The Edit view
 * has no shell either, and keeps the rest.
 *
 * The app's keys (`?`, `/`, G then R, C, S or P, ⇧A, ⇧J, ⇧K, ⇧T) work on every screen of the shell
 * and are heard before the screen's own (docs/frontend.md §5).
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'

import { api } from '@/api/client'
import AppButton from '@/components/AppButton.vue'
import AppShell from '@/components/AppShell.vue'
import CardProgress from '@/components/CardProgress.vue'
import CommandPalette from '@/components/CommandPalette.vue'
import InlineError from '@/components/InlineError.vue'
import PencilFilter from '@/components/PencilFilter.vue'
import SearchPanel from '@/components/SearchPanel.vue'
import ShortcutSheet from '@/components/ShortcutSheet.vue'
import SlidersToast from '@/components/SlidersToast.vue'
import { useCloseQuestion } from '@/composables/closeQuestion'
import { editCommands, useOpenEdit, useQuickEdits } from '@/composables/openEdit'
import {
  approveByKey,
  onPaletteKey,
  paletteKeycap,
  paletteOpen,
  searchOpen,
  sheetOpen,
  useAppShortcuts,
} from '@/composables/shortcuts'
import { useSheetLayout } from '@/composables/sheetLayout'
import { useTheme } from '@/composables/theme'
import { buildCommands } from '@/lib/commands'
import * as copy from '@/lib/copy'
import { type ShortcutId, goPlaces, shortcutGroups } from '@/lib/keymap'
import { serverSays } from '@/lib/failures'
import { starsOf } from '@/lib/shot'
import { lastRoll, logOut as endSession, typingKept } from '@/router'
import { backToSheet } from '@/router/backToSheet'
import { usePreferencesStore } from '@/stores/preferences'
import { useProgressStore } from '@/stores/progress'
import { useRollsStore } from '@/stores/rolls'
import { useSessionStore } from '@/stores/session'
import { useSheetStore } from '@/stores/sheet'
import { hasSuggestions, useTuningStore } from '@/stores/tuning'

const route = useRoute()
const router = useRouter()
const rolls = useRollsStore()
const session = useSessionStore()
const sheet = useSheetStore()
const progress = useProgressStore()
const preferences = usePreferencesStore()
const { other, toggle } = useTheme()
const tuning = useTuningStore()
const layout = useSheetLayout()

/**
 * False until the first address is settled, which waits for the server to say whether this
 * browser is logged in. Until then the app draws neither the shell nor the login screen.
 */
const started = ref(false)
void router.isReady().then(() => (started.value = true))
const onLogin = computed(() => route.name === 'login')
/** The Edit view has the whole window, without the shell (components/EditView/README.md). */
const onEdit = computed(() => route.name === 'edit')
/** True while the shell and its roll list are on screen. */
const inApp = computed(() => started.value && !onLogin.value)

const screen = computed(() =>
  route.name === 'sheet' ? 'sheet' : route.name === 'shot' ? 'detail' : 'other',
)
const currentRoll = computed(() =>
  typeof route.params.name === 'string' ? route.params.name : null,
)
/** The page on screen that is no roll, if any: the shell marks its row. */
const page = computed(() => {
  // The view that defines a preset is part of the Presets page.
  if (route.name === 'define') return 'presets'
  return route.name === 'presets' || route.name === 'profile' || route.name === 'settings'
    ? route.name
    : null
})
/** The screens with no shortcut bar, where the toast about unsaved sliders hangs from the foot. */
const barless = computed(() => ['home', 'rolls', 'missing'].includes(String(route.name)))
/** True when the roll in the store is the one on screen, loaded. */
const onRoll = computed(
  () => screen.value !== 'other' && sheet.status === 'ready' && sheet.name === currentRoll.value,
)

/** The photos the app suggests that are not kept yet, whatever the sheet shows. A suggested skip needs no command. */
const suggestedToKeep = computed(() =>
  onRoll.value
    ? sheet.all
        .filter((shot) => shot.analysis?.suggestion === 'pick' && shot.decision !== 'keep')
        .map((shot) => shot.id)
    : [],
)

/** How the sheet shows, for the palette (docs/frontend.md §5.2): only on the sheet itself. */
const sheetShows = computed(() =>
  onRoll.value && screen.value === 'sheet' && !sheet.large
    ? {
        keptOnly: sheet.approval.step === 'idle' ? sheet.keptOnly : null,
        rows: sheet.keptOnly || !layout.wide.value ? null : layout.rows.value,
        canGrow: layout.canGrow.value,
        canShrink: layout.canShrink.value,
        suggestions: hasSuggestions(sheet.roll) ? tuning.open : null,
      }
    : null,
)

/** Where the focused shot is among the shots the sheet shows, or -1. */
const place = computed(() =>
  onRoll.value ? sheet.order.findIndex((shot) => shot.id === sheet.focusedId) : -1,
)

const toSheet = (name: string) => router.push({ name: 'sheet', params: { name } })

/**
 * A phone has no keys, so nothing offers the shortcut sheet there. A narrow window with a fine
 * pointer (a narrowed desktop browser) still has its keyboard.
 */
const PHONE = '(max-width: 639px) and (pointer: coarse)'
const phone = ref(false)
let phoneQuery: MediaQueryList | null = null
const readPhone = (): void => {
  phone.value = phoneQuery?.matches ?? false
}

/**
 * Approve roll's first press. Its buttons are on the contact sheet, so the large view closes and
 * the shot view gives way to the sheet. From ⇧A focus goes to the confirm button, from the
 * palette to Cancel (brand-design.md §10, call 71).
 */
async function beginApprove(byKey: boolean): Promise<void> {
  if (!onRoll.value) return
  // A roll past review says so, as P does.
  if (!sheet.reviewable) return sheet.sayReadOnly()
  if (sheet.approval.step !== 'idle') return
  // A change that wasn't saved keeps Approve roll off: the toast says so where the reader is.
  if (sheet.blocked > 0) return sheet.beginApprove()
  approveByKey.value = byKey
  sheet.closeLarge()
  if (screen.value === 'detail' && currentRoll.value !== null) await toSheet(currentRoll.value)
  sheet.beginApprove()
}

/** ⇧J and ⇧K: the next or the previous roll in the roll list's order. */
function stepRoll(by: 1 | -1): void {
  const list = rolls.rolls
  const at = list.findIndex((each) => each.name === currentRoll.value)
  // With no roll on screen ⇧J opens the first roll and ⇧K the last.
  const target = at === -1 ? (by === 1 ? list[0] : list.at(-1)) : list[at + by]
  if (target) void toSheet(target.name)
}

const toRollList = (): void => void router.push({ name: 'rolls' })
const toPresets = (): void => void router.push({ name: 'presets' })
const toProfile = (): void => void router.push({ name: 'profile' })
const toSettings = (): void => void router.push({ name: 'settings' })

/** Where each G sequence of the keyboard map goes. G then C goes to the roll last open in this tab. */
const GO: Partial<Record<ShortcutId, () => void>> = {
  rollList: toRollList,
  lastSheet: () =>
    void (lastRoll.value !== null ? toSheet(lastRoll.value) : router.push({ name: 'home' })),
  settings: toSettings,
  profile: toProfile,
}
/** A key that would leave the page does nothing while the page keeps typing (`typingKept`). */
const unlessTyping = (go: () => void) => (): void => {
  if (!typingKept.value) go()
}
const places = Object.fromEntries(
  goPlaces().flatMap((place) => {
    const go = GO[place.id]
    return go ? [[place.key.k.toLowerCase(), unlessTyping(go)] as const] : []
  }),
)

const paletteKey = paletteKeycap()
const sheetGroups = computed(() =>
  shortcutGroups({ paletteKey, otherTheme: other(), canLogOut: session.canLogOut }),
)

/**
 * Whether the server has the documentation server's settings, and where its links go: what the
 * search panel needs before it offers docs (docs/frontend.md §14). Read when the app shows, and
 * again when the panel opens after a read that failed. Null until known.
 */
const docsFact = ref<{ set: boolean; linkBase: string | null } | null>(null)
let readingDocsFact = false
async function readDocsFact(): Promise<void> {
  if (readingDocsFact || docsFact.value !== null) return
  readingDocsFact = true
  try {
    const { docs_server } = await api.getSettings()
    docsFact.value = { set: docs_server.set, linkBase: docs_server.link_base }
  } catch {
    // Left unknown: the panel searches shots alone until a read works.
  } finally {
    readingDocsFact = false
  }
}
watch(searchOpen, (open) => {
  if (open) void readDocsFact()
})

/** On a roll's sheet or shot view the search starts in that roll; elsewhere in every roll. */
const searchRoll = computed(() => (screen.value === 'other' ? null : currentRoll.value))

/** A shot found: the large view closes, and the shot view opens on the shot's own roll. */
function openFound(found: { roll: string; id: number }): void {
  sheet.closeLarge()
  void router.push({ name: 'shot', params: { name: found.roll, id: found.id } })
}

/** The panel closed: focus goes back to the shot, unless a found shot was opened. */
function searchClosed(openedShot: boolean): void {
  if (!openedShot) restoreFocus()
}

/**
 * What G does at once, besides starting the G keys (call 88): in the large view and the shot view
 * it goes back to the contact sheet, as Esc does, and from the large view over the shot view all
 * the way. Elsewhere it does nothing more. Answers once the sheet is on screen.
 */
function backToGrid(): Promise<void> | void {
  if (sheet.large) sheet.closeLarge()
  if (screen.value === 'detail' && currentRoll.value !== null) {
    return backToSheet(router, currentRoll.value)
  }
}

const EDIT_KEYS: ReadonlySet<string> = new Set(['?', '/', 'shift+t'])
useAppShortcuts(
  {
    '?': () => (sheetOpen.value = true),
    '/': () => (searchOpen.value = true),
    'shift+a': () => void beginApprove(true),
    'shift+j': unlessTyping(() => stepRoll(1)),
    'shift+k': unlessTyping(() => stepRoll(-1)),
    'shift+t': toggle,
  },
  places,
  () => inApp.value,
  backToGrid,
  // The Edit view keeps the app's help, search and theme. Its edits belong to one photo, so no key
  // there leads to another place of the roll.
  (key) => onEdit.value && !EDIT_KEYS.has(key),
)

/** Ends the session and shows the login screen. A logout that fails is said above the screen. */
const logOut = (): Promise<void> => endSession(router)
const logoutFailure = computed(() =>
  session.logoutError ? copy.errors.logOut(serverSays(session.logoutError)) : null,
)

const { canEdit, openEdit } = useOpenEdit(router)
const { turnPhoto, autoExposure } = useQuickEdits()
useCloseQuestion()

const sections = computed(() =>
  buildCommands({
    screen: screen.value,
    hasShot: onRoll.value && sheet.focused !== null,
    focusedKept: onRoll.value && sheet.focused?.decision === 'keep',
    focusedRating: onRoll.value && sheet.focused ? starsOf(sheet.focused) : null,
    canNext: place.value !== -1 && place.value < sheet.order.length - 1,
    canPrevious: place.value > 0,
    reviewable: onRoll.value && sheet.reviewable,
    canRedo: onRoll.value && sheet.canRedo,
    canEdit: onRoll.value && canEdit.value,
    editing: onEdit.value ? editCommands.value : null,
    suggestedToKeep: suggestedToKeep.value.length,
    layout: sheetShows.value,
    rolls: rolls.rolls,
    currentRoll: currentRoll.value,
    otherTheme: other(),
    canLogOut: session.canLogOut,
    large: onRoll.value && sheet.large,
    keyboard: !phone.value,
    // From the view that defines a preset, "Open presets" leads back.
    page: route.name === 'define' ? null : page.value,
    actions: {
      // As P and U: decide, then focus the next shot (mockup 261213-keyboard-review-flow).
      keep: () => sheet.decideAndMove('keep'),
      clear: () => sheet.decideAndMove('undecided'),
      // As 1 to 5 and 0: rate, then focus the next shot (mockup 261216-star-ratings).
      rate: (stars) => sheet.rateAndMove(stars),
      edit: openEdit,
      turn: turnPhoto,
      autoExposure,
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
      redo: () => void sheet.redo(),
      keepSuggested: () => void sheet.decide('keep', suggestedToKeep.value),
      toggleKeptOnly: () => sheet.toggleKeptOnly(),
      toggleRows: layout.toggleRows,
      growPhotos: layout.grow,
      shrinkPhotos: layout.shrink,
      toggleSuggestions: () => tuning.toggle(),
      approve: () => void beginApprove(false),
      goTo: (name) => void toSheet(name),
      switchTheme: toggle,
      logOut: () => void logOut(),
      viewLarge: () => sheet.openLarge(),
      leaveLarge: () => sheet.closeLarge(),
      rollList: toRollList,
      shortcuts: () => (sheetOpen.value = true),
      openPresets: toPresets,
      openProfile: toProfile,
      openSettings: toSettings,
    },
  }),
)

/**
 * After the palette closes, focus goes back to the shot that had it, or to the large view when
 * that is open, unless a command moved it.
 * The dialog is still on the page when it says it is closing, so this waits for it to go.
 */
function restoreFocus(): void {
  setTimeout(() => {
    // The palette's "Keyboard shortcuts" opened the sheet, which holds focus now.
    if (sheetOpen.value) return
    const active = document.activeElement
    if (active instanceof HTMLElement && active !== document.body) return
    // The large view covers the shot, so it takes the focus itself.
    const home = sheet.large
      ? '[data-part="large-view"]'
      : '[data-shot-id][tabindex="0"], [data-focus-home]'
    document.querySelector<HTMLElement>(home)?.focus()
  }, 0)
}

/** What had focus when the shortcut sheet opened. */
let beforeSheet: Element | null = null
watch(sheetOpen, (open) => {
  if (open) beforeSheet = document.activeElement
})

/** The sheet closed: focus goes back to what had it, or to the focused shot when that is gone. */
function sheetClosed(): void {
  const target = beforeSheet
  beforeSheet = null
  // ⌘K closed the sheet to open the palette, which takes focus itself.
  if (paletteOpen.value) return
  const back =
    target instanceof HTMLElement &&
    target !== document.body &&
    target.isConnected &&
    // The palette is gone once it closes; the large view is still open behind the sheet.
    target.closest('[data-part="palette"]') === null
  if (back) target.focus()
  else restoreFocus()
}

/** The server changes rolls by itself: an analysis ends, an upload ends. Look again on return. */
function onVisible(): void {
  if (document.visibilityState === 'hidden') sheet.sendMarksNow()
  else if (inApp.value) {
    void rolls.load()
    void progress.poll()
  }
}
/** The page may never come back, so the marks that wait go now (docs/frontend.md §6.4). */
const onLeave = (): void => sheet.sendMarksNow()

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

// The rolls and the reviewer's preferences are read when the app shows: at the start, and again
// after each login, which may be another account's. The palette starts closed on either side:
// its shortcut does nothing visible on the login screen, and a press there must not open it once
// the reader is in.
watch(
  inApp,
  (shown) => {
    paletteOpen.value = false
    sheetOpen.value = false
    searchOpen.value = false
    if (shown) {
      void rolls.load()
      void readDocsFact()
      void preferences.load()
      progress.start()
    } else {
      progress.stop()
      preferences.reset()
    }
  },
  { immediate: true },
)

onMounted(() => {
  window.addEventListener('keydown', onPaletteKey)
  document.addEventListener('visibilitychange', onVisible)
  window.addEventListener('pagehide', onLeave)
  // jsdom has no matchMedia: a window that cannot say is taken as one with keys.
  if (typeof window.matchMedia === 'function') {
    phoneQuery = window.matchMedia(PHONE)
    readPhone()
    phoneQuery.addEventListener('change', readPhone)
  }
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onPaletteKey)
  document.removeEventListener('visibilitychange', onVisible)
  window.removeEventListener('pagehide', onLeave)
  phoneQuery?.removeEventListener('change', readPhone)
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
    <RouterView v-if="onEdit" :key="route.path" />
    <AppShell
      v-else
      :rolls="rolls.rolls"
      :current="currentRoll"
      :status="rolls.status"
      :analysing="progress.analysing"
      :page="page"
      :can-log-out="session.canLogOut"
      @commands="paletteOpen = true"
      @search="searchOpen = true"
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
      <SlidersToast v-if="barless" />
    </AppShell>
    <CommandPalette v-model:open="paletteOpen" :sections="sections" @closed="restoreFocus" />
    <SearchPanel
      v-model:open="searchOpen"
      :roll="searchRoll"
      :docs="docsFact"
      @open-shot="openFound"
      @closed="searchClosed"
    />
    <ShortcutSheet
      v-model:open="sheetOpen"
      :groups="sheetGroups"
      :palette-key="paletteKey"
      @closed="sheetClosed"
    />
  </template>
</template>
