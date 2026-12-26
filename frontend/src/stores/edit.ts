/**
 * The edit of one photo while the Edit view is open (docs/frontend.md §18): the photo with its
 * files, the edit as it stands and as it is saved, the steps back, and how far the RAW file is.
 *
 * It stands here and not in the view for two reasons: Undo in the toast after Cancel opens the view
 * again with the changes, and a session that ends keeps them for the login that follows.
 */
import { defineStore } from 'pinia'
import { computed, ref, shallowRef, watch } from 'vue'

import {
  type ApiError,
  api,
  asApiError,
  isLoginRequired,
  isNotFound,
  isUnreachable,
} from '@/api/client'
import type { EditDocument, RawFile, ShotFull } from '@/api/types'
import * as copy from '@/lib/copy'
import {
  type EditFiles,
  NO_EDIT,
  type Source,
  changesBetween,
  editFiles,
  formatWord,
  isEdited,
  sameEdit,
  sourceOf,
  tidy,
} from '@/lib/edit'
import { dropAllEdits, dropEdit, keepEdit, keptEdit } from '@/lib/keptEdit'
import type { Typed } from '@/lib/photoCurve'

import type { Toast } from './sheet'
import { useSheetStore } from './sheet'
import type { ChangeKind } from './sliders'

/** The parts of the panel. The last two have a tab of their own on a phone alone. */
export type EditTab = 'preset' | 'light' | 'curve' | 'clipping' | 'crop'

/** How the reader left the view, as in the sliders store. */
export type EditLeaving = 'page' | 'login'

/** How long a run of the same small moves waits for its next one, in milliseconds. */
const RUN_MS = 1000
/** More steps back than this are forgotten, the oldest first. */
const MOST_STEPS = 200
/** How long to wait before the server is asked again how far the RAW file is. */
export const POLL_MS = 1500

const UNDER_WAY: readonly RawFile['state'][] = ['waiting', 'waiting_for_analysis', 'preparing']

/** What stands where: the edit, and the tones that a hand gave its points in the graph. */
interface Step {
  document: EditDocument
  typed: Typed
}
/** What was left unsaved, for Undo. */
interface Left extends Step {
  id: number
  from: EditDocument
  version: string | null
}

const NO_TYPED: Typed = new Map()
const NO_FILES: EditFiles = { raw: null, camera: null }

export const useEditStore = defineStore('edit', () => {
  const sheet = useSheetStore()

  const id = ref<number | null>(null)
  const status = ref<'loading' | 'ready' | 'failed'>('loading')
  const loadError = shallowRef<ApiError | null>(null)
  const shot = shallowRef<ShotFull | null>(null)
  const document = shallowRef<EditDocument>(NO_EDIT)
  const saved = shallowRef<EditDocument>(NO_EDIT)
  let version: string | null = null
  const typed = shallowRef<Typed>(NO_TYPED)

  const past = shallowRef<readonly Step[]>([])
  let last: { kind: ChangeKind | 'preset'; at: number } | null = null
  /** What a change did, said in the view. */
  const toast = shallowRef<Toast | null>(null)
  let toasts = 0

  const saving = ref(false)
  const saveError = shallowRef<ApiError | null>(null)
  /** The view was left while its save was on its way: how that ended is said where the reader is. */
  let leftBehind: { reopen: () => void } | null = null
  let left: Left | null = null
  /** The edit as crop mode began, or null outside it. */
  const beforeCrop = shallowRef<EditDocument | null>(null)

  /** What the server last said of the RAW file. Null before its first answer. */
  const raw = shallowRef<RawFile | null>(null)
  /** Why the server could not be asked for it. */
  const rawError = shallowRef<ApiError | null>(null)
  let polling: ReturnType<typeof setTimeout> | undefined
  let asking: AbortController | null = null

  /** The part of the panel on screen, and whether the large view was open when ⇧E was pressed. */
  const tab = ref<EditTab>('preset')
  const fromLarge = ref(false)

  const files = computed<EditFiles>(() => (shot.value ? editFiles(shot.value.files) : NO_FILES))
  const name = computed(() => shot.value?.name ?? '')
  const changes = computed(() => changesBetween(document.value, saved.value))
  const edited = computed(() => isEdited(document.value))
  const canStepBack = computed(() => past.value.length > 0)
  const cropping = computed(() => beforeCrop.value !== null)

  const rawState = computed<'none' | 'waiting' | 'ready' | 'failed'>(() => {
    if (files.value.raw === null) return 'none'
    if (raw.value?.state === 'ready') return 'ready'
    return rawError.value !== null || raw.value?.state === 'failed' ? 'failed' : 'waiting'
  })
  /** False while a preset and a tone would show nothing: their file is not there yet. */
  const tonesWork = computed(() => rawState.value === 'none' || rawState.value === 'ready')
  /** The file that the edit asks for, whether it is there or not (ADR-0043). */
  const wants = computed<Source>(() => sourceOf(document.value, files.value))
  /** The file on show: the camera's own picture while the RAW is not ready. */
  const source = computed<Source>(() =>
    wants.value === 'raw' && rawState.value !== 'ready' && files.value.camera !== null
      ? 'camera'
      : wants.value,
  )
  /** A saved preset or tone that the file on show has not. */
  const hidden = computed(
    () => wants.value === 'raw' && files.value.camera !== null && source.value === 'camera',
  )

  // For a reload of the page, and for a login.
  function keep(): void {
    if (id.value === null || status.value !== 'ready') return
    if (sameEdit(document.value, saved.value)) dropEdit(id.value)
    else keepEdit(id.value, { document: document.value, from: saved.value, version })
  }
  watch([document, saved], keep, { flush: 'sync' })

  // ---- The photo ------------------------------------------------------------------------------

  /** The view shows this photo. Undo, a login and a reload come back to the changes as they stood. */
  async function open(shotId: number): Promise<void> {
    stopAsking()
    leftBehind = null
    id.value = shotId
    status.value = 'loading'
    loadError.value = null
    shot.value = null
    raw.value = null
    rawError.value = null
    saveError.value = null
    beforeCrop.value = null
    forgetSteps()
    let found: ShotFull
    try {
      found = await api.getShot(shotId)
    } catch (failure) {
      if (id.value !== shotId) return
      loadError.value = asApiError(failure)
      status.value = 'failed'
      return
    }
    if (id.value !== shotId) return
    const now = found.edit?.document ?? NO_EDIT
    const before = left?.id === shotId ? left : keptEdit(shotId)
    typed.value = left?.id === shotId ? left.typed : NO_TYPED
    left = null
    saved.value = now
    // A save on it says so when another tab saved since: the version is the one it was made on.
    version = before === null ? (found.edit?.version ?? null) : before.version
    document.value = before?.document ?? now
    if (before !== null) saved.value = before.from
    shot.value = found
    status.value = 'ready'
    // An edit that is stored as it stands here has nothing to save, whatever it was made on.
    if (before !== null && sameEdit(before.document, now)) take(now, found.edit?.version ?? null)
    keep()
    if (files.value.raw !== null) void askForRaw()
  }

  function take(now: EditDocument, itsVersion: string | null): void {
    version = itsVersion
    saved.value = now
  }

  // ---- The RAW file ---------------------------------------------------------------------------

  function stopAsking(): void {
    clearTimeout(polling)
    asking?.abort()
    asking = null
  }

  /**
   * Asks for the RAW file as the view opens. One that failed before is not tried again by itself:
   * the reader sees why, and "Retry RAW file" asks anew.
   */
  async function askForRaw(again = false): Promise<void> {
    const shotId = id.value
    if (shotId === null) return
    stopAsking()
    const going = new AbortController()
    asking = going
    rawError.value = null
    if (again) raw.value = null
    try {
      let answer = again
        ? await api.askRaw(shotId, going.signal)
        : await api.getRaw(shotId, going.signal)
      if (!going.signal.aborted && answer.state === 'not_asked') {
        answer = await api.askRaw(shotId, going.signal)
      }
      if (going.signal.aborted) return
      raw.value = answer
      if (UNDER_WAY.includes(answer.state)) later()
    } catch (failure) {
      if (going.signal.aborted) return
      // A server that does not answer may be back in a moment. The wait goes on.
      if (isUnreachable(failure)) later()
      else rawError.value = asApiError(failure)
    }
  }
  function later(): void {
    clearTimeout(polling)
    polling = setTimeout(() => void askForRaw(), POLL_MS)
  }

  // ---- Changes --------------------------------------------------------------------------------

  function forgetSteps(): void {
    past.value = []
    last = null
    toast.value = null
  }
  function say(text: string, undo: boolean): void {
    toasts += 1
    toast.value = { id: toasts, text, undo }
  }
  const step = (): Step => ({ document: document.value, typed: typed.value })

  /**
   * Something moved. In crop mode the whole visit is one step back, which `applyCrop` makes. A
   * tone that brings another file says so, for the camera's look goes or comes with it.
   */
  function change(
    now: Partial<EditDocument>,
    kind: ChangeKind | 'preset',
    itsTyped: Typed = typed.value,
  ): void {
    if (shot.value === null || saving.value) return
    const next = { ...document.value, ...now }
    if (sameEdit(next, document.value)) {
      // Another ratio with no crop is no change, and is still the one that was chosen.
      if (cropping.value) document.value = next
      typed.value = itsTyped
      return
    }
    const from = wants.value
    let goesOn = false
    if (!cropping.value) {
      const at = Date.now()
      goesOn =
        last !== null &&
        last.kind === kind &&
        kind !== 'press' &&
        kind !== 'preset' &&
        (kind === 'drag' || at - last.at < RUN_MS)
      if (!goesOn) past.value = [...past.value, step()].slice(-MOST_STEPS)
      last = { kind, at }
    }
    document.value = next
    typed.value = itsTyped
    // What the toast offers back is the last step, so it goes with the next one.
    if (!goesOn) toast.value = null
    if (wants.value !== from && kind !== 'preset' && !cropping.value) sayFile()
  }
  function sayFile(): void {
    const { camera } = files.value
    if (camera === null) return
    if (wants.value === 'raw') say(copy.edit.toast.usesRaw(name.value), true)
    else say(copy.edit.toast.usesCamera(name.value, formatWord(camera)), false)
  }
  /** The hand let go: the next move is a step of its own. */
  function rest(): void {
    last = null
  }
  /** A press that takes something away says so, and its toast offers it back. */
  function takeAway(now: Partial<EditDocument>, text: string): void {
    const before = document.value
    change(now, 'press')
    if (!sameEdit(before, document.value)) say(text, true)
  }
  const reset = (): void => takeAway(NO_EDIT, copy.edit.toast.reset(name.value))

  function stepBack(): void {
    const before = past.value.at(-1)
    if (before === undefined || saving.value || cropping.value) return
    past.value = past.value.slice(0, -1)
    last = null
    toast.value = null
    document.value = before.document
    typed.value = before.typed
  }

  function beginCrop(): void {
    if (cropping.value || shot.value === null || saving.value) return
    toast.value = null
    last = null
    beforeCrop.value = document.value
  }
  function applyCrop(): void {
    const before = beforeCrop.value
    if (before === null) return
    beforeCrop.value = null
    if (!sameEdit(before, document.value)) {
      past.value = [...past.value, { document: before, typed: typed.value }].slice(-MOST_STEPS)
    }
  }
  function cancelCrop(): void {
    if (beforeCrop.value === null) return
    document.value = beforeCrop.value
    beforeCrop.value = null
  }

  // ---- Save and leave -------------------------------------------------------------------------

  /** Keeps the edit. True when the view can close. */
  async function save(): Promise<boolean> {
    const shotId = id.value
    if (shotId === null || saving.value || status.value !== 'ready') return false
    if (changes.value === 0) return true
    const sent = tidy(document.value)
    const itsName = name.value
    const madeOn = version
    saving.value = true
    saveError.value = null
    toast.value = null
    try {
      const answer = await api.saveEdit(shotId, {
        version: madeOn,
        document: isEdited(sent) ? sent : null,
      })
      dropEdit(shotId)
      if (id.value === shotId) {
        beforeCrop.value = null
        take(answer.edit.document, answer.edit.version)
        document.value = answer.edit.document
      }
      sheet.takeEdit(shotId, isEdited(answer.edit.document), answer)
      sheet.say(copy.edit.toast.saved(itsName), true)
      leftBehind = null
      return true
    } catch (failure) {
      const error = asApiError(failure)
      const reopen = leftBehind?.reopen
      leftBehind = null
      if (reopen !== undefined) {
        // The reader is elsewhere, and the changes are not saved: they can still have them.
        if (!isLoginRequired(error)) discarded(shotId, itsName, reopen)
        return false
      }
      if (id.value === shotId) {
        saveError.value = error
        if (error.code === 'edit_conflict') await readAgain(shotId)
      }
      return false
    } finally {
      saving.value = false
    }
  }

  /** Another tab saved first: what is saved now is what the next save is made on. */
  async function readAgain(shotId: number): Promise<void> {
    try {
      const found = await api.getShot(shotId)
      if (id.value !== shotId || !found.edit) return
      take(found.edit.document, found.edit.version)
    } catch {
      // The next save says the same again.
    }
  }

  /** The toast after Cancel. Its Undo opens the view again with the changes. */
  function discarded(shotId: number, itsName: string, reopen: () => void): void {
    if (left === null || left.id !== shotId) return
    const many = changesBetween(left.document, left.from)
    sheet.say(copy.edit.toast.discarded(many, itsName), true, () => {
      if (left?.id === shotId) reopen()
    })
  }

  /**
   * The reader left the view. Changes that are not saved go, and a toast says so. While a save is
   * on its way, its end says what became of them.
   */
  function leave(how: EditLeaving, reopen: () => void): void {
    stopAsking()
    const shotId = id.value
    if (shotId === null) return
    const itsName = name.value
    if (status.value === 'ready' && how === 'page' && changes.value > 0) {
      left = { id: shotId, ...step(), from: saved.value, version }
      if (saving.value) leftBehind = { reopen }
      else discarded(shotId, itsName, reopen)
      dropEdit(shotId)
    }
    id.value = null
    shot.value = null
    status.value = 'loading'
    raw.value = null
    beforeCrop.value = null
    document.value = NO_EDIT
    saved.value = NO_EDIT
    typed.value = NO_TYPED
    forgetSteps()
  }

  /** The reader logged out: nothing stays, in the page or in the tab. */
  function forgetAll(): void {
    stopAsking()
    left = null
    leftBehind = null
    id.value = null
    tab.value = 'preset'
    dropAllEdits()
  }

  function dismissToast(which: number): void {
    if (toast.value?.id === which) toast.value = null
  }

  /** True when the photo is gone, or was never there. */
  const missing = computed(() => loadError.value !== null && isNotFound(loadError.value))

  return {
    id,
    status,
    loadError,
    missing,
    shot,
    name,
    files,
    document,
    saved,
    typed,
    changes,
    edited,
    canStepBack,
    cropping,
    raw,
    rawError,
    rawState,
    tonesWork,
    wants,
    source,
    hidden,
    saving,
    saveError,
    toast,
    tab,
    fromLarge,
    open,
    askForRaw,
    change,
    rest,
    takeAway,
    reset,
    stepBack,
    beginCrop,
    applyCrop,
    cancelCrop,
    save,
    leave,
    forgetAll,
    dismissToast,
  }
})
