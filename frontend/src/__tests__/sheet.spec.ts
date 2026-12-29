import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import type {
  ApproveResult,
  CannotBeFinished,
  Counts,
  Decision,
  DecisionChange,
  DecisionResult,
  RollDetail,
  Shot,
  UndoResult,
} from '@/api/types'
import * as copy from '@/lib/copy'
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
    counts: { shots: 8, kept: 0, not_kept: 8, not_viewed: 8, deleted: 0, videos: 2 },
    undoable: 1,
    ...overrides,
  }
}

function undone(overrides: Partial<UndoResult> = {}): UndoResult {
  return {
    roll: ROLL,
    action: '3f9c1a2b4d5e',
    restored: [{ shot_id: 4, from: 'keep', to: 'undecided', from_viewed: true, to_viewed: false }],
    counts: { shots: 8, kept: 0, not_kept: 8, not_viewed: 8, deleted: 0, videos: 2 },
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

const flush = (): Promise<void> => new Promise((resolve) => setTimeout(resolve))

/** The demo roll with these shots marked keep, as the server would send it. */
function kept(...ids: number[]): RollDetail {
  const roll = demoRoll()
  for (const each of [...roll.groups.flatMap((group) => group.shots), ...roll.not_scored]) {
    if (ids.includes(each.id)) each.decision = 'keep'
  }
  roll.roll.counts = {
    shots: 8,
    kept: ids.length,
    not_kept: 8 - ids.length,
    not_viewed: 8 - ids.length,
    deleted: 0,
    videos: 2,
  }
  return roll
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
  const actions: { id: number; was: Decision; viewed: boolean }[][] = []
  const sent: Sent[] = []
  let approvedWith: Record<number, Decision> | null = null
  const shots = (): Shot[] => [...detail.groups.flatMap((each) => each.shots), ...detail.not_scored]
  const decisions = (): Record<number, Decision> =>
    Object.fromEntries(shots().map((each) => [each.id, each.decision]))
  const counts = (): Counts => {
    const all = shots()
    const kept = all.filter((each) => each.decision === 'keep').length
    return {
      shots: all.length,
      kept,
      not_kept: all.length - kept,
      not_viewed: all.filter((each) => each.decision !== 'keep' && !each.viewed).length,
      deleted: 0,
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
      .map((each) => ({ id: each.id, was: each.decision, viewed: each.viewed }))
    for (const each of shots()) {
      if (!ids.includes(each.id)) continue
      each.decision = decision
      each.viewed = true
    }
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
      for (const { id, was, viewed } of action) {
        const restoredShot = shots().find((each) => each.id === id)!
        restored.push({
          shot_id: id,
          from: restoredShot.decision,
          to: was,
          from_viewed: restoredShot.viewed,
          to_viewed: viewed,
        })
        restoredShot.decision = was
        restoredShot.viewed = viewed
      }
    }
    if (error) throw error
    return undone({ restored, counts: counts(), undoable: actions.length })
  })
  // The server's rule (ADR-0013): only a shot marked keep is kept, and a roll with none is
  // approved only with `keep_nothing`.
  fake.approve.mockImplementation(async (_roll: string, options?: { keepNothing?: boolean }) => {
    const keepNothing = options?.keepNothing === true
    const { done, error } = await answer(keepNothing ? 'approve keep_nothing' : 'approve')
    const nothingKept = shots().every((each) => each.decision !== 'keep')
    if (done && nothingKept && !keepNothing) {
      throw new ApiError(409, 'no_shot_kept', 'No shot is marked keep.', 'Send keep_nothing.')
    }
    if (done && keepNothing && !nothingKept) {
      throw new ApiError(409, 'shots_kept', 'A shot is marked keep.', null)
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
      counts: { shots_promoted: 0, shots_not_kept: 0, files_promoted: 0 },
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
    expect(
      sheet.sections.map((section) => [section.title, section.meta, section.shots.length]),
    ).toEqual([
      ['Group 1', 'Burst · 3 shots · 14:02', 3],
      ['Group 2', 'Single · 14:02', 1],
      ['Group 3', 'Similar · 2 shots · 14:02', 2],
      ['Videos', '2 videos · not scored', 2],
    ])
  })
})

describe('moving focus', () => {
  it('moves across groups with L and H and stops at the ends', async () => {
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

describe('keep and clear', () => {
  it('shows the decision, the count and the toast before the server answers', async () => {
    const sheet = await loaded()
    const request = deferred<DecisionResult>()
    fake.setDecision.mockReturnValue(request.promise)

    const done = sheet.decide('keep')

    expect(sheet.focused?.decision).toBe('keep')
    expect(sheet.counts).toEqual({
      shots: 8,
      kept: 1,
      not_kept: 7,
      not_viewed: 7,
      deleted: 0,
      videos: 2,
    })
    expect(sheet.toast).toMatchObject({ text: 'Kept DEMO0003.', undo: true })
    await vi.waitFor(() => expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [3], 'keep'))
    expect(sheet.roll?.undoable).toBe(0)

    request.resolve(decided())
    await done
    expect(sheet.roll?.undoable).toBe(1)
    expect(sheet.problem).toBeNull()
  })

  it('clears the keep on the focused shot, back to undecided', async () => {
    const sheet = await loaded(kept(4))
    fake.setDecision.mockResolvedValue(
      decided({
        decision: 'undecided',
        counts: { shots: 8, kept: 0, not_kept: 8, not_viewed: 8, deleted: 0, videos: 2 },
      }),
    )
    sheet.focus(4)

    await sheet.decide('undecided')

    expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [4], 'undecided')
    expect(sheet.shot(4)?.decision).toBe('undecided')
    expect(sheet.counts).toMatchObject({ kept: 0, not_kept: 8 })
    expect(sheet.toast).toMatchObject({ text: 'Cleared the keep on DEMO0004.', undo: true })
  })

  it('takes the decision back and says why when the server refuses', async () => {
    const sheet = await loaded(kept(3))
    fake.setDecision.mockRejectedValue(
      new ApiError(
        500,
        'operation_failed',
        'The catalogue could not be written.',
        'Check the disk.',
      ),
    )

    await sheet.decide('undecided')

    expect(sheet.focused?.decision).toBe('keep')
    expect(sheet.counts).toEqual({
      shots: 8,
      kept: 1,
      not_kept: 7,
      not_viewed: 7,
      deleted: 0,
      videos: 2,
    })
    expect(sheet.toast).toBeNull()
    expect(sheet.refusals).toHaveLength(1)
    expect(sheet.refusals[0]!.copy).toEqual({
      failed: 'The change to DEMO0003 wasn’t saved.',
      items: ['DEMO0003 is still kept.'],
      reason: 'The catalogue could not be written. Check the disk.',
    })
    expect(sheet.refusals[0]!.retryLabel).toBe('Retry change')
    // The server may have changed part of a batch, so the roll is read again.
    expect(fake.getRoll).toHaveBeenCalledTimes(2)
  })

  it('takes the decision back when the server does not answer, and can try again', async () => {
    const sheet = await loaded()
    fake.setDecision.mockRejectedValueOnce(new ApiError(0, 'unreachable', 'no answer'))

    await sheet.decide('keep')

    expect(sheet.focused?.decision).toBe('undecided')
    expect(sheet.refusals[0]!.copy.items).toContain('The server didn’t answer.')
    expect(sheet.refusals[0]!.retryLabel).toBe('Retry keep')

    fake.setDecision.mockResolvedValue(decided())
    await sheet.retryRefusal(sheet.refusals[0]!.id)

    expect(sheet.focused?.decision).toBe('keep')
    expect(sheet.refusals).toEqual([])
  })

  // With two states a second decision on one shot is always the first one's opposite, so the
  // shot ends where it began. The write queue's tests cover this across two shots (P1).
  it('leaves a later decision alone when an earlier one is taken back', async () => {
    const sheet = await loaded()
    const first = deferred<DecisionResult>()
    fake.setDecision.mockReturnValueOnce(first.promise).mockResolvedValue(decided())

    const keeping = sheet.decide('keep')
    const clearing = sheet.decide('undecided')
    first.reject(new ApiError(0, 'unreachable', 'no answer'))
    await Promise.all([keeping, clearing])

    expect(fake.setDecision).toHaveBeenNthCalledWith(2, ROLL, [3], 'undecided')
    expect(sheet.focused?.decision).toBe('undecided')
  })

  it('sets several shots in one action and counts only the ones that change', async () => {
    const sheet = await loaded(kept(4))
    fake.setDecision.mockResolvedValue(
      decided({ counts: { shots: 8, kept: 3, not_kept: 5, not_viewed: 5, deleted: 0, videos: 2 } }),
    )

    await sheet.decide('keep', [3, 4, 2])

    expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [3, 2], 'keep')
    expect(sheet.toast?.text).toBe('Kept 2 shots.')
    expect(sheet.counts.kept).toBe(3)
  })

  it('clears several keeps in one action, and leaves the undecided shots out of it', async () => {
    const sheet = await loaded(kept(3, 2))
    fake.setDecision.mockResolvedValue(decided({ decision: 'undecided' }))

    await sheet.decide('undecided', [3, 4, 2])

    expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [3, 2], 'undecided')
    expect(sheet.toast?.text).toBe('Cleared the keep on 2 shots.')
  })

  it('does nothing for a shot that already has the decision', async () => {
    const sheet = await loaded(kept(3))

    await sheet.decide('keep')

    expect(fake.setDecision).not.toHaveBeenCalled()
    expect(sheet.toast).toBeNull()
  })

  it('does nothing when a keep is cleared on a shot that has none', async () => {
    const sheet = await loaded()

    await sheet.decide('undecided')
    await sheet.decide('undecided', [4, 7, 18])

    expect(fake.setDecision).not.toHaveBeenCalled()
    expect(sheet.toast).toBeNull()
    expect(sheet.roll?.undoable).toBe(0)
  })
})

describe('the move after a decision (mockup 261213-keyboard-review-flow, 1A)', () => {
  it('keeps the focused shot, names it in the toast and moves to the next, across groups', async () => {
    const sheet = await loaded()
    fake.setDecision.mockResolvedValue(decided())
    sheet.focus(2) // the last shot of Group 1

    sheet.decideAndMove('keep')

    expect(sheet.shot(2)?.decision).toBe('keep')
    expect(sheet.focusedId).toBe(7) // the first shot of Group 2
    expect(sheet.toast).toMatchObject({ text: 'Kept DEMO0002.', undo: true })
    await vi.waitFor(() => expect(fake.setDecision).toHaveBeenCalledWith(ROLL, [2], 'keep'))
  })

  it('clears a keep, names the shot and moves on', async () => {
    const sheet = await loaded(kept(4))
    fake.setDecision.mockResolvedValue(decided({ decision: 'undecided' }))
    sheet.focus(4)

    sheet.decideAndMove('undecided')

    expect(sheet.shot(4)?.decision).toBe('undecided')
    expect(sheet.focusedId).toBe(2)
    expect(sheet.toast).toMatchObject({ text: 'Cleared the keep on DEMO0004.', undo: true })
  })

  it('moves on with no toast and no request when nothing changes', async () => {
    const sheet = await loaded(kept(3))

    sheet.decideAndMove('keep') // 3 is kept already
    expect(sheet.focusedId).toBe(4)
    sheet.decideAndMove('undecided') // 4 is undecided already
    expect(sheet.focusedId).toBe(2)

    await settle()
    expect(sheet.toast).toBeNull()
    expect(fake.setDecision).not.toHaveBeenCalled()
  })

  it('decides the last shot of the roll and leaves focus on it', async () => {
    const sheet = await loaded()
    fake.setDecision.mockResolvedValue(decided())
    sheet.focus(38)

    sheet.decideAndMove('keep')

    expect(sheet.shot(38)?.decision).toBe('keep')
    expect(sheet.focusedId).toBe(38)
  })

  it('keeps two shots on two quick presses, and the toast names the second', async () => {
    const sheet = await loaded()
    fake.setDecision.mockResolvedValue(decided())

    sheet.decideAndMove('keep')
    sheet.decideAndMove('keep')

    expect(sheet.shot(3)?.decision).toBe('keep')
    expect(sheet.shot(4)?.decision).toBe('keep')
    expect(sheet.focusedId).toBe(2)
    expect(sheet.toast?.text).toBe('Kept DEMO0004.')
  })

  it('leaves focus where it is on a roll past review, and says why', async () => {
    const sheet = await loaded(
      demoRoll({ state: 'approved', reviewable: false, upload: { status: 'ready', reason: null } }),
    )

    sheet.decideAndMove('keep')

    expect(sheet.focusedId).toBe(3)
    expect(sheet.toast?.text).toBe('Decisions on this roll can no longer change.')
    expect(fake.setDecision).not.toHaveBeenCalled()
  })

  it('leaves focus where it is between the two presses of Approve roll', async () => {
    const sheet = await loaded()
    sheet.beginApprove()

    sheet.decideAndMove('keep')

    expect(sheet.focusedId).toBe(3)
    expect(sheet.shot(3)?.decision).toBe('undecided')
    expect(sheet.toast?.text).toBe(
      'Approve roll is waiting for its second press. Cancel it to change a decision.',
    )
  })
})

describe('the large view', () => {
  it('opens on the focused shot and closes again', async () => {
    const sheet = await loaded()
    expect(sheet.large).toBe(false)

    sheet.openLarge()
    expect(sheet.large).toBe(true)
    sheet.closeLarge()
    expect(sheet.large).toBe(false)
  })

  it('does not open with no shot to show', async () => {
    const sheet = useSheetStore()
    sheet.openLarge()
    expect(sheet.large).toBe(false)
  })

  it('closes when another roll is opened', async () => {
    const sheet = await loaded()
    sheet.openLarge()
    fake.getRoll.mockResolvedValue(demoRoll({ name: 'another' }))
    await sheet.load('another')
    expect(sheet.large).toBe(false)
  })
})

describe('reading the roll again', () => {
  // Going back from a shot to its sheet reads the roll again. That must never put an older
  // answer over a decision the reviewer has just made.
  it('waits for a decision on its way, so the answer it shows holds that decision', async () => {
    const sheet = await loaded()
    const request = deferred<DecisionResult>()
    fake.setDecision.mockReturnValue(request.promise)
    let onServer: Decision = 'undecided'
    fake.getRoll.mockImplementation(async () => {
      const roll = demoRoll()
      roll.groups[0]!.shots[0]!.decision = onServer
      return roll
    })

    const keeping = sheet.decide('keep')
    const reading = sheet.load(ROLL)
    onServer = 'keep'
    request.resolve(decided())
    await Promise.all([keeping, reading])

    expect(sheet.shot(3)?.decision).toBe('keep')
    expect(sheet.counts.kept).toBe(1)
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
    const roll = kept(4)
    roll.roll.undoable = 1
    const sheet = await loaded(roll)
    fake.undo.mockResolvedValue(undone())

    await sheet.undo()

    expect(sheet.shot(4)?.decision).toBe('undecided')
    expect(sheet.counts.kept).toBe(0)
    expect(sheet.toast).toMatchObject({ text: 'Undone. DEMO0004 has no mark again.', undo: false })
    expect(sheet.focusedId).toBe(4)
    expect(sheet.roll?.undoable).toBe(0)
  })

  it('puts a cleared keep back, and says the shot is kept again', async () => {
    const sheet = await loaded(demoRoll({ undoable: 1 }))
    fake.undo.mockResolvedValue(
      undone({
        restored: [
          { shot_id: 4, from: 'undecided', to: 'keep', from_viewed: false, to_viewed: true },
        ],
        counts: { shots: 8, kept: 1, not_kept: 7, not_viewed: 7, deleted: 0, videos: 2 },
      }),
    )

    await sheet.undo()

    expect(sheet.shot(4)?.decision).toBe('keep')
    expect(sheet.counts).toMatchObject({ kept: 1, not_kept: 7 })
    expect(sheet.toast).toMatchObject({ text: 'Undone. DEMO0004 is kept again.', undo: false })
    expect(sheet.focusedId).toBe(4)
  })

  it('says how many shots a batch undo restored', async () => {
    const sheet = await loaded(demoRoll({ undoable: 1 }))
    fake.undo.mockResolvedValue(
      undone({
        restored: [
          { shot_id: 3, from: 'keep', to: 'undecided', from_viewed: true, to_viewed: false },
          { shot_id: 4, from: 'keep', to: 'undecided', from_viewed: true, to_viewed: false },
        ],
      }),
    )

    await sheet.undo()

    expect(sheet.toast?.text).toBe('Undone. 2 shots have no mark again.')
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
      return undone({
        restored: [
          { shot_id: 3, from: 'keep', to: 'undecided', from_viewed: true, to_viewed: false },
        ],
      })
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
    const roll = kept(4)
    roll.roll.undoable = 1
    const sheet = await loaded(roll)
    fake.undo.mockRejectedValue(new ApiError(0, 'unreachable', 'no answer'))

    await sheet.undo()

    expect(sheet.shot(4)?.decision).toBe('keep')
    expect(sheet.problem?.copy.failed).toBe('The last action wasn’t undone.')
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
    counts: { shots_promoted: 8, shots_not_kept: 0, files_promoted: 12 },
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
    const sheet = await loaded(kept(3))
    // Every shot that is not marked keep is deleted: the seven undecided ones.
    expect(sheet.figures).toEqual({ total: 8, kept: 1, notKept: 7, notViewed: 7, days: 14 })
  })
})

describe('an approved roll', () => {
  const approved = () =>
    demoRoll({ state: 'approved', reviewable: false, upload: { status: 'ready', reason: null } })

  it('takes no decision, no undo and no approval, and asks nothing of the server', async () => {
    const sheet = await loaded(approved())

    await sheet.decide('keep')
    await sheet.decide('keep', [4, 2])
    await sheet.decide('undecided', [4, 2])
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
    await sheet.decide('keep', [4])
    await sheet.decide('undecided')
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
    expect(sheet.problem?.copy.items.join(' ')).toContain('approved')
    expect(sheet.problem?.retry).toBeNull()
  })
})

describe('the write queue', () => {
  // The reviewer's probes P1 to P5, then the cases beside them.
  it('keeps a queued decision on screen when the write before it is refused (P1)', async () => {
    const srv = server(kept(4))
    const sheet = await opened()
    void sheet.decide('keep', [3])
    void sheet.decide('undecided', [4])
    await settle()
    expect(srv.whats()).toEqual(['keep 3'])

    srv.sent[0]!.refuse(busy())
    await settle()
    expect(sheet.shot(3)?.decision).toBe('undecided')
    expect(sheet.shot(4)?.decision).toBe('undecided') // its clear is still waiting, so still shown
    expect(sheet.counts.kept).toBe(0)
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
    void sheet.decide('keep', [3])
    void sheet.decide('undecided', [3])
    void sheet.decide('keep', [3])
    await settle()

    srv.sent[0]!.refuse(down())
    await settle()
    expect(sheet.shot(3)?.decision).toBe('keep') // the later decisions are still waiting
    srv.sent[1]!.refuse(down())
    await settle()
    expect(sheet.shot(3)?.decision).toBe('keep') // the third is still waiting
    srv.sent[2]!.refuse(down())
    await settle()

    // Never the decision before the last press (a clear), which no server confirmed either.
    expect(sheet.shot(3)?.decision).toBe('undecided')
    expect(onScreen(sheet)).toEqual(srv.decisions())
    expect(sheet.counts).toEqual(srv.counts())
    expect(sheet.status).toBe('ready')
  })

  it('does not approve when the decision queued before it was refused (P3)', async () => {
    const srv = server(kept(3, 7))
    const sheet = await opened()
    void sheet.decide('undecided', [3])
    await settle()
    sheet.beginApprove()
    expect(sheet.figures).toMatchObject({ total: 8, kept: 1, notKept: 7 })
    void sheet.confirmApprove()
    await settle()

    srv.sent[0]!.refuse(busy())
    await settle()

    expect(srv.whats()).toEqual(['undecided 3']) // the approval never went out
    expect(srv.approvedWith()).toBeNull()
    expect(sheet.roll?.state).toBe('analysed')
    expect(sheet.approval).toMatchObject({ step: 'idle', justApproved: false })
    expect(sheet.approval.failed?.failed).toBe('The roll wasn’t approved.')
    expect(sheet.approval.failed?.items).toEqual([
      'A change made just before it wasn’t saved. Check the counts, then approve again.',
    ])
    expect(sheet.refusals[0]?.copy.failed).toBe('The change to DEMO0003 wasn’t saved.')
    expect(sheet.figures).toMatchObject({ total: 8, kept: 2, notKept: 6 })
  })

  it('drops an undo queued behind a decision that was refused, and says so (P4)', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('keep', [7]) // an earlier decision, saved
    await settle()
    srv.sent[0]!.accept()
    await settle()

    void sheet.decide('keep', [3])
    void sheet.undo() // Z, meant for the keep
    await settle()
    srv.sent[1]!.refuse(busy())
    await settle()

    expect(srv.whats()).toEqual(['keep 7', 'keep 3']) // the undo never went out
    expect(srv.decisions()[7]).toBe('keep')
    expect(sheet.shot(7)?.decision).toBe('keep')
    expect(sheet.toast).toMatchObject({
      text: 'Nothing was undone, because a change before it wasn’t saved.',
      undo: false,
    })
    expect(sheet.refusals[0]?.copy.failed).toBe('The keep for DEMO0003 wasn’t saved.')
  })

  it('keeps a decision made while going back to the sheet reads the roll again (P5)', async () => {
    const srv = server(kept(4))
    const sheet = await opened()
    void sheet.decide('keep', [3]) // in the detail view
    await settle()
    const back = sheet.load(ROLL) // Esc: the sheet reads the same roll again
    void sheet.decide('undecided', [4]) // pressed before the first answer
    await settle()

    srv.sent[0]!.accept()
    await back
    await settle()
    expect(sheet.shot(4)?.decision).toBe('undecided')
    expect(sheet.counts).toMatchObject({ kept: 1, not_kept: 7 })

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
    void sheet.decide('keep', [3])
    await settle()
    srv.sent[0]!.accept()
    await settle()
    old.resolve(demoRoll()) // read before the decision: every shot undecided
    await reading
    await settle()

    expect(sheet.shot(3)?.decision).toBe('keep')
    expect(onScreen(sheet)).toEqual(srv.decisions())
  })

  it('shows a later decision on a shot while an earlier one is confirmed', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('keep', [3])
    void sheet.decide('undecided', [3])
    await settle()

    srv.sent[0]!.accept()
    await settle()
    expect(sheet.shot(3)?.decision).toBe('undecided')
    srv.sent[1]!.refuse(busy())
    await settle()

    expect(sheet.shot(3)?.decision).toBe('keep') // what the server confirmed, not what it was at first
    expect(onScreen(sheet)).toEqual(srv.decisions())
  })

  it('says it isn’t known whether a decision was saved when the answer is too late, then shows what the server holds', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('keep', [3])
    await settle()

    srv.sent[0]!.lose(late()) // the server took it, and the app never heard
    await settle()

    expect(sheet.refusals[0]?.copy.failed).toBe(
      'It isn’t known whether the keep for DEMO0003 was saved.',
    )
    expect(sheet.refusals[0]?.copy).toMatchObject({
      items: [
        'The server didn’t answer in time.',
        'DEMO0003 shows what the server last confirmed.',
      ],
      closing: 'Check it, then retry or dismiss this message.',
    })
    // The server had saved it after all, so a retry has nothing left to send and the message goes.
    await sheet.retryRefusal(sheet.refusals[0]!.id)
    expect(sheet.refusals).toEqual([])
    expect(srv.whats()).toEqual(['keep 3'])
    expect(fake.getRoll).toHaveBeenCalledTimes(2)
    expect(sheet.shot(3)?.decision).toBe('keep')
    expect(onScreen(sheet)).toEqual(srv.decisions())
    expect(sheet.counts).toEqual(srv.counts())
  })

  it('drops an undo queued behind a decision the server answered too late', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('keep', [3])
    void sheet.undo()
    await settle()

    srv.sent[0]!.lose(late())
    await settle()

    expect(srv.whats()).toEqual(['keep 3'])
    expect(srv.decisions()[3]).toBe('keep')
    expect(onScreen(sheet)).toEqual(srv.decisions())
    expect(sheet.toast?.text).toBe('Nothing was undone, because a change before it wasn’t saved.')
  })

  it('says it isn’t known whether an undo happened when the answer is too late', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('keep', [3])
    await settle()
    srv.sent[0]!.accept()
    await settle()

    void sheet.undo()
    await settle()
    srv.sent[1]!.lose(late())
    await settle()

    expect(sheet.problem?.copy.failed).toBe('It isn’t known whether the last action was undone.')
    expect(sheet.shot(3)?.decision).toBe('undecided')
    expect(onScreen(sheet)).toEqual(srv.decisions())
  })
})

describe('approve checks the roll first', () => {
  it('approves with the decisions queued before it once the server holds them', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('keep', [3])
    await settle()
    sheet.beginApprove()
    void sheet.confirmApprove()
    await settle()
    expect(srv.whats()).toEqual(['keep 3'])

    srv.sent[0]!.accept()
    await settle()
    expect(srv.whats()).toEqual(['keep 3', 'approve'])
    expect(fake.getRoll).toHaveBeenCalledTimes(2) // the roll is read before the approval goes
    srv.sent[1]!.accept()
    await settle()

    // Approved with exactly the one keep: every other shot went in undecided, so not kept.
    expect(srv.approvedWith()).toEqual({
      3: 'keep',
      4: 'undecided',
      2: 'undecided',
      7: 'undecided',
      10: 'undecided',
      11: 'undecided',
      18: 'undecided',
      38: 'undecided',
    })
    expect(sheet.roll?.state).toBe('approved')
    expect(sheet.approval).toMatchObject({ step: 'idle', failed: null, justApproved: true })
  })

  it('does not approve when the server’s counts are not the ones confirmed', async () => {
    const srv = server(kept(3, 7))
    const sheet = await opened()
    srv.change(3, 'undecided') // its keep cleared from another window: one more shot is deleted
    sheet.beginApprove()
    expect(sheet.figures).toMatchObject({ total: 8, kept: 2, notKept: 6 })

    void sheet.confirmApprove()
    await settle()

    expect(srv.whats()).toEqual([]) // nothing was sent
    expect(srv.approvedWith()).toBeNull()
    expect(sheet.approval.step).toBe('idle')
    expect(sheet.approval.failed).toEqual({
      failed: 'The roll wasn’t approved.',
      items: [
        'The server holds other decisions than the ones on screen when Approve was pressed.',
        'The counts now show the server’s.',
      ],
      closing: 'Check them, then approve again.',
    })
    expect(onScreen(sheet)).toEqual(srv.decisions())
    expect(sheet.figures).toMatchObject({ total: 8, kept: 1, notKept: 7 })
  })

  it('does not approve when the counts match and the shots differ', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('keep', [3])
    await settle()
    srv.sent[0]!.accept()
    await settle()
    srv.change(3, 'undecided') // another window moved the keep to another shot
    srv.change(4, 'keep')
    sheet.beginApprove()

    void sheet.confirmApprove()
    await settle()

    expect(srv.whats()).toEqual(['keep 3'])
    expect(srv.approvedWith()).toBeNull()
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
    expect(sheet.approval.failed?.items).toContain('The server didn’t answer.')
  })

  it('takes no decision and no undo while the approval is on its way', async () => {
    const srv = server(kept(7))
    const sheet = await opened()
    sheet.beginApprove()
    void sheet.confirmApprove()
    await settle()
    expect(srv.whats()).toEqual(['approve'])

    void sheet.decide('keep', [3])
    void sheet.decide('undecided', [7])
    void sheet.undo()
    await settle()
    expect(sheet.shot(3)?.decision).toBe('undecided')

    srv.sent[0]!.accept()
    await settle()
    expect(srv.whats()).toEqual(['approve'])
    expect(srv.approvedWith()?.[3]).toBe('undecided')
    expect(srv.approvedWith()?.[7]).toBe('keep')
    expect(sheet.roll?.state).toBe('approved')
  })

  it('says it isn’t known whether the roll was approved when the answer is too late and the roll is still in review', async () => {
    const srv = server(kept(7))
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
    const srv = server(kept(7))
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
    const srv = server(kept(7))
    const sheet = await opened()
    sheet.beginApprove()

    void sheet.decide('keep')
    void sheet.decide('keep', [4, 2])
    void sheet.decide('undecided', [7])
    await settle()

    expect(srv.whats()).toEqual([])
    expect(onScreen(sheet)).toEqual(srv.decisions())
    expect(sheet.figures).toMatchObject({ kept: 1, notKept: 7 })
    expect(sheet.approval.step).toBe('confirming')
    expect(sheet.toast?.text).toBe(WAITING)
  })

  it('takes no undo while it shows', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('keep', [3])
    await settle()
    srv.sent[0]!.accept()
    await settle()
    sheet.beginApprove()

    void sheet.undo()
    await settle()

    expect(srv.whats()).toEqual(['keep 3'])
    expect(sheet.shot(3)?.decision).toBe('keep')
    expect(sheet.approval.step).toBe('confirming')
    expect(sheet.toast?.text).toBe(WAITING)
  })

  it('is cancelled, with the reason, when a decision made before it is refused', async () => {
    const srv = server(kept(3, 7))
    const sheet = await opened()
    void sheet.decide('undecided', [3])
    await settle()
    sheet.beginApprove()
    expect(sheet.figures.notKept).toBe(7)

    srv.sent[0]!.refuse(busy())
    await settle()

    expect(sheet.approval.step).toBe('idle')
    expect(sheet.approval.failed).toEqual({
      failed: 'Approve roll was cancelled.',
      items: [
        'The decisions changed while it waited for the second press. Check the counts, then approve again.',
      ],
    })
    expect(sheet.refusals).toHaveLength(1)
    expect(sheet.figures.notKept).toBe(6)
  })

  it('is cancelled, with the reason, when the roll is read again and another window changed it', async () => {
    const srv = server()
    const sheet = await opened()
    sheet.beginApprove()
    srv.change(4, 'keep')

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
// W30: what becomes of the kept shots' edits (docs/api.md §4.22).
describe('the edits of the kept shots', () => {
  const GONE = { shot_id: 4, name: 'DEMO0004', kind: 'preset_gone', reason: 'Gone.' } as const
  const without = (roll: RollDetail, ...shots: CannotBeFinished[]): RollDetail => {
    roll.roll.cannot_be_finished = shots
    return roll
  }
  /** These shots kept, and these edited, as the server would send it. */
  function edited(keeps: number[], edits: number[]): RollDetail {
    const roll = kept(...keeps)
    for (const each of roll.groups.flatMap((group) => group.shots))
      if (edits.includes(each.id)) each.edited = true
    return roll
  }

  it('counts the edited shots that are kept, less those that go without their edits', async () => {
    fake.getShot.mockResolvedValue({ edit: { document: { preset: 'Warm evening' } } })
    const sheet = await loaded(without(edited([3, 4, 7], [3, 4, 2]), GONE))
    await flush()
    expect(sheet.figures.edits).toEqual({
      finishing: 1,
      unfinished: [{ shotId: 4, name: 'DEMO0004', kind: 'preset_gone', preset: 'Warm evening' }],
    })
  })

  it('counts a photo that waits for the disk among the edited ones', async () => {
    const sheet = await loaded(without(edited([3, 4], [3, 4]), { ...GONE, kind: 'disk' }))
    expect(sheet.figures.edits?.finishing).toBe(2)
  })

  it('says nothing of edits when no kept shot has one', async () => {
    const sheet = await loaded(edited([3], [4]))
    expect(sheet.figures).toEqual({ total: 8, kept: 1, notKept: 7, notViewed: 7, days: 14 })
  })

  it('does without the preset’s name when the server does not give it', async () => {
    fake.getShot.mockRejectedValue(new ApiError(0, 'unreachable', 'No answer.'))
    const sheet = await loaded(without(edited([4], [4]), GONE))
    await flush()
    expect(sheet.figures.edits?.unfinished).toEqual([
      { shotId: 4, name: 'DEMO0004', kind: 'preset_gone' },
    ])
  })

  it('reads the roll again when an edited shot is kept, for only the server knows', async () => {
    const sheet = await loaded(edited([], [4]))
    fake.setDecision.mockResolvedValue(
      decided({
        changed: [
          { shot_id: 4, from: 'undecided', to: 'keep', from_viewed: false, to_viewed: true },
        ],
        counts: { shots: 8, kept: 1, not_kept: 7, not_viewed: 7, deleted: 0, videos: 2 },
      }),
    )
    fake.getRoll.mockClear()
    fake.getRoll.mockResolvedValue(without(edited([4], [4]), GONE))
    fake.getShot.mockResolvedValue({ edit: { document: { preset: 'Warm evening' } } })
    await sheet.decide('keep', [4])
    await flush()
    expect(fake.getRoll).toHaveBeenCalledTimes(1)
    expect(sheet.figures.edits?.unfinished).toHaveLength(1)
  })

  it('reads nothing again when a shot without edits is kept', async () => {
    const sheet = await loaded(edited([], [4]))
    fake.setDecision.mockResolvedValue(
      decided({
        changed: [
          { shot_id: 3, from: 'undecided', to: 'keep', from_viewed: false, to_viewed: true },
        ],
      }),
    )
    fake.getRoll.mockClear()
    await sheet.decide('keep', [3])
    await flush()
    expect(fake.getRoll).not.toHaveBeenCalled()
  })

  it('does not approve when a photo goes without its edits since the press', async () => {
    const sheet = await loaded(edited([4], [4]))
    sheet.beginApprove()
    fake.getRoll.mockResolvedValue(without(edited([4], [4]), GONE))
    await sheet.confirmApprove()
    expect(fake.approve).not.toHaveBeenCalled()
    expect(sheet.approval.failed).toEqual(copy.errors.approvalEditsChanged)
  })

  describe('that waited for the disk', () => {
    const DISK = { shot_id: 4, name: 'DEMO0004', kind: 'disk', reason: 'No disk.' } as const
    const approved = () => {
      const { roll } = edited([4], [4])
      return { roll: { ...roll, state: 'approved', reviewable: false } }
    }

    it('are approved with the same press once the disk works, for nothing else changed', async () => {
      const sheet = await loaded(without(edited([4], [4]), DISK))
      sheet.beginApprove()
      fake.getRoll.mockResolvedValue(edited([4], [4]))
      fake.approve.mockResolvedValue(approved())
      await sheet.confirmApprove()
      expect(sheet.approval.failed).toBeNull()
      expect(fake.approve).toHaveBeenCalledTimes(1)
    })

    it('reach the server with the second press while the disk is still away, for it says why', async () => {
      const sheet = await loaded(without(edited([4], [4]), DISK))
      sheet.beginApprove()
      const why = 'The disk does not give the LUTs.'
      fake.approve.mockRejectedValue(new ApiError(503, 'luts_not_read', why))
      await sheet.confirmApprove()
      expect(fake.approve).toHaveBeenCalledTimes(1)
      expect(sheet.approval.failed).toEqual(copy.errors.approval(why))
    })

    it('keep the confirm step open when the roll is read again meanwhile', async () => {
      const sheet = await loaded(without(edited([4], [4]), DISK))
      sheet.beginApprove()
      fake.getRoll.mockResolvedValue(edited([4], [4]))
      await sheet.refresh()
      expect(sheet.approval.step).toBe('confirming')
    })

    it.each<[string, RollDetail]>([
      ['its preset turns out to be gone', without(edited([3, 4], [3, 4]), GONE)],
      ['another photo waits for it', without(edited([3, 4], [3, 4]), { ...DISK, shot_id: 3 })],
      ['its edits are gone', edited([3, 4], [3])],
    ])('are not when %s, for nobody has read that', async (_, now) => {
      const sheet = await loaded(without(edited([3, 4], [3, 4]), DISK))
      sheet.beginApprove()
      fake.getRoll.mockResolvedValue(now)
      fake.getShot.mockResolvedValue({ edit: null })
      await sheet.confirmApprove()
      expect(fake.approve).not.toHaveBeenCalled()
      expect(sheet.approval.failed).toEqual(copy.errors.approvalEditsChanged)
    })
  })

  it.each<[string, Partial<UndoResult>]>([
    [
      'brings back the keep of an edited shot',
      {
        restored: [
          { shot_id: 4, from: 'undecided', to: 'keep', from_viewed: false, to_viewed: true },
        ],
      },
    ],
    ['puts a kept shot’s edit back', { restored: [], edit: { shot_id: 7, edited: true } }],
  ])('reads the roll again when Undo %s', async (_, its) => {
    const roll = edited([7], [4])
    roll.roll.undoable = 1
    const sheet = await loaded(roll)
    fake.undo.mockResolvedValue(undone({ ...its, counts: roll.roll.counts }))
    fake.getRoll.mockClear()
    await sheet.undo()
    await flush()
    expect(fake.getRoll).toHaveBeenCalledTimes(1)
  })

  it('cancels the step when the edits changed, and not when a preset’s name comes', async () => {
    fake.getShot.mockResolvedValue({ edit: { document: { preset: 'Warm evening' } } })
    const sheet = await loaded(without(edited([4], [4]), GONE))
    sheet.beginApprove()
    await flush()
    expect(sheet.figures.edits?.unfinished[0]?.preset).toBe('Warm evening')
    expect(sheet.approval.step).toBe('confirming')

    fake.getRoll.mockResolvedValue(edited([4], [4]))
    await sheet.refresh()
    expect(sheet.approval.step).toBe('idle')
    expect(sheet.approval.failed).toEqual(copy.errors.approvalEditsCancelled)
  })
})

describe('a refused decision', () => {
  /** Shots 7 and 10 are kept on the server, and the keep for shot 3 is refused. */
  async function refusedKeep() {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('keep', [7, 10])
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
      items: ['DEMO0003 isn’t kept.'],
      reason: 'The catalogue is busy.',
    })
    expect(refusal!.retryLabel).toBe('Retry keep')
    expect(sheet.notes.get(3)?.refused).toBe('keep')
    expect(sheet.shot(3)?.decision).toBe('undecided')
  })

  it('stays through three more decisions, an undo and their toasts', async () => {
    const { srv, sheet } = await refusedKeep()

    for (const id of [4, 2, 11]) {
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
    expect(srv.whats()).toEqual(['keep 7,10', 'keep 3'])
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
    // As the server has it: the refused keep is not counted, so shot 3 is among the deleted.
    expect(sheet.figures).toMatchObject({ kept: 2, notKept: 6 })
  })

  it('goes when its retry is saved', async () => {
    const { srv, sheet } = await refusedKeep()

    void sheet.retryRefusal(sheet.refusals[0]!.id)
    await settle()
    expect(srv.whats()).toEqual(['keep 7,10', 'keep 3', 'keep 3'])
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
    expect(sheet.refusals[0]!.copy).toMatchObject({
      items: ['DEMO0003 isn’t kept.', 'The server didn’t answer.'],
      closing: 'Check that it is running, then retry.',
    })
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
    void sheet.decide('undecided', [7, 10])
    await settle()
    srv.sent[2]!.refuse(busy())
    await settle()

    expect(sheet.refusals.map((each) => each.copy.failed)).toEqual([
      'The change to 2 shots wasn’t saved.',
      'The keep for DEMO0003 wasn’t saved.',
    ])
    expect(sheet.refusals[0]!.copy.items).toEqual(['The 2 shots are as the server has them.'])
    expect(sheet.refusals[0]!.retryLabel).toBe('Retry change')
    expect(sheet.blocked).toBe(2)
    expect([...sheet.notes.keys()].sort((a, b) => a - b)).toEqual([3, 7, 10])
    expect(sheet.notes.get(7)?.refused).toBe('undecided')
    // The two keeps are still on screen, as the server has them.
    expect(sheet.shot(7)?.decision).toBe('keep')
    expect(sheet.shot(10)?.decision).toBe('keep')

    sheet.showRefusal(sheet.refusals[0]!.id)
    expect(sheet.focusedId).toBe(7)
  })

  it('says it isn’t known whether it was saved when the answer is too late', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('keep', [3])
    await settle()
    srv.sent[0]!.refuse(late())
    await settle()

    expect(sheet.refusals[0]!.copy).toEqual({
      failed: 'It isn’t known whether the keep for DEMO0003 was saved.',
      items: [
        'The server didn’t answer in time.',
        'DEMO0003 shows what the server last confirmed.',
      ],
      closing: 'Check it, then retry or dismiss this message.',
    })
  })

  it('keeps an undo that failed on screen too, and it blocks the approval until dismissed', async () => {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('keep', [3])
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

    expect(sheet.problem?.copy.failed).toBe('The last action wasn’t undone.')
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
    const roll = kept(3, 7)
    roll.roll.retention_days = 21
    const sheet = await loaded(roll)

    expect(sheet.figures).toEqual({ total: 8, kept: 2, notKept: 6, notViewed: 6, days: 21 })
  })

  it('follows a decision at once, and then the counts in the server’s answer', async () => {
    const srv = server()
    const sheet = await opened()
    expect(sheet.figures).toMatchObject({ kept: 0, notKept: 8 })
    void sheet.decide('keep', [3])
    expect(sheet.figures).toMatchObject({ kept: 1, notKept: 7 })
    await settle()
    srv.sent[0]!.accept()
    await settle()
    expect(sheet.roll?.counts).toEqual(srv.counts())
    expect(sheet.figures).toMatchObject({ kept: 1, notKept: 7 })

    void sheet.decide('undecided', [3])
    expect(sheet.figures).toMatchObject({ kept: 0, notKept: 8 })
  })

  // Criterion 3: the count that is deleted is every shot not marked keep.
  it('counts every shot that is not marked keep as not kept, video or photo', async () => {
    const sheet = await loaded(kept(3, 18))
    const notKept = sheet.order.filter((shot) => shot.decision !== 'keep').map((shot) => shot.id)
    expect(notKept).toEqual([4, 2, 7, 10, 11, 38])
    expect(sheet.figures.notKept).toBe(notKept.length)
    expect(sheet.counts).toEqual({
      shots: 8,
      kept: 2,
      not_kept: 6,
      not_viewed: 6,
      deleted: 0,
      videos: 2,
    })
  })
})

describe('show discarded', () => {
  /** Six shots kept: shots 4 and 11 are left undecided, so they are not kept. */
  async function withKeeps() {
    const srv = server()
    const sheet = await opened()
    void sheet.decide('keep', [3, 2, 7, 10, 18, 38])
    await settle()
    srv.sent[0]!.accept()
    await settle()
    return { srv, sheet }
  }

  it('shows only the discarded shots, in their groups, and L and H walk those', async () => {
    const { sheet } = await withKeeps()
    sheet.beginApprove()

    sheet.toggleNotKept()

    expect(sheet.approval.showing).toBe('notKept')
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
    expect(sheet.figures).toMatchObject({ kept: 6, notKept: 2 })
    // What the filter shows is what the line counts.
    expect(sheet.order).toHaveLength(sheet.figures.notKept)

    sheet.toggleNotKept()
    expect(sheet.approval.showing).toBe('all')
    expect(sheet.order).toHaveLength(8)
    expect(sheet.focusedId).toBe(11)
  })

  it('is only for the confirm step: Cancel brings every shot back', async () => {
    const { sheet } = await withKeeps()
    sheet.toggleNotKept()
    expect(sheet.approval.showing).toBe('all')

    sheet.beginApprove()
    sheet.toggleNotKept()
    sheet.cancelApprove()

    expect(sheet.approval.showing).toBe('all')
    expect(sheet.order).toHaveLength(8)
  })

  it('changes no decision, and takes none while it shows', async () => {
    const { srv, sheet } = await withKeeps()
    sheet.beginApprove()
    sheet.toggleNotKept()

    void sheet.decide('keep') // P on a shot that is about to be deleted
    void sheet.decide('undecided', [3])
    void sheet.undo()
    await settle()

    expect(srv.whats()).toEqual(['keep 3,2,7,10,18,38'])
    expect(sheet.shot(4)?.decision).toBe('undecided')
    expect(sheet.approval.showing).toBe('notKept')
    expect(sheet.toast?.text).toBe(
      'Approve roll is waiting for its second press. Cancel it to change a decision.',
    )
  })
})

describe('a roll with no shot kept', () => {
  /** A roll nobody has touched: every shot undecided, so nothing is kept. */
  async function untouched() {
    const srv = server()
    const sheet = await opened()
    return { srv, sheet }
  }

  it('asks a second time when the server says no shot is kept, then confirms it', async () => {
    const { srv, sheet } = await untouched()
    sheet.beginApprove()
    expect(sheet.approval.step).toBe('confirming')
    expect(sheet.figures).toMatchObject({ total: 8, kept: 0, notKept: 8 })
    void sheet.confirmApprove()
    await settle()
    srv.sent[0]!.accept()
    await settle()

    expect(srv.whats()).toEqual(['approve'])
    expect(fake.approve).toHaveBeenLastCalledWith(ROLL)
    expect(sheet.approval.step).toBe('confirmingNothing')
    expect(sheet.approval.failed).toBeNull()
    expect(sheet.reviewable).toBe(true)
    expect(srv.approvedWith()).toBeNull()

    // The second confirmation is a confirm step too: nothing changes under it.
    void sheet.decide('keep', [3])
    await settle()
    expect(srv.whats()).toHaveLength(1)

    void sheet.confirmApprove()
    await settle()
    expect(srv.whats().at(-1)).toBe('approve keep_nothing')
    srv.sent[1]!.accept()
    await settle()

    expect(fake.approve).toHaveBeenLastCalledWith(ROLL, { keepNothing: true })
    expect(sheet.roll?.state).toBe('nothing_kept')
    expect(sheet.reviewable).toBe(false)
    expect(sheet.approval).toMatchObject({ step: 'idle', failed: null, justApproved: true })
  })

  it('asks a second time too when every keep was cleared', async () => {
    const srv = server(kept(3, 7))
    const sheet = await opened()
    void sheet.decide('undecided', [3, 7])
    await settle()
    srv.sent[0]!.accept()
    await settle()

    sheet.beginApprove()
    void sheet.confirmApprove()
    await settle()
    srv.sent[1]!.accept()
    await settle()

    expect(sheet.approval.step).toBe('confirmingNothing')
    expect(srv.approvedWith()).toBeNull()
  })

  it('never sends keep_nothing on the first confirmation, whatever the screen counts', async () => {
    const { srv, sheet } = await untouched()
    sheet.beginApprove()
    void sheet.confirmApprove()
    await settle()

    expect(srv.whats()).toEqual(['approve'])
    expect(fake.approve).toHaveBeenCalledTimes(1)
    expect(fake.approve).toHaveBeenCalledWith(ROLL)
  })

  it('never asks a second time for a roll with a kept shot', async () => {
    const srv = server(kept(7))
    const sheet = await opened()
    sheet.beginApprove()
    void sheet.confirmApprove()
    await settle()
    srv.sent[0]!.accept()
    await settle()

    expect(srv.whats()).toEqual(['approve'])
    expect(sheet.roll?.state).toBe('approved')
    expect(srv.approvedWith()?.[7]).toBe('keep')
  })

  it('can be cancelled at the second confirmation, and nothing is approved', async () => {
    const { srv, sheet } = await untouched()
    sheet.beginApprove()
    void sheet.confirmApprove()
    await settle()
    srv.sent[0]!.accept()
    await settle()

    sheet.cancelApprove()

    expect(sheet.approval.step).toBe('idle')
    expect(srv.approvedWith()).toBeNull()
    expect(srv.whats()).toEqual(['approve'])
  })

  it('reads the roll again and says what changed when the confirmation went stale', async () => {
    const { srv, sheet } = await untouched()
    sheet.beginApprove()
    void sheet.confirmApprove()
    await settle()
    srv.sent[0]!.accept()
    await settle()
    void sheet.confirmApprove()
    await settle()
    // Another window keeps a shot after this approval's own check of the roll.
    srv.change(3, 'keep')
    srv.sent[1]!.accept()
    await settle()

    expect(sheet.approval.step).toBe('idle')
    expect(sheet.approval.failed).toEqual({
      failed: 'The roll wasn’t approved.',
      items: ['A shot is kept now: the server holds 1 kept shot.', 'The counts show the server’s.'],
      closing: 'Check them, then approve again.',
    })
    expect(srv.approvedWith()).toBeNull()
    expect(onScreen(sheet)).toEqual(srv.decisions())
    expect(sheet.reviewable).toBe(true)
  })
})

describe('after the approval', () => {
  const setAside = {
    path: '_rejected/2026-12-11_demo_01',
    files: 2,
    shots: 1,
    set_aside_at: '2026-12-12T09:30:00.123456+00:00',
    delete_after: '2026-12-26T09:30:00.123456+00:00',
  }
  /** A roll past review, with what became of each shot as the API says it (`outcome`). */
  function past(
    head: Parameters<typeof demoRoll>[0],
    outcomes: Record<number, NonNullable<Shot['outcome']>>,
  ): RollDetail {
    const roll = demoRoll({ reviewable: false, ...head })
    for (const each of [...roll.groups.flatMap((group) => group.shots), ...roll.not_scored]) {
      each.outcome = outcomes[each.id] ?? 'kept'
      if (each.outcome === 'set_aside' || each.outcome === 'deleted') {
        each.thumb_url = null
        each.preview_url = null
      }
    }
    return roll
  }

  it('marks the shots of a closed roll that were set aside, from what the API says', async () => {
    const roll = past(
      {
        state: 'closed',
        closed: true,
        counts: { shots: 8, kept: 7, not_kept: 1, not_viewed: 1, deleted: 0, videos: 2 },
        set_aside: setAside,
      },
      { 4: 'set_aside' },
    )
    const sheet = await loaded(roll)

    expect(sheet.notes.get(4)).toEqual({ setAside: true })
    expect(sheet.notes.get(3)).toBeUndefined()
    expect(sheet.notes.size).toBe(1)
  })

  it('marks the shots whose files are deleted', async () => {
    const roll = past(
      {
        state: 'closed',
        closed: true,
        counts: { shots: 8, kept: 6, not_kept: 2, not_viewed: 2, deleted: 2, videos: 2 },
      },
      { 4: 'deleted', 38: 'deleted' },
    )
    const sheet = await loaded(roll)

    expect(sheet.notes.get(4)).toEqual({ deleted: true })
    expect(sheet.notes.get(38)).toEqual({ deleted: true })
    expect(sheet.notes.size).toBe(2)
  })

  it('never reads a set-aside shot off its decision or its missing preview', async () => {
    // Undecided, no preview, on a closed roll with files set aside: the API says it was kept.
    const roll = past(
      {
        state: 'closed',
        closed: true,
        counts: { shots: 8, kept: 7, not_kept: 1, not_viewed: 1, deleted: 0, videos: 2 },
        set_aside: setAside,
      },
      { 4: 'set_aside' },
    )
    roll.groups[0]!.shots[0]!.thumb_url = null
    const sheet = await loaded(roll)

    expect(sheet.shot(3)?.decision).toBe('undecided')
    expect(sheet.notes.get(3)).toBeUndefined()
  })

  it('marks nothing on a roll that is approved and not yet closed', async () => {
    const roll = past(
      {
        state: 'approved',
        counts: { shots: 8, kept: 7, not_kept: 1, not_viewed: 1, deleted: 0, videos: 2 },
      },
      { 4: 'not_kept' },
    )
    const sheet = await loaded(roll)
    expect(sheet.notes.size).toBe(0)
  })

  // Criterion 4: a roll approved by an earlier release kept its undecided shots. The header
  // and the result line say what the approval did, never what the decisions would mean today.
  it('takes the counts of a roll past review from the API, not from the decisions', async () => {
    const roll = past(
      {
        state: 'uploaded',
        counts: { shots: 8, kept: 7, not_kept: 1, not_viewed: 1, deleted: 0, videos: 2 },
      },
      { 4: 'not_kept' },
    )
    roll.groups[0]!.shots[0]!.decision = 'keep' // one keep, six undecided shots kept with it
    const sheet = await loaded(roll)

    expect(sheet.order.filter((shot) => shot.decision === 'keep')).toHaveLength(1)
    expect(sheet.counts).toEqual({
      shots: 8,
      kept: 7,
      not_kept: 1,
      not_viewed: 1,
      deleted: 0,
      videos: 2,
    })
    expect(sheet.figures).toMatchObject({ total: 8, kept: 7, notKept: 1 })
  })

  it('counts from the decisions again only while the roll is in review', async () => {
    const roll = kept(3)
    roll.roll.counts = { shots: 8, kept: 7, not_kept: 1, not_viewed: 1, deleted: 0, videos: 2 } // a stale answer
    const sheet = await loaded(roll)
    expect(sheet.counts).toMatchObject({ kept: 1, not_kept: 7 })
  })
})
