<script setup lang="ts">
/**
 * The Presets page (components/PresetsScreen/README.md, mockups 261223-preset-comparison, C, and
 * 261225-preset-verdict, B): how well image-roll copies each Lightroom preset, by the last
 * preset check. The presets with their verdicts, the photos of the one on screen as a row of
 * small pictures, and one photo compared in one place.
 *
 * The page reads results and starts nothing: `image-roll presets check` runs on the server
 * (docs/presets.md §7).
 */
import { computed, nextTick, onBeforeUnmount, onMounted, useTemplateRef } from 'vue'
import { useRouter } from 'vue-router'

import AdjustedFacts from '@/components/AdjustedFacts.vue'
import AppButton from '@/components/AppButton.vue'
import ComparisonView from '@/components/ComparisonView.vue'
import FactList from '@/components/FactList.vue'
import InlineError from '@/components/InlineError.vue'
import KeyCap from '@/components/KeyCap.vue'
import PresetFacts from '@/components/PresetFacts.vue'
import PresetPicker from '@/components/PresetPicker.vue'
import PresetReasons from '@/components/PresetReasons.vue'
import PresetRule from '@/components/PresetRule.vue'
import PresetVerdict from '@/components/PresetVerdict.vue'
import ScoreNotes from '@/components/ScoreNotes.vue'
import ShortcutBar, { type KeyHint } from '@/components/ShortcutBar.vue'
import SlidersToast from '@/components/SlidersToast.vue'
import ToneFilter from '@/components/ToneFilter.vue'
import VerdictTag from '@/components/VerdictTag.vue'
import { usePhone } from '@/composables/phone'
import { keysOf, usePictureTones } from '@/composables/pictureTones'
import { paletteKeycap, useShortcuts } from '@/composables/shortcuts'
import * as copy from '@/lib/copy'
import { serverSays } from '@/lib/failures'
import { localClock, localDay } from '@/lib/format'
import { CAPS } from '@/lib/keymap'
import { presetCounts, proportions } from '@/lib/presets'
import { hasEndPoints, isPlain } from '@/lib/tone'
import { backToWork } from '@/router'
import { usePictureTonesStore } from '@/stores/pictureTones'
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
const none = computed(() =>
  P.noPicture(
    (store.photo ?? store.preset)?.state ?? 'waiting',
    store.photo !== null,
    running.value,
  ),
)
const adjusted = computed(() => !isPlain(store.preset?.look))
/** A black or white point starts from each photo's own tones. Without one nothing is read. */
const tones = usePictureTonesStore()
const pointed = computed(() => {
  const look = store.preset?.look
  return look && hasEndPoints(look) ? keysOf(store.preset?.photos ?? []) : []
})
usePictureTones(() => pointed.value)
const ends = computed(() => [null, ...pointed.value.map((key) => tones.endsOf(key))])
/** Its photos that can't be read, so that no point acts on them. One still being read is not. */
const unread = computed(() => pointed.value.filter((key) => tones.of(key) === null).length)
/** Where "Define preset" leads. "No preset" has nothing to define. */
const define = computed(() =>
  store.preset === null || store.preset.name === null
    ? null
    : { name: 'define', params: { id: store.preset.id } },
)

const ratio = computed(() =>
  store.check === null ? null : proportions(store.check, store.photo?.name),
)

/**
 * On a phone the photo comes before the picker. The order on the page is the order of the
 * keyboard and of a screen reader, so the picker moves on the page, not in the styles alone.
 */
const phone = usePhone()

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
  a: () => {
    if (define.value !== null) void router.push(define.value)
  },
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
  const toDefine = define.value === null ? [] : [{ keys: [CAPS.a], does: P.keys.define }]
  if (store.photo === null) return [presets, ...toDefine, ...app]
  return [
    { keys: [CAPS.l, CAPS.h], does: P.keys.photo },
    presets,
    { keys: [CAPS.f], does: P.keys.flip },
    { keys: [CAPS.s], does: P.view.split },
    { keys: [CAPS.d], does: P.view.map },
    { keys: [CAPS.w], does: P.view.spot },
    { keys: [CAPS.plus, CAPS.minus, CAPS.zero], does: P.keys.zoom },
    { keys: [CAPS.shiftLeft, CAPS.shiftRight], does: P.keys.pan },
    ...toDefine,
    ...app,
  ]
})

/** Back on the page: a check may have run since. */
const onVisible = (): void => {
  if (document.visibilityState === 'visible') void store.load()
}

async function takeFocus(): Promise<void> {
  const back = store.fromDefine
  store.fromDefine = false
  // A phone's order of the page, with another button, is there a moment after the page itself.
  if (back) await nextTick()
  const button = back ? document.querySelector<HTMLElement>('[data-part="define"]') : null
  ;(button ?? head.value)?.focus()
}
onMounted(() => {
  void takeFocus()
  store.start()
  document.addEventListener('visibilitychange', onVisible)
})
onBeforeUnmount(() => {
  store.stop()
  document.removeEventListener('visibilitychange', onVisible)
})
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col" data-part="presets">
    <ToneFilter :look="store.preset?.look ?? null" :ends="ends" />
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
        <div class="border-line grid gap-x-8 gap-y-5 border-t px-3 py-4 sm:grid-cols-2 sm:px-5">
          <PresetRule v-if="store.check" :limits="store.check.limits" />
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
        <!-- Two verdicts: a preset that passes can have a photo that fails. On a phone each has a
             line of its own, and the words keep the room of the longest, so a long name wraps the
             same with every one and "Next photo" keeps its place. The spaces are for who hears
             the title: nothing draws them. -->
        <div class="flex min-w-0 flex-wrap items-center justify-between gap-x-5 gap-y-2">
          <h2
            ref="title"
            class="title-1 grid min-w-0 gap-1 outline-none sm:flex sm:flex-wrap sm:gap-x-5"
            tabindex="-1"
            data-part="photo-title"
          >
            <span
              class="flex min-h-5 min-w-0 flex-wrap items-center gap-x-2 gap-y-1"
              data-part="of-preset"
            >
              <span class="min-w-0 wrap-anywhere">{{ presetName }}</span>{{ ' ' }}
              <PresetVerdict
                class="max-sm:min-h-4.5 max-sm:min-w-32"
                :preset="store.preset"
                :running="running"
              /> </span
            >{{ ' ' }}
            <span
              v-if="store.photo"
              class="flex min-h-5 min-w-0 flex-wrap items-center gap-x-2 gap-y-1"
              data-part="of-photo"
            >
              <span class="text-ink-secondary min-w-0 font-normal wrap-anywhere">{{
                store.photo.name
              }}</span>{{ ' ' }}
              <span class="flex max-sm:min-h-4.5 max-sm:min-w-22 max-sm:items-center">
                <VerdictTag :state="store.photo.state" :word="P.photoWord(store.photo, running)" />
              </span>
            </span>
          </h2>
          <AppButton v-if="define && !phone" class="-my-1" :to="define" data-part="define">
            {{ P.define.open }}<KeyCap :k="CAPS.a.k" />
          </AppButton>
        </div>
        <div
          class="grid items-start gap-3 min-[1200px]:grid-cols-[minmax(0,1fr)_280px] min-[1200px]:gap-6"
        >
          <ComparisonView
            :result="store.photo?.result ?? null"
            :limits="store.check.limits"
            :name="store.photo ? `${store.photo.name}, ${presetName}` : presetName"
            :none="none"
            :ratio="ratio"
            :look="store.preset.look"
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
            <AppButton
              v-if="define && phone"
              class="mt-1 w-full"
              size="tool"
              :to="define"
              data-part="define"
            >
              {{ P.define.open }}
            </AppButton>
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
            <AdjustedFacts
              v-if="adjusted && store.preset.name !== null && store.preset.look"
              :preset="store.preset.name"
              :look="store.preset.look"
              :unread="unread"
            />
            <PresetReasons :check="store.check" :preset="store.preset" />
            <PresetFacts
              v-if="store.photo"
              :check="store.check"
              :preset="store.preset"
              :photo="store.photo"
            />
            <PresetRule :limits="store.check.limits" :preset="store.preset" />
            <ScoreNotes about="left-out" />
            <ScoreNotes class="lg:hidden" about="means" />
          </div>
        </div>
      </div>
    </div>
    <SlidersToast always />
    <ShortcutBar class="hidden sm:flex" :hints="hints" />
  </div>
</template>
