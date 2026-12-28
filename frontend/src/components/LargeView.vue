<script setup lang="ts">
/**
 * The focused shot's photo over the whole window, to judge it before keeping it
 * (components/LargeView/README.md, mockup 261213-keyboard-review-flow, 2A). It is the app's own
 * view, never the browser's full screen.
 *
 * The contact sheet and the shot detail view mount it, and keep their keys: L, H, P, U, X, Z, E,
 * ⇧E, R, A, 1 to 5 and 0 act on the store whichever of the three shows. J and K, like ↓ and ↑, do
 * nothing here. The bar has a button for each but 0, which clears the stars (mockup 261228, 1B).
 * Esc is the view's own: Reka UI's dialog closes it, and the screen under it leaves Esc alone
 * while the view is open.
 *
 * It takes z-10, over the sheet's own z-10 pieces because it comes later in the page. The app's own
 * windows (the palette, the search panel, the shortcut sheet) open over it and take z-20: this view
 * comes after them in the page once a screen was built anew, as it is after going to a shot and back.
 *
 * A modal dialog named by the shot's file name. The shot's words in the bar are the dialog's
 * live description, so a move reads the next shot's name.
 *
 * The layer of the composition overlay the reviewer turned on is drawn over the photo, as in the
 * shot detail view (components/CompositionOverlay/README.md). O, S and D are the screen's keys.
 *
 * The modal covers the screen under it, so the view says what the screen would: a decision the
 * server refused and a failed undo at its top, and the screen's own toast, moved in above the bar
 * (`toastHome`). The screen leaves its copy of the refusals out while the view is open.
 */
import { DialogContent, DialogDescription, DialogPortal, DialogRoot, DialogTitle } from 'reka-ui'
import { computed, ref, useTemplateRef, watch } from 'vue'

import { useOpenEdit, useQuickEdits } from '@/composables/openEdit'
import { dropHeldEnter } from '@/composables/shortcuts'
import { useShotPicture } from '@/composables/shotPicture'
import * as copy from '@/lib/copy'
import { CAPS, keycap } from '@/lib/keymap'
import { isVideo } from '@/lib/navigation'
import { editTagOf, isKept, reasonsOf, starsOf, stateOf } from '@/lib/shot'
import { useOverlayStore } from '@/stores/overlay'
import { useSheetStore } from '@/stores/sheet'

import AppButton from './AppButton.vue'
import CompositionOverlay from './CompositionOverlay.vue'
import EditProblem from './EditProblem.vue'
import InlineError from './InlineError.vue'
import KeyCap from './KeyCap.vue'
import RatingControl from './RatingControl.vue'
import RefusedDecisions from './RefusedDecisions.vue'
import ShotStars from './ShotStars.vue'
import StateGlyph from './StateGlyph.vue'
import { toastHome } from './UndoToast.vue'

const emit = defineEmits<{
  /** The view closed: the screen under it puts the browser's focus on the shot. */
  closed: []
}>()

/** The bar's two move buttons show the keyboard map's keys for next and previous: L and H. */
const nextKey = keycap('nextShot').k
const previousKey = keycap('previousShot').k

const sheet = useSheetStore()
const overlays = useOverlayStore()
const content = useTemplateRef<{ $el: HTMLElement }>('content')

const shot = computed(() => sheet.focused)
const open = computed(() => sheet.large && shot.value !== null)
const video = computed(() => (shot.value ? isVideo(shot.value) : false))
const state = computed(() => (shot.value ? stateOf(shot.value) : null))
const stars = computed(() => (shot.value ? starsOf(shot.value) : null))
/** "Group 8 · 1 of 4": the shot's place in its group, as the sheet heads it. */
const place = computed(() => {
  const id = shot.value?.id
  const section = sheet.sections.find((each) => each.shots.some((s) => s.id === id))
  if (!section) return null
  const index = section.shots.findIndex((each) => each.id === id)
  return copy.large.place(section.title, index + 1, section.shots.length)
})
/** True while P and U act: the roll is in review and Approve roll is not between presses. */
const deciding = computed(() => sheet.reviewable && sheet.approval.step === 'idle')
/** What the photo's place says when there is no photo to show. */
const gone = computed(() => {
  if (!shot.value) return null
  if (shot.value.outcome === 'set_aside') return copy.detail.setAside
  if (shot.value.outcome === 'deleted') return copy.detail.deleted
  return copy.detail.noPreview
})

const previewFailed = ref(false)
const previewAttempt = ref(0)
/** The photo's width over its height once it has loaded: the overlay lies on it exactly. */
const photoAspect = ref<number | null>(null)
watch(
  () => shot.value?.id,
  () => {
    previewFailed.value = false
    photoAspect.value = null
  },
)

function photoLoaded(event: Event): void {
  const image = event.target as HTMLImageElement
  photoAspect.value = image.naturalHeight > 0 ? image.naturalWidth / image.naturalHeight : null
}

/** What the overlay draws over this photo, or null for a shot that has none to draw. */
const overlay = computed(() =>
  open.value && shot.value?.preview_url && !video.value && !previewFailed.value
    ? overlays.of(shot.value.id)
    : null,
)
/** The photo with its edits. The overlay lies on the plain one, so that shows while a layer is on. */
const picture = useShotPicture(() => shot.value, 'preview_url', {
  plain: () => overlay.value !== null && overlays.layer !== null,
  turns: () => shot.value && { id: shot.value.id, ...sheet.turnsOf(shot.value) },
})
const { image } = picture
function pictureMissed(): void {
  if (!picture.missed()) previewFailed.value = true
}
const { canEdit, openEdit } = useOpenEdit()
const { turnPhoto, autoExposure } = useQuickEdits()
const reasons = computed(() => (shot.value ? reasonsOf(shot.value) : []))
watch(
  () => (open.value && shot.value?.preview_url && !video.value ? shot.value.id : null),
  (id) => {
    if (id !== null) void overlays.load(id)
  },
  { immediate: true },
)

function retryPreview(): void {
  previewFailed.value = false
  previewAttempt.value += 1
}

/** The box above the bar the screen's toast moves into while the view is open. */
function placeToast(box: unknown): void {
  toastHome.value = box instanceof HTMLElement ? box : null
}

function onOpenChange(isOpen: boolean): void {
  if (!isOpen) sheet.closeLarge()
}

/** Esc goes back to the screen under the view, and is marked as handled. */
function onEscape(event: KeyboardEvent): void {
  event.preventDefault()
  sheet.closeLarge()
}

/** Focus goes into the view itself, not onto the bar's first button. */
function onOpenAutoFocus(event: Event): void {
  event.preventDefault()
  content.value?.$el.focus({ preventScroll: true })
}

/**
 * Focus goes back to the shot on the screen under the view, which the screen knows how to find.
 * The dialog is still on the page when it says it is closing, so this waits for it to go. A
 * command that closed the view may have put focus somewhere meanwhile (Approve roll focuses
 * Cancel): then it stays there, as the palette leaves it (App.vue, restoreFocus).
 */
function onCloseAutoFocus(event: Event): void {
  event.preventDefault()
  setTimeout(() => {
    const active = document.activeElement
    if (active instanceof HTMLElement && active !== document.body) return
    emit('closed')
  }, 0)
}

/**
 * The bar's keys are hints of the ShortcutBar that are also buttons: no border, a `tile` fill on
 * hover, and the app's focus ring. Below 640px each takes presses 12px above and below itself,
 * 44px in all, as a Button's `reach` does; the rows of keys sit 24px apart so no two meet.
 */
const KEY =
  'relative inline-flex cursor-pointer items-center gap-1.5 rounded-sm leading-5 whitespace-nowrap text-ink-secondary hover:bg-tile hover:text-ink max-sm:after:absolute max-sm:after:inset-x-0 max-sm:after:-inset-y-3'
</script>

<template>
  <DialogRoot :open="open" @update:open="onOpenChange">
    <DialogPortal>
      <DialogContent
        v-if="shot"
        ref="content"
        tabindex="-1"
        class="bg-canvas text-ink fixed inset-0 z-10 flex flex-col outline-none"
        data-part="large-view"
        @escape-key-down="onEscape"
        @open-auto-focus="onOpenAutoFocus"
        @close-auto-focus="onCloseAutoFocus"
      >
        <DialogTitle class="sr-only">{{ copy.large.label(shot.name) }}</DialogTitle>
        <!-- As the contact sheet pins it under its header: a change that wasn't saved. Past half
             the window's height the block scrolls in itself, so the photo still shows. -->
        <div
          v-if="sheet.refusals.length > 0 || sheet.problem"
          class="bg-canvas border-line grid max-h-[50dvh] flex-none gap-3 overflow-y-auto border-b p-3"
          data-part="large-unsaved"
        >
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
        <div class="grid min-h-0 flex-1 place-items-center [container-type:size]">
          <InlineError v-if="previewFailed" :copy="copy.errors.preview(shot.name)">
            <AppButton @click="retryPreview">{{ copy.tile.retryPreview }}</AppButton>
          </InlineError>
          <!-- Fitted whole, with space-4 round it. A click goes back, as E and Esc do: a pointer's
               way, beside the bar's Back button and the keys. -->
          <!-- eslint-disable-next-line vuejs-accessibility/click-events-have-key-events, vuejs-accessibility/no-static-element-interactions -->
          <figure
            v-else
            class="relative aspect-3/2 w-[min(calc(100cqw-32px),calc((100cqh-32px)*1.5))] cursor-zoom-out"
            data-part="large-photo"
            @click="sheet.closeLarge()"
          >
            <img
              v-if="shot.preview_url"
              :key="`${shot.id}-${previewAttempt}`"
              v-bind="image"
              :alt="shot.name"
              draggable="false"
              class="absolute inset-0 block size-full rounded-xs object-contain"
              @load="photoLoaded"
              @error="pictureMissed"
            />
            <CompositionOverlay
              v-if="overlay && overlays.layer"
              :overlay="overlay"
              :layer="overlays.layer"
              :reasons="reasons"
              :aspect="photoAspect"
            />
            <div
              v-if="!shot.preview_url"
              class="text-ink-secondary absolute inset-0 grid place-content-center justify-items-center gap-1 p-4 text-center"
              data-part="large-no-photo"
            >
              <span
                v-if="video"
                class="bg-canvas text-ink border-control-border mb-1 inline-flex size-7.5 items-center justify-center rounded-full border"
                data-part="play"
              >
                <StateGlyph name="video" class="ml-0.5" />
              </span>
              <p>{{ gone }}</p>
            </div>
            <span
              v-if="video && shot.preview_url"
              class="bg-canvas text-ink absolute top-1/2 left-1/2 -mt-3.75 -ml-3.75 inline-flex size-7.5 items-center justify-center rounded-full"
              data-part="play"
            >
              <StateGlyph name="video" class="ml-0.5" />
            </span>
          </figure>
        </div>

        <!-- The screen's toast moves in here, just above the bar (UndoToast.vue). -->
        <div :ref="placeToast" class="contents" data-part="large-toast"></div>

        <footer
          class="border-line bg-canvas flex flex-none flex-wrap items-center gap-x-4 gap-y-1.5 border-t px-3 py-2 max-sm:pb-3 sm:px-5"
          data-part="large-bar"
        >
          <!-- The photo is the plain one then. Heard as it comes, as the shot's words below are. -->
          <div role="status" class="contents">
            <EditProblem
              v-if="shot.edited_pictures?.problem"
              :problem="shot.edited_pictures.problem"
              class="min-w-0 basis-full"
            />
          </div>
          <!-- The shot in words: the dialog's description, read again after every move. -->
          <DialogDescription
            as="p"
            aria-live="polite"
            aria-atomic="true"
            class="mr-auto inline-flex min-w-0 items-baseline gap-3 whitespace-nowrap max-sm:flex-wrap max-sm:gap-y-0.5"
            data-part="large-id"
          >
            <span class="code min-w-0 truncate">
              <span class="mr-1.5">{{ shot.frame }}</span>
              <span class="text-ink-secondary font-normal">{{ shot.name }}</span>
            </span>
            <span
              v-if="state"
              class="inline-flex items-center gap-1 self-center"
              :class="{
                'caption-strong text-keep': isKept(shot),
                'caption text-ink-secondary': !isKept(shot),
              }"
              data-part="state"
            >
              <StateGlyph v-if="state.glyph" :name="state.glyph" />{{ state.word
              }}<ShotStars v-if="stars !== null" :stars="stars" class="ml-0.5" />
            </span>
            <span v-if="editTagOf(shot)" class="caption text-ink-secondary" data-part="edited">{{
              editTagOf(shot)
            }}</span>
            <span v-if="place" class="caption text-ink-secondary">{{ place }}</span>
          </DialogDescription>
          <div class="flex flex-wrap gap-x-4 gap-y-1.5 max-sm:gap-y-6">
            <span class="caption text-ink-secondary inline-flex items-center gap-1.5 leading-5!">
              <!-- Each name starts with the key it shows (WCAG 2.5.3, label in name). A held ⏎ on
                   any of the bar's buttons presses it once. -->
              <button
                id="large-next"
                @keydown="dropHeldEnter"
                type="button"
                :class="KEY"
                :aria-label="`${nextKey} ${copy.large.next}`"
                @click="sheet.move(1)"
              >
                <KeyCap :k="nextKey" />
              </button>
              <button
                id="large-previous"
                @keydown="dropHeldEnter"
                type="button"
                :class="[KEY, '-ml-0.5']"
                :aria-label="`${previousKey} ${copy.large.previous}`"
                @click="sheet.move(-1)"
              >
                <KeyCap :k="previousKey" />
              </button>
              {{ copy.keys.nextAndPrevious }}
            </span>
            <template v-if="deciding">
              <button
                id="large-keep"
                @keydown="dropHeldEnter"
                type="button"
                :class="[KEY, 'caption']"
                @click="sheet.decideAndMove('keep')"
              >
                <KeyCap k="P" />{{ copy.keys.keep }}
              </button>
              <button
                id="large-clear"
                @keydown="dropHeldEnter"
                type="button"
                :class="[KEY, 'caption']"
                @click="sheet.decideAndMove('undecided')"
              >
                <KeyCap k="U" />{{ copy.keys.clear }}
              </button>
              <!-- The stars: a phone sets them under the shot detail, so below 640px they are absent. -->
              <span
                class="caption text-ink-secondary inline-flex items-center gap-1.5 leading-5! max-sm:hidden"
              >
                <span class="inline-flex items-center gap-1">
                  <KeyCap :k="CAPS.one.k" />{{ copy.keys.to }}<KeyCap :k="CAPS.five.k" />
                </span>
                <RatingControl
                  id="large-stars"
                  :name="shot.name"
                  :rating="stars"
                  size="bar"
                  @rate="sheet.rateAndMove($event)"
                />
              </span>
            </template>
            <template v-if="canEdit">
              <button
                id="large-turn"
                @keydown="dropHeldEnter"
                type="button"
                :class="[KEY, 'caption']"
                @click="turnPhoto"
              >
                <KeyCap :k="CAPS.r.k" />{{ copy.keys.turn }}
              </button>
              <button
                id="large-auto-exposure"
                @keydown="dropHeldEnter"
                type="button"
                :class="[KEY, 'caption']"
                @click="autoExposure"
              >
                <KeyCap :k="CAPS.a.k" />{{ copy.keys.autoExposure }}
              </button>
            </template>
            <button
              v-if="canEdit"
              id="large-edit"
              @keydown="dropHeldEnter"
              type="button"
              :class="[KEY, 'caption']"
              @click="openEdit"
            >
              <KeyCap :k="copy.edit.keycap.k" :name="copy.edit.keycap.name" />{{ copy.edit.key }}
            </button>
            <button
              id="large-back"
              @keydown="dropHeldEnter"
              type="button"
              :class="[KEY, 'caption']"
              @click="sheet.closeLarge()"
            >
              <KeyCap k="E" /><KeyCap k="Esc" class="-ml-0.5" />{{ copy.keys.back }}
            </button>
          </div>
        </footer>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>
