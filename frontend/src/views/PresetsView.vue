<script setup lang="ts">
/**
 * The Presets page (components/PresetsScreen/README.md, mockup 261223-preset-comparison, C):
 * how well image-roll copies each Lightroom preset, by the last preset check. A row of presets
 * with their verdicts, the photos of the one on screen, and one photo compared in one place.
 *
 * The page reads results and starts nothing: `image-roll presets check` runs on the server
 * (docs/presets.md §7).
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useTemplateRef } from 'vue'
import { useRouter } from 'vue-router'

import AppButton from '@/components/AppButton.vue'
import ComparisonView from '@/components/ComparisonView.vue'
import FactList from '@/components/FactList.vue'
import InlineError from '@/components/InlineError.vue'
import PresetFacts from '@/components/PresetFacts.vue'
import PresetPicker from '@/components/PresetPicker.vue'
import ScoreNotes from '@/components/ScoreNotes.vue'
import ShortcutBar, { type KeyHint } from '@/components/ShortcutBar.vue'
import VerdictTag from '@/components/VerdictTag.vue'
import { paletteKeycap, useShortcuts } from '@/composables/shortcuts'
import * as copy from '@/lib/copy'
import { serverSays } from '@/lib/failures'
import { localClock, localDay } from '@/lib/format'
import { CAPS } from '@/lib/keymap'
import { presetCounts, proportions } from '@/lib/presets'
import { backToWork } from '@/router'
import { usePresetsStore } from '@/stores/presets'

const store = usePresetsStore()
const router = useRouter()
const P = copy.presets

const running = computed(() => store.check?.running != null)
const empty = computed(() => store.check !== null && store.check.presets.length === 0)

const failure = computed(() =>
  store.error === null
    ? null
    : copy.errors.presets(serverSays(store.error), store.check !== null && !empty.value),
)
const stopped = computed(() => {
  const why = store.check?.stopped
  return why ? copy.errors.presetsStopped([why.message, why.hint].filter(Boolean).join(' ')) : null
})

const said = computed(() => {
  if (store.found !== null) return P.found[store.found]
  return running.value && store.error === null ? P.running : ''
})

const counts = computed(() => {
  if (store.check === null || empty.value) return []
  const { presets, pass, fail, unfinished } = presetCounts(store.check)
  return [
    { id: 'presets', n: presets, word: P.counts.presets(presets) },
    { id: 'pass', n: pass, word: P.counts.pass(pass) },
    { id: 'fail', n: fail, word: P.counts.fail(fail) },
    { id: 'unfinished', n: unfinished, word: P.counts.unfinished },
  ]
})

const checked = computed(() => {
  const at = store.check?.finished_at
  return at ? P.checked(copy.account.when(localDay(at), localClock(at))) : null
})

const presetName = computed(() => store.preset?.name ?? P.noPreset)
const none = computed(() => {
  const state = store.photo?.state ?? store.preset?.state ?? 'waiting'
  if (state === 'passes' || state === 'fails') return ''
  return state === 'waiting' && running.value ? P.view.none.rendering : P.view.none[state]
})

const ratio = computed(() =>
  store.check === null ? null : proportions(store.check, store.photo?.name),
)

/**
 * On a phone the photo comes before the picker. The order on the page is the order of the
 * keyboard and of a screen reader, so the picker moves on the page, not in the styles alone.
 */
const PHONE = '(max-width: 639px)'
const phone = ref(false)
let query: MediaQueryList | null = null
const readWidth = (): void => {
  phone.value = query?.matches ?? false
}

const title = useTemplateRef<HTMLElement>('title')
const head = useTemplateRef<HTMLElement>('head')

/** By key the title takes focus, so a screen reader says which photo came. */
async function byKey(event: KeyboardEvent, go: () => void): Promise<void> {
  if (event.shiftKey) return
  event.preventDefault()
  const before = store.place
  go()
  if (store.place === before) return
  await nextTick()
  title.value?.focus({ preventScroll: true })
}
const photoBy = (by: number) => (event: KeyboardEvent) =>
  void byKey(event, () => store.toPhoto(store.place.photo + by))
const presetBy = (by: number) => (event: KeyboardEvent) =>
  void byKey(event, () => store.toPreset(store.place.preset + by))

useShortcuts({
  // As on the Profile and Settings pages.
  Escape: (event) => {
    event.preventDefault()
    void router.push(backToWork())
  },
  l: photoBy(1),
  ArrowRight: photoBy(1),
  h: photoBy(-1),
  ArrowLeft: photoBy(-1),
  j: presetBy(1),
  ArrowDown: presetBy(1),
  k: presetBy(-1),
  ArrowUp: presetBy(-1),
})

const photos = computed(() => store.preset?.photos.length ?? 0)
const nav = useTemplateRef<HTMLElement>('nav')

/** The phone's buttons. At the last photo the one that turned off hands focus to the other. */
async function step(by: 1 | -1): Promise<void> {
  store.toPhoto(store.place.photo + by)
  await nextTick()
  const active = document.activeElement
  if (active instanceof HTMLButtonElement && active.disabled) {
    nav.value?.querySelector<HTMLElement>('button:not(:disabled)')?.focus({ preventScroll: true })
  }
}

const hints = computed<KeyHint[]>(() => {
  const app = [
    { keys: [CAPS.esc], does: copy.keys.back },
    { keys: [paletteKeycap()], does: copy.keys.commands },
  ]
  if (store.preset === null) return app
  const presets = { keys: [CAPS.j, CAPS.k], does: P.keys.preset }
  if (store.photo === null) return [presets, ...app]
  return [
    { keys: [CAPS.l, CAPS.h], does: P.keys.photo },
    presets,
    { keys: [CAPS.f], does: P.keys.flip },
    { keys: [CAPS.s], does: P.view.split },
    { keys: [CAPS.d], does: P.view.map },
    { keys: [CAPS.w], does: P.view.spot },
    { keys: [CAPS.plus, CAPS.minus, CAPS.zero], does: P.keys.zoom },
    { keys: [CAPS.shiftLeft, CAPS.shiftRight], does: P.keys.pan },
    ...app,
  ]
})

/** Back on the page: a check may have run since. */
const onVisible = (): void => {
  if (document.visibilityState === 'visible') void store.load()
}

onMounted(() => {
  head.value?.focus()
  store.start()
  document.addEventListener('visibilitychange', onVisible)
  // jsdom has no matchMedia.
  if (typeof window.matchMedia === 'function') {
    query = window.matchMedia(PHONE)
    readWidth()
    query.addEventListener('change', readWidth)
  }
})
onBeforeUnmount(() => {
  store.stop()
  document.removeEventListener('visibilitychange', onVisible)
  query?.removeEventListener('change', readWidth)
})
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col" data-part="presets">
    <div class="min-h-0 flex-1 overflow-y-auto">
      <header
        class="border-line flex flex-wrap items-center gap-x-3 gap-y-2 border-b p-3 sm:gap-x-5 sm:px-5"
      >
        <div class="mr-auto grid min-w-0">
          <span class="caption text-ink-secondary">{{ P.title }}</span>
          <h1
            id="presets-title"
            ref="head"
            class="title-1 outline-none wrap-anywhere"
            tabindex="-1"
            data-focus-home
          >
            {{ store.check?.folder ?? P.title }}
          </h1>
          <span v-if="checked" class="caption text-ink-secondary" data-part="checked">{{
            checked
          }}</span>
        </div>
        <ul
          v-if="counts.length > 0"
          class="caption text-ink-secondary order-3 flex w-full flex-wrap gap-x-3 gap-y-0.5 sm:order-none sm:w-auto sm:gap-x-4"
          data-part="counts"
        >
          <li
            v-for="each in counts"
            :key="each.id"
            class="inline-flex items-center gap-1 whitespace-nowrap"
            :data-count="each.id"
          >
            <b class="title-3 text-ink">{{ each.n }}</b>{{ each.word }}
          </li>
        </ul>
        <AppButton id="presets-look" reach :busy="store.checking" @click="store.look()">
          {{ store.checking ? P.looking : P.look }}
        </AppButton>
      </header>

      <!-- Always on the page, so a screen reader hears what appears in it. -->
      <p class="caption" :class="{ 'px-3 pt-2 sm:px-5': said }" role="status" data-part="said">
        {{ said }}
      </p>
      <div v-if="failure" class="p-3 pb-0 sm:px-5">
        <InlineError id="presets-failure" :copy="failure">
          <AppButton @click="store.load()">{{ P.retry }}</AppButton>
        </InlineError>
      </div>
      <div v-if="stopped && !failure" class="p-3 pb-0 sm:px-5">
        <InlineError id="presets-stopped" :copy="stopped" />
      </div>

      <p v-if="store.check === null && !failure" class="caption text-ink-secondary p-3 sm:p-5">
        {{ P.loading }}
      </p>

      <template v-else-if="empty && !running">
        <div class="p-3 sm:p-5">
          <section
            class="bg-panel border-line grid max-w-[60ch] gap-1 rounded-lg border px-4 pt-3 pb-4"
            data-part="no-results"
          >
            <h2 class="label">{{ P.empty.heading }}</h2>
            <FactList :items="P.empty.items" :closing="P.empty.closing" />
          </section>
        </div>
        <div
          class="border-line grid gap-x-8 gap-y-5 border-t px-3 py-4 sm:grid-cols-2 sm:gap-y-3 sm:px-5"
        >
          <ScoreNotes about="means" />
          <ScoreNotes about="left-out" />
        </div>
      </template>

      <div v-else-if="store.check && store.preset" class="grid gap-3 p-3 sm:px-5 sm:pt-4 sm:pb-6">
        <PresetPicker
          v-if="!phone"
          :presets="store.check.presets"
          :place="store.place"
          :running="running"
          @preset="store.toPreset"
          @photo="store.toPhoto"
        />
        <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h2
            ref="title"
            class="title-1 outline-none wrap-anywhere"
            tabindex="-1"
            data-part="photo-title"
          >
            {{ presetName }}
            <span v-if="store.photo" class="text-ink-secondary ml-3 font-normal">{{
              store.photo.name
            }}</span>
          </h2>
          <!-- As large as the largest verdict, so a long name wraps the same with every one and
               "Next photo" keeps its place. -->
          <span class="flex max-sm:min-h-4.5 max-sm:min-w-22 max-sm:items-center">
            <VerdictTag :state="store.photo?.state ?? store.preset.state" :running="running" />
          </span>
        </div>
        <div
          class="grid items-start gap-3 min-[1200px]:grid-cols-[minmax(0,1fr)_280px] min-[1200px]:gap-6"
        >
          <ComparisonView
            :result="store.photo?.result ?? null"
            :name="store.photo ? `${store.photo.name}, ${presetName}` : presetName"
            :none="none"
            :ratio="ratio"
            @reload="store.load()"
          >
            <div
              v-if="phone && photos > 1"
              ref="nav"
              class="mt-2 flex items-center gap-2"
              data-part="photo-nav"
            >
              <AppButton
                class="flex-1"
                size="tool"
                :disabled="store.place.photo === 0"
                @click="step(-1)"
              >
                {{ P.view.previous }}
              </AppButton>
              <span class="caption text-ink-secondary">{{
                P.view.place(store.place.photo + 1, photos)
              }}</span>
              <AppButton
                class="flex-1"
                size="tool"
                :disabled="store.place.photo === photos - 1"
                @click="step(1)"
              >
                {{ P.view.next }}
              </AppButton>
            </div>
          </ComparisonView>
          <PresetPicker
            v-if="phone"
            :presets="store.check.presets"
            :place="store.place"
            :running="running"
            @preset="store.toPreset"
            @photo="store.toPhoto"
          />
          <div
            class="border-line grid gap-x-6 gap-y-4 border-t pt-3 sm:grid-cols-2 lg:grid-cols-3 min-[1200px]:grid-cols-1 min-[1200px]:border-t-0 min-[1200px]:pt-0"
            data-part="preset-facts"
          >
            <PresetFacts :check="store.check" :preset="store.preset" :photo="store.photo" />
            <ScoreNotes about="left-out" />
            <ScoreNotes class="lg:hidden" about="means" />
          </div>
        </div>
      </div>
    </div>
    <ShortcutBar class="hidden sm:flex" :hints="hints" />
  </div>
</template>
