<script setup lang="ts">
/**
 * One shot, large (components/ShotDetail/README.md): its photo, what the analysis measured and
 * saw, its files, and Keep shot and Clear keep. The photo is never drawn over: the reviewer
 * opened it to judge it. Below 640px "Previous shot" and "Next shot" come straight after the
 * photo, above the overlay's row.
 *
 * The shot on screen is the sheet's focused shot, so Esc goes back with the same shot focused,
 * and L and H walk the roll in the sheet's own order. P and U decide and load the next shot,
 * and so do 1 to 5 and 0, which rate it (mockup 261216-star-ratings). R turns the photo and A sets
 * its exposure, and the shot stays (mockup 261228-turn-and-auto). E, or from 640px up a
 * click on the photo, shows the shot in the large view over this screen.
 *
 * O, S and D show a layer of the composition overlay over the photo, one at a time
 * (components/CompositionOverlay/README.md). The layer stays on through L and H and the large
 * view, and goes when this screen does. A reason a layer explains is a button to it.
 */
import { computed, nextTick, onBeforeUnmount, ref, useTemplateRef, watch } from 'vue'
import { useRouter } from 'vue-router'

import { api, asApiError } from '@/api/client'
import type { ShotFull } from '@/api/types'
import AppButton from '@/components/AppButton.vue'
import FactList from '@/components/FactList.vue'
import EditProblem from '@/components/EditProblem.vue'
import InlineError from '@/components/InlineError.vue'
import KeyCap from '@/components/KeyCap.vue'
import LargeView from '@/components/LargeView.vue'
import CompositionOverlay from '@/components/CompositionOverlay.vue'
import OverlayBar from '@/components/OverlayBar.vue'
import PhoneActionBar from '@/components/PhoneActionBar.vue'
import PhotoTag from '@/components/PhotoTag.vue'
import RatingControl from '@/components/RatingControl.vue'
import RefusedDecisions from '@/components/RefusedDecisions.vue'
import ShortcutBar, { type KeyHint } from '@/components/ShortcutBar.vue'
import ShotImage from '@/components/ShotImage.vue'
import ShotStars from '@/components/ShotStars.vue'
import StateGlyph from '@/components/StateGlyph.vue'
import SlidersToast from '@/components/SlidersToast.vue'
import UndoToast from '@/components/UndoToast.vue'
import { useEditShortcut } from '@/composables/openEdit'
import { useQuickPictures } from '@/composables/quickPictures'
import { paletteKeycap, starKeys, useShortcuts } from '@/composables/shortcuts'
import { useShotPicture } from '@/composables/shotPicture'
import * as copy from '@/lib/copy'
import { CAPS, keycap } from '@/lib/keymap'
import { rollFailure, serverSays } from '@/lib/failures'
import { editFiles } from '@/lib/edit'
import { editRows } from '@/lib/editRows'
import { fileLabel, fileSize, sentenceCase, signalScore } from '@/lib/format'
import { isVideo } from '@/lib/navigation'
import { LAYER_KEYS, type LayerId, layerOf } from '@/lib/overlay'
import {
  editTagOf,
  lengthOf,
  rankOf,
  reasonsOf,
  scoreOf,
  starsOf,
  stateOf,
  suggestionOf,
} from '@/lib/shot'
import { backToSheet } from '@/router/backToSheet'
import { useOverlayStore } from '@/stores/overlay'
import { useEditStore } from '@/stores/edit'
import { useSheetStore } from '@/stores/sheet'

const props = defineProps<{ name: string; id: string }>()

/** The window width from which the large view opens on a click on the photo: Tailwind's `sm`. */
const WIDE = '(min-width: 640px)'

const sheet = useSheetStore()
const edit = useEditStore()
const overlays = useOverlayStore()
const router = useRouter()
const title = useTemplateRef<HTMLElement>('title')

const shotId = computed(() => (/^\d+$/.test(props.id) ? Number(props.id) : null))

// The roll comes first: it holds the shot's place, its neighbours and its decision.
watch(
  () => [props.name, shotId.value] as const,
  ([name, id]) => {
    if (sheet.name === name && sheet.status === 'ready') {
      if (id !== null) sheet.reveal(id)
    } else {
      void sheet.load(name, id ?? undefined)
    }
  },
  { immediate: true },
)

const ready = computed(() => sheet.status === 'ready' && sheet.name === props.name)
// The last photo of Kept only went out here: the sheet says that none is left, and has the toast.
watch(
  () => ready.value && sheet.keptOnly && sheet.order.length === 0,
  (empty) => {
    if (empty) void backToSheet(router, props.name)
  },
)
const shot = computed(() =>
  ready.value && shotId.value !== null ? sheet.shot(shotId.value) : null,
)
const section = computed(
  () => sheet.sections.find((each) => each.shots.some((s) => s.id === shotId.value)) ?? null,
)

// The address follows focus: L, H and an undo that restores another shot all move it.
watch(
  () => sheet.focusedId,
  (focused) => {
    if (!ready.value || focused === null || focused === shotId.value || shot.value === null) return
    void router.replace({ name: 'shot', params: { name: props.name, id: focused } })
  },
)

/** The files, the signals and the reason for a missing preview: the shot's own request. */
const full = ref<ShotFull | null>(null)
const detailFailure = ref<copy.ErrorCopy | null>(null)
const previewFailed = ref(false)
const previewAttempt = ref(0)
/** The photo's width over its height once it has loaded: the overlay lies on it exactly. */
const photoAspect = ref<number | null>(null)

function photoLoaded(image: HTMLImageElement): void {
  photoAspect.value = image.naturalHeight > 0 ? image.naturalWidth / image.naturalHeight : null
}

let asks = 0
async function loadDetails(): Promise<void> {
  const id = shotId.value
  const name = shot.value?.name
  if (id === null || name === undefined) return
  detailFailure.value = null
  // A slow answer never takes the place of one that was asked for after it.
  const ask = (asks += 1)
  const edits = sheet.editsChanged
  try {
    const answer = await api.getShot(id)
    if (shotId.value === id && ask === asks) full.value = answer
    // One that was asked for before the last change of an edit may be older than the sheet.
    if (sheet.editsChanged === edits) sheet.takePictures(answer)
  } catch (failure) {
    if (shotId.value === id && ask === asks) {
      detailFailure.value = copy.errors.shotDetails(name, serverSays(asApiError(failure)))
    }
  }
}

watch(
  () => shot.value?.id,
  (id) => {
    full.value = null
    previewFailed.value = false
    photoAspect.value = null
    if (id === undefined) return
    void loadDetails()
    if (shot.value?.preview_url && !isVideo(shot.value)) void overlays.load(id)
    // Focus says which shot this is. The page does not scroll for it: on a phone the next and
    // previous buttons must stay where the thumb is. In the large view focus stays in it.
    if (!sheet.large) void nextTick(() => title.value?.focus({ preventScroll: true }))
  },
  { immediate: true },
)

// An edit that was saved, or undone from here, changes the list of edits.
watch(
  () => sheet.editsChanged,
  () => void loadDetails(),
)

function retryPreview(): void {
  previewFailed.value = false
  previewAttempt.value += 1
}

const video = computed(() => (shot.value ? isVideo(shot.value) : false))
const state = computed(() => (shot.value ? stateOf(shot.value) : null))
const suggestion = computed(() =>
  shot.value ? suggestionOf(shot.value, section.value?.alone) : null,
)
const score = computed(() => (shot.value ? scoreOf(shot.value) : null))
const rank = computed(() =>
  shot.value && section.value ? rankOf(shot.value, section.value.ranked) : null,
)
const reasons = computed(() => (shot.value ? reasonsOf(shot.value) : []))
/**
 * What the composition overlay draws over this photo, or null: a video, a shot with no preview or
 * a photo that did not load, and a shot with none, have no row, no reason buttons and no keys.
 */
const overlay = computed(() =>
  shot.value && shot.value.preview_url && !video.value && !previewFailed.value
    ? overlays.of(shot.value.id)
    : null,
)
/** The layer a reason leads to, when this shot has an overlay to show it on. */
const reasonLayer = (reason: string): LayerId | null => (overlay.value ? layerOf(reason) : null)
/** The photo with its edits. The overlay lies on the plain one, so that shows while a layer is on. */
const picture = useShotPicture(() => shot.value, 'preview_url', {
  plain: () => overlay.value !== null && overlays.layer !== null,
  turns: () => shot.value && { id: shot.value.id, ...sheet.turnsOf(shot.value) },
})
const { drawn } = picture
function pictureMissed(): void {
  if (!picture.missed()) previewFailed.value = true
}
/** What the saved edit sets, and why its picture is not the edited one, if so. */
const edits = computed(() => {
  const edit = full.value?.edit
  return edit && full.value ? editRows(edit, editFiles(full.value.files)) : []
})
const editProblem = computed(() => shot.value?.edited_pictures?.problem ?? null)
const stars = computed(() => (shot.value ? starsOf(shot.value) : null))
const length = computed(() => (shot.value ? lengthOf(shot.value) : null))
const where = computed(() => {
  if (!shot.value || !section.value) return null
  const index = section.value.shots.findIndex((each) => each.id === shot.value?.id)
  return copy.detail.where(
    section.value.title,
    section.value.kind,
    index + 1,
    section.value.shots.length,
  )
})
/**
 * For the phone's next and previous: whether the shot is the first or the last the sheet shows,
 * and its place in its group, "1 of 4".
 */
const place = computed(() => {
  const index = sheet.order.findIndex((each) => each.id === shot.value?.id)
  const inGroup = section.value?.shots.findIndex((each) => each.id === shot.value?.id) ?? -1
  return {
    first: index <= 0,
    last: index === -1 || index === sheet.order.length - 1,
    inGroup:
      section.value && inGroup !== -1
        ? copy.tile.rank(inGroup + 1, section.value.shots.length)
        : null,
  }
})
/** Why there is no score: a video is never scored, a roll may be waiting, a file may not decode. */
const unscored = computed(() => {
  if (!shot.value || video.value) return null
  if (shot.value.analysis === null) return copy.detail.notScoredYet
  return shot.value.analysis.score === null ? copy.detail.notScored : null
})
const signals = computed(() => full.value?.analysis?.signals ?? [])
/** Where the shot's files are when they were set aside, or null. The API says (`outcome`). */
const setAside = computed(() => {
  const aside = sheet.roll?.set_aside ?? null
  if (!shot.value || aside === null) return null
  return shot.value.outcome === 'set_aside' ? aside : null
})
/** True when the shot was rejected and its files have been deleted. */
const deleted = computed(() => shot.value?.outcome === 'deleted')
/** True while P and U act: the roll is in review and Approve roll is not between presses. */
const deciding = computed(() => sheet.reviewable && sheet.approval.step === 'idle')

const loadFailure = computed(() => {
  if (sheet.status === 'missing') return copy.errors.unknownRoll(props.name)
  if (sheet.status === 'failed' && sheet.loadError) return rollFailure(props.name, sheet.loadError)
  if (ready.value && shot.value === null) return copy.errors.unknownShot(props.id, props.name)
  return null
})

/**
 * A click on the photo shows it in the large view, from 640px up. Below that the photo already
 * fills the screen's width, so a tap does nothing new; the palette's "View full screen" is a
 * phone's way in (components/LargeView/README.md).
 */
function viewLarge(): void {
  // jsdom has no matchMedia: a window that cannot say is taken as a wide one.
  const wide = typeof window.matchMedia !== 'function' || window.matchMedia(WIDE).matches
  if (wide) sheet.openLarge()
}

/** Esc: back to the sheet. The sheet's address is reused when it is the one before this. */
function back(): void {
  void backToSheet(router, props.name)
}

const { canEdit, openEdit, turnPhoto, autoExposure } = useEditShortcut()
useQuickPictures()
const key = paletteKeycap()
/** The keys come from the keyboard map (lib/keymap.ts), in the ShortcutBar's order. */
const hints = computed<KeyHint[]>(() => [
  { keys: [keycap('nextShot'), keycap('previousShot')], does: copy.keys.nextAndPrevious },
  ...(deciding.value
    ? [
        { keys: [keycap('keep')], does: copy.keys.keep },
        { keys: [keycap('reject')], does: copy.keys.reject },
        { keys: [CAPS.one, CAPS.five], does: copy.keys.rate, range: true },
      ]
    : []),
  { keys: [keycap('fullScreen')], does: copy.keys.fullScreen },
  { keys: [keycap('back')], does: copy.keys.back },
  ...(canEdit.value ? [{ keys: [keycap('edit')], does: copy.edit.key }] : []),
  { keys: [keycap('shortcuts')], does: copy.keys.shortcuts },
  { keys: [key], does: copy.keys.commands },
])

const taking =
  (action: (held: boolean) => void) =>
  (event: KeyboardEvent): void => {
    if (!shot.value) return
    event.preventDefault()
    action(event.repeat)
  }

const next = taking((held) => sheet.move(1, held))
const previous = taking((held) => sheet.move(-1, held))
const clear = taking(() => sheet.decideAndMove('undecided'))
const rate = (stars: number): void => sheet.rateAndMove(stars)
/**
 * O, S and D, on a shot that has an overlay or whose overlay is still on its way: a key pressed
 * before it comes shows its layer once it has. They work in the large view too.
 */
const showing =
  (layer: LayerId) =>
  (event: KeyboardEvent): void => {
    if (previewFailed.value || !overlays.takesKeys(shot.value)) return
    event.preventDefault()
    overlays.toggle(layer)
  }

// The moves are vim's beside the arrows (brand-design.md §10, call 87). This view has no rows, so
// J and K do nothing, as ↓ and ↑ do nothing. X is U's second key.
useShortcuts({
  l: next,
  h: previous,
  ArrowRight: next,
  ArrowLeft: previous,
  p: taking(() => sheet.decideAndMove('keep')),
  u: clear,
  x: clear,
  z: taking(() => void sheet.undo()),
  'shift+z': taking(() => void sheet.redo()),
  ...starKeys(taking, rate),
  e: taking(() => (sheet.large ? sheet.closeLarge() : sheet.openLarge())),
  [LAYER_KEYS.objects]: showing('objects'),
  [LAYER_KEYS.mask]: showing('mask'),
  [LAYER_KEYS.depth]: showing('depth'),
  // In the large view Esc is the dialog's: it goes back to this screen, not further.
  Escape: (event) => {
    if (sheet.large) return
    event.preventDefault()
    back()
  },
})

// The large view lives over this screen only. The overlay's layer goes with this screen too.
onBeforeUnmount(() => {
  sheet.closeLarge()
  overlays.hide()
})
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col overflow-y-auto" data-part="detail">
    <header
      class="border-line flex flex-none flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b px-3 py-2"
    >
      <AppButton kind="quiet" reach @click="back">
        {{ copy.actions.backToSheet }}<KeyCap k="Esc" />
      </AppButton>
      <p v-if="where" class="caption text-ink-secondary">{{ where }}</p>
    </header>

    <!-- While the large view covers this screen, the view shows these instead: one copy a page. -->
    <div
      v-if="(loadFailure || sheet.problem || sheet.refusals.length > 0) && !sheet.large"
      class="bg-canvas sticky top-0 z-10 grid gap-3 px-3 pt-3"
      data-part="unsaved"
    >
      <InlineError v-if="loadFailure" :copy="loadFailure">
        <AppButton v-if="sheet.status === 'failed'" @click="sheet.load(name, shotId ?? undefined)">
          {{ copy.errors.retryRoll }}
        </AppButton>
        <AppButton v-else-if="sheet.status === 'missing'" :to="{ name: 'rolls' }">
          {{ copy.actions.showRolls }}
        </AppButton>
        <AppButton v-else :to="{ name: 'sheet', params: { name } }">
          {{ copy.actions.backToSheet }}
        </AppButton>
      </InlineError>
      <RefusedDecisions
        :refusals="sheet.refusals"
        @retry="sheet.retryRefusal($event)"
        @show="sheet.showRefusal($event)"
        @dismiss="sheet.dismissRefusal($event)"
      />
      <InlineError v-if="sheet.problem" :copy="sheet.problem.copy">
        <div class="flex flex-wrap gap-2">
          <AppButton v-if="sheet.problem.retry" @click="sheet.problem.retry()">
            {{ sheet.problem.retryLabel }}
          </AppButton>
          <AppButton @click="sheet.dismissProblem()">{{ copy.errors.dismiss }}</AppButton>
        </div>
      </InlineError>
    </div>

    <div v-if="shot" class="grid flex-1 md:grid-cols-[minmax(0,1fr)_280px]">
      <div class="m-3 self-start md:m-8">
        <InlineError v-if="previewFailed" :copy="copy.errors.preview(shot.name)">
          <AppButton @click="retryPreview">{{ copy.tile.retryPreview }}</AppButton>
        </InlineError>
        <!-- The photo is fitted whole, and never taller than the window leaves room for. -->
        <!-- From 640px up a click shows it in the large view: a pointer's way, beside E and the
             palette. -->
        <!-- eslint-disable-next-line vuejs-accessibility/click-events-have-key-events, vuejs-accessibility/no-static-element-interactions -->
        <figure
          v-else
          class="relative mx-auto aspect-3/2 max-w-[calc((100dvh-11rem)*1.5)] sm:cursor-zoom-in"
          data-part="detail-photo"
          @click="viewLarge"
        >
          <div class="bg-canvas absolute inset-0 overflow-hidden rounded-xs">
            <ShotImage
              v-if="shot.preview_url"
              :key="`${shot.id}-${previewAttempt}`"
              :picture="drawn"
              :alt="shot.name"
              class="block size-full object-contain"
              @loaded="photoLoaded"
              @missed="pictureMissed"
            />
            <CompositionOverlay
              v-if="overlay && overlays.layer"
              :overlay="overlay"
              :layer="overlays.layer"
              :reasons="reasons"
              :aspect="photoAspect"
            />
            <!-- No photo to show. Set aside: the files are in `_rejected/` on the server, and
                 nothing is missing or failed. Deleted: they are gone. A video's disc heads the
                 words, in one stack. -->
            <div
              v-if="!shot.preview_url"
              class="text-ink-secondary absolute inset-0 grid place-content-center justify-items-center gap-1 p-4 text-center"
              :data-part="setAside ? 'set-aside' : deleted ? 'deleted' : 'no-preview'"
            >
              <span
                v-if="video"
                class="bg-canvas text-ink border-control-border mb-1 inline-flex size-7.5 items-center justify-center rounded-full border"
                data-part="play"
              >
                <StateGlyph name="video" class="ml-0.5" />
              </span>
              <!-- The word, then its facts as a list whose text starts at the left. -->
              <template v-if="setAside">
                <p>{{ copy.detail.setAside }}</p>
                <div class="caption grid max-w-[48ch] text-left wrap-anywhere">
                  <FactList
                    :items="copy.detail.setAsideWhere(setAside.path, setAside.delete_after)"
                  />
                </div>
              </template>
              <template v-else-if="deleted">
                <p>{{ copy.detail.deleted }}</p>
                <div class="caption grid max-w-[48ch] text-left">
                  <FactList :items="copy.detail.deletedWhy" />
                </div>
              </template>
              <template v-else>
                <p data-part="no-preview-words">{{ copy.detail.noPreview }}</p>
                <p v-if="shot.analysis?.no_preview_reason" class="caption max-w-[48ch]">
                  {{ shot.analysis.no_preview_reason }}
                </p>
              </template>
            </div>
          </div>
          <span class="absolute bottom-2 left-2 flex gap-1">
            <PhotoTag>{{ shot.format_label }}</PhotoTag>
            <PhotoTag v-if="editTagOf(shot)" data-tag="edited">{{ editTagOf(shot) }}</PhotoTag>
          </span>
          <span
            v-if="video && shot.preview_url"
            class="bg-canvas text-ink absolute top-1/2 left-1/2 -mt-3.75 -ml-3.75 inline-flex size-7.5 items-center justify-center rounded-full"
            data-part="play"
          >
            <StateGlyph name="video" class="ml-0.5" />
          </span>
          <PhotoTag v-if="video && length" class="absolute right-2 bottom-2">{{ length }}</PhotoTag>
        </figure>
        <!-- A phone has no L and H: next and previous sit under the photo, where the thumb is. They
             come before the overlay's row, which arrives later than the shot and would push them
             down under a tap. From 640px up they are not shown, so the row is under the photo. -->
        <div class="mt-3 flex items-center gap-2 sm:hidden" data-part="shot-nav">
          <AppButton size="phone" :disabled="place.first" @click="sheet.move(-1)">
            {{ copy.actions.previousShot }}
          </AppButton>
          <span
            v-if="place.inGroup"
            class="caption text-ink-secondary flex-none"
            data-part="shot-place"
          >
            {{ place.inGroup }}
          </span>
          <AppButton size="phone" :disabled="place.last" @click="sheet.move(1)">
            {{ copy.actions.nextShot }}
          </AppButton>
        </div>
        <OverlayBar
          v-if="overlay && !previewFailed"
          :overlay="overlay"
          :layer="overlays.layer"
          :reasons="reasons"
          @toggle="overlays.toggle($event)"
        />
      </div>

      <aside
        class="bg-panel border-line grid content-start gap-4 border-t p-4 md:border-t-0 md:border-l"
        :aria-label="copy.detail.about"
      >
        <div class="grid gap-1">
          <h1 ref="title" class="title-1 outline-none wrap-anywhere" tabindex="-1" data-focus-home>
            <span class="mr-2">{{ shot.frame }}</span>{{ shot.name }}
          </h1>
          <div class="flex items-center gap-2">
            <span
              v-if="state"
              class="inline-flex items-center gap-1 whitespace-nowrap"
              :class="state.tone"
              data-part="state"
            >
              <StateGlyph :name="state.glyph" />{{ state.word
              }}<ShotStars v-if="stars !== null" :stars="stars" class="ml-0.5" />
            </span>
            <PhotoTag v-if="suggestion" :pick="suggestion.pick">{{ suggestion.text }}</PhotoTag>
          </div>
        </div>

        <!-- The stars: a press rates, keeps and loads the next shot. A phone has its own row. -->
        <section v-if="deciding" class="hidden sm:block" data-part="detail-stars">
          <h2 class="caption text-ink-secondary mb-1">{{ copy.stars.heading }}</h2>
          <div class="flex items-center gap-2">
            <RatingControl
              id="detail-stars"
              :name="shot.name"
              :rating="stars"
              size="panel"
              @rate="rate"
            />
            <span class="inline-flex items-center gap-1">
              <KeyCap :k="CAPS.one.k" /><span class="caption text-ink-secondary">{{
                copy.keys.to
              }}</span
              ><KeyCap :k="CAPS.five.k" />
            </span>
          </div>
        </section>

        <p v-if="video">{{ copy.detail.videosNotScored }}</p>
        <p v-else-if="unscored">{{ unscored }}</p>
        <template v-else>
          <dl class="grid gap-0.5">
            <div class="flex items-baseline justify-between gap-3">
              <dt class="caption text-ink-secondary">{{ copy.detail.score }}</dt>
              <dd class="code">{{ score }}</dd>
            </div>
            <div v-if="rank" class="flex items-baseline justify-between gap-3">
              <dt class="caption text-ink-secondary">{{ copy.detail.rank }}</dt>
              <dd class="code">{{ rank }}</dd>
            </div>
          </dl>
          <section>
            <h2 class="caption text-ink-secondary mb-1">{{ copy.detail.reasons }}</h2>
            <ul v-if="reasons.length > 0" class="grid gap-0.5">
              <li v-for="reason in reasons" :key="reason">
                <!-- A reason a layer explains leads to it: a press does what its key does. -->
                <AppButton
                  v-if="reasonLayer(reason)"
                  kind="quiet"
                  class="-mx-1.5 w-[calc(100%+12px)] justify-between! px-1.5! font-normal! max-sm:h-9"
                  :aria-label="
                    copy.overlay.reasonName(
                      reason,
                      reasonLayer(reason)!,
                      overlays.layer === reasonLayer(reason),
                    )
                  "
                  data-part="reason-layer"
                  :data-layer="reasonLayer(reason)"
                  @click="overlays.toggle(reasonLayer(reason)!)"
                >
                  <span>{{ reason }}</span>
                  <span class="ml-auto inline-flex items-center gap-2">
                    <span class="caption text-ink-secondary">{{
                      overlays.layer === reasonLayer(reason) ? copy.overlay.hide : copy.overlay.show
                    }}</span>
                    <KeyCap
                      class="max-sm:hidden"
                      :k="LAYER_KEYS[reasonLayer(reason)!].toUpperCase()"
                    />
                  </span>
                </AppButton>
                <template v-else>{{ reason }}</template>
              </li>
            </ul>
            <p v-else>{{ copy.detail.noReasons }}</p>
          </section>
          <section>
            <h2 class="caption text-ink-secondary mb-1">{{ copy.detail.signals }}</h2>
            <dl v-if="signals.length > 0" class="grid gap-0.5">
              <div
                v-for="signal in signals"
                :key="signal.name"
                class="flex items-baseline justify-between gap-3"
              >
                <dt>{{ sentenceCase(signal.name) }}</dt>
                <dd class="code">{{ signalScore(signal.score) }}</dd>
              </div>
            </dl>
            <p v-else-if="!full && !detailFailure" class="text-ink-secondary">
              {{ copy.detail.loading }}
            </p>
          </section>
        </template>

        <section>
          <h2 class="caption text-ink-secondary mb-1">{{ copy.detail.files }}</h2>
          <ul v-if="full" class="grid gap-0.5">
            <li
              v-for="file in full.files"
              :key="file.id"
              class="flex flex-wrap items-baseline justify-between gap-x-3"
            >
              <span class="code wrap-anywhere">{{ file.name }}</span>
              <span class="caption text-ink-secondary">
                {{ fileLabel(file) }} · {{ fileSize(file.size) }}
              </span>
            </li>
          </ul>
          <p v-else-if="!detailFailure" class="text-ink-secondary">{{ copy.detail.loading }}</p>
        </section>

        <section v-if="edits.length > 0" data-part="detail-edits">
          <h2 class="caption text-ink-secondary mb-1">{{ copy.detail.edits }}</h2>
          <dl class="grid gap-0.5">
            <div
              v-for="row in edits"
              :key="row.name"
              class="flex flex-wrap items-baseline justify-between gap-x-3"
            >
              <dt>{{ row.name }}</dt>
              <dd class="wrap-anywhere" :class="row.words ? '' : 'code'">{{ row.value }}</dd>
            </div>
          </dl>
          <!-- The photo is the plain one then, so the reason stands with what it leaves out. -->
          <EditProblem v-if="editProblem" :problem="editProblem" class="mt-1" />
        </section>

        <InlineError v-if="detailFailure" :copy="detailFailure">
          <AppButton @click="loadDetails">{{ copy.errors.retryShot }}</AppButton>
        </InlineError>

        <div v-if="deciding" class="hidden gap-2 sm:grid">
          <AppButton class="justify-between!" @click="sheet.decideAndMove('keep')">
            {{ copy.actions.keepShot }}<KeyCap k="P" />
          </AppButton>
          <AppButton
            class="justify-between!"
            :disabled="shot.decision !== 'keep'"
            @click="sheet.decideAndMove('undecided')"
          >
            {{ copy.actions.clearKeep }}<KeyCap k="U" />
          </AppButton>
          <AppButton
            id="detail-clear-stars"
            class="justify-between!"
            :disabled="stars === null"
            @click="rate(0)"
          >
            {{ copy.actions.clearStars }}<KeyCap :k="CAPS.zero.k" />
          </AppButton>
          <AppButton v-if="canEdit" id="detail-edit" class="justify-between!" @click="openEdit">
            {{ copy.edit.shot }}<KeyCap :k="copy.edit.keycap.k" :name="copy.edit.keycap.name" />
          </AppButton>
          <!-- Both save at once, and the shot stays. -->
          <template v-if="canEdit">
            <AppButton id="detail-turn" class="justify-between!" @click="turnPhoto">
              {{ copy.actions.turnPhoto }}<KeyCap :k="CAPS.r.k" />
            </AppButton>
            <AppButton id="detail-auto-exposure" class="justify-between!" @click="autoExposure">
              {{ copy.actions.autoExposure }}<KeyCap :k="CAPS.a.k" />
            </AppButton>
          </template>
        </div>
      </aside>
    </div>
    <p v-else-if="!loadFailure" class="caption text-ink-secondary px-3 py-4" role="status">
      {{ copy.detail.loading }}
    </p>
  </div>

  <!-- While the large view is open this one toast moves into it, above its bar. -->
  <!-- One toast at a time: a save of an edit that failed comes first, in SlidersToast. -->
  <!-- At the left of the side panel (280px): its buttons may be the next press. -->
  <div class="contents md:[--toast-in:280px]">
    <UndoToast
      v-if="!edit.notSaved"
      :toast="sheet.toast"
      @undo="sheet.undo()"
      @redo="sheet.redo()"
      @dismiss="sheet.dismissToast($event)"
    />
    <SlidersToast />
  </div>
  <ShortcutBar class="hidden sm:flex" :hints="hints" />
  <LargeView @closed="title?.focus({ preventScroll: true })" />
  <PhoneActionBar
    v-if="shot && deciding"
    class="sm:hidden"
    deciding
    :can-edit="canEdit"
    :kept="shot.decision === 'keep'"
    :stars="shot.name"
    :rating="stars"
    @keep="sheet.decideAndMove('keep')"
    @clear="sheet.decideAndMove('undecided')"
    @rate="rate"
    @edit="openEdit"
    @turn="turnPhoto"
    @auto="autoExposure"
  />
</template>
