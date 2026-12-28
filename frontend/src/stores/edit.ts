/**
 * The edit of one photo while the Edit view is open (docs/frontend.md §18): the photo with its
 * files, the edit as it stands and as it is saved, the steps back, and how far the RAW file is.
 *
 * It stands here and not in the view, for changes outlive the view: Undo in the toast after Cancel
 * opens it again with them, a login keeps them, and a save ends when its reader may be elsewhere. So
 * a save belongs to its photo (`Send`), and its answer goes there, whatever is open by then.
 */
import { defineStore } from 'pinia'
import { computed, ref, shallowRef, watch } from 'vue'

import { ApiError, api, asApiError, isNotFound, isUnreachable } from '@/api/client'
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
import { whyNotSaved } from '@/lib/failures'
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
/** A failure that may pass is said after so many in a row, or after so long without an answer. */
const FAILURES_UNSAID = 3
const SILENCE_UNSAID_MS = 10_000

const UNDER_WAY: readonly RawFile['state'][] = ['waiting', 'waiting_for_analysis', 'preparing']

/** What stands where: the edit, and the tones that a hand gave its points in the graph. */
interface Standing {
  document: EditDocument
  typed: Typed
}
interface Step extends Standing {
  /** For a step that was made in crop mode, the edit that Esc went back to then. */
  crop: EditDocument | null
  /** Reset edits in crop mode: it stays a step of its own when the visit ends. */
  reset?: true
}
/** The changes of a photo, whether it is open or not. */
interface Unsaved extends Standing {
  id: number
  name: string
  from: EditDocument
  version: string | null
}
/** A save on its way to the server. */
interface Send extends Unsaved {
  /** The way back to its photo, once the view that sent it was left. Null while it is open. */
  reopen: (() => void) | null
  /** Settles when the save has its answer, whatever that is. */
  ended: Promise<void>
}
/** Changes that come back when their photo is opened, with why they were not saved. */
interface Waiting extends Unsaved {
  error: ApiError | null
}

/** A failure that may be over in a moment: no answer came, or the server was too busy for one. */
const passes = (error: ApiError): boolean =>
  isUnreachable(error) || error.status >= 500 || error.status === 408 || error.status === 429

const NO_TYPED: Typed = new Map()
function without<Value>(from: ReadonlyMap<number, Value>, key: number): ReadonlyMap<number, Value> {
  const rest = new Map(from)
  rest.delete(key)
  return rest
}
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
  /** What was undone, for a redo. A new change ends it. */
  const ahead = shallowRef<readonly Step[]>([])
  /** A figure for A is on its way. */
  let exposing = false
  /** Counts the presses of A, and an undo that takes one back before its figure has come. */
  let asked = 0
  /** The edit as A was pressed: another one on screen means that something was changed since. */
  let askedOn: EditDocument | null = null
  let last: { kind: ChangeKind | 'preset'; at: number } | null = null
  /** What a change did, said in the view. */
  const toast = shallowRef<Toast | null>(null)
  /** Counts down, for the view shows these toasts and the sheet's in one place, by their ids. */
  let toasts = 0

  /** The saves on their way, one for a photo at most. */
  const sends = shallowRef<ReadonlyMap<number, Send>>(new Map())
  const saving = computed(() => id.value !== null && sends.value.has(id.value))
  /** Why the last save of the photo on screen failed. */
  const saveError = shallowRef<ApiError | null>(null)
  /** Why the last press of A gave no exposure, until the next change. */
  const autoError = shallowRef<ApiError | null>(null)
  const waiting = shallowRef<ReadonlyMap<number, Waiting>>(new Map())
  /** The saves that failed after their view was left, for a toast on whatever page the reader is. */
  const failures = shallowRef<readonly (Toast & { shot: number })[]>([])
  const notSaved = computed<Toast | null>(() => failures.value[0] ?? null)
  /** The sheet's toast that offers discarded changes back. */
  let offered: { shot: number; toast: number } | null = null
  /** Counts the visits: an answer that was asked for in an earlier one is dropped. */
  let visit = 0
  /** The edit as crop mode began, or null outside it. */
  const beforeCrop = shallowRef<EditDocument | null>(null)
  /** How everything stood then, steps too. Reset edits moves the one above and not this. */
  let cropFrom: (Standing & { past: readonly Step[]; ahead: readonly Step[] }) | null = null

  /** What the server last said of the RAW file. Null before its first answer. */
  const raw = shallowRef<RawFile | null>(null)
  /** Why the server could not be asked for it. */
  const rawError = shallowRef<ApiError | null>(null)
  let polling: ReturnType<typeof setTimeout> | undefined
  let asking: AbortController | null = null
  /** The failures in a row, the last of them, and the clock that runs until there is an answer. */
  let missed = 0
  let lastMiss: ApiError | null = null
  let silence: ReturnType<typeof setTimeout> | undefined

  /** The part of the panel on screen, and whether the large view was open when ⇧E was pressed. */
  const tab = ref<EditTab>('preset')
  const fromLarge = ref(false)

  const files = computed<EditFiles>(() => (shot.value ? editFiles(shot.value.files) : NO_FILES))
  const name = computed(() => shot.value?.name ?? '')
  const oneFile = computed(() => files.value.raw === null || files.value.camera === null)
  /** What Save sends: without a trace of what changes nothing, so that is no change either. */
  const tidied = computed(() => tidy(document.value, oneFile.value))
  // An edit as it is stored has no changes, also one that was stored before it was tidied.
  const changes = computed(() =>
    sameEdit(document.value, saved.value) ? 0 : changesBetween(tidied.value, saved.value),
  )
  const edited = computed(() => isEdited(document.value))
  const cropping = computed(() => beforeCrop.value !== null)
  /** In crop mode the steps are the crop's own: the edits before it are not in view. */
  const isNext = (one: Step | undefined): boolean =>
    one !== undefined && (!cropping.value || one.crop !== null)
  const canStepBack = computed(() => isNext(past.value.at(-1)))
  const canStepForward = computed(() => isNext(ahead.value.at(-1)))
  /** Something would be lost if the tab closed now, here or on its way from another photo. */
  const unsaved = computed(
    () => changes.value > 0 || sends.value.size > 0 || waiting.value.size > 0,
  )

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
    if (changes.value === 0) dropEdit(id.value)
    else keepEdit(id.value, { document: document.value, from: saved.value, version })
  }
  watch([document, saved], keep, { flush: 'sync' })
  watch(document, () => (autoError.value = null), { flush: 'sync' })

  // ---- The photo ------------------------------------------------------------------------------

  /**
   * The view shows this photo. Undo, a failed save, a login and a reload come back to the changes as
   * they stood. A save of it that is still on its way is waited for: until then nobody knows what is
   * saved.
   */
  async function open(shotId: number): Promise<void> {
    stopAsking()
    visit += 1
    const mine = visit
    id.value = shotId
    status.value = 'loading'
    loadError.value = null
    shot.value = null
    raw.value = null
    rawError.value = null
    saveError.value = null
    autoError.value = null
    beforeCrop.value = null
    forgetSteps()
    // Its Undo would open what is open.
    if (offered?.shot === shotId) withdraw()
    const going = sends.value.get(shotId)
    if (going !== undefined) await going.ended
    // R or A just before ⇧E: the edit that opens has it, and the next save is made on that one.
    const pressed = sheet.editSettled(shotId)
    if (pressed !== null) await pressed
    if (mine !== visit) return
    let found: ShotFull
    try {
      found = await api.getShot(shotId)
    } catch (failure) {
      if (mine !== visit) return
      loadError.value = asApiError(failure)
      status.value = 'failed'
      return
    }
    if (mine !== visit) return
    const now = found.edit?.document ?? NO_EDIT
    const itsVersion = found.edit?.version ?? null
    const left = waiting.value.get(shotId)
    const before = left ?? keptEdit(shotId)
    waiting.value = without(waiting.value, shotId)
    failures.value = failures.value.filter((each) => each.shot !== shotId)
    typed.value = left?.typed ?? NO_TYPED
    saved.value = before?.from ?? now
    // A save on it says so when another tab saved since: the version is the one it was made on.
    version = before === null ? itsVersion : before.version
    document.value = before?.document ?? now
    shot.value = found
    status.value = 'ready'
    // An edit that is stored as it stands here has nothing to save, whatever it was made on.
    const stored = before !== null && sameEdit(before.document, now)
    if (!stored) saveError.value = left?.error ?? null
    // The reader is told of the other tab's edit, so the next save is made on that one.
    if (stored || saveError.value?.code === 'edit_conflict') take(now, itsVersion)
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
    answered()
  }
  /** The server said something of the RAW file, or nobody asks any more. */
  function answered(): void {
    clearTimeout(silence)
    silence = undefined
    missed = 0
    lastMiss = null
  }

  /**
   * Asks for the RAW file as the view opens. One that failed before is not tried again by itself:
   * the reader sees why, and "Retry RAW file" asks anew.
   */
  async function askForRaw(again = false): Promise<void> {
    const shotId = id.value
    if (shotId === null) return
    stopAsking()
    rawError.value = null
    if (again) raw.value = null
    await ask(shotId, again)
  }
  /** One question. What was said of a failure stands until an answer comes. */
  async function ask(shotId: number, again: boolean): Promise<void> {
    const going = new AbortController()
    asking = going
    silence ??= setTimeout(() => {
      rawError.value = lastMiss ?? new ApiError(0, 'timeout', 'The server did not answer.')
    }, SILENCE_UNSAID_MS)
    try {
      let answer = again
        ? await api.askRaw(shotId, going.signal)
        : await api.getRaw(shotId, going.signal)
      if (!going.signal.aborted && answer.state === 'not_asked') {
        answer = await api.askRaw(shotId, going.signal)
      }
      if (going.signal.aborted) return
      answered()
      rawError.value = null
      raw.value = answer
      if (UNDER_WAY.includes(answer.state)) later(shotId, false)
    } catch (failure) {
      if (going.signal.aborted) return
      const error = asApiError(failure)
      if (!passes(error)) {
        answered()
        rawError.value = error
        return
      }
      // The questions go on, and a Retry that did not get through is sent again.
      missed += 1
      lastMiss = error
      if (missed >= FAILURES_UNSAID || rawError.value !== null) rawError.value = error
      later(shotId, again)
    }
  }
  function later(shotId: number, again: boolean): void {
    clearTimeout(polling)
    polling = setTimeout(() => void ask(shotId, again), POLL_MS)
  }

  // ---- Changes --------------------------------------------------------------------------------

  function forgetSteps(): void {
    exposing = false
    past.value = []
    ahead.value = []
    cropFrom = null
    last = null
    toast.value = null
  }
  const nextToast = (): number => (toasts -= 1)
  function say(text: string, undo: boolean): void {
    toast.value = { id: nextToast(), text, undo }
  }
  const step = (): Step => ({
    document: document.value,
    typed: typed.value,
    crop: beforeCrop.value,
  })
  function addStep(one: Step): void {
    past.value = [...past.value, one].slice(-MOST_STEPS)
    ahead.value = []
  }

  /**
   * Something moved. In crop mode each move is a step too, and the end of the visit makes one of
   * them all. A tone that brings another file says so, for the camera's look goes or comes with it.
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
    const at = Date.now()
    const goesOn =
      last !== null &&
      last.kind === kind &&
      kind !== 'press' &&
      kind !== 'preset' &&
      (kind === 'drag' || at - last.at < RUN_MS)
    if (!goesOn) addStep(step())
    last = { kind, at }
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
  /**
   * A: the slider goes to the exposure that the server works out for the photo. It is a change like
   * any other. One that was made while the figure was on its way is newer, and stands. Answers the
   * exposure, or null when nothing was moved.
   */
  async function autoExposure(): Promise<number | null> {
    const shotId = id.value
    if (shotId === null || !takesTones() || exposing) return null
    const mine = visit
    const before = document.value.exposure
    const mineIs = (asked += 1)
    askedOn = document.value
    // The change it offers to take back is no longer the last thing pressed.
    toast.value = null
    exposing = true
    autoError.value = null
    try {
      const { exposure, held_back } = await api.getAutoExposure(shotId)
      if (mine !== visit || mineIs !== asked || !takesTones() || document.value.exposure !== before)
        return null
      if (exposure === before) {
        const { exposedNot, exposedAlready } = copy.edit.toast
        say((held_back ? exposedNot : exposedAlready)(name.value), false)
        return null
      }
      change({ exposure }, 'press')
      return exposure
    } catch (failure) {
      if (mine === visit && mineIs === asked) autoError.value = asApiError(failure)
      return null
    } finally {
      if (mine === visit && mineIs === asked) exposing = false
    }
  }
  const takesTones = (): boolean =>
    status.value === 'ready' && tonesWork.value && !cropping.value && !saving.value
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
  /**
   * Takes everything away. In crop mode it is a step of its own, ahead of the visit's: Esc there goes
   * back to no edits, and Undo to the visit as it stood.
   */
  function reset(): void {
    if (shot.value === null || saving.value || !edited.value) return
    addStep(cropping.value ? { ...step(), reset: true } : step())
    last = null
    document.value = NO_EDIT
    if (cropping.value) beforeCrop.value = NO_EDIT
    say(copy.edit.toast.reset(name.value), true)
  }

  /** Undo and redo: from the end of one list to the end of the other, and it stands as it did there. */
  function go(from: typeof past, to: typeof past, nothing: string): void {
    if (shot.value === null || saving.value) return
    const there = from.value.at(-1)
    last = null
    if (there === undefined || !isNext(there)) return say(nothing, false)
    // The mark of a reset belongs to the change between the two, whichever way it is gone.
    const here: Step = there.reset ? { ...step(), reset: true } : step()
    from.value = from.value.slice(0, -1)
    to.value = [...to.value, here]
    toast.value = null
    document.value = there.document
    typed.value = there.typed
    if (cropping.value) beforeCrop.value = there.crop
  }
  const stepBack = (): void => {
    if (exposing && !cropping.value && document.value === askedOn) {
      // The last press was an A that still waits for its figure: that is what is taken back.
      asked += 1
      exposing = false
      return
    }
    const { nothingToUndoInCrop } = copy.edit.toast
    go(past, ahead, cropping.value ? nothingToUndoInCrop : copy.toast.noUndo.nothing)
  }
  const stepForward = (): void => {
    const { nothingToRedoInCrop } = copy.edit.toast
    go(ahead, past, cropping.value ? nothingToRedoInCrop : copy.toast.noRedo.nothing)
  }

  function beginCrop(): void {
    if (cropping.value || shot.value === null || saving.value) return
    toast.value = null
    last = null
    beforeCrop.value = document.value
    cropFrom = {
      document: document.value,
      typed: typed.value,
      past: past.value,
      ahead: ahead.value,
    }
  }
  /** A whole visit to crop mode is one step. With a Reset edits in it that is one, and so is what
   * came before it and after it. */
  function endCrop(): void {
    if (cropFrom === null) return
    const stood: Standing[] = [cropFrom]
    for (const one of past.value) {
      if (one.crop !== null && one.reset) stood.push(one, { ...one, document: NO_EDIT })
    }
    const steps = stood
      .filter((one, at) => !sameEdit(one.document, stood[at + 1]?.document ?? document.value))
      .map((one): Step => ({ document: one.document, typed: one.typed, crop: null }))
    // Its many moves push nothing out, and one that left nothing behind ends no redo.
    past.value = [...cropFrom.past, ...steps].slice(-MOST_STEPS)
    ahead.value = steps.length === 0 ? cropFrom.ahead : []
    last = null
    beforeCrop.value = null
    cropFrom = null
  }
  // A crop that is on its way to the server stays as it was sent, so neither end works then.
  function applyCrop(): void {
    if (beforeCrop.value === null || saving.value) return
    endCrop()
  }
  function cancelCrop(): void {
    if (beforeCrop.value === null || saving.value) return
    document.value = beforeCrop.value
    endCrop()
  }

  // ---- Save and leave -------------------------------------------------------------------------

  /**
   * Keeps the edit. True when the view that sent it can close, and false when it was left meanwhile:
   * whatever is open by then is not this save's to close or to change.
   */
  async function save(): Promise<boolean> {
    const shotId = id.value
    if (shotId === null || saving.value || status.value !== 'ready') return false
    if (changes.value === 0) return true
    const sent = tidied.value
    let end = (): void => {}
    const going: Send = {
      ...unsavedNow(shotId),
      reopen: null,
      ended: new Promise((done) => (end = done)),
    }
    sends.value = new Map(sends.value).set(shotId, going)
    saveError.value = null
    toast.value = null
    /** False after a logout, which forgets every save. */
    const counts = (): boolean => sends.value.get(shotId) === going
    try {
      const answer = await api.saveEdit(shotId, {
        version: going.version,
        document: isEdited(sent) ? sent : null,
      })
      if (!counts()) return false
      const stays = going.reopen === null
      if (stays) {
        endCrop()
        take(answer.edit.document, answer.edit.version)
        document.value = answer.edit.document
      }
      dropEdit(shotId)
      sheet.takeEdit(shotId, isEdited(answer.edit.document), answer)
      // Who opened the photo again sees it as it is saved. Undo is the roll's on the sheet, so in
      // another one it would take back something else, and so it would when this save was none.
      if (stays || id.value !== shotId) {
        const { toast: T } = copy.edit
        if (answer.action !== null) sheet.say(T.saved(going.name), answer.roll === sheet.name)
        else sheet.say(T.alreadySaved(going.name, isEdited(answer.edit.document)), false)
      }
      return stays
    } catch (failure) {
      const error = asApiError(failure)
      if (counts() && going.reopen === null) {
        saveError.value = error
        if (error.code === 'edit_conflict') await readAgain(shotId)
      }
      if (counts() && going.reopen !== null) comeBack(going, error, going.reopen)
      return false
    } finally {
      if (counts()) sends.value = without(sends.value, shotId)
      end()
    }
  }
  const unsavedNow = (shotId: number): Unsaved => ({
    id: shotId,
    name: name.value,
    document: document.value,
    typed: typed.value,
    from: saved.value,
    version,
  })

  /** Another tab saved first: what is saved now is what the next save is made on. */
  async function readAgain(shotId: number): Promise<void> {
    const mine = visit
    try {
      const found = await api.getShot(shotId)
      if (mine !== visit || !found.edit) return
      take(found.edit.document, found.edit.version)
    } catch {
      // The next save says the same again.
    }
  }

  /** The changes are there when their photo is opened again, after a reload of the page too. */
  function setAside(what: Unsaved, error: ApiError | null): void {
    const { document: itsDocument, from, version: itsVersion } = what
    waiting.value = new Map(waiting.value).set(what.id, { ...what, error })
    keepEdit(what.id, { document: itsDocument, from, version: itsVersion })
  }
  /** A save failed after its view was left. The reader hears it wherever they are. */
  function comeBack(what: Unsaved, error: ApiError, reopen: () => void): void {
    setAside(what, error)
    const text = copy.edit.toast.notSaved(what.name, whyNotSaved(error))
    const said = { id: nextToast(), text, undo: true, label: copy.edit.toast.open, act: reopen }
    failures.value = [...failures.value, { ...said, shot: what.id }]
  }
  /** The toast after Cancel. Its Undo opens the view again with the changes, and nothing else does. */
  function discard(what: Unsaved, reopen: () => void): void {
    dropEdit(what.id)
    const many = changesBetween(what.document, what.from)
    sheet.say(copy.edit.toast.discarded(many, what.name), true, () => {
      setAside(what, null)
      reopen()
    })
    offered = sheet.toast === null ? null : { shot: what.id, toast: sheet.toast.id }
  }
  function withdraw(): void {
    if (offered !== null) sheet.dismissToast(offered.toast)
    offered = null
  }

  /**
   * The reader left the view. Changes that are not saved go, and a toast says so. While a save is
   * on its way, its end says what became of them.
   */
  function leave(how: EditLeaving, reopen: () => void): void {
    stopAsking()
    visit += 1
    const shotId = id.value
    if (shotId === null) return
    const going = sends.value.get(shotId)
    if (going !== undefined) going.reopen = reopen
    else if (status.value === 'ready' && how === 'page' && changes.value > 0) {
      discard(unsavedNow(shotId), reopen)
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
    visit += 1
    sends.value = new Map()
    waiting.value = new Map()
    failures.value = []
    withdraw()
    id.value = null
    document.value = NO_EDIT
    saved.value = NO_EDIT
    tab.value = 'preset'
    dropAllEdits()
  }

  function dismissNotSaved(which: number): void {
    failures.value = failures.value.filter((each) => each.id !== which)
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
    canStepForward,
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
    autoError,
    unsaved,
    toast,
    notSaved,
    tab,
    fromLarge,
    open,
    askForRaw,
    change,
    autoExposure,
    rest,
    takeAway,
    reset,
    stepBack,
    stepForward,
    beginCrop,
    applyCrop,
    cancelCrop,
    save,
    leave,
    forgetAll,
    dismissToast,
    dismissNotSaved,
  }
})
