<script setup lang="ts">
/**
 * One photo with its preset, its tones and its crop, over the whole window
 * (components/EditView/README.md, docs/frontend.md §18). The store holds the edit, `EditPanel` its
 * controls, and `composables/editPhoto.ts` draws the photo.
 *
 * The view itself has the focus, so the keys work without a control in focus. A press gives it back,
 * and in crop mode the crop stands in for the view.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useTemplateRef, watch } from 'vue'
import { useRouter } from 'vue-router'

import AppButton from '@/components/AppButton.vue'
import CropOverlay from '@/components/CropOverlay.vue'
import EditPanel from '@/components/EditPanel.vue'
import InlineError from '@/components/InlineError.vue'
import KeyCap from '@/components/KeyCap.vue'
import ShortcutBar, { type KeyHint } from '@/components/ShortcutBar.vue'
import UndoToast from '@/components/UndoToast.vue'
import { useEditPhoto } from '@/composables/editPhoto'
import { editCommands } from '@/composables/openEdit'
import { usePhone } from '@/composables/phone'
import { onControl, useShortcuts } from '@/composables/shortcuts'
import * as copy from '@/lib/copy'
import { swapped, withRatio } from '@/lib/crop'
import { lookOf } from '@/lib/drawing'
import {
  type EditSlider,
  SHAPE_SLIDERS,
  TONE_SLIDERS,
  formatWord,
  putBack,
  quarters,
  shapeOf,
  sizeWord,
  sliderValue,
  stops,
  turnedLying,
  withSlider,
} from '@/lib/edit'
import { serverSays } from '@/lib/failures'
import { CAPS, undoCap } from '@/lib/keymap'
import { isVideo } from '@/lib/navigation'
import { NO_CROP, RATIOS, type Shape, cut, turned } from '@/lib/shape'
import { END_POINTS } from '@/lib/tone'
import { type EditTab, useEditStore } from '@/stores/edit'
import { useSheetStore } from '@/stores/sheet'
import type { ChangeKind } from '@/stores/sliders'

const props = defineProps<{ name: string; id: string }>()

const E = copy.edit
const edit = useEditStore()
const sheet = useSheetStore()
const router = useRouter()
const phone = usePhone()

const shotId = computed(() => (/^\d+$/.test(props.id) ? Number(props.id) : null))
/** The photo is there, and it is one of the roll in the address. */
const ready = computed(() => edit.status === 'ready' && edit.shot?.roll === props.name)

const view = useTemplateRef<HTMLElement>('view')
const stage = useTemplateRef<HTMLElement>('stage')
const canvas = useTemplateRef<HTMLCanvasElement>('canvas')
const overlay = useTemplateRef<InstanceType<typeof CropOverlay>>('overlay')

const original = ref(false)
const clipping = ref(false)

// ---- The parts of the panel -----------------------------------------------------------------

/** The part on screen. Clipping has a tab of its own on a phone alone, and crop mode is a tab there. */
const tab = computed<EditTab>(() => {
  if (edit.cropping) return 'crop'
  return edit.tab === 'clipping' && !phone.value ? 'curve' : edit.tab
})
function toTab(to: EditTab): void {
  if (to === 'crop') return beginCrop()
  if (edit.cropping) applyCrop()
  edit.tab = to
}
const TABS = {
  wide: ['preset', 'light', 'curve'],
  phone: ['preset', 'light', 'curve', 'clipping', 'crop'],
} as const
function nextTab(): void {
  const all: readonly EditTab[] = phone.value ? TABS.phone : TABS.wide
  toTab(all[(all.indexOf(tab.value) + 1) % all.length]!)
}

const setOf = computed<readonly EditSlider[]>(() => {
  if (tab.value === 'light') return TONE_SLIDERS
  if (tab.value === 'curve' || tab.value === 'clipping') return END_POINTS
  return tab.value === 'crop' ? SHAPE_SLIDERS : []
})
const lastChosen = ref<EditSlider | null>(null)
/** The slider that the arrows move. Crop mode has one only while it is in focus. */
const chosen = computed<EditSlider | null>(() => {
  const set = setOf.value
  if (lastChosen.value !== null && set.includes(lastChosen.value)) return lastChosen.value
  return tab.value === 'crop' ? null : (set[0] ?? null)
})

// ---- The stage --------------------------------------------------------------------------------

/** The line above the photo when it is not the edited one. */
const showing = computed(() => {
  if (original.value || photo.standsIn.value) {
    const { raw, camera } = edit.files
    // A JPG alone needs no name while it is drawn. In place of a drawing it says what it is.
    const named = camera !== null && (raw !== null || photo.standsIn.value)
    return E.showing.original(named ? formatWord(camera) : null)
  }
  return clipping.value ? E.showing.clipped : ''
})

const stageSize = ref({ width: 0, height: 0 })
let watching: ResizeObserver | null = null
watch(stage, (now) => {
  watching?.disconnect()
  // jsdom has none, and lays nothing out either.
  if (now === null || typeof ResizeObserver === 'undefined') return
  watching = new ResizeObserver(([entry]) => {
    if (entry)
      stageSize.value = { width: entry.contentRect.width, height: entry.contentRect.height }
  })
  watching.observe(now)
})
/** The room round the photo: `space-8`, and on a phone `space-3`, with the line above clear of it. */
const room = computed(() => {
  const { width, height } = stageSize.value
  const across = phone.value ? 24 : 64
  const down = phone.value && showing.value === '' ? 24 : 64
  return { width: width - across, height: height - down }
})

const photo = useEditPhoto(
  () => canvas.value,
  () => room.value,
  {
    original: () => original.value,
    clipping: () => clipping.value && !original.value && !edit.cropping,
    counting: () => tab.value === 'curve',
    presets: () => ready.value && tab.value === 'preset',
  },
)
const { state, canvasKey, placing, cropPlacing, lies } = photo
/** The canvas has the photo, also while a preset is on its way over the picture before it. */
const drawn = computed(
  () =>
    state.value.name === 'ready' ||
    state.value.name === 'partial' ||
    (state.value.name === 'loading' && state.value.what === 'preset'),
)
const drawingError = computed(() => (state.value.name === 'failed' ? state.value.error : null))

const cameraPicture = photo.camera

/** The file on show: the camera's own while the original is, and while nothing is drawn. */
const fileName = computed(() => {
  const { raw, camera } = edit.files
  const onRaw = edit.source === 'raw' && !original.value && !photo.standsIn.value
  return ((onRaw ? raw : camera) ?? raw)?.name ?? ''
})

const onCameraLoad = ({ target }: Event): void => {
  if (!(target instanceof HTMLImageElement) || target.naturalWidth === 0) return
  const { naturalWidth: width, naturalHeight: height } = target
  photo.cameraLoaded(target.getAttribute('src') ?? '', { width, height })
}

const size = computed(() => {
  if (lies.value === null || photo.full.value === null) return null
  const { frame, place } = lies.value
  return sizeWord(cut(shapeOf(edit.document), photo.full.value, frame, place))
})
/** The preset's own look, which the curve and the points start from. */
const look = computed(() => {
  const drawing = edit.raw?.drawing
  return drawing ? (lookOf(drawing, edit.document.preset)?.look ?? null) : null
})

// ---- What a hand or a key does ------------------------------------------------------------------

function change(...what: Parameters<typeof edit.change>): void {
  original.value = false
  edit.change(...what)
}
// The curve goes to the store by itself, and ends "Show original" all the same.
watch(
  () => edit.document,
  () => (original.value = false),
)

const isShape = (slider: EditSlider): boolean =>
  (SHAPE_SLIDERS as readonly EditSlider[]).includes(slider)
const canMove = (slider: EditSlider): boolean => isShape(slider) || edit.tonesWork

function slide(slider: EditSlider, value: number, kind: ChangeKind): void {
  if (canMove(slider)) change(withSlider(edit.document, slider, value), kind)
}
/** An arrow on the chosen slider, `by` steps. */
function nudge(by: number): void {
  const slider = chosen.value
  if (slider === null) return
  slide(slider, sliderValue(edit.document, look.value, slider) + by, `key-${slider}`)
  if (!(document.activeElement instanceof HTMLInputElement)) sayValue(slider)
}
const inputOf = (slider: EditSlider): HTMLElement | null =>
  view.value?.querySelector<HTMLElement>(`#slider-${slider}`) ?? null

/** ↑ and ↓: the slider or the preset before or after. */
function step(by: 1 | -1): void {
  if (tab.value === 'preset') {
    if (!edit.tonesWork || edit.shot?.edit?.presets_off != null) return
    const all = photo.presets.value
    const at = all.indexOf(edit.document.preset)
    // A preset that is gone has no place: ↓ starts at the first, and ↑ at the last.
    const next = at === -1 ? all.at(by === 1 ? 0 : -1) : all[at + by]
    if (next !== undefined) choosePreset(next)
    return
  }
  const set = setOf.value
  if (chosen.value === null) return
  const next = set[set.indexOf(chosen.value) + by]
  if (next === undefined) return
  const onSlider = document.activeElement === inputOf(chosen.value)
  lastChosen.value = next
  if (onSlider) inputOf(next)?.focus({ preventScroll: true })
  inputOf(next)?.scrollIntoView?.({ block: 'nearest' })
  if (!onSlider) sayValue(next)
}
const choosePreset = (preset: string | null): void => change({ preset }, 'preset')

const setShape = (shape: Partial<Shape>, kind: ChangeKind = 'press'): void => change(shape, kind)
function nextRatio(): void {
  if (lies.value === null) return
  const next = RATIOS[(RATIOS.indexOf(edit.document.ratio) + 1) % RATIOS.length]!
  const { frame } = turnedLying(lies.value, edit.document.turn)
  setShape(withRatio(shapeOf(edit.document), frame, next))
}
/** R in crop mode: the photo with its crop, a quarter clockwise. Esc takes it back with the crop. */
const turnPhoto = (): void => setShape(turned(shapeOf(edit.document)))
/** A: the slider is on the Light part alone, so the exposure is said on every part. */
async function autoExposure(): Promise<void> {
  const exposure = await edit.autoExposure()
  if (exposure !== null) sayLater(() => `${E.names.exposure} ${stops(exposure)}`)
}
function back(): void {
  const slider = chosen.value
  if (slider !== null && canMove(slider)) change(putBack(slider), 'press')
}

function toggleOriginal(): void {
  original.value = !original.value
  if (original.value) clipping.value = false
}
function setClipping(shows: boolean): void {
  clipping.value = shows
  if (shows) original.value = false
}

function beginCrop(): void {
  original.value = false
  clipping.value = false
  lastChosen.value = null
  edit.beginCrop()
  toHome()
}
function applyCrop(): void {
  edit.applyCrop()
  toHome()
}
function leaveCrop(): void {
  edit.cancelCrop()
  toHome()
}
const reset = (): void => {
  original.value = false
  edit.reset()
}

// ---- What is heard ------------------------------------------------------------------------------

/** What a key did away from the focus, said once the keys rest. */
const heard = ref('')
let saying: ReturnType<typeof setTimeout> | undefined
function sayLater(words: () => string): void {
  clearTimeout(saying)
  heard.value = ''
  saying = setTimeout(() => (heard.value = words()), 500)
}
const sayValue = (slider: EditSlider): void =>
  sayLater(() => {
    const input = inputOf(slider)
    const label = view.value?.querySelector(`label[for="slider-${slider}"]`)?.textContent?.trim()
    return `${label ?? ''} ${input?.getAttribute('aria-valuetext') ?? ''}`.trim()
  })
/** In crop mode a turn is heard, and the crop's size after it. */
watch([() => edit.document.turn, size], ([turn, now], [before]) => {
  if (!edit.cropping) return
  const words = turn === before ? [] : [E.heardTurn(turn === 0 ? null : quarters(turn))]
  if (now !== null) words.push(E.cropBox(now))
  if (words.length > 0) sayLater(() => words.join(' '))
})
watch(
  () => edit.rawState,
  (now, before) => {
    if (now === 'ready' && before !== 'none' && ready.value) sayLater(() => E.notice.ready)
    // The notice can go by itself with the focus on its Retry.
    if (before === 'failed') {
      void nextTick(() => {
        if (document.activeElement === document.body) toHome()
      })
    }
  },
)
watch([original, clipping], () => (heard.value = ''))

// ---- The focus ----------------------------------------------------------------------------------

/** The view has the focus, or in crop mode the crop. */
function toHome(): void {
  void nextTick(() => {
    if (edit.cropping && overlay.value) overlay.value.focus()
    else view.value?.focus({ preventScroll: true })
  })
}
/** What a hand sets by moving or typing keeps the focus from a press. */
const KEEPS = 'input, label, [data-part="curve-point"], [data-part="crop"], [data-part="toast"]'
function afterPress(event: MouseEvent): void {
  // A press with the keyboard has no `detail`: that control was reached with Tab, and keeps it.
  if (event.detail === 0 || !(event.target instanceof Element)) return
  // The part of the panel can change height under the pointer, and the click is then on what holds
  // both the tab and what came in its place. So where the focus went counts too.
  if (event.target.closest(KEEPS) ?? document.activeElement?.closest(KEEPS)) return
  toHome()
}

/** The keys of a slider in focus that are the view's, ahead of the browser's own for it. */
function onKeydown(event: KeyboardEvent): void {
  if (event.metaKey || event.ctrlKey || event.altKey) return
  const { target } = event
  if (!(target instanceof HTMLInputElement)) return
  if (target.type === 'number') {
    // ⏎ ends the typing first. The next one saves.
    if (event.key !== 'Enter') return
    event.preventDefault()
    toHome()
    return
  }
  const by = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
  if (by !== undefined) nudge(event.shiftKey ? 5 * by : by)
  else if (event.key === 'ArrowUp') step(-1)
  else if (event.key === 'ArrowDown') step(1)
  else return
  event.preventDefault()
}

// ---- Save and leave -----------------------------------------------------------------------------

const here = { name: props.name, id: props.id }
const reopen = (): void => void router.push({ name: 'edit', params: here })

/** Back to where ⇧E was pressed, and to the sheet for who came by the address. */
function goBack(): void {
  const from = window.history.state?.back
  const sheetPath = router.resolve({ name: 'sheet', params: { name: props.name } }).fullPath
  const shotPath = router.resolve({ name: 'shot', params: here }).fullPath
  if (from === sheetPath || from === shotPath) router.back()
  else void router.replace(sheetPath)
}
async function save(): Promise<void> {
  if (edit.saving) return
  toHome()
  // True only for a reader who is still here: whoever left stays where they went.
  if (await edit.save()) goBack()
  else toHome()
}
/** Out of crop mode, or out of the view. What a save has sent is its own, so then it is the view. */
function escape(): void {
  if (edit.cropping && !edit.saving) leaveCrop()
  else goBack()
}
const cancel = (): void => (phone.value ? goBack() : escape())

// Another photo's address is another view (App.vue), so this one has its photo for good.
void sheet.load(props.name, shotId.value ?? undefined)
if (shotId.value !== null) void edit.open(shotId.value).then(toHome)

/** What can't be edited shows its photo instead, with the reason. */
const barred = computed(() => {
  if (!ready.value || sheet.status !== 'ready' || sheet.name !== props.name) return null
  if (edit.shot && isVideo(edit.shot)) return 'video'
  return !sheet.reviewable || edit.shot?.edit == null ? 'closed' : null
})
watch(
  barred,
  async (why) => {
    if (why === null) return
    await router.replace({ name: 'shot', params: here })
    if (why === 'video') sheet.say(E.noVideos, false)
    else sheet.sayReadOnly()
  },
  { immediate: true },
)

const failure = computed(() => {
  if (shotId.value === null || edit.missing) return copy.errors.unknownShot(props.id, props.name)
  if (edit.status === 'ready' && edit.shot?.roll !== props.name)
    return copy.errors.unknownShot(props.id, props.name)
  if (edit.loadError !== null) return copy.errors.shotDetails(props.id, serverSays(edit.loadError))
  return null
})
const again = (): void => {
  if (shotId.value !== null) void edit.open(shotId.value).then(toHome)
}

/**
 * The one toast on the stage: first a save of another photo that failed, then what a change did here,
 * then the changes that Cancel left on another photo. Z is this photo's own step back, so it does
 * what the button does only for the second.
 */
const toast = computed(() => {
  if (edit.notSaved !== null) {
    const { act } = edit.notSaved
    return { what: edit.notSaved, byKey: false, act: () => act?.(), dismiss: edit.dismissNotSaved }
  }
  if (edit.toast !== null || sheet.toast?.act === undefined) {
    return { what: edit.toast, byKey: true, act: edit.stepBack, dismiss: edit.dismissToast }
  }
  const undo = (): void => void sheet.undo()
  return { what: sheet.toast, byKey: false, act: undo, dismiss: sheet.dismissToast }
})

// ---- Keys ---------------------------------------------------------------------------------------

/** A key that does one thing in the view and another, or nothing, in crop mode. */
const either =
  (
    inView: ((event: KeyboardEvent) => void) | null,
    inCrop: ((event: KeyboardEvent) => void) | null,
  ) =>
  (event: KeyboardEvent): void => {
    if (!ready.value || edit.saving) return
    const run = edit.cropping ? inCrop : inView
    if (run === null) return
    event.preventDefault()
    run(event)
  }
/** With the tones off no arrow moves anything, and it scrolls the part that it is pressed in. */
const arrow =
  (inView: (event: KeyboardEvent) => void) =>
  (event: KeyboardEvent): void => {
    if (edit.cropping || edit.tonesWork) either(inView, moveCrop)(event)
  }
const steps = (by: 1 | -1) => (event: KeyboardEvent) => nudge(event.shiftKey ? 5 * by : by)
const moveCrop = (event: KeyboardEvent): void => void overlay.value?.nudge(event)
function toSlider(slider: EditSlider): void {
  lastChosen.value = slider
  inputOf(slider)?.focus({ preventScroll: true })
}
const enter = (event: KeyboardEvent): void => {
  // ⏎ on a button that Tab reached is the button's. A handle of the crop does nothing with it.
  const handle =
    event.target instanceof Element && event.target.closest('[data-part="crop-handle"]')
  if (!ready.value || (onControl(event) && !handle)) return
  event.preventDefault()
  if (edit.cropping) applyCrop()
  else void save()
}
useShortcuts({
  ArrowLeft: arrow(steps(-1)),
  ArrowRight: arrow(steps(1)),
  ArrowUp: arrow(() => step(-1)),
  ArrowDown: arrow(() => step(1)),
  h: either(steps(-1), () => toSlider('horizontal')),
  l: either(steps(1), null),
  'shift+h': either(steps(-1), null),
  'shift+l': either(steps(1), null),
  k: either(() => step(-1), null),
  j: either(() => step(1), null),
  p: either(() => toTab('preset'), null),
  t: either(nextTab, null),
  c: either(() => {
    setClipping(!clipping.value)
    sayLater(() => copy.presets.clipping.heard(clipping.value))
  }, null),
  r: either(beginCrop, turnPhoto),
  '\\': either(toggleOriginal, null),
  z: either(edit.stepBack, edit.stepBack),
  'shift+z': either(edit.stepForward, edit.stepForward),
  'shift+r': either(reset, null),
  s: either(null, () => toSlider('straighten')),
  v: either(null, () => toSlider('vertical')),
  a: either(() => void autoExposure(), nextRatio),
  o: either(null, () => setShape(swapped(shapeOf(edit.document)))),
  Backspace: either(back, () => (chosen.value === null ? setShape(NO_CROP) : back())),
  Enter: enter,
  Escape: (event) => {
    event.preventDefault()
    escape()
  },
})

const K = E.keys
const hints = computed<KeyHint[]>(() =>
  edit.cropping
    ? [
        { keys: [CAPS.left, CAPS.right, CAPS.up, CAPS.down], does: K.move },
        { keys: [CAPS.shift], does: K.further },
        { keys: [CAPS.s, CAPS.v, CAPS.h], does: K.sliders },
        { keys: [CAPS.r], does: K.turn },
        { keys: [CAPS.a], does: K.ratio },
        { keys: [CAPS.o], does: K.swap },
        { keys: [undoCap()], does: K.undo },
        { keys: [CAPS.backspace], does: K.resetCrop },
        { keys: [CAPS.enter], does: K.apply },
        { keys: [CAPS.esc], does: K.back },
      ]
    : [
        { keys: [CAPS.p], does: K.preset },
        { keys: [CAPS.t], does: K.nextTab },
        { keys: [CAPS.up, CAPS.down], does: K.choose },
        { keys: [CAPS.left, CAPS.right], does: K.adjust },
        { keys: [CAPS.a], does: K.autoExposure },
        { keys: [CAPS.c], does: K.clipping },
        { keys: [CAPS.r], does: K.crop },
        { keys: [CAPS.backslash], does: K.original },
        { keys: [undoCap()], does: K.undo },
        { keys: [CAPS.enter], does: K.save },
        { keys: [CAPS.esc], does: K.cancel },
      ],
)

/** The palette's rows do what the buttons do. */
watch(
  () =>
    ready.value && [
      edit.cropping,
      edit.edited,
      edit.canStepBack,
      edit.canStepForward,
      edit.tonesWork,
    ],
  (now) => {
    editCommands.value = now
      ? {
          save: () => void save(),
          auto: edit.cropping || !edit.tonesWork ? null : () => void autoExposure(),
          crop: edit.cropping ? null : beginCrop,
          turn: edit.cropping ? turnPhoto : null,
          original: toggleOriginal,
          clipping: () => setClipping(!clipping.value),
          undo: edit.canStepBack ? edit.stepBack : null,
          redo: edit.canStepForward ? edit.stepForward : null,
          reset: edit.edited ? reset : null,
          cancel,
        }
      : null
  },
  { immediate: true },
)

// One that leads back to another photo's edits stays: nothing else brings them back.
onMounted(() => {
  if (sheet.toast?.act === undefined) sheet.dismissToast()
})
onBeforeUnmount(() => {
  watching?.disconnect()
  clearTimeout(saying)
  editCommands.value = null
  const to = router.currentRoute.value
  // A session that ended leads to a login with the way back in it. A logout has none.
  edit.leave(to.name === 'login' && to.query.next !== undefined ? 'login' : 'page', reopen)
  if (edit.fromLarge && (to.name === 'sheet' || to.name === 'shot')) {
    void nextTick(() => sheet.openLarge())
  }
  edit.fromLarge = false
})
</script>

<!-- The view is one place for the keys: it takes the focus back after a press on a button. The
     comment stands here, for one in the template would be a second root. -->
<!-- eslint-disable vuejs-accessibility/no-static-element-interactions -->
<template>
  <main
    ref="view"
    class="bg-canvas text-ink fixed inset-0 flex flex-col overflow-hidden outline-none"
    tabindex="-1"
    aria-labelledby="edit-title"
    :data-focus-home="edit.cropping ? undefined : ''"
    data-part="edit-view"
    :data-raw="edit.rawState"
    :data-drawn="drawn ? state.name : undefined"
    @click="afterPress"
    @keydown.capture="onKeydown"
  >
    <header
      class="border-line flex flex-none items-center justify-between gap-3 border-b px-3 py-2"
      data-part="edit-head"
    >
      <AppButton kind="quiet" size="tool" class="px-3!" data-act="cancel" @click="cancel">
        {{ E.cancel }}<KeyCap v-if="!phone" :k="CAPS.esc.k" />
      </AppButton>
      <div v-if="ready" class="flex items-center gap-3">
        <p
          v-if="!phone"
          class="caption"
          :class="edit.changes === 0 ? 'text-ink-secondary' : ''"
          role="status"
          data-part="unsaved-changes"
        >
          {{ E.unsaved(edit.changes) }}
        </p>
        <AppButton
          kind="primary"
          size="tool"
          class="px-3!"
          :busy="edit.saving"
          data-act="save"
          @click="save"
        >
          <template v-if="edit.saving">{{ E.saving }}</template>
          <template v-else
            >{{ E.save
            }}<KeyCap v-if="!phone && !edit.cropping" :k="CAPS.enter.k" :name="CAPS.enter.name"
          /></template>
        </AppButton>
      </div>
    </header>
    <div
      v-if="ready && phone"
      class="border-line flex flex-none items-baseline justify-between gap-3 border-b px-3 py-1"
      data-part="edit-sub"
    >
      <h1 id="edit-title" class="code min-w-0 truncate">
        {{ edit.shot?.frame }}
        <span class="text-ink-secondary font-normal">{{ fileName }}</span>
      </h1>
      <p
        class="caption whitespace-nowrap"
        :class="edit.changes === 0 ? 'text-ink-secondary' : ''"
        role="status"
        data-part="unsaved-changes"
      >
        {{ E.unsaved(edit.changes) }}
      </p>
    </div>

    <div v-if="failure" class="p-3">
      <InlineError :copy="failure">
        <AppButton v-if="edit.loadError && !edit.missing" @click="again">
          {{ copy.errors.retryShot }}
        </AppButton>
      </InlineError>
    </div>
    <p v-else-if="!ready" class="caption text-ink-secondary p-3" role="status">
      {{ copy.detail.loading }}
    </p>
    <div
      v-else
      class="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_280px] max-sm:flex max-sm:flex-col"
      :inert="edit.saving"
    >
      <div
        class="relative grid min-h-0 min-w-0 place-items-center overflow-hidden max-sm:min-h-[200px] max-sm:flex-1"
        data-part="edit-stage"
      >
        <div ref="stage" class="absolute inset-0" aria-hidden="true"></div>
        <p
          class="caption absolute inset-x-0 top-2 text-center"
          role="status"
          data-part="edit-showing"
        >
          {{ showing }}
        </p>
        <p
          v-if="photo.preview.value === null && !photo.onRaw.value"
          class="text-ink-secondary"
          data-part="no-preview"
        >
          {{ copy.detail.noPreview }}
        </p>
        <!-- The canvas stays while the photo is loaded, for the drawing needs one to begin with. -->
        <div
          class="relative"
          :class="edit.cropping && !original ? '' : 'overflow-hidden rounded-xs'"
          :style="
            placing ? { width: `${placing.box.width}px`, height: `${placing.box.height}px` } : {}
          "
          data-part="edit-photo"
        >
          <canvas
            :key="canvasKey"
            ref="canvas"
            class="absolute origin-top-left"
            :class="drawn && !cameraPicture ? '' : 'invisible'"
            :style="
              placing
                ? {
                    left: `${placing.left}px`,
                    top: `${placing.top}px`,
                    width: `${placing.width}px`,
                    height: `${placing.height}px`,
                    transform: placing.transform,
                  }
                : {}
            "
            role="img"
            :aria-label="edit.name"
          ></canvas>
          <CropOverlay
            v-if="cropPlacing && lies && !drawingError"
            ref="overlay"
            :shape="shapeOf(edit.document)"
            :lies="lies"
            :placing="cropPlacing"
            :size="size"
            :phone="phone"
            @change="setShape"
            @rest="edit.rest()"
          />
        </div>
        <img
          v-if="cameraPicture"
          :src="cameraPicture.url"
          :alt="edit.name"
          draggable="false"
          class="absolute inset-0 m-auto block rounded-xs object-contain"
          :style="{
            width: `${cameraPicture.box.width}px`,
            height: `${cameraPicture.box.height}px`,
          }"
          data-part="camera-picture"
          @load="onCameraLoad"
          @error="photo.cameraFailed(cameraPicture.url)"
        />
        <div class="absolute inset-x-0 bottom-0 max-sm:[&_kbd]:hidden sm:[--toast-up:--spacing(2)]">
          <UndoToast
            :toast="toast.what"
            :by-key="toast.byKey"
            @undo="toast.act"
            @dismiss="toast.dismiss"
          />
        </div>
      </div>
      <EditPanel
        :clipping="clipping"
        :tab="tab"
        :phone="phone"
        :chosen="chosen"
        :lies="lies"
        :full="photo.full.value"
        :size="size"
        :before="photo.before.value"
        :after="photo.after.value"
        :presets="photo.presets.value"
        :pictures="photo.pictures.value"
        :drawing="drawingError"
        :file="fileName"
        :original="original"
        :look="look"
        @update:tab="toTab"
        @update:clipping="setClipping"
        @slide="(slider, value) => slide(slider, value, `slide-${slider}`)"
        @choose="lastChosen = $event"
        @preset="choosePreset"
        @shape="setShape($event)"
        @crop="beginCrop"
        @apply="applyCrop"
        @turn="turnPhoto"
        @auto="autoExposure"
        @original="toggleOriginal"
        @reset="reset"
        @redraw="photo.retry"
      />
    </div>
    <div
      v-if="ready && phone"
      class="border-line flex flex-none gap-2 border-t px-3 py-2"
      data-part="edit-bar"
      :inert="edit.saving"
    >
      <AppButton
        size="phone"
        class="aria-pressed:bg-tile aria-pressed:border-ink!"
        :aria-pressed="original ? 'true' : 'false'"
        data-act="original"
        @click="toggleOriginal"
      >
        {{ E.original }}
      </AppButton>
      <AppButton size="phone" :disabled="!edit.edited" data-act="reset" @click="reset">
        {{ E.reset }}
      </AppButton>
    </div>
    <p class="sr-only" role="status" data-part="heard">{{ heard }}</p>
    <ShortcutBar v-if="ready" class="hidden sm:flex" :hints="hints" />
  </main>
</template>
