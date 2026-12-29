// ⌘Z and ⇧⌘Z on a roll (ADR-0055): every action one step, the presses that only moved on in their
// place among the server's own actions, and the writes that wait or fail before them.
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import type { Decision, RollDetail, Shot } from '@/api/types'
import UndoToast from '@/components/UndoToast.vue'
import { useSheetStore } from '@/stores/sheet'

import { shotEdit } from './editFixtures'
import { demoRoll } from './fixtures'

const fake = vi.hoisted(() => ({
  getRoll: vi.fn(),
  setDecision: vi.fn(),
  undo: vi.fn(),
  redo: vi.fn(),
  turnPhoto: vi.fn(),
  setAutoExposure: vi.fn(),
}))
vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const ROLL = '2026-12-11_demo_01'
const COUNTS = { shots: 8, kept: 0, not_kept: 8, not_viewed: 8, deleted: 0, videos: 2 }

type Change = { id: number; was: Decision; now: Decision }

/** A server with a list of actions and a list of undone ones. `hold` lets a test answer by hand. */
function server() {
  const detail: RollDetail = demoRoll()
  const shots = (): Shot[] => [...detail.groups.flatMap((each) => each.shots), ...detail.not_scored]
  const shotOf = (id: number): Shot => shots().find((each) => each.id === id)!
  const done: Change[][] = []
  const undone: Change[][] = []
  const gates: { open: () => void; fail: (error: ApiError) => void }[] = []
  let holds = false
  const wait = (): Promise<void> =>
    holds
      ? new Promise((open, fail) => gates.push({ open: () => open(), fail }))
      : Promise.resolve()
  const steps = () => ({ undoable: done.length, redoable: undone.length })
  const set = (ids: readonly number[], now: Decision): string | null => {
    const action = ids
      .filter((id) => shotOf(id).decision !== now)
      .map((id) => ({ id, was: shotOf(id).decision, now }))
    if (action.length === 0) return null
    for (const { id } of action) shotOf(id).decision = now
    done.push(action)
    undone.length = 0
    return 'a'
  }

  fake.getRoll.mockImplementation(async () => {
    Object.assign(detail.roll, steps())
    return JSON.parse(JSON.stringify(detail)) as RollDetail
  })
  fake.setDecision.mockImplementation(async (_: string, ids: number[], decision: Decision) => {
    await wait()
    const action = set(ids, decision)
    return { roll: ROLL, action, decision, changed: [], unchanged: [], counts: COUNTS, ...steps() }
  })
  const step = (from: Change[][], to: Change[][], undoing: boolean) => async () => {
    await wait()
    const action = from.pop()
    if (action === undefined) throw new ApiError(409, 'nothing_to_redo', 'Nothing.')
    to.push(action)
    const restored = action.map(({ id, was, now }) => {
      const change = { shot_id: id, from: undoing ? now : was, to: undoing ? was : now }
      shotOf(id).decision = change.to
      return change
    })
    return { roll: ROLL, action: 'b', restored, counts: COUNTS, ...steps() }
  }
  fake.undo.mockImplementation(step(done, undone, true))
  fake.redo.mockImplementation(step(undone, done, false))
  return {
    decision: (id: number) => shotOf(id).decision,
    gates,
    hold: () => (holds = true),
    /** Another window's action. */
    elsewhere: set,
  }
}

async function opened() {
  const srv = server()
  const sheet = useSheetStore()
  await sheet.load(ROLL)
  sheet.focus(3)
  return { srv, sheet }
}
const busy = () => new ApiError(503, 'catalogue_busy', 'The catalogue is busy.')

beforeEach(() => {
  setActivePinia(createPinia())
  for (const call of Object.values(fake)) call.mockReset()
})

describe('a decision', () => {
  it('goes back and forward: undo to its photo, redo on to the next one', async () => {
    const { srv, sheet } = await opened()
    sheet.decideAndMove('keep')
    await flushPromises()
    const next = sheet.focusedId
    expect(sheet.canRedo).toBe(false)

    await sheet.undo()
    expect(srv.decision(3)).toBe('undecided')
    expect(sheet.focusedId).toBe(3)
    expect(sheet.toast).toMatchObject({
      text: 'Undone. DEMO0003 has no mark again.',
      undo: false,
      redo: true,
    })
    expect(sheet.canRedo).toBe(true)

    await sheet.redo()
    expect(srv.decision(3)).toBe('keep')
    expect(sheet.shot(3)?.decision).toBe('keep')
    expect(sheet.focusedId).toBe(next)
    expect(sheet.toast).toMatchObject({ text: 'Redone. DEMO0003 is kept again.', undo: true })
    expect(sheet.toast?.redo).toBeUndefined()

    await sheet.redo()
    expect(fake.redo).toHaveBeenCalledOnce()
    expect(sheet.toast).toMatchObject({ text: 'Nothing to redo.', undo: false })
  })

  it('leaves the focus where it was after a redo of many', async () => {
    const { sheet } = await opened()
    await sheet.decide('keep', [3, 4])
    await sheet.undo()
    sheet.focus(18)
    await sheet.redo()
    expect(sheet.focusedId).toBe(18)
    expect(sheet.toast?.text).toBe('Redone. 2 shots are kept again.')
  })

  it('ends what could be redone when it is a new one', async () => {
    const { sheet } = await opened()
    await sheet.decide('keep', [3])
    await sheet.undo()
    await sheet.decide('keep', [4])
    expect(sheet.canRedo).toBe(false)
    await sheet.redo()
    expect(fake.redo).not.toHaveBeenCalled()
  })
})

describe('an edit', () => {
  it('comes back on its photo, where the focus stays', async () => {
    const { sheet } = await opened()
    const its = { shot_id: 3, edited: true, edited_pictures: null, edit: shotEdit({}) }
    sheet.roll!.undoable = 0
    sheet.roll!.redoable = 1
    fake.redo.mockResolvedValue({
      roll: ROLL,
      action: 'c',
      restored: [],
      edit: its,
      counts: COUNTS,
      undoable: 1,
      redoable: 0,
    })
    sheet.focus(4)
    await sheet.redo()
    expect(sheet.toast).toMatchObject({
      text: 'Redone. DEMO0003 has its later edits again.',
      undo: true,
    })
    expect(sheet.focusedId).toBe(3)
  })
})

describe('a press that had nothing to change and moved on', () => {
  it('is what an undo takes back, and never the decision before it', async () => {
    // X on photo 4, which is undecided, after a keep on photo 3. The undo once cleared that keep.
    const { srv, sheet } = await opened()
    sheet.decideAndMove('keep')
    await flushPromises()
    const second = sheet.focusedId!
    sheet.decideAndMove('undecided')
    await flushPromises()
    const third = sheet.focusedId
    expect(third).not.toBe(second)

    await sheet.undo()
    expect(srv.decision(3)).toBe('keep')
    expect(sheet.focusedId).toBe(second)
    expect(sheet.toast).toMatchObject({
      text: `Back to ${sheet.shot(second)!.name}. It has no mark again.`,
      redo: true,
    })
    expect(fake.undo).not.toHaveBeenCalled()

    await sheet.redo()
    expect(sheet.focusedId).toBe(third)
    expect(sheet.toast).toMatchObject({
      text: `Moved on from ${sheet.shot(second)!.name}.`,
      undo: true,
    })
    expect(fake.redo).not.toHaveBeenCalled()
  })

  it('goes back over all of them and forward again, in their order', async () => {
    const { srv, sheet } = await opened()
    const seen = [sheet.focusedId]
    for (const decision of ['undecided', 'keep', 'undecided', 'undecided', 'keep'] as const) {
      sheet.decideAndMove(decision)
      await flushPromises()
      seen.push(sheet.focusedId)
    }
    const all = seen.slice(0, 5).map((id) => srv.decision(id!))
    expect(all).toEqual(['undecided', 'keep', 'undecided', 'undecided', 'keep'])

    for (const id of seen.slice(0, 5).reverse()) {
      await sheet.undo()
      expect(sheet.focusedId).toBe(id)
    }
    expect(seen.map((id) => srv.decision(id!))).not.toContain('keep')
    await sheet.undo()
    expect(sheet.toast?.text).toBe('Nothing to undo.')

    for (const id of seen.slice(1)) {
      await sheet.redo()
      expect(sheet.focusedId).toBe(id)
    }
    expect(seen.slice(0, 5).map((id) => srv.decision(id!))).toEqual(all)
    await sheet.redo()
    expect(sheet.toast?.text).toBe('Nothing to redo.')
  })

  it('ends what could be redone, as any new action does', async () => {
    const { srv, sheet } = await opened()
    await sheet.decide('keep', [3])
    await sheet.undo()
    sheet.focus(4)
    sheet.decideAndMove('undecided')
    await flushPromises()
    expect(sheet.canRedo).toBe(false)
    await sheet.redo()
    expect(fake.redo).not.toHaveBeenCalled()

    // Undone as well, it is the one thing to redo: the keep before it stays gone.
    await sheet.undo()
    await sheet.redo()
    expect(sheet.toast?.text).toBe('Moved on from DEMO0004.')
    await sheet.redo()
    expect(sheet.toast?.text).toBe('Nothing to redo.')
    expect(srv.decision(3)).toBe('undecided')

    // And a real action after it is redone as ever.
    await sheet.decide('keep', [4])
    await sheet.undo()
    await sheet.redo()
    expect(srv.decision(4)).toBe('keep')
  })

  it('counts for stars that the shot has already, and on the last shot', async () => {
    const { sheet } = await opened()
    const last = sheet.order.at(-1)!.id
    sheet.focus(last)
    sheet.rateAndMove(0)
    await flushPromises()
    expect(sheet.focusedId).toBe(last)
    await sheet.undo()
    expect(sheet.toast?.text).toMatch(/^Back to /)
  })

  it('takes the toast of the action before it away, for its button would do something else', async () => {
    const { sheet } = await opened()
    sheet.decideAndMove('keep')
    await flushPromises()
    expect(sheet.toast?.undo).toBe(true)
    sheet.decideAndMove('undecided')
    expect(sheet.toast).toBeNull()
    await flushPromises()

    // The way back to discarded edits goes as well: Z is this press's.
    const act = vi.fn()
    sheet.toast = { id: 99, text: 'Discarded 2 changes to DEMO0003.', undo: true, act }
    sheet.decideAndMove('undecided')
    await flushPromises()
    await sheet.undo()
    expect(act).not.toHaveBeenCalled()
    expect(sheet.toast?.text).toMatch(/^Back to /)
  })

  it('stays while the roll fails to load and is tried again', async () => {
    const { srv, sheet } = await opened()
    sheet.decideAndMove('keep')
    await flushPromises()
    sheet.decideAndMove('undecided')
    await flushPromises()
    fake.getRoll.mockRejectedValueOnce(busy())
    await sheet.load(ROLL)
    expect(sheet.status).toBe('failed')
    await sheet.load(ROLL)
    await sheet.undo()
    expect(srv.decision(3)).toBe('keep')
    expect(sheet.toast?.text).toMatch(/^Back to /)
  })

  it('is forgotten with the roll', async () => {
    const { sheet } = await opened()
    sheet.decideAndMove('undecided')
    await flushPromises()
    await sheet.load('another')
    await sheet.load(ROLL)
    await sheet.undo()
    expect(sheet.toast?.text).toBe('Nothing to undo.')
  })

  it('takes back no action too many when another window has changed the roll meanwhile', async () => {
    const { srv, sheet } = await opened()
    await sheet.decide('keep', [3])
    sheet.focus(4)
    sheet.decideAndMove('undecided')
    await flushPromises()
    await fake.undo()
    await sheet.refresh()
    srv.elsewhere([18], 'keep')
    await sheet.refresh()
    // One action again, another one: the press counts as made after it, and is undone first.
    await sheet.undo()
    expect(srv.decision(18)).toBe('keep')
    await sheet.undo()
    expect(srv.decision(18)).toBe('undecided')
    await sheet.undo()
    expect(sheet.toast?.text).toBe('Nothing to undo.')
  })
})

describe('a press that the server found to be no change', () => {
  it('goes back to its shot when another window had kept it already', async () => {
    const { srv, sheet } = await opened()
    await sheet.decide('keep', [2])
    srv.elsewhere([7], 'keep')
    sheet.focus(7)
    sheet.decideAndMove('keep')
    await flushPromises()
    expect(sheet.toast).toMatchObject({ text: 'Kept DEMO0007.', undo: true })
    await sheet.undo()
    expect(sheet.toast?.text).toBe('Back to DEMO0007. It was kept already.')
    expect(srv.decision(2)).toBe('keep')
    expect(fake.undo).not.toHaveBeenCalled()
  })

  it('offers no Undo for a batch of them', async () => {
    const { srv, sheet } = await opened()
    await sheet.decide('keep', [2])
    srv.elsewhere([4, 7], 'keep')
    await sheet.decide('keep', [4, 7])
    expect(sheet.toast).toBeNull()
    await sheet.undo()
    expect(srv.decision(2)).toBe('keep')
    expect(fake.undo).not.toHaveBeenCalled()
  })

  it('stops one undo after an A that set nothing, and the next one goes on', async () => {
    const { srv, sheet } = await opened()
    await sheet.decide('keep', [3])
    fake.setAutoExposure.mockResolvedValue({
      roll: ROLL,
      shot_id: 4,
      action: null,
      edit: shotEdit({}),
      edited_pictures: null,
      undoable: 1,
      exposure: 0,
      held_back: false,
      changed: false,
    })
    await sheet.autoExposure(4)
    await sheet.undo()
    expect(srv.decision(3)).toBe('keep')
    expect(sheet.toast?.text).toBe(
      'Nothing was undone, because the press before it changed nothing.',
    )
    await sheet.undo()
    expect(srv.decision(3)).toBe('undecided')

    // A redo after such an A is the last thing done, so an undo takes it back at once.
    await sheet.autoExposure(4)
    await sheet.redo()
    expect(srv.decision(3)).toBe('keep')
    await sheet.undo()
    expect(srv.decision(3)).toBe('undecided')
  })
})

describe('with writes on their way', () => {
  it('takes its place in the queue, and an undo waits for it', async () => {
    const { srv, sheet } = await opened()
    srv.hold()
    sheet.decideAndMove('keep')
    const second = sheet.focusedId
    sheet.decideAndMove('undecided')
    void sheet.undo()
    await flushPromises()
    expect(fake.undo).not.toHaveBeenCalled()
    srv.gates[0]!.open()
    await flushPromises()
    expect(sheet.focusedId).toBe(second)
    expect(srv.decision(3)).toBe('keep')
    expect(fake.undo).not.toHaveBeenCalled()
  })

  it('goes back over a press made after the change that failed, and over no action before it', async () => {
    const { srv, sheet } = await opened()
    await sheet.decide('keep', [4])
    srv.hold()
    sheet.focus(3)
    sheet.decideAndMove('keep')
    sheet.focus(18)
    sheet.decideAndMove('undecided')
    void sheet.undo()
    void sheet.undo()
    await flushPromises()
    srv.gates[0]!.fail(busy())
    await flushPromises()
    expect(sheet.toast?.text).toBe('Nothing was undone, because a change before it wasn’t saved.')
    expect(fake.undo).not.toHaveBeenCalled()
    expect(srv.decision(4)).toBe('keep')
  })

  it('redoes nothing behind an undo that failed, and says so', async () => {
    const { srv, sheet } = await opened()
    await sheet.decide('keep', [3])
    srv.hold()
    void sheet.undo()
    void sheet.redo()
    await flushPromises()
    srv.gates[0]!.fail(busy())
    await flushPromises()
    expect(fake.redo).not.toHaveBeenCalled()
    expect(sheet.toast?.text).toBe('Nothing was redone, because a change before it wasn’t saved.')
    expect(sheet.problem?.copy.failed).toBe('The last action wasn’t undone.')
  })

  it('offers no retry of an undo once something was pressed after it', async () => {
    const { srv, sheet } = await opened()
    await sheet.decide('keep', [3])
    for (const press of [
      () => sheet.decide('keep', [7]),
      // A save in the Edit view, which has a request of its own.
      async () => {
        const its = { roll: ROLL, edited_pictures: null, undoable: 3, redoable: 0 }
        sheet.takeEdit(7, true, { action: 'e', ...its })
      },
      async () => {
        sheet.focus(4)
        sheet.decideAndMove('undecided')
        await flushPromises()
      },
    ]) {
      fake.undo.mockRejectedValueOnce(busy())
      await sheet.undo()
      expect(sheet.problem?.retryLabel).toBe('Retry undo')
      await press()
      // The message stays until it is dismissed, and the retry would take back the press.
      expect(sheet.problem).toMatchObject({ retryLabel: null, retry: null })
    }
    expect(srv.decision(3)).toBe('keep')
  })
  it('offers no retry when the press came before the undo had failed', async () => {
    const { srv, sheet } = await opened()
    await sheet.decide('keep', [3])
    srv.hold()
    void sheet.undo()
    void sheet.decide('keep', [7])
    await flushPromises()
    srv.gates[0]!.fail(busy())
    await flushPromises()
    expect(sheet.problem).toMatchObject({ retryLabel: null, retry: null })
  })
  it('retries an undo that failed', async () => {
    const { srv, sheet } = await opened()
    await sheet.decide('keep', [3])
    fake.undo.mockRejectedValueOnce(busy())
    await sheet.undo()
    await sheet.problem!.retry!()
    expect(srv.decision(3)).toBe('undecided')
    expect(sheet.problem).toBeNull()
  })

  it('offers a retry after a refused redo, and none after one that was answered too late', async () => {
    const { sheet } = await opened()
    await sheet.decide('keep', [3])
    await sheet.undo()
    fake.redo.mockRejectedValueOnce(busy())
    await sheet.redo()
    expect(sheet.problem).toMatchObject({
      copy: { failed: 'The last action wasn’t redone.' },
      retryLabel: 'Retry redo',
    })
    sheet.dismissProblem()
    fake.redo.mockRejectedValueOnce(new ApiError(0, 'timeout', 'late'))
    await sheet.redo()
    expect(sheet.problem).toMatchObject({
      copy: { failed: 'It isn’t known whether the last action was redone.' },
      retry: null,
    })
  })
})

describe('a server from before redo', () => {
  it('still undoes, and offers no redo', async () => {
    const { sheet } = await opened()
    await sheet.decide('keep', [3])
    fake.undo.mockResolvedValue({
      roll: ROLL,
      action: 'b',
      restored: [
        { shot_id: 3, from: 'keep', to: 'undecided', from_viewed: true, to_viewed: false },
      ],
      counts: COUNTS,
      undoable: 0,
    })
    await sheet.undo()
    expect(sheet.canRedo).toBe(false)
  })
})

describe('the toast', () => {
  const button = () => document.querySelector<HTMLElement>('[data-part="toast"] button')
  it.each([
    [{ undo: true }, 'Undo', 'undo'],
    [{ undo: false, redo: true as const }, 'Redo', 'redo'],
  ])('offers its button with the key of this machine: %o', async (offers, label, event) => {
    const wrapper = mount(UndoToast, {
      props: { toast: { id: 1, text: 'Said.', ...offers } },
      attachTo: document.body,
    })
    await flushPromises()
    expect(button()!.textContent).toContain(label)
    expect(button()!.querySelector('kbd')!.textContent).toContain(
      label === 'Undo' ? 'Ctrl Z' : 'Ctrl Shift Z',
    )
    button()!.click()
    expect(wrapper.emitted(event)).toHaveLength(1)
    wrapper.unmount()
  })
})
