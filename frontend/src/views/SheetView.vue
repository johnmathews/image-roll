<script setup lang="ts">
/**
 * The contact sheet of one roll: the header with its counts and Approve roll, the groups, the
 * keys, the toast and, on a phone, the action bar. A click or a tap on the focused shot opens
 * it, as ⏎ and the bar's "Open shot" do. E shows the focused shot in the large view, over this
 * screen; the keys here keep working there. 1 to 5 rate the focused shot and 0 clears its
 * stars, then focus moves on, as P does (mockup 261216-star-ratings). R turns the focused photo and A
 * sets its exposure, and focus stays (mockup 261228-turn-and-auto).
 *
 * "Suggestions" in the header shows the panel of the scoring weights (mockup 261217-weight-sliders,
 * A): beside the sheet at 1000px and wider, above it below that. While a slider is moved the sheet
 * shows the preview's suggestions, with nothing saved.
 *
 * The photo size, a row for each group and Kept only (mockup 261229-rows-and-picks) change how the
 * sheet shows and nothing else (docs/frontend.md §5.2).
 */
import { computed, nextTick, onBeforeUnmount, useTemplateRef, watch } from 'vue'
import { useRouter } from 'vue-router'

import AppButton from '@/components/AppButton.vue'
import ApproveRoll from '@/components/ApproveRoll.vue'
import ContactSheet from '@/components/ContactSheet.vue'
import EmptyState from '@/components/EmptyState.vue'
import FinishedPhotosMessages from '@/components/FinishedPhotosMessages.vue'
import InlineError from '@/components/InlineError.vue'
import LargeView from '@/components/LargeView.vue'
import NotInImmich from '@/components/NotInImmich.vue'
import PhoneActionBar from '@/components/PhoneActionBar.vue'
import RefusedDecisions from '@/components/RefusedDecisions.vue'
import SheetControls from '@/components/SheetControls.vue'
import SheetHeader from '@/components/SheetHeader.vue'
import ShortcutBar, { type KeyHint } from '@/components/ShortcutBar.vue'
import SlidersToast from '@/components/SlidersToast.vue'
import UndoToast from '@/components/UndoToast.vue'
import WeightsPanel from '@/components/WeightsPanel.vue'
import { useFinishedPhotos } from '@/composables/finishedPhotos'
import { useEditShortcut } from '@/composables/openEdit'
import { useQuickPictures } from '@/composables/quickPictures'
import { useReadyToEdit } from '@/composables/readyToEdit'
import { isLow, useSheetLayout } from '@/composables/sheetLayout'
import {
  approveByKey,
  onControl,
  paletteKeycap,
  starKeys,
  useShortcuts,
} from '@/composables/shortcuts'
import * as copy from '@/lib/copy'
import { CAPS, keycap } from '@/lib/keymap'
import { LAYER_KEYS, type LayerId } from '@/lib/overlay'
import { rollFailure } from '@/lib/failures'
import {
  analysisById,
  blurryCount,
  groupsWithAChoice,
  overlaySections,
  pickChanges,
  rankedCount,
} from '@/lib/tuning'
import { useRollsStore } from '@/stores/rolls'
import { useOverlayStore } from '@/stores/overlay'
import { useEditStore } from '@/stores/edit'
import { useReadyStore } from '@/stores/readyToEdit'
import { useSheetStore } from '@/stores/sheet'
import { hasSuggestions, useTuningStore } from '@/stores/tuning'

const props = defineProps<{ name: string }>()

const sheet = useSheetStore()
const edit = useEditStore()
const rolls = useRollsStore()
const tuning = useTuningStore()
const router = useRouter()
const grid = useTemplateRef<InstanceType<typeof ContactSheet>>('grid')

watch(
  () => props.name,
  (name) => void sheet.load(name),
  { immediate: true },
)

const ready = computed(() => sheet.status === 'ready' && sheet.roll !== null)
/** The roll as the roll list has it, for the header while the roll itself loads. */
const listed = computed(() => rolls.rolls.find((roll) => roll.name === props.name) ?? null)
/** The counts while the roll loads come from the roll list, so the header does not jump. */
const counts = computed(() => (ready.value ? sheet.counts : (listed.value?.counts ?? null)))

const loadFailure = computed(() =>
  sheet.status === 'missing'
    ? copy.errors.unknownRoll(props.name)
    : sheet.status === 'failed' && sheet.loadError
      ? rollFailure(props.name, sheet.loadError)
      : null,
)

/** True once the roll is approved. While it loads, the roll list says. */
const pastReview = computed(() => {
  const roll = ready.value ? sheet.roll : rolls.rolls.find((each) => each.name === props.name)
  return roll ? !roll.reviewable : false
})

/** The files immich-go left out of an uploaded or closed roll's upload. None before that. */
const notInImmich = computed(() => (ready.value ? (sheet.roll?.not_in_immich?.files ?? []) : []))

/** How many kept photos Edit opens at once, while the roll is in review (§12.2). */
useReadyToEdit()
const readyStore = useReadyStore()
const readyCount = computed(() =>
  ready.value && sheet.reviewable && readyStore.of?.roll === props.name ? readyStore.shown : null,
)

/** The finished photos of the roll's edits, followed while the server makes them (§12.1). */
const finished = useFinishedPhotos()
const finishedProblem = computed(() => {
  const photos = ready.value ? finished.photos.value : null
  if (photos === null) return null
  return photos.failures.length > 0 ||
    photos.not_started !== null ||
    finished.failure.value !== null
    ? photos
    : null
})
/** After the press the button can be gone with its message. Focus goes back to the shot then. */
async function retryFinished(): Promise<void> {
  await finished.retry()
  await nextTick()
  if (document.activeElement === document.body) grid.value?.focusCurrent('stay')
}

/** What an approved roll's upload needs, when it needs anything. */
const uploadProblem = computed(() => {
  const roll = sheet.roll
  // Only an approved roll waits for an upload. Every later state has had it.
  if (!roll || roll.state !== 'approved') return null
  if (roll.upload.status === 'failed') {
    return copy.errors.upload(roll.name, sheet.figures.kept, roll.upload.reason)
  }
  return roll.upload.reason ? copy.errors.uploadWaiting(roll.upload.reason) : null
})

/** The button stands there while the roll loads too, so that nothing moves as it comes. */
const weighable = computed(() => hasSuggestions(ready.value ? sheet.roll : listed.value))
const weightsShown = computed(() => ready.value && weighable.value && tuning.open)

const layout = useSheetLayout()
const approving = computed(() => sheet.approval.step !== 'idle')
const noneKept = computed(() => ready.value && sheet.keptOnly && sheet.order.length === 0)

// The weights load the first time the panel shows. The preview ranks the roll on screen, and
// only while the panel shows: closing it puts the saved suggestions back on the sheet.
watch(
  weightsShown,
  (shown) => {
    if (shown && tuning.status === 'idle') void tuning.load()
  },
  { immediate: true },
)
watch(
  () => (weightsShown.value ? props.name : null),
  (name) => tuning.setRoll(name),
  { immediate: true },
)
onBeforeUnmount(() => tuning.setRoll(null))

/** The preview of the roll on screen, while the panel shows it. */
const previewed = computed(() =>
  weightsShown.value && tuning.roll === props.name ? tuning.previewed : null,
)
const pickMoves = computed(() =>
  previewed.value ? pickChanges(sheet.groups, previewed.value.groups) : [],
)
/** The sheet's groups with the preview's suggestions over them, or as the server ranked them. */
const sections = computed(() =>
  previewed.value
    ? overlaySections(sheet.sections, analysisById(previewed.value), pickMoves.value)
    : sheet.sections,
)
const blurry = computed(() => {
  if (!previewed.value) return null
  const now = blurryCount(previewed.value)
  const was = blurryCount({ groups: sheet.groups, not_scored: sheet.notScored })
  return now === was ? null : { now, was, shots: rankedCount(sheet.groups) }
})

function open(id: number | null = sheet.focused?.id ?? null): void {
  if (id === null) return
  sheet.focus(id)
  void router.push({ name: 'shot', params: { name: props.name, id } })
}

const { canEdit, openEdit, turnPhoto, autoExposure } = useEditShortcut()
useQuickPictures()
const key = paletteKeycap()
/** True while P, X and Z act: the roll is in review and Approve roll is not between presses. */
const deciding = computed(() => sheet.reviewable && sheet.approval.step === 'idle')
/** The keys come from the keyboard map (lib/keymap.ts), in the ShortcutBar's order. */
const hints = computed<KeyHint[]>(() => [
  { keys: [keycap('nextShot'), keycap('previousShot')], does: copy.keys.move },
  ...(deciding.value
    ? [
        { keys: [keycap('keep')], does: copy.keys.keep },
        { keys: [keycap('reject')], does: copy.keys.reject },
        // 0 is left out: the bar would take two rows (ShortcutBar/README.md).
        { keys: [CAPS.one, CAPS.five], does: copy.keys.rate, range: true },
      ]
    : []),
  { keys: [keycap('fullScreen')], does: copy.keys.fullScreen },
  { keys: [keycap('open')], does: copy.keys.open },
  ...(canEdit.value ? [{ keys: [keycap('edit')], does: copy.edit.key }] : []),
  { keys: [keycap('smallerPhotos'), keycap('largerPhotos')], does: copy.header.size },
  ...(approving.value ? [] : [{ keys: [keycap('keptOnly')], does: copy.header.keptOnly }]),
  ...(sheet.keptOnly ? [] : [{ keys: [keycap('groupRows')], does: copy.header.rows }]),
  { keys: [keycap('shortcuts')], does: copy.keys.shortcuts },
  { keys: [key], does: copy.keys.commands },
])

/** A press of Approve roll itself: focus goes to Cancel, as ⇧A's goes to the confirm button. */
function beginByPointer(): void {
  approveByKey.value = false
  sheet.beginApprove()
}

/** Runs a key's action and keeps the browser from also scrolling or clicking. */
const taking =
  (action: (held: boolean) => void) =>
  (event: KeyboardEvent): void => {
    if (!ready.value) return
    event.preventDefault()
    action(event.repeat)
  }

/**
 * The rows (J, K and the arrows ↓ ↑), ⏎ and the keys for how the sheet shows belong to the sheet: in
 * the large view they do nothing.
 */
const onSheet =
  (action: (held: boolean) => void) =>
  (event: KeyboardEvent): void => {
    if (sheet.large) return
    taking(action)(event)
  }

const next = taking((held) => sheet.move(1, held))
const previous = taking((held) => sheet.move(-1, held))
const below = onSheet((held) => grid.value?.moveRow(1, held))
const above = onSheet((held) => grid.value?.moveRow(-1, held))
const larger = onSheet(layout.grow)
const reject = taking(() => sheet.decideAndMove('undecided'))

/**
 * O, S and D show a layer of the composition overlay in the large view, on a shot that has one or
 * whose overlay is still on its way. The sheet itself is never drawn over, and the layer goes
 * when the view closes over it.
 */
const overlays = useOverlayStore()
const showing =
  (layer: LayerId) =>
  (event: KeyboardEvent): void => {
    if (!sheet.large || !overlays.takesKeys(sheet.focused)) return
    event.preventDefault()
    overlays.toggle(layer)
  }
watch(
  () => sheet.large,
  (open) => {
    if (!open) overlays.hide()
  },
)

// The moves are vim's beside the arrows (brand-design.md §10, call 87).
useShortcuts({
  l: next,
  h: previous,
  ArrowRight: next,
  ArrowLeft: previous,
  j: below,
  k: above,
  ArrowDown: below,
  ArrowUp: above,
  p: taking(() => sheet.decideAndMove('keep')),
  x: reject,
  u: reject,
  '-': onSheet(layout.shrink),
  '=': larger,
  '+': larger,
  f: onSheet(() => sheet.toggleKeptOnly()),
  v: onSheet(() => {
    if (!sheet.keptOnly) layout.toggleRows()
  }),
  z: taking(() => void sheet.undo()),
  'shift+z': taking(() => void sheet.redo()),
  ...starKeys(taking, (stars) => sheet.rateAndMove(stars)),
  e: taking(() => (sheet.large ? sheet.closeLarge() : sheet.openLarge())),
  [LAYER_KEYS.objects]: showing('objects'),
  [LAYER_KEYS.mask]: showing('mask'),
  [LAYER_KEYS.depth]: showing('depth'),
  Enter: (event) => {
    // ⏎ on a button presses the button. Anywhere else it opens the focused shot.
    if (!ready.value || sheet.large || onControl(event)) return
    event.preventDefault()
    open()
  },
  // In the large view Esc is the dialog's.
  Escape: (event) => {
    if (sheet.large) return
    if (sheet.approval.step !== 'confirming' && sheet.approval.step !== 'confirmingNothing') return
    event.preventDefault()
    sheet.cancelApprove()
    if (isLow()) void backToShot()
  },
})

// The large view lives over this screen only, and the overlay's layer with it.
onBeforeUnmount(() => {
  sheet.closeLarge()
  overlays.hide()
})

/**
 * After Esc in a low window, where Approve roll scrolls with the photos: back to the photo that the
 * keys act on, once ApproveRoll has given its own button the focus. Not after a press on Cancel, for
 * the photos would move under the pointer and a double click would reject one. Nor after a step that
 * cancelled itself, whose reason is at the top.
 */
async function backToShot(): Promise<void> {
  await nextTick()
  await nextTick()
  grid.value?.focusCurrent()
}

/** Show shot: focus goes to the refused decision's shot, and the sheet scrolls to it. */
function showRefused(id: number): void {
  sheet.showRefusal(id)
  void nextTick(() => grid.value?.focusCurrent('center'))
}

// A confirm step that closed by itself leaves Approve roll switched off, and a switched-off
// button cannot hold focus. Focus goes back to the shot.
watch(
  () => sheet.approval.step,
  (step, before) => {
    if (step === 'idle' && before !== 'approving' && sheet.blocked > 0) {
      void nextTick(() => grid.value?.focusCurrent())
    }
  },
)

// When the approval ends, its buttons are gone. Focus goes back to the shot.
watch(
  () => sheet.reviewable,
  (reviewable, before) => {
    if (before && !reviewable) void nextTick(() => grid.value?.focusCurrent())
  },
)
</script>

<template>
  <div
    class="low:[container-type:size] roomy:overflow-hidden flex min-h-0 flex-1 flex-col overflow-y-auto"
    data-part="sheet-scroll"
  >
    <SheetHeader :name="name" :counts="counts" :past-review="pastReview" :ready="readyCount">
      <template v-if="!loadFailure" #controls>
        <SheetControls
          :kept-only="sheet.keptOnly"
          :approving="approving"
          :suggestions="weighable ? tuning.open : null"
          @kept-only="sheet.toggleKeptOnly()"
          @suggestions="tuning.toggle()"
        />
      </template>
      <ApproveRoll
        v-if="ready && sheet.roll"
        :roll="sheet.roll"
        :step="sheet.approval.step"
        :figures="sheet.figures"
        :showing="sheet.approval.showing"
        :blocked="sheet.blocked"
        :just-approved="sheet.approval.justApproved"
        :focus-confirm="approveByKey"
        :left="finished.left.value"
        @begin="beginByPointer()"
        @cancel="sheet.cancelApprove()"
        @confirm="sheet.confirmApprove()"
        @toggle-not-kept="sheet.toggleNotKept()"
      />
      <!-- While the roll loads, the button and its line keep their room, so nothing jumps. The
           line is a list as tall as its facts, so the roll list's figures draw it, unseen.
           Tests wait for the tiles (openSheet) before reading the real ApproveRoll's parts. -->
      <div
        v-else-if="sheet.status === 'loading' && listed"
        class="invisible contents"
        aria-hidden="true"
        inert
        data-part="approve-placeholder"
      >
        <ApproveRoll
          :roll="listed"
          step="idle"
          :figures="copy.approveFigures(listed.counts, listed.retention_days)"
          showing="all"
          :blocked="0"
          :just-approved="false"
        />
      </div>
      <template v-else-if="sheet.status === 'loading'">
        <span class="sheet-act invisible h-7 w-28" aria-hidden="true"></span>
        <p class="sheet-note caption invisible" aria-hidden="true">&nbsp;</p>
      </template>
    </SheetHeader>

    <!-- The weights' panel sits beside the sheet from 1000px, and above it below that, where
         the two scroll as one from 640px. With the panel closed the sheet scrolls as before.
         In a low window all of it scrolls as one, and the panel beside the sheet in itself. -->
    <div
      class="roomy:min-h-0 roomy:flex-1 flex flex-col lg:flex-row"
      :class="weightsShown ? 'roomy:max-lg:overflow-y-auto' : ''"
      data-part="sheet-body"
    >
      <WeightsPanel
        v-if="weightsShown"
        class="low:lg:sticky low:lg:top-0 low:lg:max-h-[100cqh] low:lg:self-start lg:order-last"
        :changes="pickMoves"
        :total="groupsWithAChoice(sheet.groups)"
        :blurry="blurry"
        :reread="sheet.refresh"
      />
      <!-- While a toast shows, the focused tile scrolls clear of it (data-toast, ShotTile). -->
      <div
        class="flex-none"
        :class="
          weightsShown
            ? 'roomy:lg:min-h-0 roomy:lg:overflow-y-auto lg:min-w-0 lg:flex-1'
            : 'roomy:min-h-0 roomy:overflow-y-auto sm:flex-1 lg:min-w-0'
        "
        data-part="sheet-region"
        :data-toast="sheet.toast ? '' : undefined"
      >
        <!-- Pinned: a change that wasn't saved stays in view while the sheet scrolls under it.
           Past half the window's height the block scrolls in itself, so the sheet still shows.
           While the large view covers the sheet, the view shows it instead: one copy a page. -->
        <div
          v-if="(sheet.refusals.length > 0 || sheet.problem) && !sheet.large"
          class="bg-canvas border-line sticky top-0 z-10 grid max-h-[50dvh] gap-3 overflow-y-auto border-b px-3 py-3 sm:px-6"
          data-part="unsaved"
        >
          <RefusedDecisions
            :refusals="sheet.refusals"
            @retry="sheet.retryRefusal($event)"
            @show="showRefused($event)"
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
        <!-- Under the header, where a refused decision's message sits, and scrolls with the sheet:
           the files immich-go left out. It has no Dismiss, because the fact does not change. -->
        <div v-if="notInImmich.length > 0" class="px-3 pt-3 sm:px-6">
          <NotInImmich :key="name" :files="notInImmich" />
        </div>
        <div
          v-if="
            loadFailure ||
            sheet.approval.failed ||
            uploadProblem ||
            finishedProblem ||
            (ready && sheet.roll?.state === 'ingested')
          "
          class="grid gap-3 px-3 pt-3 sm:px-6 sm:pt-4"
        >
          <InlineError v-if="loadFailure" :copy="loadFailure">
            <AppButton v-if="sheet.status === 'failed'" @click="sheet.load(name)">
              {{ copy.errors.retryRoll }}
            </AppButton>
            <AppButton v-else :to="{ name: 'rolls' }">{{ copy.actions.showRolls }}</AppButton>
          </InlineError>
          <InlineError v-if="sheet.approval.failed" :copy="sheet.approval.failed" />
          <InlineError v-if="uploadProblem" :copy="uploadProblem" />
          <FinishedPhotosMessages
            v-if="finishedProblem && sheet.roll"
            :key="name"
            :photos="finishedProblem"
            :roll="sheet.roll"
            :retrying="finished.retrying.value"
            :failure="finished.failure.value"
            @retry="retryFinished()"
          />
          <EmptyState v-if="ready && sheet.roll?.state === 'ingested'">
            {{ copy.empty.notAnalysed }} {{ copy.empty.notAnalysedCommand }}
            <code class="font-mono text-xs wrap-anywhere">{{
              copy.empty.analyseCommand(name)
            }}</code>
          </EmptyState>
        </div>

        <!-- Said once, when the last finished photo arrives. The line in the header is silent. -->
        <p class="sr-only" role="status" data-part="finished-photos-said">
          {{ finished.said.value }}
        </p>
        <p
          v-if="ready && sheet.approval.showing === 'notKept'"
          class="caption text-ink-secondary px-3 pt-3 sm:px-6 sm:pt-4"
          role="status"
          data-part="showing"
        >
          {{ copy.approve.showing(sheet.figures) }}
        </p>
        <p
          v-if="ready && sheet.keptOnly && !noneKept"
          class="caption text-ink-secondary px-3 pt-3 sm:px-6"
          role="status"
          data-part="showing"
        >
          {{ copy.header.showingKept(sheet.order.length) }}
        </p>
        <div v-if="noneKept" class="p-3 sm:px-6 sm:pt-4" role="status" data-part="none-kept">
          <EmptyState>
            {{ copy.empty.noneKept }}
            <template #action>
              <AppButton id="show-all-photos" @click="sheet.toggleKeptOnly()">
                {{ copy.empty.showAllPhotos }}
              </AppButton>
            </template>
          </EmptyState>
        </div>
        <ContactSheet
          v-if="ready"
          v-show="!noneKept"
          ref="grid"
          :photo="layout.size.value"
          :rows="layout.rows.value"
          :kept-only="sheet.keptOnly"
          :sections="sections"
          :focused-id="sheet.focusedId"
          :notes="sheet.notes"
          @pick="sheet.goTo($event)"
          @focus="(id, held) => sheet.goTo(id, held)"
          @open="open($event)"
        />
        <p
          v-else-if="sheet.status === 'loading'"
          class="caption text-ink-secondary px-3 py-4 sm:px-6"
          role="status"
        >
          {{ copy.detail.loading }}
        </p>
      </div>
    </div>
  </div>

  <!-- While the large view is open this one toast moves into it, above its bar. -->
  <!-- One toast at a time: a save of an edit that failed comes first, in SlidersToast. -->
  <UndoToast
    v-if="!edit.notSaved"
    :toast="sheet.toast"
    @undo="sheet.undo()"
    @redo="sheet.redo()"
    @dismiss="sheet.dismissToast($event)"
  />
  <SlidersToast />
  <ShortcutBar class="roomy:flex hidden" :hints="hints" />
  <LargeView @closed="grid?.focusCurrent()" />
  <!-- Open shot works on every roll, so the bar stays when Keep shot has gone. -->
  <PhoneActionBar
    v-if="ready && sheet.focused !== null"
    class="sm:hidden"
    :deciding="deciding"
    :kept="sheet.focused?.decision === 'keep'"
    :can-edit="canEdit"
    can-open
    @keep="sheet.decideAndMove('keep')"
    @clear="sheet.decideAndMove('undecided')"
    @open="open()"
    @edit="openEdit"
    @turn="turnPhoto"
    @auto="autoExposure"
  />
</template>
