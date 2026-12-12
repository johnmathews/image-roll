<script setup lang="ts">
/**
 * The whole app: the shell, the screen the address names, the command palette, and the one SVG
 * filter every pencil mark shares.
 */
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'

import AppShell from '@/components/AppShell.vue'
import CommandPalette from '@/components/CommandPalette.vue'
import PencilFilter from '@/components/PencilFilter.vue'
import { isPaletteKey, paletteOpen } from '@/composables/shortcuts'
import { useTheme } from '@/composables/theme'
import { buildCommands } from '@/lib/commands'
import { useRollsStore } from '@/stores/rolls'
import { useSheetStore } from '@/stores/sheet'

const route = useRoute()
const router = useRouter()
const rolls = useRollsStore()
const sheet = useSheetStore()
const { other, toggle } = useTheme()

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

const toSheet = (name: string) => router.push({ name: 'sheet', params: { name } })

const sections = computed(() =>
  buildCommands({
    screen: screen.value,
    hasShot: onRoll.value && sheet.focused !== null,
    reviewable: onRoll.value && sheet.reviewable,
    picksToKeep: picksToKeep.value.length,
    rejectsToReject: rejectsToReject.value.length,
    rolls: rolls.rolls,
    currentRoll: currentRoll.value,
    otherTheme: other(),
    actions: {
      keep: () => void sheet.decide('keep'),
      reject: () => void sheet.decide('reject'),
      open: () => {
        if (sheet.name !== null && sheet.focusedId !== null) {
          void router.push({ name: 'shot', params: { name: sheet.name, id: sheet.focusedId } })
        }
      },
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

function onKeydown(event: KeyboardEvent): void {
  if (!isPaletteKey(event)) return
  event.preventDefault()
  paletteOpen.value = !paletteOpen.value
}

/** The server changes rolls by itself: an analysis ends, an upload ends. Look again on return. */
function onVisible(): void {
  if (document.visibilityState === 'visible') void rolls.load()
}

onMounted(() => {
  void rolls.load()
  window.addEventListener('keydown', onKeydown)
  document.addEventListener('visibilitychange', onVisible)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  document.removeEventListener('visibilitychange', onVisible)
})
</script>

<template>
  <PencilFilter />
  <AppShell
    :rolls="rolls.rolls"
    :current="currentRoll"
    :status="rolls.status"
    @commands="paletteOpen = true"
  >
    <RouterView />
  </AppShell>
  <CommandPalette v-model:open="paletteOpen" :sections="sections" @closed="restoreFocus" />
</template>
