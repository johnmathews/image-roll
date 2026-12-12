/**
 * The roll on screen: its shots, where focus is, and everything that changes it.
 *
 * The contact sheet and the shot detail view both read this store, so a decision made on one
 * shows on the other and focus is on the same shot when the reviewer goes back.
 *
 * A decision shows at once and is taken back if the server refuses it. Requests that change the
 * roll go to the server one at a time, in the order they were made, so an undo always follows
 * the decision it was pressed after.
 */
import { defineStore } from 'pinia'
import { computed, reactive, ref } from 'vue'

import { type ApiError, api, asApiError, isNotFound, isUnreachable } from '@/api/client'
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
  /** The requests that change the roll, one after another. */
  let pending: Promise<void> = Promise.resolve()
  /**
   * Counts every change the reviewer starts. An answer to "what does the roll hold" that was
   * asked for before a change began is older than the screen, and is not shown.
   */
  let changes = 0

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

  const figures = computed<ApproveFigures>(() => ({
    total: counts.value.shots,
    sending: counts.value.shots - counts.value.rejected,
    rejected: counts.value.rejected,
    undecided: counts.value.undecided,
  }))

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

  function take(detail: RollDetail): void {
    roll.value = detail.roll
    groups.value = detail.groups
    notScored.value = detail.not_scored
  }

  /** Runs after every request made before it has finished, whether it worked or not. */
  function inTurn(task: () => Promise<void>): Promise<void> {
    pending = pending.then(task, task)
    return pending
  }

  async function load(rollName: string, focus?: number): Promise<void> {
    const sameRoll = name.value === rollName && status.value === 'ready'
    name.value = rollName
    if (!sameRoll) {
      status.value = 'loading'
      roll.value = null
      groups.value = []
      notScored.value = []
      toast.value = null
      problem.value = null
      saidReadOnly = false
      approval.step = 'idle'
      approval.failed = null
      approval.justApproved = false
    }
    try {
      // Reading the same roll again (back from a shot's detail view) waits for the changes
      // already on their way, so the answer holds them.
      if (sameRoll) await pending
      const asked = changes
      const detail = await api.getRoll(rollName)
      if (name.value !== rollName) return // another roll was opened meanwhile
      if (!sameRoll || changes === asked) take(detail)
      loadError.value = null
      status.value = 'ready'
      const wanted = focus ?? (sameRoll ? focusedId.value : null)
      focusedId.value =
        wanted !== null && byId.value.has(wanted) ? wanted : (order.value[0]?.id ?? null)
    } catch (failure) {
      if (name.value !== rollName) return
      loadError.value = asApiError(failure)
      status.value = isNotFound(failure) ? 'missing' : 'failed'
    }
  }

  /** Reads the roll again without clearing the screen. Keeps what is shown if it fails. */
  async function refresh(): Promise<void> {
    const rollName = name.value
    if (rollName === null) return
    try {
      const asked = changes
      const detail = await api.getRoll(rollName)
      if (name.value !== rollName || changes !== asked) return
      take(detail)
      if (focusedId.value === null || !byId.value.has(focusedId.value)) {
        focusedId.value = order.value[0]?.id ?? null
      }
    } catch {
      // The failure that led here is already on screen.
    }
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
   * server refuses, the shots go back as they were and an error says why.
   */
  async function decide(decision: Decision, ids?: readonly number[]): Promise<void> {
    const rollName = name.value
    if (rollName === null || roll.value === null) return
    if (!reviewable.value) return sayReadOnly()
    const wanted = ids ?? (focusedId.value === null ? [] : [focusedId.value])
    const targets = wanted
      .map((id) => byId.value.get(id))
      .filter((each): each is Shot => each !== undefined && each.decision !== decision)
    if (targets.length === 0) return
    const before = targets.map((each) => ({ shot: each, was: each.decision }))
    changes += 1
    for (const each of targets) each.decision = decision
    problem.value = null
    const shown = show(copy.toast.decided(decision, targets.length), true)
    const targetIds = targets.map((each) => each.id)

    await inTurn(async () => {
      try {
        const result = await api.setDecision(rollName, targetIds, decision)
        if (name.value === rollName && roll.value) roll.value.undoable = result.undoable
      } catch (failure) {
        if (name.value !== rollName) return
        const error = asApiError(failure)
        // A later decision on the same shot stands. Only what this action set goes back.
        for (const { shot: each, was } of before) {
          if (each.decision === decision) each.decision = was
        }
        dismissToast(shown)
        if (error.code === 'roll_not_reviewable') {
          problem.value = {
            copy: copy.errors.decisionOnApprovedRoll,
            retryLabel: null,
            retry: null,
          }
        } else {
          problem.value = {
            copy: copy.errors.decision(
              targets.map((each) => each.name),
              serverSays(error),
            ),
            retryLabel: copy.errors.retryDecision,
            retry: () => decide(decision, targetIds),
          }
        }
        // The server answered, so it may hold something else than the screen: part of a batch,
        // or a roll approved from another window.
        if (!isUnreachable(error)) await refresh()
      }
    })
  }

  /** Z: undo the last decision action, whichever shots it changed. */
  async function undo(): Promise<void> {
    const rollName = name.value
    if (rollName === null || roll.value === null) return
    if (!reviewable.value) return sayReadOnly()
    changes += 1

    await inTurn(async () => {
      if (name.value !== rollName || roll.value === null) return
      if (roll.value.undoable === 0) {
        show(copy.toast.nothingToUndo, false)
        return
      }
      try {
        const result = await api.undo(rollName)
        if (name.value !== rollName) return
        for (const change of result.restored) {
          const restored = byId.value.get(change.shot_id)
          if (restored) restored.decision = change.to
        }
        if (roll.value) roll.value.undoable = result.undoable
        problem.value = null
        const [first] = result.restored
        if (first === undefined) return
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
      } catch (failure) {
        if (name.value !== rollName) return
        const error = asApiError(failure)
        if (error.code === 'nothing_to_undo') {
          if (roll.value) roll.value.undoable = 0
          show(copy.toast.nothingToUndo, false)
        } else if (error.code === 'roll_not_reviewable') {
          await refresh()
          sayReadOnly()
        } else {
          dismissToast()
          problem.value = {
            copy: copy.errors.undo(serverSays(error)),
            retryLabel: copy.errors.retryUndo,
            retry: undo,
          }
        }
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

  /** The second press. Approving cannot be undone, so it never runs without the first. */
  async function confirmApprove(): Promise<void> {
    const rollName = name.value
    if (rollName === null || approval.step !== 'confirming' || !reviewable.value) return
    approval.step = 'approving'
    changes += 1

    await inTurn(async () => {
      try {
        const result = await api.approve(rollName)
        if (name.value !== rollName) return
        roll.value = { ...result.roll, undoable: 0 }
        approval.justApproved = true
        toast.value = null
        problem.value = null
      } catch (failure) {
        if (name.value !== rollName) return
        const error = asApiError(failure)
        // A 409 means the server holds another state than the screen: the roll is approved
        // already, or another request is approving it now. Read it again, then say what the
        // server said unless the roll turns out to be approved.
        if (error.status === 409) await refresh()
        if (reviewable.value) approval.failed = copy.errors.approval(serverSays(error))
      } finally {
        if (name.value === rollName) approval.step = 'idle'
      }
      // The roll list shows the roll's new state.
      await useRollsStore().load()
    })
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
