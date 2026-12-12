/**
 * The roll on screen: its shots, where focus is, and everything that changes it.
 *
 * The contact sheet and the shot detail view both read this store, so a decision made on one
 * shows on the other and focus is on the same shot when the reviewer goes back.
 *
 * How a change reaches the server (docs/frontend.md §6):
 *
 * 1. A decision, an undo and an approval are writes. They go to the server one at a time, in
 *    the order they were made. Each one knows whether the writes waiting ahead of it worked.
 * 2. Every shot has the decision the server last confirmed. The screen shows that, with the
 *    decisions still waiting drawn over it. A failed write is taken off, so its shots show the
 *    next waiting decision or the confirmed one. The counts are counted from the screen.
 * 3. The roll is read again only while no write is waiting. An answer that crossed a write is
 *    dropped, and the roll is read once when the last write has been answered.
 * 4. An undo or an approval that follows a failed write is never sent. An approval also reads
 *    the roll first, and is sent only when the server holds the decisions that were confirmed.
 */
import { defineStore } from 'pinia'
import { computed, reactive, ref } from 'vue'

import { type ApiError, api, asApiError, isNotFound, isTimeout, isUnreachable } from '@/api/client'
import type { Counts, Decision, Group, RollDetail, RollHead, Shot } from '@/api/types'
import * as copy from '@/lib/copy'
import type { ApproveFigures, ErrorCopy } from '@/lib/copy'
import { serverSays } from '@/lib/failures'
import { isVideo, readingOrder, step } from '@/lib/navigation'
import { type Section, buildSections } from '@/lib/sections'

import { useRollsStore } from './rolls'

export interface Toast {
  /** Changes with every toast, so a new one restarts the 8 seconds. */
  id: number
  text: string
  /** True when the toast offers Undo. */
  undo: boolean
}

/** A failure shown above the sheet until it is dealt with. */
export interface Problem {
  copy: ErrorCopy
  retryLabel: string | null
  retry: (() => Promise<void>) | null
}

export type ApprovalStep = 'idle' | 'confirming' | 'approving'

/** A request that changes a roll, from the press until the server has answered it. */
interface Write {
  roll: string
  /** The decision it draws on its shots while it waits. An undo and an approval draw nothing. */
  sets: { ids: readonly number[]; decision: Decision } | null
  /** False once a write of the same roll that was waiting ahead of it has failed. */
  clean: boolean
}

/** What the approve line states, from a roll's counts. */
const figuresOf = (counts: Counts): ApproveFigures => ({
  total: counts.shots,
  sending: counts.shots - counts.rejected,
  rejected: counts.rejected,
  undecided: counts.undecided,
})

const sameFigures = (one: ApproveFigures, other: ApproveFigures): boolean =>
  one.total === other.total &&
  one.sending === other.sending &&
  one.rejected === other.rejected &&
  one.undecided === other.undecided

export const useSheetStore = defineStore('sheet', () => {
  const name = ref<string | null>(null)
  const status = ref<'idle' | 'loading' | 'ready' | 'missing' | 'failed'>('idle')
  const loadError = ref<ApiError | null>(null)
  const roll = ref<RollHead | null>(null)
  const groups = ref<Group[]>([])
  const notScored = ref<Shot[]>([])
  const focusedId = ref<number | null>(null)
  const toast = ref<Toast | null>(null)
  const problem = ref<Problem | null>(null)
  const approval = reactive({
    step: 'idle' as ApprovalStep,
    failed: null as ErrorCopy | null,
    /** True when the approval happened on this screen, so the result is announced. */
    justApproved: false,
  })

  let toastId = 0
  let saidReadOnly = false
  /** The writes not answered yet, in the order they were made. The first is with the server. */
  let waiting: Write[] = []
  /** Settles when the last write made so far has been answered. */
  let lastWrite: Promise<void> = Promise.resolve()
  /** Counts every write made, so a read can tell that a write began after it was asked. */
  let writesMade = 0
  /** True when the screen may not be the server's: the roll is read when no write is waiting. */
  let stale = false
  /** Each shot's decision as the server last confirmed it: in a read, or in a write's answer. */
  const confirmed = new Map<number, Decision>()

  const sections = computed<Section[]>(() => buildSections(groups.value, notScored.value))
  const order = computed<Shot[]>(() => readingOrder(groups.value, notScored.value))
  const byId = computed(() => new Map(order.value.map((shot) => [shot.id, shot])))
  const reviewable = computed(() => roll.value?.reviewable ?? false)
  const focused = computed<Shot | null>(() =>
    focusedId.value === null ? null : (byId.value.get(focusedId.value) ?? null),
  )

  /** The header's counts, from the shots on screen, so they follow a decision at once. */
  const counts = computed<Counts>(() => {
    const tally: Counts = { shots: 0, kept: 0, rejected: 0, undecided: 0, videos: 0 }
    for (const shot of order.value) {
      tally.shots += 1
      if (shot.decision === 'keep') tally.kept += 1
      else if (shot.decision === 'reject') tally.rejected += 1
      else tally.undecided += 1
      if (isVideo(shot)) tally.videos += 1
    }
    return tally
  })

  const figures = computed<ApproveFigures>(() => figuresOf(counts.value))

  const shot = (id: number): Shot | null => byId.value.get(id) ?? null

  function show(text: string, undo: boolean): number {
    toastId += 1
    toast.value = { id: toastId, text, undo }
    return toastId
  }

  /** Clears the toast. With an id, only if that toast is still the one showing. */
  function dismissToast(id?: number): void {
    if (id === undefined || toast.value?.id === id) toast.value = null
  }

  /** True while a write of the roll on screen has not been answered. */
  const writing = (): boolean => waiting.some((write) => write.roll === name.value)

  /**
   * Draws shots as they stand: the newest waiting decision on the shot, or else the decision
   * the server last confirmed. This is the only place a shot's decision changes on screen.
   */
  function draw(ids: Iterable<number>): void {
    for (const id of ids) {
      const drawn = byId.value.get(id)
      if (drawn === undefined) continue
      let decision = confirmed.get(id) ?? drawn.decision
      for (const write of waiting) {
        if (write.roll === name.value && write.sets?.ids.includes(id)) {
          decision = write.sets.decision
        }
      }
      drawn.decision = decision
    }
  }

  /** Shows a roll as the server answered it, with the decisions still waiting drawn over it. */
  function take(detail: RollDetail): void {
    roll.value = detail.roll
    groups.value = detail.groups
    notScored.value = detail.not_scored
    confirmed.clear()
    for (const each of order.value) confirmed.set(each.id, each.decision)
    draw(waiting.flatMap((write) => write.sets?.ids ?? []))
    if (focusedId.value === null || !byId.value.has(focusedId.value)) {
      focusedId.value = order.value[0]?.id ?? null
    }
  }

  /**
   * Sends a write once every write made before it has been answered. `send` is told whether
   * all of those worked, and answers whether this one did. When the last write has been
   * answered and the screen may differ from the server, the roll is read again.
   */
  function inTurn(write: Write, send: (clean: boolean) => Promise<boolean>): Promise<void> {
    waiting.push(write)
    writesMade += 1
    if (write.sets) draw(write.sets.ids)

    const run = async (): Promise<void> => {
      let worked = false
      try {
        worked = await send(write.clean)
      } finally {
        waiting = waiting.filter((each) => each !== write)
        if (!worked) {
          for (const later of waiting) if (later.roll === write.roll) later.clean = false
        }
        // Its shots now show the next waiting decision, or what the server confirmed.
        if (write.sets) draw(write.sets.ids)
      }
    }
    const turn = lastWrite.then(run, run)
    lastWrite = turn
    return turn.then(() => (stale && !writing() ? refresh() : undefined))
  }

  /**
   * Reads the roll while no write is waiting. The answer is shown only if no write was made
   * between the asking and the answer. Otherwise it may be older than the screen: it is
   * dropped, and the roll is read once more when the last write has been answered. Answers
   * the failure when a read was sent and failed.
   */
  async function reread(): Promise<ApiError | null> {
    const rollName = name.value
    if (rollName === null) return null
    stale = true
    while (stale && !writing()) {
      stale = false
      const asked = writesMade
      let detail: RollDetail
      try {
        detail = await api.getRoll(rollName)
      } catch (failure) {
        if (name.value !== rollName) return null
        stale = true
        return asApiError(failure)
      }
      if (name.value !== rollName) return null
      if (writesMade === asked) take(detail)
      else stale = true
    }
    return null
  }

  /** Reads the roll again without clearing the screen. Keeps what is shown if it fails. */
  async function refresh(): Promise<void> {
    // A failure here follows one that is already on screen.
    await reread()
  }

  async function load(rollName: string, focus?: number): Promise<void> {
    const sameRoll = name.value === rollName && status.value === 'ready'
    name.value = rollName
    let failure: ApiError | null = null
    if (sameRoll) {
      // Back from a shot's detail view. A write still waiting keeps its place on screen.
      failure = await reread()
    } else {
      status.value = 'loading'
      roll.value = null
      groups.value = []
      notScored.value = []
      confirmed.clear()
      toast.value = null
      problem.value = null
      saidReadOnly = false
      approval.step = 'idle'
      approval.failed = null
      approval.justApproved = false
      // A write of this roll can still be waiting: the roll failed to load and is tried again.
      stale = writing()
      try {
        const detail = await api.getRoll(rollName)
        if (name.value !== rollName) return // another roll was opened meanwhile
        take(detail)
        if (stale) void refresh()
      } catch (thrown) {
        failure = asApiError(thrown)
      }
    }
    if (name.value !== rollName) return
    if (failure) {
      loadError.value = failure
      status.value = isNotFound(failure) ? 'missing' : 'failed'
      return
    }
    loadError.value = null
    status.value = 'ready'
    const wanted = focus ?? (sameRoll ? focusedId.value : null)
    focusedId.value =
      wanted !== null && byId.value.has(wanted) ? wanted : (order.value[0]?.id ?? null)
  }

  function focus(id: number): void {
    if (byId.value.has(id)) focusedId.value = id
  }

  /** J and K: the next or the previous shot, across groups. */
  function move(delta: 1 | -1): void {
    focusedId.value = step(
      order.value.map((each) => each.id),
      focusedId.value,
      delta,
    )
  }

  /** P, X and Z on a roll past review do nothing, and say why the first time. */
  function sayReadOnly(): void {
    if (saidReadOnly) return
    saidReadOnly = true
    show(copy.toast.readOnly, false)
  }

  /**
   * Keep or reject: the focused shot, or the shots named. The screen changes at once. If the
   * server refuses or does not answer, the shots show what the server last confirmed and an
   * error says why.
   */
  async function decide(decision: Decision, ids?: readonly number[]): Promise<void> {
    const rollName = name.value
    if (rollName === null || roll.value === null) return
    if (!reviewable.value) return sayReadOnly()
    // The approval was confirmed with the decisions as they were.
    if (approval.step === 'approving') return
    const wanted = ids ?? (focusedId.value === null ? [] : [focusedId.value])
    const targets = wanted
      .map((id) => byId.value.get(id))
      .filter((each): each is Shot => each !== undefined && each.decision !== decision)
    if (targets.length === 0) return
    const targetIds = targets.map((each) => each.id)
    const names = targets.map((each) => each.name)
    problem.value = null
    const shown = show(copy.toast.decided(decision, targets.length), true)

    await inTurn({ roll: rollName, sets: { ids: targetIds, decision }, clean: true }, async () => {
      try {
        const result = await api.setDecision(rollName, targetIds, decision)
        if (name.value !== rollName) return true
        for (const id of targetIds) confirmed.set(id, decision)
        if (roll.value) roll.value.undoable = result.undoable
        return true
      } catch (failure) {
        if (name.value !== rollName) return false
        const error = asApiError(failure)
        // The server may hold something else than the screen: part of a batch, a roll approved
        // from another window, or this very decision when its answer was lost.
        stale = true
        dismissToast(shown)
        if (error.code === 'roll_not_reviewable') {
          problem.value = {
            copy: copy.errors.decisionOnApprovedRoll,
            retryLabel: null,
            retry: null,
          }
        } else {
          problem.value = {
            copy: isTimeout(error)
              ? copy.errors.decisionUnknown(names)
              : copy.errors.decision(names, serverSays(error)),
            retryLabel: copy.errors.retryDecision,
            // A retry with nothing left to change (the server had saved it) clears the error.
            retry: () => {
              problem.value = null
              return decide(decision, targetIds)
            },
          }
        }
        return false
      }
    })
  }

  /** Z: undo the last decision action, whichever shots it changed. */
  async function undo(): Promise<void> {
    const rollName = name.value
    if (rollName === null || roll.value === null) return
    if (!reviewable.value) return sayReadOnly()
    if (approval.step === 'approving') return

    await inTurn({ roll: rollName, sets: null, clean: true }, async (clean) => {
      if (name.value !== rollName || roll.value === null) return false
      if (!clean) {
        // The undo was pressed to follow a change that was never saved. Sending it would
        // take back an older action.
        show(copy.toast.undoDropped, false)
        return false
      }
      if (roll.value.undoable === 0) {
        show(copy.toast.nothingToUndo, false)
        return true
      }
      try {
        const result = await api.undo(rollName)
        if (name.value !== rollName) return true
        for (const change of result.restored) confirmed.set(change.shot_id, change.to)
        draw(result.restored.map((change) => change.shot_id))
        if (roll.value) roll.value.undoable = result.undoable
        problem.value = null
        const [first] = result.restored
        if (first === undefined) return true
        const restoredTo = result.restored.every((change) => change.to === first.to)
          ? first.to
          : null
        const firstShot = byId.value.get(first.shot_id)
        show(
          result.restored.length === 1 && firstShot
            ? copy.toast.undoneOne(firstShot.name, first.to)
            : copy.toast.undoneMany(result.restored.length, restoredTo),
          false,
        )
        if (firstShot) focusedId.value = firstShot.id
        return true
      } catch (failure) {
        if (name.value !== rollName) return false
        const error = asApiError(failure)
        if (error.code === 'nothing_to_undo') {
          if (roll.value) roll.value.undoable = 0
          show(copy.toast.nothingToUndo, false)
          return true
        }
        stale = true
        if (error.code === 'roll_not_reviewable') {
          sayReadOnly()
        } else if (isTimeout(error)) {
          dismissToast()
          // No retry: if the server did undo, a second undo would take back one action more.
          problem.value = { copy: copy.errors.undoUnknown, retryLabel: null, retry: null }
        } else {
          dismissToast()
          problem.value = {
            copy: copy.errors.undo(serverSays(error)),
            retryLabel: copy.errors.retryUndo,
            retry: undo,
          }
        }
        return false
      }
    })
  }

  /** The first press of Approve roll. Nothing is sent: the second step asks once more. */
  function beginApprove(): void {
    if (!reviewable.value || approval.step !== 'idle') return
    approval.failed = null
    approval.step = 'confirming'
  }

  function cancelApprove(): void {
    if (approval.step === 'confirming') approval.step = 'idle'
  }

  /**
   * Reads the roll from inside a write's turn and answers it, or the failure. Nothing else is
   * with the server during a turn, so the answer is exact and is not held to `reread`'s rule.
   */
  async function readInTurn(rollName: string): Promise<RollDetail | ApiError> {
    try {
      return await api.getRoll(rollName)
    } catch (failure) {
      return asApiError(failure)
    }
  }

  /**
   * The approval's turn. Approving cannot be undone and sends every shot that is not rejected,
   * so it is sent only when every write before it worked and the server holds the decisions
   * the reviewer confirmed. Answers whether the roll is approved.
   */
  async function approveInTurn(
    rollName: string,
    confirmedFigures: ApproveFigures,
    clean: boolean,
  ): Promise<boolean> {
    if (name.value !== rollName) return false
    if (!clean) {
      approval.failed = copy.errors.approvalDropped
      return false
    }
    const detail = await readInTurn(rollName)
    if (name.value !== rollName) return false
    if (detail instanceof Error) {
      approval.failed = copy.errors.approval(serverSays(detail))
      return false
    }
    const serverShots = readingOrder(detail.groups, detail.not_scored)
    const asConfirmed =
      sameFigures(confirmedFigures, figuresOf(detail.roll.counts)) &&
      serverShots.length === order.value.length &&
      serverShots.every((each) => byId.value.get(each.id)?.decision === each.decision)
    take(detail)
    if (!detail.roll.reviewable) return true // approved from another window: the screen says so
    if (!asConfirmed) {
      approval.failed = copy.errors.approvalChanged
      return false
    }
    try {
      const result = await api.approve(rollName)
      if (name.value !== rollName) return true
      roll.value = { ...result.roll, undoable: 0 }
      approval.justApproved = true
      toast.value = null
      // Any error still shown is older than the second press, and its retry can no longer run.
      problem.value = null
      return true
    } catch (failure) {
      if (name.value !== rollName) return false
      const error = asApiError(failure)
      // A 409 means the server holds another state than the screen: the roll is approved
      // already, or another request is approving it now. With no answer, the server may have
      // approved it all the same. Read the roll again, then say what happened unless the roll
      // turns out to be approved.
      if (error.status === 409 || isUnreachable(error)) {
        const now = await readInTurn(rollName)
        if (name.value !== rollName) return false
        if (now instanceof Error) stale = true
        else take(now)
      }
      if (!reviewable.value) return true
      approval.failed = isTimeout(error)
        ? copy.errors.approvalUnknown
        : copy.errors.approval(serverSays(error))
      return false
    }
  }

  /** The second press. Approving cannot be undone, so it never runs without the first. */
  async function confirmApprove(): Promise<void> {
    const rollName = name.value
    if (rollName === null || approval.step !== 'confirming' || !reviewable.value) return
    approval.step = 'approving'
    // What the confirm line said when it was pressed.
    const confirmedFigures = { ...figures.value }

    await inTurn({ roll: rollName, sets: null, clean: true }, async (clean) => {
      try {
        return await approveInTurn(rollName, confirmedFigures, clean)
      } finally {
        if (name.value === rollName) approval.step = 'idle'
      }
    })
    // The roll list shows the roll's new state.
    await useRollsStore().load()
  }

  return {
    name,
    status,
    loadError,
    roll,
    groups,
    notScored,
    focusedId,
    toast,
    problem,
    approval,
    sections,
    order,
    counts,
    figures,
    reviewable,
    focused,
    shot,
    load,
    refresh,
    focus,
    move,
    decide,
    undo,
    beginApprove,
    cancelApprove,
    confirmApprove,
    dismissToast,
  }
})
