<script setup lang="ts">
/**
 * The view that defines a preset (components/DefineScreen/README.md, mockup
 * 261225-preset-sliders, B, and 261225-tone-curve, 1B): all of its photos as pairs with a panel
 * beside them, or one photo large with the panel under it. The panel has three sliders, a curve
 * and a black and a white point. They are a choice of look on top of the preset check, which never
 * reads them (ADR-0039, ADR-0041, ADR-0042).
 *
 * The address holds the preset's id and the number of the open photo, never a name. Opening a
 * photo adds a step to the browser's history and going to the next one does not, so Back closes
 * the photo. A newer check can have it at another number: the view follows its name. The Presets page shows the same preset and photo afterwards.
 */
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
  useTemplateRef,
  watch,
} from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AppButton from '@/components/AppButton.vue'
import FactList from '@/components/FactList.vue'
import InlineError from '@/components/InlineError.vue'
import KeyCap from '@/components/KeyCap.vue'
import OpenPhoto from '@/components/OpenPhoto.vue'
import PhotoPairs from '@/components/PhotoPairs.vue'
import PresetVerdict from '@/components/PresetVerdict.vue'
import ShortcutBar, { type KeyHint } from '@/components/ShortcutBar.vue'
import SlidersPanel from '@/components/SlidersPanel.vue'
import SlidersToast from '@/components/SlidersToast.vue'
import ToneFilter from '@/components/ToneFilter.vue'
import { usePhone } from '@/composables/phone'
import { keysOf, usePictureTones } from '@/composables/pictureTones'
import { paletteKeycap, useShortcuts } from '@/composables/shortcuts'
import type { Preset } from '@/api/types'
import * as copy from '@/lib/copy'
import { serverSays } from '@/lib/failures'
import { CAPS, undoCap } from '@/lib/keymap'
import { type PhotoPlace, photoPlace, proportions } from '@/lib/presets'
import { NO_LOOK, hasEndPoints } from '@/lib/tone'
import { usePictureTonesStore } from '@/stores/pictureTones'
import { usePresetsStore } from '@/stores/presets'
import { useSlidersStore } from '@/stores/sliders'

const props = defineProps<{ id: string }>()

const store = usePresetsStore()
const sliders = useSlidersStore()
const tones = usePictureTonesStore()
const route = useRoute()
const router = useRouter()
const phone = usePhone()
const P = copy.presets
const D = P.define

const running = computed(() => store.check?.running != null)
/** Where the preset is in the check, or -1. The photos with no preset have nothing to define. */
const at = computed(
  () => store.check?.presets.findIndex((each) => each.id === props.id && each.name !== null) ?? -1,
)
const preset = computed(() => store.check?.presets[at.value] ?? null)
/** The open photo and the number in the address that stands for it, since the address came. */
const following = shallowRef<{ id: string; asked: string; photo: PhotoPlace } | null>(null)
/** The open photo, or null when all are shown: also for a number that no photo has. */
const photoAt = computed(() => {
  const asked = route.query.photo
  const photos = preset.value?.photos ?? []
  const known = following.value
  if (known !== null && known.id === props.id && known.asked === asked) {
    const now = photoPlace(photos, known.photo)
    return now === -1 ? null : now
  }
  const number = typeof asked === 'string' && /^[1-9]\d*$/.test(asked) ? Number(asked) : 0
  return photos[number - 1] === undefined ? null : number - 1
})

const failure = computed(() =>
  store.error === null ? null : copy.errors.presets(serverSays(store.error), preset.value !== null),
)
const gone = computed(
  () => store.check !== null && preset.value === null && store.status === 'ready',
)
const ratio = computed(() =>
  store.check === null || photoAt.value === null
    ? null
    : proportions(store.check, preset.value?.photos[photoAt.value]?.name),
)

/** The room between the photos and the panel, and the least a toast needs above the panel. */
const BESIDE = 24
const TOAST = 80

const held = ref(false)
/** What the pictures show: the look, or the preset without it while the button is held. */
const shown = computed(() => (held.value ? NO_LOOK : sliders.values))
/** True while image-roll's pictures show their clipped tones. It stays through the photos. */
const clipping = ref(false)
/** The panel's button. It says its own state, and what C said goes, so the next C is heard again. */
function setClipping(shows: boolean): void {
  clipping.value = shows
  came.value = ''
}
/**
 * Where the tones of the photos on screen end. A black or white point starts from there, so they
 * are read before the first move of one: with the tab that has them.
 */
const ends = computed(() => {
  const photos = preset.value?.photos ?? []
  const seen = photoAt.value === null ? photos : photos.slice(photoAt.value, photoAt.value + 1)
  // The look alone, for a photo with no picture: the filters are never without one.
  return seen.length === 0 ? [null] : seen.map((photo) => tones.endsOf(photo.result?.key))
})
usePictureTones(() =>
  sliders.tab !== 'sliders' || hasEndPoints(sliders.values)
    ? keysOf(preset.value?.photos ?? [])
    : [],
)
/** Two pictures of an open photo, or one. It stays through the photos. */
const side = ref(true)

const head = useTemplateRef<HTMLElement>('head')
const scroller = useTemplateRef<HTMLElement>('scroller')
const pairs = useTemplateRef<InstanceType<typeof PhotoPairs>>('pairs')
const open = useTemplateRef<InstanceType<typeof OpenPhoto>>('open')
const panel = useTemplateRef<InstanceType<typeof SlidersPanel>>('panel')

const toHead = (): void => head.value?.focus({ preventScroll: true })

const address = (photo: number | null) => ({
  name: 'define',
  params: { id: props.id },
  ...(photo === null ? {} : { query: { photo: String(photo + 1) } }),
})

/** The preset whose sliders the store holds for this view, and its open photo, for Undo. */
let opened: { id: string; photo: PhotoPlace | null } | null = null
/** True when an Undo opened it: a slider has the focus then, and not the title. */
let byUndo = false
watch(
  [() => props.id, preset, photoAt, () => route.query.photo],
  () => {
    if (opened !== null && opened.id !== props.id) {
      sliders.leave('page', opened.id, opened.photo)
      opened = null
      held.value = false
      clipping.value = false
      came.value = ''
    }
    if (preset.value === null) return
    if (opened === null) {
      byUndo = sliders.undone
      sliders.undone = false
      sliders.open(preset.value)
      store.toPreset(at.value)
      if (byUndo) void nextTick(() => panel.value?.focusFirst())
    }
    opened = { id: props.id, photo: follow(preset.value.photos) }
  },
  { immediate: true },
)

/** Keeps the address on the open photo, by its name. */
function follow(photos: Preset['photos']): PhotoPlace | null {
  const asked = route.query.photo
  const now = photoAt.value
  if (now === null || typeof asked !== 'string') {
    // The photo is gone: its name still stands for the number until the address has changed.
    if (following.value?.id === props.id && following.value.asked === asked)
      void router.replace(address(null))
    else following.value = null
    return null
  }
  const photo = { at: now, name: photos[now]!.name }
  following.value = { id: props.id, asked, photo }
  store.toPhoto(now)
  if (asked !== String(now + 1)) void router.replace(address(now))
  return photo
}

async function openPhoto(photo: number): Promise<void> {
  await router.push(address(photo))
  await nextTick()
  if (scroller.value) scroller.value.scrollTop = 0
  open.value?.focus()
}

/** Back to all photos, by the browser's own step when the photo was opened from there. */
function closePhoto(): void {
  const all = router.resolve(address(null)).fullPath
  if (window.history.state?.back === all) router.back()
  else void router.replace(all)
}
// However it closes, also by the browser's Back.
watch(photoAt, async (now, was) => {
  if (now !== null || was === null || preset.value === null) return
  // The address still has it when a newer check took it away: no pair is its own then.
  const gone = route.query.photo !== undefined
  await nextTick()
  if (!gone) pairs.value?.focus(was)
  else if (document.activeElement === document.body) toHead()
})

/** What a key did away from the focus, for who can't see it: which photo came, or the clipping. */
const came = ref('')
async function step(by: 1 | -1): Promise<void> {
  if (photoAt.value === null || preset.value === null) return
  const next = photoAt.value + by
  const photo = preset.value.photos[next]
  if (!photo) return
  const onButton = document.activeElement instanceof HTMLButtonElement
  const onPanel = panel.value?.holds(document.activeElement) ?? false
  await router.replace(address(next))
  await nextTick()
  came.value = onPanel
    ? D.came(
        photo.name,
        P.photoWord(photo, running.value),
        P.view.place(next + 1, preset.value.photos.length),
      )
    : ''
  if (!onPanel && !onButton) open.value?.focus()
}

const toPresets = (): void => void router.push({ name: 'presets' })
useShortcuts({
  Escape: (event) => {
    event.preventDefault()
    toPresets()
  },
  c: () => {
    if (preset.value === null) return
    clipping.value = !clipping.value
    came.value = P.clipping.heard(clipping.value)
  },
})

const hints = computed<KeyHint[]>(() => {
  const app = [
    { keys: [CAPS.esc], does: copy.keys.back },
    { keys: [paletteKeycap()], does: copy.keys.commands },
  ]
  const own = [
    { keys: [CAPS.c], does: P.keys.clipping },
    { keys: [undoCap()], does: copy.keys.undo },
  ]
  if (photoAt.value === null) return [...own, ...app]
  return [
    { keys: [CAPS.s], does: D.side },
    { keys: [CAPS.f], does: P.keys.flip },
    { keys: [CAPS.l, CAPS.h], does: P.keys.photo },
    { keys: [CAPS.plus, CAPS.minus, CAPS.zero], does: P.keys.zoom },
    ...own,
    ...app,
  ]
})

/**
 * How far the toast moves to stand clear of the panel: beside the photos to its left, and above
 * it where it stands at the foot. Not above a panel that fills the view: there it has no room.
 */
const toastClear = ref<{ '--toast-in'?: string; '--toast-up'?: string }>({})
function clearToast(): void {
  const box = panel.value?.element?.getBoundingClientRect()
  const view = scroller.value?.getBoundingClientRect()
  toastClear.value = {}
  if (sliders.toast === null || !box || !view) return
  if (photoAt.value === null && !phone.value) {
    toastClear.value = { '--toast-in': `${box.width + BESIDE}px` }
    return
  }
  const up = view.bottom - box.top
  if (up > 0 && up < view.height - TOAST) toastClear.value = { '--toast-up': `${up}px` }
}
watch([() => sliders.toast, photoAt, phone, () => sliders.tab], clearToast, { flush: 'post' })

/** The toast is gone, and what its Undo brought back is there after the next render. */
const focusPanel = (): Promise<void> => nextTick(() => panel.value?.focusFirst())

/** Back on the page: a check may have run since. */
const onVisible = (): void => {
  if (document.visibilityState === 'visible') void store.load()
}
onMounted(() => {
  if (!byUndo && !sliders.undone) toHead()
  store.start()
  window.addEventListener('resize', clearToast)
  document.addEventListener('visibilitychange', onVisible)
})
onBeforeUnmount(() => {
  store.stop()
  window.removeEventListener('resize', clearToast)
  document.removeEventListener('visibilitychange', onVisible)
  const to = router.currentRoute.value
  if (to.name === 'presets') store.fromDefine = true
  if (opened === null) return
  // A session that ended leads to a login with the way back in it. A logout has none.
  const how = to.name !== 'login' ? 'page' : to.query.next === undefined ? 'logout' : 'login'
  sliders.leave(how, opened.id, opened.photo)
})
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col" data-part="define-view">
    <ToneFilter :look="preset === null ? null : shown" :ends="ends" :clipping="clipping" />
    <!-- On a phone the panel covers the foot, so a pair that takes the focus stays above it. -->
    <div
      ref="scroller"
      class="min-h-0 flex-1 overflow-y-auto max-sm:flex max-sm:scroll-pb-100 max-sm:flex-col sm:[container-type:size]"
      @scroll.passive="clearToast"
    >
      <header
        class="border-line flex flex-none flex-wrap items-center gap-x-3 gap-y-2 border-b p-3 sm:gap-x-5 sm:px-5"
      >
        <div class="mr-auto grid min-w-0">
          <span class="caption text-ink-secondary">{{ P.title }}</span>
          <h1
            ref="head"
            class="title-1 flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 outline-none"
            tabindex="-1"
            data-focus-home
            data-part="define-title"
          >
            <span class="min-w-0 wrap-anywhere">{{
              preset?.name ? D.title(preset.name) : D.open
            }}</span>{{ ' ' }}<PresetVerdict v-if="preset" :preset="preset" :running="running" />
          </h1>
        </div>
        <AppButton kind="quiet" reach class="max-sm:px-0!" @click="toPresets">
          {{ D.back }}<KeyCap class="max-sm:hidden" :k="CAPS.esc.k" />
        </AppButton>
      </header>

      <p class="sr-only" role="status" data-part="open-said">{{ came }}</p>
      <div v-if="failure" class="p-3 pb-0 sm:px-5">
        <InlineError id="presets-failure" :copy="failure">
          <AppButton @click="store.load()">{{ P.retry }}</AppButton>
        </InlineError>
      </div>
      <p v-if="store.check === null && !failure" class="caption text-ink-secondary p-3 sm:p-5">
        {{ P.loading }}
      </p>
      <div v-else-if="gone" class="p-3 sm:p-5">
        <section
          class="bg-panel border-line grid max-w-[60ch] gap-1 rounded-lg border px-4 pt-3 pb-4"
          data-part="nothing"
        >
          <h2 class="label">{{ D.gone.heading }}</h2>
          <FactList :items="D.gone.items" :closing="D.gone.closing" />
        </section>
      </div>

      <!-- On a phone a column and no grid, so the panel can stay at the foot of all of it. -->
      <div
        v-else-if="preset"
        class="flex flex-1 flex-col gap-3 p-3 pb-0 sm:grid sm:items-start sm:px-5 sm:pt-4 sm:pb-6"
        :class="photoAt === null ? 'sm:grid-cols-[minmax(0,1fr)_280px] sm:gap-6' : 'sm:grid-cols-1'"
      >
        <OpenPhoto
          v-if="photoAt !== null"
          ref="open"
          v-model:side="side"
          :preset="preset"
          :at="photoAt"
          :running="running"
          :look="shown"
          :clipping="clipping"
          :phone="phone"
          :ratio="ratio"
          @step="step"
          @close="closePhoto"
          @reload="store.load()"
        />
        <div v-else class="grid min-w-0 gap-3">
          <p class="caption text-ink-secondary">
            {{
              preset.photos.length === 0 ? P.view.none.photos : clipping ? D.whichClipped : D.which
            }}
          </p>
          <PhotoPairs
            ref="pairs"
            :photos="preset.photos"
            :running="running"
            :look="shown"
            :clipping="clipping"
            @open="openPhoto"
          />
        </div>
        <SlidersPanel
          ref="panel"
          v-model:held="held"
          :clipping="clipping"
          :preset="preset"
          :shown="shown"
          :photo="photoAt"
          :phone="phone"
          @update:clipping="setClipping"
          @saved="toHead"
        />
      </div>
    </div>
    <div class="contents" :style="toastClear"><SlidersToast @stepped="focusPanel" /></div>
    <ShortcutBar class="hidden sm:flex" :hints="hints" />
  </div>
</template>
