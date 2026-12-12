import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import type {
  ApproveResult,
  Counts,
  Decision,
  DecisionChange,
  DecisionResult,
  RollDetail,
  Shot,
  UndoResult,
} from '@/api/types'
import { useRollsStore } from '@/stores/rolls'
import { useSheetStore } from '@/stores/sheet'

import { demoRoll, rollHead } from './fixtures'

const fake = vi.hoisted(() => ({
  listRolls: vi.fn(),
  getRoll: vi.fn(),
  getShot: vi.fn(),
  setDecision: vi.fn(),
  undo: vi.fn(),
  approve: vi.fn(),
}))

vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const ROLL = '2026-12-11_demo_01'

function decided(overrides: Partial<DecisionResult> = {}): DecisionResult {
  return {
    roll: ROLL,
    action: '3f9c1a2b4d5e',
    decision: 'keep',
    changed: [],
    unchanged: [],
    counts: { shots: 8, kept: 0, rejected: 0, undecided: 8, videos: 2 },
    undoable: 1,
    ...overrides,
  }
}

function undone(overrides: Partial<UndoResult> = {}): UndoResult {
  return {
    roll: ROLL,
    action: '3f9c1a2b4d5e',
    restored: [{ shot_id: 4, from: 'reject', to: 'undecided' }],
    counts: { shots: 8, kept: 0, rejected: 0, undecided: 8, videos: 2 },
    undoable: 0,
    ...overrides,
  }
}

/** A promise the test settles by hand, to look at the screen while a request is in flight. */
function deferred<T>(): {
  promise: Promise<T>
  resolve: (value: T) => void
  reject: (e: unknown) => void
} {
  let resolve!: (value: T) => void
  let reject!: (e: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

async function loaded(roll: RollDetail = demoRoll()) {
  fake.getRoll.mockResolvedValue(roll)
  const sheet = useSheetStore()
  await sheet.load(ROLL)
  return sheet
}

/** One write the fake server has been sent and has not answered yet. */
interface Sent {
  what: string
  /** The server does it and says so. */
  accept: () => void
  /** The server answers with an error and changes nothing. */
  refuse: (error: ApiError) => void
  /** The server does it, and its answer never arrives. */
  lose: (error: ApiError) => void
}

/**
 * A server that holds the roll, so a test can compare the screen with it. Each write waits until
 * the test answers it. A read is answered at once with what the server holds then.
 */
function server(detail: RollDetail = demoRoll()) {
  const actions: { id: number; was: Decision }[][] = []
  const sent: Sent[] = []
  let approvedWith: Record<number, Decision> | null = null
  const shots = (): Shot[] => [...detail.groups.flatMap((each) => each.shots), ...detail.not_scored]
  const decisions = (): Record<number, Decision> =>
    Object.fromEntries(shots().map((each) => [each.id, each.decision]))
  const counts = (): Counts => {
    const all = shots()
    const rejected = all.filter((each) => each.decision === 'reject').length
    const kept = all.filter((each) => each.decision === 'keep').length
    return {
      shots: all.length,
      kept,
      rejected,
      undecided: all.length - kept - rejected,
      videos: all.filter((each) => each.shape === 'video').length,
    }
  }
  const read = (): RollDetail => {
    detail.roll.counts = counts()
    detail.roll.undoable = actions.length
    return JSON.parse(JSON.stringify(detail)) as RollDetail
  }
  const set = (ids: readonly number[], decision: Decision): void => {
    const action = shots()
      .filter((each) => ids.includes(each.id) && each.decision !== decision)
      .map((each) => ({ id: each.id, was: each.decision }))
    for (const each of shots()) if (ids.includes(each.id)) each.decision = decision
    if (action.length > 0) actions.push(action)
  }
  const answer = (what: string): Promise<{ done: boolean; error?: ApiError }> =>
    new Promise((resolve) =>
      sent.push({
        what,
        accept: () => resolve({ done: true }),
        refuse: (error) => resolve({ done: false, error }),
        lose: (error) => resolve({ done: true, error }),
      }),
    )

  fake.getRoll.mockImplementation(async () => read())
  fake.setDecision.mockImplementation(
    async (_roll: string, ids: readonly number[], decision: Decision) => {
      const { done, error } = await answer(`${decision} ${ids.join(',')}`)
      if (done) set(ids, decision)
      if (error) throw error
      return decided({ decision, counts: counts(), undoable: actions.length })
    },
  )
  fake.undo.mockImplementation(async () => {
    const { done, error } = await answer('undo')
    const restored: DecisionChange[] = []
    if (done) {
      const action = actions.pop()
      if (!action) throw new ApiError(409, 'nothing_to_undo', 'Nothing to undo.')
      for (const { id, was } of action) {
        const restoredShot = shots().find((each) => each.id === id)!
        restored.push({ shot_id: id, from: restoredShot.decision, to: was })
        restoredShot.decision = was
      }
    }
    if (error) throw error
    return undone({ restored, counts: counts(), undoable: actions.length })
  })
  fake.approve.mockImplementation(async (_roll: string, options?: { rejectAll?: boolean }) => {
    const rejectAll = options?.rejectAll === true
    const { done, error } = await answer(rejectAll ? 'approve reject_all' : 'approve')
    const nothingKept = shots().every((each) => each.decision === 'reject')
    if (done && nothingKept && !rejectAll) {
      throw new ApiError(409, 'all_rejected', 'Every shot is rejected.', 'Send reject_all.')
    }
    if (done && rejectAll && !nothingKept) {
      throw new ApiError(409, 'not_all_rejected', 'Not every shot is rejected.', null)
    }
    if (done) {
      approvedWith = decisions()
      detail.roll.state = nothingKept ? 'nothing_kept' : 'approved'
      detail.roll.reviewable = false
      detail.roll.upload = { status: nothingKept ? 'none' : 'ready', reason: null }
    }
    if (error) throw error
    const result: ApproveResult = {
      roll: read().roll,
      status: nothingKept ? 'nothing_to_upload' : 'promoted',
      outbox_path: '/photos/20_outbox/2026-12-11_demo_01',
      counts: { shots_promoted: 0, shots_rejected: 0, files_promoted: 0 },
      message: 'Promoted roll',
    }
    return result
  })

  return {
    /** Every write sent so far, answered or not, in the order it arrived. */
    sent,
    whats: (): string[] => sent.map((each) => each.what),
    decisions,
    counts,
    /** A change made from another window: the app is not told. */
    change: (id: number, decision: Decision): void => set([id], decision),
    /** The decisions the roll was approved with, or null while it is not approved. */
    approvedWith: (): Record<number, Decision> | null => approvedWith,
  }
}

async function opened() {
  const sheet = useSheetStore()
  await sheet.load(ROLL)
  return sheet
}

const onScreen = (sheet: ReturnType<typeof useSheetStore>): Record<number, Decision> =>
  Object.fromEntries(sheet.order.map((each) => [each.id, each.decision]))
/** Lets every answer that has arrived be dealt with. */
const settle = (): Promise<void> => new Promise((resolve) => setTimeout(resolve, 0))
const busy = (): ApiError => new ApiError(503, 'catalogue_busy', 'The catalogue is busy.')
const down = (): ApiError => new ApiError(0, 'unreachable', 'no answer')
const late = (): ApiError => new ApiError(0, 'timeout', 'no answer in time')

beforeEach(() => {
  setActivePinia(createPinia())
  for (const call of Object.values(fake)) call.mockReset()
  fake.listRolls.mockResolvedValue([])
})

describe('loading a roll', () => {
  it('shows the roll and puts focus on the first shot in reading order', async () => {
    const sheet = await loaded()

    expect(sheet.status).toBe('ready')
    expect(sheet.focusedId).toBe(3)
    expect(sheet.order.map((shot) => shot.id)).toEqual([3, 4, 2, 7, 10, 11, 18, 38])
  })

  it('can put focus on a shot the address names', async () => {
    fake.getRoll.mockResolvedValue(demoRoll())
    const sheet = useSheetStore()
    await sheet.load(ROLL, 10)
    expect(sheet.focusedId).toBe(10)
  })

  it('says a roll is missing when the server has none of that name', async () => {
    fake.getRoll.mockRejectedValue(new ApiError(404, 'unknown_roll', 'No roll named x'))
    const sheet = useSheetStore()
    await sheet.load('x')
    expect(sheet.status).toBe('missing')
  })

  it('keeps the failure when the server does not answer', async () => {
    fake.getRoll.mockRejectedValue(new ApiError(0, 'unreachable', 'no answer'))
    const sheet = useSheetStore()
    await sheet.load(ROLL)
    expect(sheet.status).toBe('failed')
    expect(sheet.loadError?.code).toBe('unreachable')
  })

  it('heads each group and puts the videos last', async () => {
    const sheet = await loaded()
    expect(sheet.sections.map((section) => [section.title, section.meta, section.span])).toEqual([
      ['Group 1', 'Burst · 3 shots · 14:02', 3],
      ['Group 2', 'Single · 14:02', 1],
      ['Group 3', 'Similar · 2 shots · 14:02', 2],
      ['Videos', '2 videos · not scored', 2],
    ])
  })
})

describe('moving focus', () => {
  it('moves across groups with J and K and stops at the ends', async () => {
    const sheet = await loaded()

    sheet.move(1)
    sheet.move(1)
    expect(sheet.focusedId).toBe(2)
    sheet.move(1)
    expect(sheet.focusedId).toBe(7)
    sheet.move(-1)
    expect(sheet.focusedId).toBe(2)
    sheet.focus(38)
    sheet.move(1)
    expect(sheet.focusedId).toBe(38)
  })
})

describe('keep and reject', () => {
  it('shows the decision, the count and the toast before the server answers', async () => {
    const sheet = await loaded()
    const request = deferred<DecisionResult>()
    fake.setDecision.mockReturnValue(request.promise)

    const done = sheet.decide('keep')

    expect(sheet.focused?.decision).toBe('keep')
    expect(sheet.counts).toEqual({ shots: 8, kept: 1, rejected: 0, undecided: 7, videos: 2 })
    expect(sheet.toast).toMatchObject({ text: 'Kept 1 shot.', undo: true })
    await vi.waitFor(() => expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [3], 'keep'))
    expect(sheet.roll?.undoable).toBe(0)

    request.resolve(decided())
    await done
    expect(sheet.roll?.undoable).toBe(1)
    expect(sheet.problem).toBeNull()
  })

  it('rejects the focused shot', async () => {
    const sheet = await loaded()
    fake.setDecision.mockResolvedValue(decided({ decision: 'reject' }))
    sheet.focus(4)

    await sheet.decide('reject')

    expect(sheet.shot(4)?.decision).toBe('reject')
    expect(sheet.counts.rejected).toBe(1)
    expect(sheet.toast?.text).toBe('Rejected 1 shot.')
  })

  it('takes the decision back and says why when the server refuses', async () => {
    const sheet = await loaded()
    fake.setDecision.mockRejectedValue(
      new ApiError(
        500,
        'operation_failed',
        'The catalogue could not be written.',
        'Check the disk.',
      ),
    )

    await sheet.decide('reject')

    expect(sheet.focused?.decision).toBe('undecided')
    expect(sheet.counts).toEqual({ shots: 8, kept: 0, rejected: 0, undecided: 8, videos: 2 })
    expect(sheet.toast).toBeNull()
    expect(sheet.refusals).toHaveLength(1)
    expect(sheet.refusals[0]!.copy).toEqual({
      failed: 'The reject for DEMO0003 wasn’t saved.',
      detail: 'DEMO0003 is still undecided.',
      reason: 'The catalogue could not be written. Check the disk.',
    })
    // The server may have changed part of a batch, so the roll is read again.
    expect(fake.getRoll).toHaveBeenCalledTimes(2)
  })

  it('takes the decision back when the server does not answer, and can try again', async () => {
    const sheet = await loaded()
    fake.setDecision.mockRejectedValueOnce(new ApiError(0, 'unreachable', 'no answer'))

    await sheet.decide('keep')

    expect(sheet.focused?.decision).toBe('undecided')
    expect(sheet.refusals[0]!.copy.detail).toContain('The server didn’t answer.')
    expect(sheet.refusals[0]!.retryLabel).toBe('Retry keep')

    fake.setDecision.mockResolvedValue(decided())
    await sheet.retryRefusal(sheet.refusals[0]!.id)

    expect(sheet.focused?.decision).toBe('keep')
    expect(sheet.refusals).toEqual([])
  })

  it('leaves a later decision alone when an earlier one is taken back', async () => {
    const sheet = await loaded()
    const first = deferred<DecisionResult>()
    fake.setDecision.mockReturnValueOnce(first.promise).mockResolvedValue(decided())

    const keeping = sheet.decide('keep')
    const rejecting = sheet.decide('reject')
    first.reject(new ApiError(0, 'unreachable', 'no answer'))
    await Promise.all([keeping, rejecting])

    expect(sheet.focused?.decision).toBe('reject')
  })

  it('sets several shots in one action and counts only the ones that change', async () => {
    const roll = demoRoll()
    roll.groups[0]!.shots[1]!.decision = 'reject'
    const sheet = await loaded(roll)
    fake.setDecision.mockResolvedValue(decided({ decision: 'reject' }))

    await sheet.decide('reject', [3, 4, 2])

    expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [3, 2], 'reject')
    expect(sheet.toast?.text).toBe('Rejected 2 shots.')
    expect(sheet.counts.rejected).toBe(3)
  })

  it('does nothing for a shot that already has the decision', async () => {
    const roll = demoRoll()
    roll.groups[0]!.shots[0]!.decision = 'keep'
    const sheet = await loaded(roll)

    await sheet.decide('keep')

    expect(fake.setDecision).not.toHaveBeenCalled()
    expect(sheet.toast).toBeNull()
  })
})

describe('reading the roll again', () => {
  // Going back from a shot to its sheet reads the roll again. That must never put an older
  // answer over a decision the reviewer has just made.
  it('waits for a decision on its way, so the answer it shows holds that decision', async () => {
    const sheet = await loaded()
    const request = deferred<DecisionResult>()
    fake.setDecision.mockReturnValue(request.promise)
    let onServer: 'undecided' | 'reject' = 'undecided'
    fake.getRoll.mockImplementation(async () => {
      const roll = demoRoll()
      roll.groups[0]!.shots[0]!.decision = onServer
      return roll
    })

    const rejecting = sheet.decide('reject')
    const reading = sheet.load(ROLL)
    onServer = 'reject'
    request.resolve(decided({ decision: 'reject' }))
    await Promise.all([rejecting, reading])

    expect(sheet.shot(3)?.decision).toBe('reject')
    expect(sheet.counts.rejected).toBe(1)
  })

  it('keeps a decision made while the answer was on its way', async () => {
    const srv = server()
    const sheet = await opened()
    const old = deferred<RollDetail>()
    fake.getRoll.mockReturnValueOnce(old.promise)

    const reading = sheet.load(ROLL)
    await vi.waitFor(() => expect(fake.getRoll).toHaveBeenCalledTimes(2))
    void sheet.decide('keep')
    await settle()
    srv.sent[0]!.accept()
    await settle()
    old.resolve(demoRoll()) // read before the decision: every shot undecided
    await reading
    await settle()

    expect(sheet.shot(3)?.decision).toBe('keep')
    expect(onScreen(sheet)).toEqual(srv.decisions())
    expect(sheet.status).toBe('ready')
    expect(fake.getRoll).toHaveBeenCalledTimes(3) // the old answer was dropped and the roll read again
  })
})

describe('undo', () => {
  it('restores what the server restored, says so and moves focus there', async () => {
    const roll = demoRoll({ undoable: 1 })
    roll.groups[0]!.shots[1]!.decision = 'reject'
    const sheet = await loaded(roll)
    fake.undo.mockResolvedValue(undone())

    await sheet.undo()

    expect(sheet.shot(4)?.decision).toBe('undecided')
    expect(sheet.counts.rejected).toBe(0)
    expect(sheet.toast).toMatchObject({ text: 'Undone. DEMO0004 is undecided again.', undo: false })
    expect(sheet.focusedId).toBe(4)
    expect(sheet.roll?.undoable).toBe(0)
  })

  it('says how many shots a batch undo restored', async () => {
    const sheet = await loaded(demoRoll({ undoable: 1 }))
    fake.undo.mockResolvedValue(
      undone({
        restored: [
          { shot_id: 3, from: 'reject', to: 'undecided' },
          { shot_id: 4, from: 'reject', to: 'undecided' },
        ],
      }),
    )

    await sheet.undo()

    expect(sheet.toast?.text).toBe('Undone. 2 shots are undecided again.')
  })

  it('asks nothing of the server when there is nothing to undo', async () => {
    const sheet = await loaded()

    await sheet.undo()

    expect(fake.undo).not.toHaveBeenCalled()
    expect(sheet.toast).toMatchObject({ text: 'Nothing to undo.', undo: false })
  })

  it('goes to the server after the decision it follows, never before', async () => {
    const sheet = await loaded()
    const request = deferred<DecisionResult>()
    const sent: string[] = []
    fake.setDecision.mockImplementation(() => {
      sent.push('decision')
      return request.promise
    })
    fake.undo.mockImplementation(async () => {
      sent.push('undo')
      return undone({ restored: [{ shot_id: 3, from: 'keep', to: 'undecided' }] })
    })

    const keeping = sheet.decide('keep')
    const undoing = sheet.undo()
    await vi.waitFor(() => expect(sent).toEqual(['decision']))
    await new Promise((resolve) => setTimeout(resolve, 5))
    expect(sent).toEqual(['decision']) // the undo waits for the decision's answer
    request.resolve(decided())
    await Promise.all([keeping, undoing])

    expect(sent).toEqual(['decision', 'undo'])
    expect(sheet.shot(3)?.decision).toBe('undecided')
  })

  it('keeps every decision and says why when the server refuses', async () => {
    const roll = demoRoll({ undoable: 1 })
    roll.groups[0]!.shots[1]!.decision = 'reject'
    const sheet = await loaded(roll)
    fake.undo.mockRejectedValue(new ApiError(0, 'unreachable', 'no answer'))

    await sheet.undo()

    expect(sheet.shot(4)?.decision).toBe('reject')
    expect(sheet.problem?.copy.failed).toBe('The last decision wasn’t undone.')
  })
})

describe('approve', () => {
  const approvedResult = (): ApproveResult => ({
    roll: rollHead({
      state: 'approved',
      reviewable: false,
      upload: { status: 'ready', reason: null },
    }),
    status: 'promoted',
    outbox_path: '/photos/20_outbox/2026-12-11_demo_01',
    counts: { shots_promoted: 8, shots_rejected: 0, files_promoted: 12 },
    message: 'Promoted roll',
  })

  it('asks once more before it approves, and Cancel goes back', async () => {
    const sheet = await loaded()

    sheet.beginApprove()
    expect(sheet.approval.step).toBe('confirming')
    expect(fake.approve).not.toHaveBeenCalled()

    sheet.cancelApprove()
    expect(sheet.approval.step).toBe('idle')
    expect(fake.approve).not.toHaveBeenCalled()
  })

  it('approves on the second step, and the roll is read-only from then on', async () => {
    const sheet = await loaded()
    const rolls = useRollsStore()
    const request = deferred<ApproveResult>()
    fake.approve.mockReturnValue(request.promise)

    sheet.beginApprove()
    const approving = sheet.confirmApprove()
    void sheet.confirmApprove() // a second press while it runs
    expect(sheet.approval.step).toBe('approving')

    request.resolve(approvedResult())
    await approving

    expect(fake.approve).toHaveBeenCalledTimes(1)
    expect(fake.approve).toHaveBeenCalledWith(ROLL)
    expect(sheet.roll?.state).toBe('approved')
    expect(sheet.reviewable).toBe(false)
    expect(sheet.approval).toMatchObject({ step: 'idle', failed: null, justApproved: true })
    expect(fake.listRolls).toHaveBeenCalled()
    expect(rolls.status).toBe('ready')
  })

  it('does not approve without the first step', async () => {
    const sheet = await loaded()
    await sheet.confirmApprove()
    expect(fake.approve).not.toHaveBeenCalled()
  })

  it('brings the button back and says what stopped it when the approval fails', async () => {
    const sheet = await loaded()
    fake.approve.mockRejectedValue(
      new ApiError(500, 'operation_failed', 'DEMO0003.DNG no longer matches its checksum.', null),
    )

    sheet.beginApprove()
    await sheet.confirmApprove()

    expect(sheet.approval.step).toBe('idle')
    expect(sheet.approval.failed?.failed).toBe('The roll wasn’t approved.')
    expect(sheet.approval.failed?.reason).toBe('DEMO0003.DNG no longer matches its checksum.')
    expect(sheet.reviewable).toBe(true)
  })

  it('says so when the server is already approving the roll, and reads the roll again', async () => {
    const sheet = await loaded()
    fake.approve.mockRejectedValue(
      new ApiError(
        409,
        'promote_running',
        'The roll is being approved by another request.',
        'Wait.',
      ),
    )

    sheet.beginApprove()
    await sheet.confirmApprove()

    expect(sheet.approval.failed?.reason).toBe(
      'The roll is being approved by another request. Wait.',
    )
    // Opening the roll, the check before the approval, and the read after the refusal.
    expect(fake.getRoll).toHaveBeenCalledTimes(3)
  })

  it('shows the roll as approved when the server says it already is', async () => {
    const sheet = await loaded()
    fake.approve.mockRejectedValue(new ApiError(409, 'already_approved', 'The roll is approved.'))
    const approved = demoRoll({
      state: 'approved',
      reviewable: false,
      upload: { status: 'ready', reason: null },
    })
    // In review at the check before the approval, approved by the time the approval arrives.
    fake.getRoll.mockResolvedValueOnce(demoRoll()).mockResolvedValue(approved)

    sheet.beginApprove()
    await sheet.confirmApprove()

    expect(fake.approve).toHaveBeenCalledTimes(1)
    expect(sheet.reviewable).toBe(false)
    expect(sheet.approval.failed).toBeNull()
  })

  it('sends no approval when the roll turns out to be approved already', async () => {
    const sheet = await loaded()
    fake.getRoll.mockResolvedValue(
      demoRoll({ state: 'approved', reviewable: false, upload: { status: 'ready', reason: null } }),
    )

    sheet.beginApprove()
    await sheet.confirmApprove()

    expect(fake.approve).not.toHaveBeenCalled()
    expect(sheet.reviewable).toBe(false)
    expect(sheet.approval).toMatchObject({ step: 'idle', failed: null, justApproved: false })
  })

  it('gives the figures the approve line states', async () => {
    const roll = demoRoll()
    roll.groups[0]!.shots[0]!.decision = 'keep'
    roll.groups[0]!.shots[1]!.decision = 'reject'
    roll.roll.counts = { shots: 8, kept: 1, rejected: 1, undecided: 6, videos: 2 }
    const sheet = await loaded(roll)
    expect(sheet.figures).toMatchObject({ total: 8, sending: 7, rejected: 1, undecided: 6 })
  })
})

describe('an approved roll', () => {
  const approved = () =>
    demoRoll({ state: 'approved', reviewable: false, upload: { status: 'ready', reason: null } })

  it('takes no decision, no undo and no approval, and asks nothing of the server', async () => {
    const sheet = await loaded(approved())

    await sheet.decide('keep')
    await sheet.decide('reject', [4, 2])
    await sheet.undo()
    sheet.beginApprove()
    await sheet.confirmApprove()

    expect(sheet.order.every((shot) => shot.decision === 'undecided')).toBe(true)
    expect(fake.setDecision).not.toHaveBeenCalled()
    expect(fake.undo).not.toHaveBeenCalled()
    expect(fake.approve).not.toHaveBeenCalled()
    expect(sheet.approval.step).toBe('idle')
  })

  it('says why once, and stays quiet after that', async () => {
    const sheet = await loaded(approved())

    await sheet.decide('keep')
    expect(sheet.toast).toMatchObject({
      text: 'Decisions on this roll can no longer change.',
      undo: false,
    })

    sheet.dismissToast()
    await sheet.decide('reject')
    await sheet.undo()
    expect(sheet.toast).toBeNull()
  })

  it('becomes read-only on screen when the server says the roll was approved elsewhere', async () => {
    const sheet = await loaded()
    fake.setDecision.mockRejectedValue(
      new ApiError(409, 'roll_not_reviewable', 'The roll is approved.'),
    )
    fake.getRoll.mockResolvedValue(approved())

    await sheet.decide('keep')

    expect(sheet.reviewable).toBe(false)
    expect(sheet.focused?.decision).toBe('undecided')
    expect(sheet.problem?.copy.detail).toContain('approved')
    expect(sheet.problem?.retry).toBeNull()
  })
})

describe('the write queue', () => {
  // The reviewer's probes P1 to P5, then the cases beside them.
  it('keeps a queued decision on screen when the write before it is refused (P1)', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('keep', [3])
    void sheet.decide('reject', [4])
    await settle()
    expect(srv.whats()).toEqual(['keep 3'])

    srv.sent[0]!.refuse(busy())
    await settle()
    expect(sheet.shot(3)?.decision).toBe('undecided')
    expect(sheet.shot(4)?.decision).toBe('reject') // still waiting, so still shown
    expect(sheet.counts.rejected).toBe(1)
    expect(fake.getRoll).toHaveBeenCalledTimes(1) // no read while a write waits

    srv.sent[1]!.accept()
    await settle()
    expect(onScreen(sheet)).toEqual(srv.decisions())
    expect(sheet.counts).toEqual(srv.counts())
    expect(fake.getRoll).toHaveBeenCalledTimes(2) // one read, once the queue drained
    expect(sheet.refusals[0]?.copy.failed).toBe('The keep for DEMO0003 wasn’t saved.')
  })

  it('goes back to the decision the server last confirmed when two on one shot both fail (P2)', async () => {
    const srv = server()
    const sheet = await opened()
    fake.getRoll.mockRejectedValue(down()) // the server is gone: no read can put the screen right
    void sheet.decide('reject', [3])
    void sheet.decide('keep', [3])
    await settle()

    srv.sent[0]!.refuse(down())
    await settle()
    expect(sheet.shot(3)?.decision).toBe('keep') // the second decision is still waiting
    srv.sent[1]!.refuse(down())
    await settle()

    expect(sheet.shot(3)?.decision).toBe('undecided')
    expect(onScreen(sheet)).toEqual(srv.decisions())
    expect(sheet.counts).toEqual(srv.counts())
    expect(sheet.status).toBe('ready')
  })

  it('does not approve when the decision queued before it was refused (P3)', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('reject', [3])
    await settle()
    sheet.beginApprove()
    expect(sheet.figures).toMatchObject({ total: 8, sending: 7, rejected: 1, undecided: 7 })
    void sheet.confirmApprove()
    await settle()

    srv.sent[0]!.refuse(busy())
    await settle()

    expect(srv.whats()).toEqual(['reject 3']) // the approval never went out
    expect(srv.approvedWith()).toBeNull()
    expect(sheet.roll?.state).toBe('analysed')
    expect(sheet.approval).toMatchObject({ step: 'idle', justApproved: false })
    expect(sheet.approval.failed?.failed).toBe('The roll wasn’t approved.')
    expect(sheet.approval.failed?.detail).toBe(
      'A change made just before it wasn’t saved. Check the counts, then approve again.',
    )
    expect(sheet.refusals[0]?.copy.failed).toBe('The reject for DEMO0003 wasn’t saved.')
    expect(sheet.figures).toMatchObject({ total: 8, sending: 8, rejected: 0, undecided: 8 })
  })

  it('drops an undo queued behind a decision that was refused, and says so (P4)', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('reject', [7]) // an earlier decision, saved
    await settle()
    srv.sent[0]!.accept()
    await settle()

    void sheet.decide('keep', [3])
    void sheet.undo() // Z, meant for the keep
    await settle()
    srv.sent[1]!.refuse(busy())
    await settle()

    expect(srv.whats()).toEqual(['reject 7', 'keep 3']) // the undo never went out
    expect(srv.decisions()[7]).toBe('reject')
    expect(sheet.shot(7)?.decision).toBe('reject')
    expect(sheet.toast).toMatchObject({
      text: 'Nothing was undone, because the change before it wasn’t saved.',
      undo: false,
    })
    expect(sheet.refusals[0]?.copy.failed).toBe('The keep for DEMO0003 wasn’t saved.')
  })

  it('keeps a decision made while going back to the sheet reads the roll again (P5)', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('keep', [3]) // in the detail view
    await settle()
    const back = sheet.load(ROLL) // Esc: the sheet reads the same roll again
    void sheet.decide('reject', [4]) // pressed before the first answer
    await settle()

    srv.sent[0]!.accept()
    await back
    await settle()
    expect(sheet.shot(4)?.decision).toBe('reject')
    expect(sheet.counts).toMatchObject({ kept: 1, rejected: 1 })

    srv.sent[1]!.accept()
    await settle()
    expect(onScreen(sheet)).toEqual(srv.decisions())
    expect(sheet.counts).toEqual(srv.counts())
    expect(sheet.status).toBe('ready')
  })

  it('drops a read asked while a write waits, and reads once when the last one is answered', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('keep', [3])
    await settle()

    void sheet.refresh()
    void sheet.refresh()
    void sheet.load(ROLL)
    await settle()
    expect(fake.getRoll).toHaveBeenCalledTimes(1)

    srv.sent[0]!.accept()
    await settle()
    expect(fake.getRoll).toHaveBeenCalledTimes(2)
    expect(onScreen(sheet)).toEqual(srv.decisions())
  })

  it('drops the answer to a read asked before a write began, and reads again', async () => {
    const srv = server()
    const sheet = await opened()
    const old = deferred<RollDetail>()
    fake.getRoll.mockReturnValueOnce(old.promise)

    const reading = sheet.refresh()
    void sheet.decide('reject', [3])
    await settle()
    srv.sent[0]!.accept()
    await settle()
    old.resolve(demoRoll()) // read before the decision: every shot undecided
    await reading
    await settle()

    expect(sheet.shot(3)?.decision).toBe('reject')
    expect(onScreen(sheet)).toEqual(srv.decisions())
  })

  it('shows a later decision on a shot while an earlier one is confirmed', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('reject', [3])
    void sheet.decide('keep', [3])
    await settle()

    srv.sent[0]!.accept()
    await settle()
    expect(sheet.shot(3)?.decision).toBe('keep')
    srv.sent[1]!.refuse(busy())
    await settle()

    expect(sheet.shot(3)?.decision).toBe('reject') // what the server confirmed, not what it was at first
    expect(onScreen(sheet)).toEqual(srv.decisions())
  })

  it('says it isn’t known whether a decision was saved when the answer is too late, then shows what the server holds', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('reject', [3])
    await settle()

    srv.sent[0]!.lose(late()) // the server took it, and the app never heard
    await settle()

    expect(sheet.refusals[0]?.copy.failed).toBe(
      'It isn’t known whether the reject for DEMO0003 was saved.',
    )
    expect(sheet.refusals[0]?.copy.detail).toBe(
      'The server didn’t answer in time. DEMO0003 shows what the server last confirmed. Check it, then retry or dismiss this message.',
    )
    // The server had saved it after all, so a retry has nothing left to send and the message goes.
    await sheet.retryRefusal(sheet.refusals[0]!.id)
    expect(sheet.refusals).toEqual([])
    expect(srv.whats()).toEqual(['reject 3'])
    expect(fake.getRoll).toHaveBeenCalledTimes(2)
    expect(sheet.shot(3)?.decision).toBe('reject')
    expect(onScreen(sheet)).toEqual(srv.decisions())
    expect(sheet.counts).toEqual(srv.counts())
  })

  it('drops an undo queued behind a decision the server answered too late', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('reject', [3])
    void sheet.undo()
    await settle()

    srv.sent[0]!.lose(late())
    await settle()

    expect(srv.whats()).toEqual(['reject 3'])
    expect(srv.decisions()[3]).toBe('reject')
    expect(onScreen(sheet)).toEqual(srv.decisions())
    expect(sheet.toast?.text).toBe('Nothing was undone, because the change before it wasn’t saved.')
  })

  it('says it isn’t known whether an undo happened when the answer is too late', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('reject', [3])
    await settle()
    srv.sent[0]!.accept()
    await settle()

    void sheet.undo()
    await settle()
    srv.sent[1]!.lose(late())
    await settle()

    expect(sheet.problem?.copy.failed).toBe('It isn’t known whether the last decision was undone.')
    expect(sheet.shot(3)?.decision).toBe('undecided')
    expect(onScreen(sheet)).toEqual(srv.decisions())
  })
})

describe('approve checks the roll first', () => {
  it('approves with the decisions queued before it once the server holds them', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('reject', [3])
    await settle()
    sheet.beginApprove()
    void sheet.confirmApprove()
    await settle()
    expect(srv.whats()).toEqual(['reject 3'])

    srv.sent[0]!.accept()
    await settle()
    expect(srv.whats()).toEqual(['reject 3', 'approve'])
    expect(fake.getRoll).toHaveBeenCalledTimes(2) // the roll is read before the approval goes
    srv.sent[1]!.accept()
    await settle()

    expect(srv.approvedWith()?.[3]).toBe('reject')
    expect(sheet.roll?.state).toBe('approved')
    expect(sheet.approval).toMatchObject({ step: 'idle', failed: null, justApproved: true })
  })

  it('does not approve when the server’s counts are not the ones confirmed', async () => {
    const srv = server()
    const sheet = await opened()
    srv.change(4, 'reject') // rejected from another window
    sheet.beginApprove()
    expect(sheet.figures).toMatchObject({ total: 8, sending: 8, rejected: 0, undecided: 8 })

    void sheet.confirmApprove()
    await settle()

    expect(srv.whats()).toEqual([]) // nothing was sent
    expect(srv.approvedWith()).toBeNull()
    expect(sheet.approval.step).toBe('idle')
    expect(sheet.approval.failed).toEqual({
      failed: 'The roll wasn’t approved.',
      detail:
        'The server holds other decisions than the ones on screen when Approve was pressed. The counts now show the server’s. Check them, then approve again.',
    })
    expect(onScreen(sheet)).toEqual(srv.decisions())
    expect(sheet.figures).toMatchObject({ total: 8, sending: 7, rejected: 1, undecided: 7 })
  })

  it('does not approve when the counts match and the shots differ', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('reject', [3])
    await settle()
    srv.sent[0]!.accept()
    await settle()
    srv.change(3, 'undecided') // another window moved the reject to another shot
    srv.change(4, 'reject')
    sheet.beginApprove()

    void sheet.confirmApprove()
    await settle()

    expect(srv.whats()).toEqual(['reject 3'])
    expect(sheet.approval.failed?.failed).toBe('The roll wasn’t approved.')
    expect(onScreen(sheet)).toEqual(srv.decisions())
  })

  it('does not approve when the roll cannot be read first', async () => {
    const srv = server()
    const sheet = await opened()
    fake.getRoll.mockRejectedValue(down())
    sheet.beginApprove()

    void sheet.confirmApprove()
    await settle()

    expect(srv.whats()).toEqual([])
    expect(sheet.approval.step).toBe('idle')
    expect(sheet.approval.failed?.failed).toBe('The roll wasn’t approved.')
    expect(sheet.approval.failed?.detail).toContain('The server didn’t answer.')
  })

  it('takes no decision and no undo while the approval is on its way', async () => {
    const srv = server()
    const sheet = await opened()
    sheet.beginApprove()
    void sheet.confirmApprove()
    await settle()
    expect(srv.whats()).toEqual(['approve'])

    void sheet.decide('reject', [3])
    void sheet.undo()
    await settle()
    expect(sheet.shot(3)?.decision).toBe('undecided')

    srv.sent[0]!.accept()
    await settle()
    expect(srv.whats()).toEqual(['approve'])
    expect(srv.approvedWith()?.[3]).toBe('undecided')
    expect(sheet.roll?.state).toBe('approved')
  })

  it('says it isn’t known whether the roll was approved when the answer is too late and the roll is still in review', async () => {
    const srv = server()
    const sheet = await opened()
    sheet.beginApprove()
    void sheet.confirmApprove()
    await settle()

    srv.sent[0]!.refuse(late()) // the server is still copying, or never got it
    await settle()

    expect(sheet.approval.step).toBe('idle')
    expect(sheet.approval.failed?.failed).toBe('It isn’t known whether the roll was approved.')
    expect(sheet.reviewable).toBe(true)
  })

  it('shows the roll as approved when the answer is too late and the server did approve it', async () => {
    const srv = server()
    const sheet = await opened()
    sheet.beginApprove()
    void sheet.confirmApprove()
    await settle()

    srv.sent[0]!.lose(late())
    await settle()

    expect(sheet.reviewable).toBe(false)
    expect(sheet.roll?.state).toBe('approved')
    expect(sheet.approval).toMatchObject({ step: 'idle', failed: null })
  })
})

// F7: the count on the confirm button is what the second press approves. Nothing may change a
// decision between the two presses.
describe('the confirm step', () => {
  const WAITING = 'Approve roll is waiting for its second press. Cancel it to change a decision.'

  it('takes no decision while it shows, and says why', async () => {
    const srv = server()
    const sheet = await opened()
    sheet.beginApprove()

    void sheet.decide('reject')
    void sheet.decide('keep', [4, 7])
    await settle()

    expect(srv.whats()).toEqual([])
    expect(onScreen(sheet)).toEqual(srv.decisions())
    expect(sheet.figures.sending).toBe(8)
    expect(sheet.approval.step).toBe('confirming')
    expect(sheet.toast?.text).toBe(WAITING)
  })

  it('takes no undo while it shows', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('reject', [3])
    await settle()
    srv.sent[0]!.accept()
    await settle()
    sheet.beginApprove()

    void sheet.undo()
    await settle()

    expect(srv.whats()).toEqual(['reject 3'])
    expect(sheet.shot(3)?.decision).toBe('reject')
    expect(sheet.approval.step).toBe('confirming')
    expect(sheet.toast?.text).toBe(WAITING)
  })

  it('is cancelled, with the reason, when a decision made before it is refused', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('reject', [3])
    await settle()
    sheet.beginApprove()
    expect(sheet.figures.sending).toBe(7)

    srv.sent[0]!.refuse(busy())
    await settle()

    expect(sheet.approval.step).toBe('idle')
    expect(sheet.approval.failed).toEqual({
      failed: 'Approve roll was cancelled.',
      detail:
        'The decisions changed while it waited for the second press. Check the counts, then approve again.',
    })
    expect(sheet.refusals).toHaveLength(1)
    expect(sheet.figures.sending).toBe(8)
  })

  it('is cancelled, with the reason, when the roll is read again and another window changed it', async () => {
    const srv = server()
    const sheet = await opened()
    sheet.beginApprove()
    srv.change(4, 'reject')

    await sheet.refresh()

    expect(sheet.approval.step).toBe('idle')
    expect(sheet.approval.failed?.failed).toBe('Approve roll was cancelled.')
    expect(onScreen(sheet)).toEqual(srv.decisions())
  })

  it('stays when the roll is read again and nothing changed', async () => {
    server()
    const sheet = await opened()
    sheet.beginApprove()
    await sheet.refresh()
    expect(sheet.approval.step).toBe('confirming')
  })
})

// F19 and issue #4: a decision the server refused stays on screen until it is dealt with, and
// the roll cannot be approved past it.
describe('a refused decision', () => {
  /** Shot 3 is rejected on the server, and its keep is refused. */
  async function refusedKeep() {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('reject', [3])
    await settle()
    srv.sent[0]!.accept()
    await settle()
    void sheet.decide('keep', [3])
    await settle()
    srv.sent[1]!.refuse(busy())
    await settle()
    return { srv, sheet }
  }

  it('says which decision, on which shot, and what the shot is now', async () => {
    const { sheet } = await refusedKeep()

    expect(sheet.refusals).toHaveLength(1)
    const [refusal] = sheet.refusals
    expect(refusal!.copy).toEqual({
      failed: 'The keep for DEMO0003 wasn’t saved.',
      detail: 'DEMO0003 is still rejected.',
      reason: 'The catalogue is busy.',
    })
    expect(refusal!.retryLabel).toBe('Retry keep')
    expect(sheet.notes.get(3)?.refused).toBe('keep')
    expect(sheet.shot(3)?.decision).toBe('reject')
  })

  it('stays through three more decisions, an undo and their toasts', async () => {
    const { srv, sheet } = await refusedKeep()

    for (const id of [4, 2, 7]) {
      void sheet.decide('keep', [id])
      await settle()
      srv.sent.at(-1)!.accept()
      await settle()
    }
    void sheet.undo()
    await settle()
    srv.sent.at(-1)!.accept()
    await settle()

    expect(sheet.refusals.map((each) => each.copy.failed)).toEqual([
      'The keep for DEMO0003 wasn’t saved.',
    ])
    expect(sheet.notes.get(3)?.refused).toBe('keep')
  })

  it('keeps the roll from being approved, and says why', async () => {
    const { srv, sheet } = await refusedKeep()

    sheet.beginApprove()
    await sheet.confirmApprove()

    expect(sheet.blocked).toBe(1)
    expect(sheet.approval.step).toBe('idle')
    expect(srv.whats()).toEqual(['reject 3', 'keep 3'])
    expect(sheet.toast?.text).toBe(
      'Approve roll is off: 1 change wasn’t saved. Retry it, or dismiss its message, first.',
    )
  })

  it('goes when it is dismissed, and the roll can then be approved as the server has it', async () => {
    const { sheet } = await refusedKeep()

    sheet.dismissRefusal(sheet.refusals[0]!.id)

    expect(sheet.refusals).toEqual([])
    expect(sheet.notes.get(3)?.refused).toBeUndefined()
    expect(sheet.blocked).toBe(0)
    sheet.beginApprove()
    expect(sheet.approval.step).toBe('confirming')
    expect(sheet.figures).toMatchObject({ sending: 7, rejected: 1 })
  })

  it('goes when its retry is saved', async () => {
    const { srv, sheet } = await refusedKeep()

    void sheet.retryRefusal(sheet.refusals[0]!.id)
    await settle()
    expect(srv.whats()).toEqual(['reject 3', 'keep 3', 'keep 3'])
    srv.sent[2]!.accept()
    await settle()

    expect(sheet.refusals).toEqual([])
    expect(sheet.shot(3)?.decision).toBe('keep')
    expect(onScreen(sheet)).toEqual(srv.decisions())
  })

  it('stays when its retry is refused again, as one message', async () => {
    const { srv, sheet } = await refusedKeep()

    void sheet.retryRefusal(sheet.refusals[0]!.id)
    await settle()
    srv.sent[2]!.refuse(down())
    await settle()

    expect(sheet.refusals).toHaveLength(1)
    expect(sheet.refusals[0]!.copy.detail).toBe(
      'DEMO0003 is still rejected. The server didn’t answer. Check that it is running, then retry.',
    )
  })

  it('goes when a later decision on the same shot is saved', async () => {
    const { srv, sheet } = await refusedKeep()

    void sheet.decide('keep', [3])
    await settle()
    srv.sent[2]!.accept()
    await settle()

    expect(sheet.refusals).toEqual([])
  })

  it('gives one message for each refused decision, the newest first', async () => {
    const { srv, sheet } = await refusedKeep()
    void sheet.decide('reject', [4, 7])
    await settle()
    srv.sent[2]!.refuse(busy())
    await settle()

    expect(sheet.refusals.map((each) => each.copy.failed)).toEqual([
      'The reject for 2 shots wasn’t saved.',
      'The keep for DEMO0003 wasn’t saved.',
    ])
    expect(sheet.refusals[0]!.copy.detail).toBe('The 2 shots are as the server has them.')
    expect(sheet.blocked).toBe(2)
    expect([...sheet.notes.keys()].sort()).toEqual([3, 4, 7])

    sheet.showRefusal(sheet.refusals[0]!.id)
    expect(sheet.focusedId).toBe(4)
  })

  it('says it isn’t known whether it was saved when the answer is too late', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('reject', [3])
    await settle()
    srv.sent[0]!.refuse(late())
    await settle()

    expect(sheet.refusals[0]!.copy).toEqual({
      failed: 'It isn’t known whether the reject for DEMO0003 was saved.',
      detail:
        'The server didn’t answer in time. DEMO0003 shows what the server last confirmed. Check it, then retry or dismiss this message.',
    })
  })

  it('keeps an undo that failed on screen too, and it blocks the approval until dismissed', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('reject', [3])
    await settle()
    srv.sent[0]!.accept()
    await settle()
    void sheet.undo()
    await settle()
    srv.sent[1]!.refuse(busy())
    await settle()
    void sheet.decide('keep', [4])
    await settle()
    srv.sent[2]!.accept()
    await settle()

    expect(sheet.problem?.copy.failed).toBe('The last decision wasn’t undone.')
    expect(sheet.blocked).toBe(1)
    sheet.beginApprove()
    expect(sheet.approval.step).toBe('idle')

    sheet.dismissProblem()
    expect(sheet.problem).toBeNull()
    sheet.beginApprove()
    expect(sheet.approval.step).toBe('confirming')
  })
})

describe('the approve line', () => {
  it('takes its figures from the counts the API gave, and the days from the roll', async () => {
    const roll = demoRoll({
      counts: { shots: 8, kept: 2, rejected: 1, undecided: 5, videos: 2 },
      retention_days: 21,
    })
    roll.groups[0]!.shots[0]!.decision = 'keep'
    roll.groups[0]!.shots[1]!.decision = 'reject'
    roll.groups[1]!.shots[0]!.decision = 'keep'
    const sheet = await loaded(roll)

    expect(sheet.figures).toEqual({
      total: 8,
      kept: 2,
      undecided: 5,
      rejected: 1,
      sending: 7,
      days: 21,
    })
  })

  it('follows a decision at once, and then the counts in the server’s answer', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('reject', [3])
    expect(sheet.figures).toMatchObject({ sending: 7, rejected: 1 })
    await settle()
    srv.sent[0]!.accept()
    await settle()
    expect(sheet.roll?.counts).toEqual(srv.counts())
    expect(sheet.figures).toMatchObject({ sending: 7, rejected: 1, undecided: 7 })
  })
})

describe('show rejected', () => {
  async function withRejects() {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('reject', [4, 11])
    await settle()
    srv.sent[0]!.accept()
    await settle()
    return { srv, sheet }
  }

  it('shows only the rejected shots, in their groups, and J and K walk those', async () => {
    const { sheet } = await withRejects()
    sheet.beginApprove()

    sheet.toggleRejected()

    expect(sheet.approval.showing).toBe('rejected')
    expect(sheet.sections.map((each) => [each.title, each.shots.map((shot) => shot.id)])).toEqual([
      ['Group 1', [4]],
      ['Group 3', [11]],
    ])
    expect(sheet.sections[0]!.meta).toBe('Burst · 1 of 3 shots · 14:02')
    expect(sheet.focusedId).toBe(4)
    sheet.move(1)
    expect(sheet.focusedId).toBe(11)
    sheet.move(1)
    expect(sheet.focusedId).toBe(11)
    // The counts and the figures are the whole roll's.
    expect(sheet.counts.shots).toBe(8)
    expect(sheet.figures.sending).toBe(6)

    sheet.toggleRejected()
    expect(sheet.approval.showing).toBe('all')
    expect(sheet.order).toHaveLength(8)
    expect(sheet.focusedId).toBe(11)
  })

  it('is only for the confirm step: Cancel brings every shot back', async () => {
    const { sheet } = await withRejects()
    sheet.toggleRejected()
    expect(sheet.approval.showing).toBe('all')

    sheet.beginApprove()
    sheet.toggleRejected()
    sheet.cancelApprove()

    expect(sheet.approval.showing).toBe('all')
    expect(sheet.order).toHaveLength(8)
  })
})

describe('a roll with every shot rejected', () => {
  async function allRejected() {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('reject', [3, 4, 2, 7, 10, 11, 18, 38])
    await settle()
    srv.sent[0]!.accept()
    await settle()
    return { srv, sheet }
  }

  it('asks a second time when the server says every shot is rejected, then confirms it', async () => {
    const { srv, sheet } = await allRejected()
    sheet.beginApprove()
    void sheet.confirmApprove()
    await settle()
    srv.sent[1]!.accept()
    await settle()

    expect(srv.whats()).toEqual(['reject 3,4,2,7,10,11,18,38', 'approve'])
    expect(sheet.approval.step).toBe('confirmingNothing')
    expect(sheet.approval.failed).toBeNull()
    expect(sheet.reviewable).toBe(true)

    // The second confirmation is a confirm step too: nothing changes under it.
    void sheet.decide('keep', [3])
    await settle()
    expect(srv.whats()).toHaveLength(2)

    void sheet.confirmApprove()
    await settle()
    expect(srv.whats().at(-1)).toBe('approve reject_all')
    srv.sent[2]!.accept()
    await settle()

    expect(fake.approve).toHaveBeenLastCalledWith(ROLL, { rejectAll: true })
    expect(sheet.roll?.state).toBe('nothing_kept')
    expect(sheet.reviewable).toBe(false)
    expect(sheet.approval).toMatchObject({ step: 'idle', failed: null, justApproved: true })
  })

  it('can be cancelled at the second confirmation, and nothing is approved', async () => {
    const { srv, sheet } = await allRejected()
    sheet.beginApprove()
    void sheet.confirmApprove()
    await settle()
    srv.sent[1]!.accept()
    await settle()

    sheet.cancelApprove()

    expect(sheet.approval.step).toBe('idle')
    expect(srv.approvedWith()).toBeNull()
  })

  it('reads the roll again and says what changed when the confirmation went stale', async () => {
    const { srv, sheet } = await allRejected()
    sheet.beginApprove()
    void sheet.confirmApprove()
    await settle()
    srv.sent[1]!.accept()
    await settle()
    void sheet.confirmApprove()
    await settle()
    // Another window keeps a shot after this approval's own check of the roll.
    srv.change(3, 'keep')
    srv.sent[2]!.accept()
    await settle()

    expect(sheet.approval.step).toBe('idle')
    expect(sheet.approval.failed).toEqual({
      failed: 'The roll wasn’t approved.',
      detail:
        'Not every shot is rejected any more: the server now holds 1 kept shot and 0 undecided shots. The counts show the server’s. Check them, then approve again.',
    })
    expect(onScreen(sheet)).toEqual(srv.decisions())
    expect(sheet.reviewable).toBe(true)
  })
})

describe('after the approval', () => {
  it('marks the rejected shots of a closed roll as set aside', async () => {
    const roll = demoRoll({
      state: 'closed',
      reviewable: false,
      closed: true,
      counts: { shots: 8, kept: 0, rejected: 1, undecided: 7, videos: 2 },
      set_aside: {
        path: '_rejected/2026-12-11_demo_01',
        files: 2,
        shots: 1,
        set_aside_at: '2026-12-12T09:30:00.123456+00:00',
        delete_after: '2026-12-26T09:30:00.123456+00:00',
      },
    })
    Object.assign(roll.groups[0]!.shots[1]!, {
      decision: 'reject',
      thumb_url: null,
      preview_url: null,
    })
    const sheet = await loaded(roll)

    expect(sheet.notes.get(4)?.setAside).toBe(true)
    expect(sheet.notes.get(3)).toBeUndefined()
  })
})
