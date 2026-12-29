/**
 * The scoring weights beside the contact sheet (mockup 261217-weight-sliders, A; docs/api.md
 * §4.8): the saved values, the values on the sliders, the preview of the roll on screen, and the
 * save.
 *
 * A slider that moves asks for a preview once it rests for {@link PREVIEW_PAUSE_MS}. Each new
 * request aborts the one before it, and an answer for older values is dropped, so the newest
 * values always win (`latest` in lib/search.ts). A preview writes nothing. Save weights writes
 * the tuning file and re-ranks the roll in one request, then the sheet reads the roll again.
 */
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { ABORTED, type ApiError, api, asApiError, isTimeout, isUnreachable } from '@/api/client'
import type { RollSummary, TuningResult, WeightValues } from '@/api/types'
import { latest } from '@/lib/search'
import { PREVIEW_PAUSE_MS, copyOf, sameValues, valuesOf } from '@/lib/tuning'

/** Why a save failed, as the panel's message words it (`copy.weights.saveFailed`). */
export type SaveFailure =
  'invalid' | 'past_review' | 'not_analysed' | 'unknown_roll' | 'not_saved' | 'unknown' | 'other'

/** Whether the panel is open is kept in this browser, as the theme is. */
export const OPEN_KEY = 'image-roll-weights'

function readOpen(): boolean {
  try {
    return localStorage.getItem(OPEN_KEY) === 'open'
  } catch {
    return false
  }
}

function writeOpen(open: boolean): void {
  try {
    localStorage.setItem(OPEN_KEY, open ? 'open' : 'closed')
  } catch {
    // A browser that keeps nothing opens the panel closed next time. Nothing else changes.
  }
}

/** The API's refusal of a save, as the message words it. */
function failureOf(error: ApiError): SaveFailure {
  if (error.status === 422) return 'invalid'
  if (error.code === 'roll_not_reviewable') return 'past_review'
  if (error.code === 'roll_not_analysed') return 'not_analysed'
  if (error.status === 404) return 'unknown_roll'
  return 'other'
}

interface Asked {
  roll: string
  values: WeightValues
}

/**
 * Whether a roll has the Suggestions panel: it is analysed and still in review. A save re-ranks the
 * roll, and the server fixes a roll's ranking once it is approved.
 */
export const hasSuggestions = (roll: Pick<RollSummary, 'reviewable' | 'state'> | null): boolean =>
  roll !== null && roll.reviewable && roll.state !== 'ingested'

export const useTuningStore = defineStore('tuning', () => {
  const status = ref<'idle' | 'loading' | 'ready' | 'failed'>('idle')
  const loadError = ref<ApiError | null>(null)
  /** The signals the server weighs, in its order: one slider each. */
  const signals = ref<string[]>([])
  const defaults = ref<WeightValues | null>(null)
  /** The values in the tuning file, as the server last said. */
  const saved = ref<WeightValues | null>(null)
  /** The values on the sliders. */
  const draft = ref<WeightValues | null>(null)
  /** The roll the preview ranks and Save re-ranks: the one on screen while the panel shows. */
  const roll = ref<string | null>(null)
  /** The newest preview's answer, with what it was asked for. */
  const preview = ref<(Asked & { result: TuningResult }) | null>(null)
  /** True while a preview waits for the slider to rest or for its answer. */
  const previewing = ref(false)
  const previewError = ref<ApiError | null>(null)
  const saving = ref(false)
  const saveFailure = ref<{ why: SaveFailure; error: ApiError } | null>(null)
  /** The roll a save re-ranked and its group count (null when not known), until a slider moves. */
  const savedNote = ref<{ roll: string; groups: number | null } | null>(null)
  const open = ref(readOpen())

  /** True when the sliders differ from the saved values. */
  const changed = computed(
    () => draft.value !== null && saved.value !== null && !sameValues(draft.value, saved.value),
  )
  /** True when the sliders are at a new dataset's values: Reset then has nothing to do. */
  const atDefaults = computed(
    () =>
      draft.value !== null && defaults.value !== null && sameValues(draft.value, defaults.value),
  )

  const previews = latest<Asked, TuningResult>(
    (asked, signal) => api.previewTuning(asked.values, asked.roll, signal),
    (outcome) => {
      // `latest` drops an answer once a newer request has gone out, but a slider that moved
      // again waits out its pause first: an answer that comes back meanwhile is for values no
      // longer on the sliders. It is not shown, and the preview stays busy for the newer ones.
      const current =
        draft.value !== null &&
        roll.value === outcome.args.roll &&
        sameValues(outcome.args.values, draft.value)
      if (!current) return
      previewing.value = false
      if (outcome.ok) {
        preview.value = { ...outcome.args, result: outcome.value }
        previewError.value = null
        return
      }
      const error = asApiError(outcome.error)
      if (error.code === ABORTED) return
      // The sheet goes back to the saved suggestions, as the message says.
      preview.value = null
      previewError.value = error
    },
    PREVIEW_PAUSE_MS,
  )

  /** Asks for a preview of the sliders, or drops it when they hold the saved values. */
  function schedule(now = false): void {
    if (draft.value === null || roll.value === null || !changed.value) {
      previews.cancel()
      previewing.value = false
      preview.value = null
      previewError.value = null
      return
    }
    previewing.value = true
    previews.ask({ roll: roll.value, values: copyOf(draft.value) }, now)
  }

  async function load(): Promise<void> {
    if (status.value === 'loading') return
    status.value = 'loading'
    try {
      const state = await api.getTuning()
      signals.value = [...state.signals]
      defaults.value = valuesOf(state.defaults, state.signals)
      saved.value = valuesOf(state.tuning, state.signals)
      draft.value = copyOf(saved.value)
      loadError.value = null
      status.value = 'ready'
      schedule(true)
    } catch (thrown) {
      loadError.value = asApiError(thrown)
      status.value = 'failed'
    }
  }

  /** The roll as the sliders on screen rank it, while the panel shows it. The sheet draws this. */
  const previewed = computed(() => {
    if (preview.value === null || preview.value.roll !== roll.value) return null
    const { groups, not_scored: notScored } = preview.value.result
    return groups ? { groups, not_scored: notScored ?? [] } : null
  })

  /** The roll on screen while the panel shows, or null when it does not: no preview then. */
  function setRoll(name: string | null): void {
    if (name === roll.value) return
    roll.value = name
    savedNote.value = null
    saveFailure.value = null
    schedule(true)
  }

  /** A slider moved: the message forgets the last save, and the preview waits for it to rest. */
  function moved(): void {
    savedNote.value = null
    saveFailure.value = null
    schedule()
  }

  function setWeight(name: string, value: number): void {
    if (draft.value === null) return
    draft.value = { ...draft.value, weights: { ...draft.value.weights, [name]: value } }
    moved()
  }

  function setFloor(value: number): void {
    if (draft.value === null) return
    draft.value = { ...draft.value, blur_floor: value }
    moved()
  }

  /** Reset to defaults: the sliders take a new dataset's values. Nothing is saved until Save. */
  function reset(): void {
    if (defaults.value === null) return
    draft.value = copyOf(defaults.value)
    moved()
  }

  /** The server's values after a save: the sliders follow, unless they moved while it ran. */
  function took(
    result: { weights: Record<string, number>; blur_floor: number },
    sent: WeightValues,
  ): void {
    const stored = valuesOf(result, signals.value)
    const movedMeanwhile = draft.value !== null && !sameValues(draft.value, sent)
    saved.value = stored
    if (!movedMeanwhile) draft.value = copyOf(stored)
  }

  /**
   * Save weights: writes the sliders' values and re-ranks the roll on screen. `reread` reads the
   * roll again for the sheet; the preview stays over the sheet until it has, so no "Suggested"
   * tag jumps back and forth. A save with no answer is checked with a read of the tuning: the values
   * it finds tell whether the save was written.
   */
  async function save(reread: () => Promise<void>): Promise<boolean> {
    const name = roll.value
    if (draft.value === null || name === null || saving.value) return false
    const sent = copyOf(draft.value)
    saving.value = true
    saveFailure.value = null
    savedNote.value = null
    previewError.value = null
    previews.cancel()
    previewing.value = false
    // Null until the save is known to be written. Then the roll's group count, or null within
    // it when the save was found written by a read after no answer.
    let done: { groups: number | null } | null = null
    try {
      const result = await api.saveTuning(sent, name)
      took(result.tuning, sent)
      done = { groups: result.groups?.length ?? null }
    } catch (thrown) {
      const error = asApiError(thrown)
      let why = failureOf(error)
      if (isUnreachable(error) || isTimeout(error)) {
        why = 'unknown'
        try {
          const state = await api.getTuning()
          const stored = valuesOf(state.tuning, signals.value)
          if (sameValues(stored, sent)) {
            took(state.tuning, sent)
            done = { groups: null }
          } else {
            saved.value = stored
            why = 'not_saved'
          }
        } catch {
          // Still no answer: whether the weights were written stays unknown.
        }
      }
      if (done === null) saveFailure.value = { why, error }
    }
    if (done !== null) {
      await reread()
      // A slider moved while the save ran holds values the file does not: the panel keeps
      // previewing them rather than say they are saved.
      if (!changed.value) {
        preview.value = null
        savedNote.value = { roll: name, groups: done.groups }
      }
    }
    saving.value = false
    if (done === null || changed.value) schedule(true)
    return done !== null
  }

  function toggle(): void {
    open.value = !open.value
    writeOpen(open.value)
  }

  return {
    status,
    loadError,
    signals,
    defaults,
    saved,
    draft,
    roll,
    preview,
    previewed,
    previewing,
    previewError,
    saving,
    saveFailure,
    savedNote,
    open,
    changed,
    atDefaults,
    load,
    setRoll,
    setWeight,
    setFloor,
    reset,
    save,
    toggle,
  }
})
