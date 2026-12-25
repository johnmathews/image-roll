/**
 * The sliders of the preset in the define view, while they move (docs/frontend.md §16). What is
 * saved lives with its preset in the presets store, so every page shows one truth.
 *
 * They stand here and not in the view for two reasons: Undo in the toast returns to sliders that
 * were left unsaved, and a session that ends keeps them for the login that follows.
 */
import { defineStore } from 'pinia'
import { computed, ref, shallowRef } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

import { api, asApiError, type ApiError, isUnreachable } from '@/api/client'
import type { Preset, PresetSliders } from '@/api/types'
import * as copy from '@/lib/copy'
import { ZERO, sameSliders, type SliderName } from '@/lib/tone'
import { type Toast, useSheetStore } from '@/stores/sheet'

import { usePresetsStore } from './presets'

/** Sliders as they stand, and whose they are. */
interface Draft {
  id: string
  name: string
  sliders: PresetSliders
}

/** How a reader left the view. A login keeps the sliders for the way back, a logout does not. */
export type Leaving = 'page' | 'login' | 'logout'

export const useSlidersStore = defineStore('sliders', () => {
  const presets = usePresetsStore()

  const draft = shallowRef<Draft | null>(null)
  const saving = ref(false)
  const saveError = shallowRef<ApiError | null>(null)
  /** True from a save until a slider moves. */
  const justSaved = ref(false)
  /** What was left unsaved, with the photo that was open, for Undo. */
  const left = shallowRef<(Draft & { photo: number | null }) | null>(null)
  const toast = shallowRef<Toast | null>(null)
  /** True when Undo opened the view, until it has given a slider the focus. */
  const undone = ref(false)
  let toasts = 0

  const values = computed(() => draft.value?.sliders ?? ZERO)
  const savedOf = (id: string): PresetSliders =>
    presets.check?.presets.find((preset) => preset.id === id)?.sliders ?? ZERO
  const saved = computed(() => (draft.value === null ? ZERO : savedOf(draft.value.id)))
  const changed = computed(() => !sameSliders(values.value, saved.value))
  const canUndo = computed(() => left.value !== null)

  /** The view shows this preset. Undo and a login come back to the sliders as they stood. */
  function open(preset: Preset): void {
    // What was left of another preset can still be undone from here.
    if (left.value?.id === preset.id) forgetLeft()
    saveError.value = null
    justSaved.value = false
    if (draft.value?.id === preset.id) return
    draft.value = {
      id: preset.id,
      name: preset.name ?? '',
      sliders: { ...(preset.sliders ?? ZERO) },
    }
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
    if (sent === null || saving.value) return
    saving.value = true
    saveError.value = null
    let failure: ApiError | null = null
    try {
      presets.setSliders(sent.id, await api.savePresetSliders(sent.id, sent.sliders))
    } catch (failed) {
      failure = asApiError(failed)
      // With no answer the server may have kept them all the same: a read says which.
      if (isUnreachable(failed)) {
        await presets.load()
        if (presets.error === null && sameSliders(savedOf(sent.id), sent.sliders)) failure = null
      }
    } finally {
      saving.value = false
    }
    const here = draft.value?.id === sent.id
    if (failure === null) justSaved.value = here && !changed.value
    else if (here) saveError.value = failure
    else if (waiting?.id === sent.id) sayLeft(waiting, waiting.photo)
    waiting = null
  }

  /** What was left while its save was on its way. It is lost only when that fails. */
  let waiting: (Draft & { photo: number | null }) | null = null

  function sayLeft(what: Draft, photo: number | null): void {
    left.value = { ...what, photo }
    // One toast at a time: this one is the newer.
    useSheetStore().dismissToast()
    toasts += 1
    toast.value = { id: toasts, text: copy.presets.define.left(what.name), undo: true }
  }

  /** The reader left the view. Sliders that are not saved go back, and a toast says so. */
  function leave(how: Leaving, id: string, photo: number | null): void {
    // Undo has another preset's sliders here already when it leads away from this one.
    if (how === 'login' || draft.value?.id !== id) return
    const was = draft.value
    const lost = changed.value
    draft.value = null
    if (!lost || how === 'logout') return
    if (saving.value) waiting = { ...was, photo }
    else sayLeft(was, photo)
  }

  /** The way back to the sliders as they stood, or null when there is nothing to undo. */
  function undo(): RouteLocationRaw | null {
    if (left.value === null) return null
    const { photo, ...was } = left.value
    const here = changed.value ? draft.value : null
    draft.value = was
    forgetLeft()
    undone.value = true
    // Undo leads away from sliders that aren't saved either: they get a toast of their own.
    if (here !== null) sayLeft(here, null)
    return {
      name: 'define',
      params: { id: was.id },
      ...(photo === null ? {} : { query: { photo: String(photo) } }),
    }
  }

  /** The reader is logged out: no toast and no Undo on the way back in. */
  function forgetLeft(): void {
    left.value = null
    toast.value = null
  }

  function dismiss(id: number): void {
    if (toast.value?.id === id) toast.value = null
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
    forgetLeft,
    dismiss,
  }
})
