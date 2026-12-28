/**
 * The sliders, the curve and the black and white points of the preset in the define view, while
 * they move (docs/frontend.md §16.1): together they are its look. What is saved lives with its
 * preset in the presets store, so every page shows one truth.
 *
 * They stand here and not in the view for two reasons: Undo in the toast returns to sliders that
 * were left unsaved, and a session that ends keeps them for the login that follows.
 */
import { defineStore } from 'pinia'
import { computed, ref, shallowReactive, shallowRef, watch } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

import { api, asApiError, type ApiError, isUnreachable } from '@/api/client'
import type { Preset, PresetLook } from '@/api/types'
import * as copy from '@/lib/copy'
import { drop, dropAll, keep, kept, type Kept } from '@/lib/keptSliders'
import { type PhotoPlace, photoPlace } from '@/lib/presets'
import { type EndPointName, NO_LOOK, type SliderName, sameCurve, sameLook } from '@/lib/tone'
import { type Toast, useSheetStore } from '@/stores/sheet'

import { usePresetsStore } from './presets'

/** A look as it stands, whose it is, and the saved one it started from. */
interface Draft extends Kept {
  id: string
  name: string
}
/** What a reader left, with the photo that was open. */
interface Left extends Draft {
  photo: PhotoPlace | null
}

/**
 * What a change came from. A drag is one step back, and so is a run of `slide-…`, `key-…` or
 * `type-…` with the same rest, whose moves come within a second of each other.
 */
export type ChangeKind = 'press' | 'drag' | `slide-${string}` | `key-${string}` | `type-${string}`

/** How long a run of the same small moves waits for its next one, in milliseconds. */
const RUN_MS = 1000
/** More steps back than this are forgotten, the oldest first. */
const MOST_STEPS = 200

/** The parts of the panel. */
export type PanelTab = 'sliders' | 'curve' | 'clipping'

/** How a reader left the view. A login keeps the sliders for the way back, a logout does not. */
export type Leaving = 'page' | 'login' | 'logout'

/**
 * A draft against newly saved values, part by part: each slider is one, the black and white points
 * with them, and the curve is one, for its levels and points keep an order together. A part that
 * was moved stays, and an untouched one takes the new.
 */
function settle<D extends Draft>(draft: D, now: PresetLook): D {
  const { look, from } = draft
  const { darkest, lightest, points } = sameCurve(look, from) ? now : look
  const slider = (name: SliderName | EndPointName): number =>
    (look[name] === from[name] ? now : look)[name]
  const settled: PresetLook = {
    shadows: slider('shadows'),
    midtone_contrast: slider('midtone_contrast'),
    highlights: slider('highlights'),
    darkest,
    lightest,
    points,
    black_point: slider('black_point'),
    white_point: slider('white_point'),
  }
  return { ...draft, look: settled, from: now }
}

export const useSlidersStore = defineStore('sliders', () => {
  const presets = usePresetsStore()

  const draft = shallowRef<Draft | null>(null)
  /** What is on its way to the server, by preset: a slow save keeps no other preset waiting. */
  const sending = shallowReactive(new Map<string, PresetLook>())
  const saveError = shallowRef<ApiError | null>(null)
  /** True from a save until something moves. */
  const justSaved = ref(false)
  /** The looks before each change since the view opened, for Z, and what the last one was. */
  const past = shallowRef<readonly PresetLook[]>([])
  /** Those that Z took back, for ⇧Z. A new change ends them. */
  const ahead = shallowRef<readonly PresetLook[]>([])
  let last: { kind: ChangeKind; at: number } | null = null
  /** What was left unsaved, for Undo, and what was left before it while its toast still stood. */
  const left = shallowRef<Left | null>(null)
  let older: Left[] = []
  /** What was left while its save was on its way: the end of the save says if anything is lost. */
  const waiting = new Map<string, Left>()
  const leftToast = shallowRef<Toast | null>(null)
  /** What a press took away here: a point, the curve or all of it. It stands before the other. */
  const stepToast = shallowRef<Toast | null>(null)
  const toast = computed(() => stepToast.value ?? leftToast.value)
  /** True when Undo opened the view, until the view has seen it. */
  const undone = ref(false)
  /** Which part of the panel is on screen. It stays for the next preset, and through an Undo. */
  const tab = ref<PanelTab>('sliders')
  let toasts = 0

  const values = computed(() => draft.value?.look ?? NO_LOOK)
  /** What a preset has saved. Null when the check on screen does not have it. */
  const savedOf = (id: string | undefined): PresetLook | null =>
    presets.check?.presets.find((preset) => preset.id === id)?.look ?? null
  const saved = computed(() => savedOf(draft.value?.id) ?? NO_LOOK)
  const changed = computed(() => !sameLook(values.value, saved.value))
  const saving = computed(() => draft.value !== null && sending.has(draft.value.id))
  const canUndo = computed(() => left.value !== null)
  const canStepBack = computed(() => past.value.length > 0)
  const canStepForward = computed(() => ahead.value.length > 0)

  // Another tab may have saved: the answer of a read says so.
  watch(
    () => savedOf(draft.value?.id),
    (now) => {
      const was = draft.value
      if (was === null || now === null || sameLook(now, was.from)) return
      const own = sending.get(was.id)
      // This tab's own save. A slider put back since then has moved.
      if (own !== undefined && sameLook(own, now)) draft.value = { ...was, from: now }
      else {
        draft.value = settle(was, now)
        if (!sameLook(draft.value.look, was.look)) {
          justSaved.value = false
          // Steps back would lead to values that nobody chose here.
          forgetSteps()
        }
      }
    },
    { flush: 'sync' },
  )
  // For a reload of the page.
  watch(
    draft,
    (now, was) => {
      if (was !== null && was.id !== now?.id) drop(was.id)
      if (now !== null) remember(now)
    },
    { flush: 'sync' },
  )
  /** With what is on its way: a slider put back to where it was is a change once that is saved. */
  function remember({ id, look, from }: Draft): void {
    const sent = sending.get(id)
    if (sameLook(look, from) && (sent === undefined || sameLook(look, sent))) drop(id)
    else keep(id, { look, from, sent })
  }

  function forgetSteps(): void {
    past.value = []
    ahead.value = []
    last = null
    stepToast.value = null
  }

  /** The view shows this preset. Undo, a login and a reload come back to them as they stood. */
  function open(preset: Preset): void {
    // What was left of another preset can still be undone from here.
    older = older.filter((each) => each.id !== preset.id)
    if (left.value?.id === preset.id) showOlder()
    saveError.value = null
    justSaved.value = false
    forgetSteps()
    if (draft.value?.id === preset.id) return
    // A login kept them, and the reader came back to another preset.
    if (draft.value !== null) setAside({ ...draft.value, photo: null })
    const now = preset.look ?? NO_LOOK
    const was: Kept = waiting.get(preset.id) ?? kept(preset.id) ?? { look: now, from: now }
    waiting.delete(preset.id)
    const { look, sent } = was
    // A save that was on its way at a reload got there: what differs from it was moved since.
    const from = sent !== undefined && sameLook(sent, now) ? sent : was.from
    draft.value = settle({ id: preset.id, name: preset.name ?? '', look, from }, now)
  }

  function put(look: PresetLook): void {
    if (draft.value === null) return
    draft.value = { ...draft.value, look }
    justSaved.value = false
    stepToast.value = null
  }
  /** Something moved: the look as it is now. Z goes back to the one before. */
  function change(look: PresetLook, kind: ChangeKind): void {
    if (draft.value === null || sameLook(look, values.value)) return
    const now = Date.now()
    const goesOn =
      last !== null &&
      last.kind === kind &&
      kind !== 'press' &&
      (kind === 'drag' || now - last.at < RUN_MS)
    if (!goesOn) past.value = [...past.value, values.value].slice(-MOST_STEPS)
    ahead.value = []
    last = { kind, at: now }
    put(look)
  }
  const set = (name: SliderName | EndPointName, value: number): void =>
    change({ ...values.value, [name]: value }, `slide-${name}`)
  /** The hand let go: the next move is a step of its own. */
  function rest(): void {
    last = null
  }
  /** A press that takes something away says so, and its toast offers it back. */
  function take(look: PresetLook, text: string): void {
    if (draft.value === null || sameLook(look, values.value)) return
    change(look, 'press')
    toasts += 1
    stepToast.value = { id: toasts, text, undo: true }
  }
  const zero = (): void => take(NO_LOOK, copy.presets.define.reset(draft.value?.name ?? ''))
  /** From the end of one list to the end of the other, and the look is as it was there. */
  function go(from: typeof past, to: typeof past, nothing: string): void {
    if (draft.value === null) return
    const there = from.value.at(-1)
    last = null
    if (there === undefined) {
      toasts += 1
      stepToast.value = { id: toasts, text: nothing, undo: false }
      return
    }
    from.value = from.value.slice(0, -1)
    to.value = [...to.value, values.value]
    put(there)
  }
  /** One step back, as ⌘Z does it, and one forward again. */
  const stepBack = (): void => go(past, ahead, copy.toast.noUndo.nothing)
  const stepForward = (): void => go(ahead, past, copy.toast.noRedo.nothing)

  /** Keeps them with the preset. A failure leaves them as they stand and says why. */
  async function save(): Promise<void> {
    const sent = draft.value
    if (sent === null || sending.has(sent.id)) return
    sending.set(sent.id, sent.look)
    saveError.value = null
    stepToast.value = null
    let failure: ApiError | null = null
    try {
      presets.setLook(sent.id, await api.savePresetLook(sent.id, sent.look))
    } catch (failed) {
      failure = asApiError(failed)
      // With no answer the server may have kept them all the same: a read says which.
      if (isUnreachable(failed)) {
        await presets.load()
        const now = savedOf(sent.id)
        if (presets.error === null && now !== null && sameLook(now, sent.look)) failure = null
      }
    } finally {
      sending.delete(sent.id)
      if (draft.value?.id === sent.id) remember(draft.value)
    }
    const gone = waiting.get(sent.id)
    waiting.delete(sent.id)
    if (gone !== undefined) {
      // Left before the answer, so they start from what the server has now.
      const now = savedOf(sent.id) ?? sent.from
      // After a failure a part nobody touched takes what another tab saved. After a save, one that
      // stands as it did before it was put back on purpose.
      const lost = failure === null ? { ...gone, from: now } : settle(gone, now)
      if (!sameLook(lost.look, now)) sayLeft(lost)
    } else if (draft.value?.id === sent.id) {
      if (failure === null) justSaved.value = !changed.value
      else saveError.value = failure
    }
  }

  function show(what: Left): void {
    left.value = what
    toasts += 1
    leftToast.value = { id: toasts, text: copy.presets.define.left(what.name), undo: true }
  }
  /** One toast at a time. One that still stands comes back after this, so nothing is lost. */
  function sayLeft(what: Left): void {
    if (leftToast.value !== null && left.value !== null) older.push(left.value)
    older = older.filter((each) => each.id !== what.id)
    useSheetStore().dismissToast()
    show(what)
  }
  function showOlder(): void {
    left.value = null
    leftToast.value = null
    const next = older.pop()
    if (next !== undefined) show(next)
  }

  /**
   * Sliders that go off the screen. While their save is on its way its end says if anything is
   * lost, also when nothing seems to be: it may be of other values.
   */
  function setAside(what: Left): void {
    if (sending.has(what.id)) waiting.set(what.id, what)
    else if (!sameLook(what.look, savedOf(what.id) ?? NO_LOOK)) sayLeft(what)
  }

  /** The reader left the view. Sliders that are not saved go back, and a toast says so. */
  function leave(how: Leaving, id: string, photo: PhotoPlace | null): void {
    if (draft.value?.id === id) forgetSteps()
    // Undo has another preset's sliders here already when it leads away from this one.
    if (how === 'login' || draft.value?.id !== id) return
    const was = { ...draft.value, photo }
    draft.value = null
    if (how === 'page') setAside(was)
  }

  /** The way back to the sliders as they stood, or null when there is nothing to undo. */
  function undo(): RouteLocationRaw | null {
    if (left.value === null) return null
    const { photo, ...was } = left.value
    const here = draft.value
    forgetSteps()
    draft.value = settle(was, savedOf(was.id) ?? was.from)
    showOlder()
    undone.value = true
    // Undo leads away from sliders that aren't saved either: they get a toast of their own.
    if (here !== null) setAside({ ...here, photo: null })
    // A newer check may have the photo in another place.
    const photos = presets.check?.presets.find((each) => each.id === was.id)?.photos ?? []
    const at = photo === null ? -1 : photoPlace(photos, photo)
    return {
      name: 'define',
      params: { id: was.id },
      ...(at === -1 ? {} : { query: { photo: String(at + 1) } }),
    }
  }

  /**
   * The reader logged out: nothing stays, in the page or in the tab. A session that ends by
   * itself takes nothing away, and the toast stands after the login.
   */
  function forgetAll(): void {
    left.value = null
    older = []
    waiting.clear()
    leftToast.value = null
    forgetSteps()
    draft.value = null
    tab.value = 'sliders'
    dropAll()
  }

  /** The toast has had its time. One that waited for it comes next. */
  function dismiss(id: number): void {
    if (stepToast.value?.id === id) stepToast.value = null
    if (leftToast.value?.id !== id) return
    leftToast.value = null
    if (older.length > 0) showOlder()
  }
  /** Another toast is the newer one, and only one stands at a time. */
  function giveWay(): void {
    stepToast.value = null
    leftToast.value = null
    older = []
  }

  return {
    values,
    saved,
    changed,
    saving,
    saveError,
    justSaved,
    toast,
    stepToast,
    canUndo,
    canStepBack,
    canStepForward,
    undone,
    tab,
    open,
    change,
    set,
    rest,
    take,
    zero,
    stepBack,
    stepForward,
    save,
    leave,
    undo,
    forgetAll,
    dismiss,
    giveWay,
  }
})
