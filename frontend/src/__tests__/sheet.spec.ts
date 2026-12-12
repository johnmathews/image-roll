import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import type { ApproveResult, DecisionResult, RollDetail, UndoResult } from '@/api/types'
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
    expect(sheet.problem?.copy.failed).toBe('The decision wasn’t saved.')
    expect(sheet.problem?.copy.detail).toContain('DEMO0003 is back as it was.')
    expect(sheet.problem?.copy.reason).toBe('The catalogue could not be written. Check the disk.')
    // The server may have changed part of a batch, so the roll is read again.
    expect(fake.getRoll).toHaveBeenCalledTimes(2)
  })

  it('takes the decision back when the server does not answer, and can try again', async () => {
    const sheet = await loaded()
    fake.setDecision.mockRejectedValueOnce(new ApiError(0, 'unreachable', 'no answer'))

    await sheet.decide('keep')

    expect(sheet.focused?.decision).toBe('undecided')
    expect(sheet.problem?.copy.detail).toContain('The server didn’t answer.')
    expect(sheet.problem?.retry).not.toBeNull()

    fake.setDecision.mockResolvedValue(decided())
    await sheet.problem?.retry?.()

    expect(sheet.focused?.decision).toBe('keep')
    expect(sheet.problem).toBeNull()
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
    const sheet = await loaded()
    const answer = deferred<RollDetail>()
    fake.getRoll.mockReturnValue(answer.promise)
    fake.setDecision.mockResolvedValue(decided())

    const reading = sheet.load(ROLL)
    await vi.waitFor(() => expect(fake.getRoll).toHaveBeenCalledTimes(2))
    await sheet.decide('keep')
    answer.resolve(demoRoll()) // read before the decision: every shot undecided
    await reading

    expect(sheet.shot(3)?.decision).toBe('keep')
    expect(sheet.status).toBe('ready')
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
    expect(fake.getRoll).toHaveBeenCalledTimes(2)
  })

  it('shows the roll as approved when the server says it already is', async () => {
    const sheet = await loaded()
    fake.approve.mockRejectedValue(new ApiError(409, 'already_approved', 'The roll is approved.'))
    fake.getRoll.mockResolvedValue(
      demoRoll({ state: 'approved', reviewable: false, upload: { status: 'ready', reason: null } }),
    )

    sheet.beginApprove()
    await sheet.confirmApprove()

    expect(sheet.reviewable).toBe(false)
    expect(sheet.approval.failed).toBeNull()
  })

  it('gives the figures the approve line states', async () => {
    const roll = demoRoll()
    roll.groups[0]!.shots[0]!.decision = 'keep'
    roll.groups[0]!.shots[1]!.decision = 'reject'
    const sheet = await loaded(roll)
    expect(sheet.figures).toEqual({ total: 8, sending: 7, rejected: 1, undecided: 6 })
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
