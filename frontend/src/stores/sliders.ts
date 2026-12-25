/**
 * The sliders of the preset in the define view, while they move (docs/frontend.md §16.1). What is
 * saved lives with its preset in the presets store, so every page shows one truth.
 *
 * They stand here and not in the view for two reasons: Undo in the toast returns to sliders that
 * were left unsaved, and a session that ends keeps them for the login that follows.
 */
import { defineStore } from 'pinia'
import { computed, ref, shallowReactive, shallowRef, watch } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

import { api, asApiError, type ApiError, isUnreachable } from '@/api/client'
import type { Preset, PresetSliders } from '@/api/types'
import * as copy from '@/lib/copy'
import { drop, dropAll, keep, kept, type Kept } from '@/lib/keptSliders'
import { type PhotoPlace, photoPlace } from '@/lib/presets'
import { ZERO, sameSliders, type SliderName } from '@/lib/tone'
import { type Toast, useSheetStore } from '@/stores/sheet'

import { usePresetsStore } from './presets'

/** Sliders as they stand, whose they are, and the saved ones they started from. */
interface Draft extends Kept {
  id: string
  name: string
}
/** What a reader left, with the photo that was open. */
interface Left extends Draft {
  photo: PhotoPlace | null
}

/** How a reader left the view. A login keeps the sliders for the way back, a logout does not. */
export type Leaving = 'page' | 'login' | 'logout'

/** A draft against newly saved values: moved sliders stay, and untouched ones take the new. */
function settle<D extends Draft>(draft: D, now: PresetSliders): D {
  const moved = !sameSliders(draft.sliders, draft.from)
  return { ...draft, sliders: moved ? draft.sliders : now, from: now }
}

export const useSlidersStore = defineStore('sliders', () => {
  const presets = usePresetsStore()

  const draft = shallowRef<Draft | null>(null)
  /** What is on its way to the server, by preset: a slow save keeps no other preset waiting. */
  const sending = shallowReactive(new Map<string, PresetSliders>())
  const saveError = shallowRef<ApiError | null>(null)
  /** True from a save until a slider moves. */
  const justSaved = ref(false)
  /** What was left unsaved, for Undo, and what was left before it while its toast still stood. */
  const left = shallowRef<Left | null>(null)
  let older: Left[] = []
  /** What was left while its save was on its way: the end of the save says if anything is lost. */
  const waiting = new Map<string, Left>()
  const toast = shallowRef<Toast | null>(null)
  /** True when Undo opened the view, until the view has seen it. */
  const undone = ref(false)
  let toasts = 0

  const values = computed(() => draft.value?.sliders ?? ZERO)
  /** What a preset has saved. Null when the check on screen does not have it. */
  const savedOf = (id: string | undefined): PresetSliders | null =>
    presets.check?.presets.find((preset) => preset.id === id)?.sliders ?? null
  const saved = computed(() => savedOf(draft.value?.id) ?? ZERO)
  const changed = computed(() => !sameSliders(values.value, saved.value))
  const saving = computed(() => draft.value !== null && sending.has(draft.value.id))
  const canUndo = computed(() => left.value !== null)

  // Another tab may have saved: the answer of a read says so.
  watch(
    () => savedOf(draft.value?.id),
    (now) => {
      const was = draft.value
      if (was === null || now === null || sameSliders(now, was.from)) return
      const own = sending.get(was.id)
      // This tab's own save. A slider put back since then has moved.
      if (own !== undefined && sameSliders(own, now)) draft.value = { ...was, from: now }
      else {
        draft.value = settle(was, now)
        if (draft.value.sliders !== was.sliders) justSaved.value = false
      }
    },
    { flush: 'sync' },
  )
  // For a reload of the page.
  watch(
    draft,
    (now, was) => {
      if (was !== null && was.id !== now?.id) drop(was.id)
      if (now === null) return
      if (sameSliders(now.sliders, now.from)) drop(now.id)
      else keep(now.id, now)
    },
    { flush: 'sync' },
  )

  /** The view shows this preset. Undo, a login and a reload come back to them as they stood. */
  function open(preset: Preset): void {
    // What was left of another preset can still be undone from here.
    older = older.filter((each) => each.id !== preset.id)
    if (left.value?.id === preset.id) showOlder()
    saveError.value = null
    justSaved.value = false
    if (draft.value?.id === preset.id) return
    // A login kept them, and the reader came back to another preset.
    if (draft.value !== null) setAside({ ...draft.value, photo: null })
    const now = preset.sliders ?? ZERO
    const { sliders, from } = waiting.get(preset.id) ??
      kept(preset.id) ?? { sliders: now, from: now }
    waiting.delete(preset.id)
    draft.value = settle({ id: preset.id, name: preset.name ?? '', sliders, from }, now)
  }

  function put(sliders: PresetSliders): void {
    if (draft.value === null) return
    draft.value = { ...draft.value, sliders }
    justSaved.value = false
  }
  const set = (name: SliderName, value: number): void => put({ ...values.value, [name]: value })
  const zero = (): void => put({ ...ZERO })

  /** Keeps them with the preset. A failure leaves them as they stand and says why. */
  async function save(): Promise<void> {
    const sent = draft.value
    if (sent === null || sending.has(sent.id)) return
    sending.set(sent.id, sent.sliders)
    saveError.value = null
    let failure: ApiError | null = null
    try {
      presets.setSliders(sent.id, await api.savePresetSliders(sent.id, sent.sliders))
    } catch (failed) {
      failure = asApiError(failed)
      // With no answer the server may have kept them all the same: a read says which.
      if (isUnreachable(failed)) {
        await presets.load()
        const now = savedOf(sent.id)
        if (presets.error === null && now !== null && sameSliders(now, sent.sliders)) failure = null
      }
    } finally {
      sending.delete(sent.id)
    }
    const gone = waiting.get(sent.id)
    waiting.delete(sent.id)
    if (gone !== undefined) {
      // Left before the answer, so they start from what the server has now.
      const now = savedOf(sent.id) ?? sent.from
      if (!sameSliders(gone.sliders, now)) sayLeft({ ...gone, from: now })
    } else if (draft.value?.id === sent.id) {
      if (failure === null) justSaved.value = !changed.value
      else saveError.value = failure
    }
  }

  function show(what: Left): void {
    left.value = what
    toasts += 1
    toast.value = { id: toasts, text: copy.presets.define.left(what.name), undo: true }
  }
  /** One toast at a time. One that still stands comes back after this, so nothing is lost. */
  function sayLeft(what: Left): void {
    if (toast.value !== null && left.value !== null) older.push(left.value)
    older = older.filter((each) => each.id !== what.id)
    useSheetStore().dismissToast()
    show(what)
  }
  function showOlder(): void {
    left.value = null
    toast.value = null
    const next = older.pop()
    if (next !== undefined) show(next)
  }

  /**
   * Sliders that go off the screen. While their save is on its way its end says if anything is
   * lost, also when nothing seems to be: it may be of other values.
   */
  function setAside(what: Left): void {
    if (sending.has(what.id)) waiting.set(what.id, what)
    else if (!sameSliders(what.sliders, savedOf(what.id) ?? ZERO)) sayLeft(what)
  }

  /** The reader left the view. Sliders that are not saved go back, and a toast says so. */
  function leave(how: Leaving, id: string, photo: PhotoPlace | null): void {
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
    toast.value = null
    draft.value = null
    dropAll()
  }

  /** The toast has had its time. One that waited for it comes next. */
  function dismiss(id: number): void {
    if (toast.value?.id !== id) return
    toast.value = null
    if (older.length > 0) showOlder()
  }
  /** Another toast is the newer one, and only one stands at a time. */
  function giveWay(): void {
    toast.value = null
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
    canUndo,
    undone,
    open,
    set,
    zero,
    save,
    leave,
    undo,
    forgetAll,
    dismiss,
    giveWay,
  }
})
