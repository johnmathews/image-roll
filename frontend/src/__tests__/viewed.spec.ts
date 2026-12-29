// The marks (docs/frontend.md §6.4; contract of 2026-12-29, section 2): what makes a shot rejected on
// screen, what never does, and how that reaches the server. A cross where none belongs is the worst
// fault here, so every line of the contract's lists has its own test. `screens.spec.ts` has the same
// lists on the screens themselves.
import { flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'
import { stateIs } from '@/lib/shot'
import { useSheetStore } from '@/stores/sheet'
import { MARKS_AT_ONCE, MARKS_PAUSE_MS } from '@/stores/viewed'

import { FakeServer } from './fakeServer'
import { demoRoll, group, rollHead, shot } from './fixtures'

const fake = vi.hoisted(() => ({
  listRolls: vi.fn(),
  getRoll: vi.fn(),
  getShot: vi.fn(),
  setDecision: vi.fn(),
  setViewed: vi.fn(),
  undo: vi.fn(),
  redo: vi.fn(),
  approve: vi.fn(),
}))
vi.mock('@/api/client', async (original) => ({
  ...(await original<typeof import('@/api/client')>()),
  api: fake,
}))

const ROLL = '2026-12-11_demo_01'
/** Reading order: 3, 4, 2 · 7 · 10, 11 · videos 18, 38. */
let server: FakeServer
let sheet: ReturnType<typeof useSheetStore>

function serve(detail = demoRoll()): FakeServer {
  server = new FakeServer(detail)
  for (const name of ['getRoll', 'setDecision', 'setViewed', 'undo', 'redo'] as const) {
    fake[name].mockImplementation(server[name] as never)
  }
  return server
}
async function open(detail = demoRoll()): Promise<void> {
  serve(detail)
  sheet = useSheetStore()
  await sheet.load(ROLL)
  server.log.length = 0
}
const state = (id: number) => stateIs(sheet.shot(id)!)
/** The shots with a cross, in reading order. */
const crosses = (): number[] =>
  sheet.all.filter((each) => stateIs(each) === 'rejected').map(({ id }) => id)
const settle = async (): Promise<void> => {
  await vi.advanceTimersByTimeAsync(MARKS_PAUSE_MS + 10)
  await flushPromises()
}

beforeEach(() => {
  vi.useFakeTimers()
  setActivePinia(createPinia())
  fake.listRolls.mockResolvedValue([])
  fake.getShot.mockRejectedValue(new ApiError(404, 'unknown_shot', 'none'))
})
afterEach(() => {
  vi.useRealTimers()
  vi.clearAllMocks()
})

describe('what marks a shot viewed (section 2 item 3)', () => {
  it('moving on with L and H', async () => {
    await open()
    sheet.move(1)
    expect(crosses()).toEqual([3])
    sheet.move(1)
    sheet.move(-1)
    expect(crosses()).toEqual([3, 4, 2])
  })
  it('a click on another shot, and J or K', async () => {
    await open()
    sheet.goTo(7)
    expect(crosses()).toEqual([3])
    expect(sheet.focusedId).toBe(7)
  })
  it('X or U on it, also on the last shot, where focus stays', async () => {
    await open()
    sheet.decideAndMove('undecided')
    expect(crosses()).toEqual([3])
    sheet.focus(38)
    sheet.decideAndMove('undecided')
    expect(crosses()).toEqual([3, 38])
  })
  it('L on the last shot, where focus stays, once', async () => {
    await open()
    sheet.focus(38)
    sheet.move(1)
    expect([sheet.focusedId, crosses()]).toEqual([38, [38]])
    sheet.move(1)
    await settle()
    expect(server.log).toEqual(['viewed 38 true'])
  })
  it('a keep, which shows once the keep is cleared', async () => {
    await open()
    sheet.decideAndMove('keep')
    expect(state(3)).toBe('kept')
    await settle()
    sheet.focus(3)
    sheet.decideAndMove('undecided')
    expect(state(3)).toBe('rejected')
    await settle()
    expect(server.viewed(3)).toBe(true)
  })
})

describe('what never marks one (section 2 item 4)', () => {
  it('getting focus alone', async () => {
    await open()
    sheet.move(1)
    expect(state(4)).toBe('not_viewed')
  })
  it('shots that were jumped over', async () => {
    await open()
    sheet.goTo(11)
    expect(crosses()).toEqual([3])
  })
  it('moving on from a kept shot', async () => {
    await open()
    sheet.decideAndMove('keep')
    sheet.move(-1)
    sheet.move(1)
    expect(state(3)).toBe('kept')
    expect(crosses()).toEqual([4])
  })
  it('H on the first shot, which moves nowhere', async () => {
    await open()
    sheet.move(-1)
    expect(crosses()).toEqual([])
  })
  it('a held L that arrives at the last shot and goes on', async () => {
    await open()
    sheet.focus(18)
    sheet.move(1, true)
    sheet.move(1, true)
    expect([sheet.focusedId, crosses()]).toEqual([38, []])
  })
  it('undo and redo', async () => {
    await open()
    sheet.decideAndMove('keep')
    await settle()
    await sheet.undo()
    expect(crosses()).toEqual([])
    await sheet.redo()
    expect(crosses()).toEqual([])
    await settle()
    expect(server.log.filter((each) => each.startsWith('viewed'))).toEqual([])
  })
  it('Kept only, on and off', async () => {
    await open()
    sheet.focus(4)
    sheet.decideAndMove('keep')
    sheet.toggleKeptOnly()
    expect(sheet.focusedId).toBe(4)
    sheet.toggleKeptOnly()
    expect(crosses()).toEqual([])
  })
  it('"Show shot"', async () => {
    await open()
    server.refuse = (what) => (what === 'keep 3' ? new ApiError(500, 'broken', 'No.') : null)
    sheet.decideAndMove('keep')
    await settle()
    sheet.goTo(7)
    expect(crosses()).toEqual([4])
    sheet.showRefusal(sheet.refusals[0]!.id)
    expect(sheet.focusedId).toBe(3)
    expect(crosses()).toEqual([4])
  })
  it('a keep that the server refused', async () => {
    await open()
    server.refuse = (what) => (what === 'keep 3' ? new ApiError(500, 'broken', 'No.') : null)
    sheet.decideAndMove('keep')
    await settle()
    expect(state(3)).toBe('not_viewed')
  })
  it('opening a shot by its address, opening and leaving the roll, and a reload', async () => {
    await open()
    sheet.reveal(10)
    await sheet.load('2026-12-12_other_01')
    await sheet.load(ROLL)
    await settle()
    expect(crosses()).toEqual([])
    expect(server.log.filter((each) => each.startsWith('viewed'))).toEqual([])
  })
  it('any press between the two presses of Approve roll', async () => {
    await open()
    sheet.beginApprove()
    sheet.move(1)
    sheet.goTo(10)
    sheet.decideAndMove('undecided')
    sheet.decideAndMove('keep')
    sheet.toggleNotKept()
    sheet.move(1)
    sheet.cancelApprove()
    expect(crosses()).toEqual([])
  })
  it('a roll past review', async () => {
    await open(demoRoll({ state: 'approved', reviewable: false }))
    sheet.move(1)
    sheet.goTo(10)
    await settle()
    expect(sheet.all.some((each) => each.viewed)).toBe(false)
    expect(server.log).toEqual([])
  })
})

describe('undo (section 2 item 5)', () => {
  it('of a keep gives back a shot with no mark', async () => {
    await open()
    sheet.decideAndMove('keep')
    await settle()
    await sheet.undo()
    expect(state(3)).toBe('not_viewed')
    expect(sheet.toast?.text).toBe('Undone. DEMO0003 has no mark again.')
  })
  it('of a keep gives back a cross that was there', async () => {
    await open()
    sheet.move(1)
    sheet.move(-1)
    sheet.decideAndMove('keep')
    await settle()
    await sheet.undo()
    expect(state(3)).toBe('rejected')
    expect(sheet.toast?.text).toBe('Undone. DEMO0003 is rejected again.')
    await settle()
    expect(server.viewed(3)).toBe(true)
  })
  it('of stars does the same', async () => {
    await open()
    sheet.rateAndMove(3)
    await settle()
    await sheet.undo()
    expect(state(3)).toBe('not_viewed')
  })
  it('of a clear gives back the keep', async () => {
    await open()
    sheet.rateAndMove(3)
    sheet.focus(3)
    sheet.decideAndMove('undecided')
    await settle()
    expect(state(3)).toBe('rejected')
    await sheet.undo()
    expect(state(3)).toBe('kept')
    expect(sheet.toast?.text).toBe('Undone. DEMO0003 is kept with 3 stars again.')
  })
  it('of an X that drew the cross takes it away, here and on the server, and redo draws it', async () => {
    await open()
    sheet.decideAndMove('undecided')
    await settle()
    expect(server.viewed(3)).toBe(true)
    await sheet.undo()
    expect(state(3)).toBe('not_viewed')
    expect(sheet.focusedId).toBe(3)
    expect(sheet.toast?.text).toBe('Back to DEMO0003. It has no mark again.')
    await settle()
    expect(server.viewed(3)).toBe(false)
    await sheet.redo()
    expect(state(3)).toBe('rejected')
    await settle()
    expect(server.viewed(3)).toBe(true)
  })
  it('of an X on a shot with a cross leaves the cross', async () => {
    await open()
    sheet.move(1)
    sheet.move(-1)
    sheet.decideAndMove('undecided')
    await settle()
    await sheet.undo()
    expect(state(3)).toBe('rejected')
    expect(sheet.toast?.text).toBe('Back to DEMO0003. It was rejected already.')
  })
  it('passes over the cross of moving on', async () => {
    await open()
    sheet.decideAndMove('keep')
    sheet.move(1)
    sheet.move(1)
    await sheet.undo()
    await settle()
    expect(state(3)).toBe('not_viewed')
    expect(crosses()).toEqual([4, 2])
  })
  it('of many at once says so', async () => {
    await open()
    void sheet.decide('keep', [3, 7])
    await settle()
    await sheet.undo()
    expect(sheet.toast?.text).toBe('Undone. 2 shots have no mark again.')
  })
})

describe('how the marks reach the server', () => {
  it('sends those of a second in one request, and none twice', async () => {
    await open()
    for (let i = 0; i < 4; i += 1) sheet.move(1)
    expect(server.log).toEqual([])
    await settle()
    expect(server.log).toEqual(['viewed 3,4,2,7 true'])
    await settle()
    expect(server.log).toHaveLength(1)
  })
  it('sends and awaits them before a decision, an undo and a redo', async () => {
    await open()
    sheet.move(1)
    sheet.decideAndMove('keep')
    await flushPromises()
    expect(server.log).toEqual(['viewed 3 true', 'keep 4'])
    sheet.move(1)
    await sheet.undo()
    sheet.goTo(10)
    await sheet.redo()
    expect(server.log.slice(2)).toEqual(['viewed 2 true', 'undo', 'viewed 4 true', 'redo'])
  })
  it('holds a decision back until the marks are answered, and shows it at once', async () => {
    await open()
    let answer = (): void => {}
    server.gate = (what) =>
      what.startsWith('viewed') ? new Promise((done) => (answer = done)) : Promise.resolve()
    sheet.move(1)
    sheet.decideAndMove('keep')
    expect(state(4)).toBe('kept')
    await flushPromises()
    expect(server.log).toEqual(['viewed 3 true'])
    answer()
    await flushPromises()
    expect(server.log).toEqual(['viewed 3 true', 'keep 4'])
  })
  it('keeps the order through quick presses of P and L on a slow network', async () => {
    await open()
    server.gate = () => new Promise((done) => setTimeout(done, 300))
    sheet.decideAndMove('keep') // 3
    await flushPromises()
    sheet.move(1) // from 4
    sheet.decideAndMove('keep') // 2
    sheet.move(-1) // from 7, back to 2
    sheet.move(-1) // from 2, which is kept, to 4
    sheet.decideAndMove('keep') // 4, which has a cross
    await vi.advanceTimersByTimeAsync(5000)
    expect(server.log).toEqual(['keep 3', 'viewed 4,7 true', 'keep 2', 'keep 4'])
    // The server recorded the cross that 4 had before its keep.
    server.gate = null
    await sheet.undo()
    expect(state(4)).toBe('rejected')
    await sheet.undo()
    expect(state(2)).toBe('not_viewed')
  })
  it('sends at most 500 in a request', async () => {
    const many = Array.from({ length: 620 }, (_, i) => shot(i + 1))
    await open({
      roll: rollHead({
        counts: { shots: 620, kept: 0, not_kept: 620, not_viewed: 620, deleted: 0, videos: 0 },
      }),
      groups: [group(0, many)],
      not_scored: [],
    })
    for (let i = 0; i < 610; i += 1) sheet.move(1)
    await settle()
    const sizes = fake.setViewed.mock.calls.map(([, ids]) => (ids as number[]).length)
    expect(sizes).toEqual([MARKS_AT_ONCE, 110])
  })
  it('tries a failed send again with the next one, and says nothing', async () => {
    await open()
    server.refuse = (what) =>
      what.startsWith('viewed') ? new ApiError(0, 'unreachable', 'x') : null
    sheet.move(1)
    await settle()
    expect(crosses()).toEqual([3])
    expect([sheet.toast, sheet.problem, sheet.refusals]).toEqual([null, null, []])
    server.refuse = null
    sheet.move(1)
    await settle()
    expect(server.log).toEqual(['viewed 3 true', 'viewed 3,4 true'])
    expect(server.viewed(3)).toBe(true)
  })
  it('sends them at once when the page hides, to outlive it', async () => {
    await open()
    sheet.move(1)
    sheet.sendMarksNow()
    expect(fake.setViewed).toHaveBeenCalledWith(ROLL, [3], true, { keepalive: true })
    await settle()
    expect(server.log).toEqual(['viewed 3 true'])
  })
  it('lets a decision that waits for marks go when the page hides', async () => {
    await open()
    server.gate = (what) =>
      what.startsWith('viewed') ? new Promise(() => undefined) : Promise.resolve()
    sheet.move(1) // off 3
    sheet.decideAndMove('keep') // 4, behind the mark of 3
    await flushPromises()
    expect(server.log).toEqual(['viewed 3 true'])
    sheet.sendMarksNow()
    await flushPromises()
    expect(server.log).toContain('keep 4')
    expect(server.decision(4)).toBe('keep')
  })
  it('lets a decision go past marks that were on their way before it', async () => {
    await open()
    server.gate = (what) =>
      what.startsWith('viewed') ? new Promise(() => undefined) : Promise.resolve()
    sheet.move(1)
    await settle() // the second is over: the marks are away and get no answer
    sheet.decideAndMove('keep')
    sheet.sendMarksNow()
    await flushPromises()
    expect(server.decision(4)).toBe('keep')
  })
  describe('decisions, as the page goes', () => {
    /** Holds the answers of these until the test lets one go. */
    const hold = (...held: string[]): Map<string, () => void> => {
      const answers = new Map<string, () => void>()
      server.gate = (what) =>
        held.some((each) => what.startsWith(each))
          ? new Promise((resolve) => answers.set(what, resolve))
          : Promise.resolve()
      return answers
    }
    it('lets every keep that waits go when the page closes, not only the first', async () => {
      await open()
      const answers = hold('keep')
      sheet.decideAndMove('keep') // 3
      sheet.decideAndMove('keep') // 4
      sheet.decideAndMove('undecided') // X on 2, which only moves on
      sheet.decideAndMove('keep') // 7
      await flushPromises()
      expect([...answers.keys()]).toEqual(['keep 3'])
      sheet.sendAllNow()
      await flushPromises()
      expect([...answers.keys()]).toEqual(['keep 3', 'keep 4', 'keep 7'])
      // The browser brought the page back: the answers come in another order, and a read follows.
      for (const answer of [...answers.values()].toReversed()) {
        answer()
        await flushPromises()
      }
      await settle()
      expect(server.log.at(-1)).toBe('read')
      expect([3, 4, 7].map(state)).toEqual(['kept', 'kept', 'kept'])
      expect(sheet.roll?.undoable).toBe(3)
    })
    it('keeps them in their order when the page is only hidden: ⌘Z takes back the last', async () => {
      await open()
      await sheet.decide('keep', [3])
      const answers = hold('undecided', 'keep')
      void sheet.decide('undecided', [3])
      void sheet.decide('keep', [3])
      void sheet.decide('keep', [7])
      sheet.sendMarksNow() // another tab, and back
      await flushPromises()
      expect([...answers.keys()]).toEqual(['undecided 3'])
      for (const what of ['undecided 3', 'keep 3', 'keep 7']) {
        answers.get(what)!()
        await flushPromises()
      }
      await sheet.undo()
      await settle()
      expect([state(3), server.decision(7)]).toEqual(['kept', 'undecided'])
    })
    it('lets them go as it closes after it was hidden, when what held them is answered', async () => {
      await open()
      await sheet.decide('keep', [11])
      const answers = hold('undo', 'keep')
      void sheet.undo()
      void sheet.decide('keep', [3])
      void sheet.decide('keep', [4])
      sheet.sendAllNow()
      await flushPromises()
      expect([...answers.keys()]).toEqual(['undo'])
      answers.get('undo')!()
      await flushPromises()
      expect([...answers.keys()]).toEqual(['undo', 'keep 3'])
      sheet.sendAllNow()
      await flushPromises()
      expect([...answers.keys()]).toEqual(['undo', 'keep 3', 'keep 4'])
    })
    it('lets no keep go past an undo: it would take back that keep', async () => {
      await open()
      hold('keep 3')
      sheet.decideAndMove('keep')
      void sheet.undo()
      void sheet.decide('keep', [7])
      sheet.sendAllNow()
      await flushPromises()
      expect(server.log).toEqual(['keep 3'])
    })
    it('lets a keep go past an undo of another roll', async () => {
      await open()
      await sheet.decide('keep', [3])
      hold('undo', 'keep')
      void sheet.undo()
      await flushPromises()
      const other = demoRoll()
      fake.getRoll.mockResolvedValue({ ...other, roll: { ...other.roll, name: 'other' } })
      await sheet.load('other')
      server.log.length = 0
      void sheet.decide('keep', [4])
      void sheet.decide('keep', [7])
      sheet.sendAllNow()
      await flushPromises()
      expect(server.log).toEqual(['keep 4', 'keep 7'])
    })
    it('lets no decision go past an earlier one of the same shot', async () => {
      await open()
      hold('keep 3')
      void sheet.decide('keep', [3])
      void sheet.decide('undecided', [3])
      void sheet.decide('keep', [7])
      sheet.sendAllNow()
      await flushPromises()
      expect(server.log).toEqual(['keep 3', 'keep 7'])
    })
    it('holds an undo back until every keep that went out is answered', async () => {
      await open()
      const answers = hold('keep 3')
      sheet.decideAndMove('keep')
      sheet.decideAndMove('keep')
      sheet.sendAllNow()
      await flushPromises()
      void sheet.undo()
      await flushPromises()
      expect(server.log).toEqual(['keep 3', 'keep 4'])
      answers.get('keep 3')!()
      await flushPromises()
      expect(server.log).toContain('undo')
    })
    it('forgets no press that moved on when nothing had to pass', async () => {
      await open()
      sheet.decideAndMove('undecided') // X on 3
      await settle()
      sheet.sendAllNow()
      await sheet.undo()
      expect([sheet.focusedId, crosses()]).toEqual([3, []])
    })
    it('forgets the presses that only moved on, whose place among the actions is lost', async () => {
      await open()
      const answers = hold('keep')
      sheet.decideAndMove('keep') // 3
      sheet.decideAndMove('undecided') // X on 4
      sheet.decideAndMove('keep') // 2
      sheet.sendAllNow()
      await flushPromises()
      answers.get('keep 2')!()
      await flushPromises()
      answers.get('keep 3')!()
      await settle()
      await sheet.undo()
      await settle()
      // The server's newest action, and the cross stays.
      expect([server.decision(3), server.decision(2), state(4)]).toEqual([
        'undecided',
        'keep',
        'rejected',
      ])
    })
  })
  it('sends a keep to a server from before the marks named the kept shots', async () => {
    await open()
    fake.setViewed.mockImplementation(async () => ({ counts: server.counts() }))
    sheet.move(1)
    sheet.decideAndMove('keep')
    await settle()
    expect([server.decision(4), sheet.refusals]).toEqual(['keep', []])
  })
  it('waits for what went out as the page hid, before the next request', async () => {
    await open()
    const holds: (() => void)[] = []
    server.gate = (what) =>
      what.startsWith('viewed') ? new Promise((resolve) => holds.push(resolve)) : Promise.resolve()
    sheet.decideAndMove('undecided') // X on 3
    sheet.sendMarksNow()
    void sheet.undo() // and the page is back: the cross goes again
    await settle()
    expect(crosses()).toEqual([])
    expect(server.log).toEqual(['viewed 3 true'])
    holds.shift()!()
    await flushPromises()
    await settle()
    holds.shift()?.()
    await settle()
    expect(server.log.at(-1)).toBe('viewed 3 false')
    expect(server.viewed(3)).toBe(false)
  })
  it('waits for a request that was away before the page hid, so no cross comes back', async () => {
    await open()
    const holds: (() => void)[] = []
    server.gate = (what) =>
      what.startsWith('viewed') ? new Promise((resolve) => holds.push(resolve)) : Promise.resolve()
    sheet.decideAndMove('undecided') // X on 3
    await settle() // the mark is away, and the server hangs
    sheet.sendMarksNow() // another tab, and back
    void sheet.undo()
    await settle()
    holds[1]!() // what the hiding page sent
    await settle()
    for (const letGo of holds.slice(2)) letGo() // the undo's own, if it did not wait
    await settle()
    holds[0]!() // and the slow one, last
    await settle()
    for (const letGo of holds.slice(2)) letGo()
    await settle()
    expect(crosses()).toEqual([])
    expect(server.viewed(3)).toBe(false)
  })
  it('sends those of a roll that was left', async () => {
    await open()
    sheet.move(1)
    await sheet.load('2026-12-12_other_01')
    await settle()
    expect(fake.setViewed).toHaveBeenCalledWith(ROLL, [3], true, undefined)
    // They belong to their own roll. The one on screen has none.
    expect(crosses()).toEqual([])
  })
  it('keeps them through a session that ended, and sends them after the login', async () => {
    await open()
    server.refuse = () => new ApiError(401, 'login_required', 'Log in.')
    sheet.move(1)
    await settle()
    expect(crosses()).toEqual([3])
    server.refuse = null
    await sheet.load(ROLL)
    expect(crosses()).toEqual([3])
    await settle()
    expect(server.viewed(3)).toBe(true)
  })
  it('drops them on a roll approved elsewhere, reads it, and says nothing about them', async () => {
    await open()
    server.refuse = (what) =>
      what.startsWith('viewed') ? new ApiError(409, 'roll_not_reviewable', 'Approved.') : null
    sheet.move(1)
    await settle()
    expect([sheet.toast, sheet.problem, sheet.refusals]).toEqual([null, null, []])
    expect(server.log).toEqual(['viewed 3 true', 'read'])
    expect(crosses()).toEqual([])
    await settle()
    expect(server.log).toHaveLength(2)
  })
})

describe('a read that is older than a mark', () => {
  it('takes away no mark that waits', async () => {
    await open()
    sheet.move(1)
    await sheet.refresh()
    expect(crosses()).toEqual([3])
  })
  it('takes away no mark that was saved after the read was asked for', async () => {
    await open()
    let answer = (): void => {}
    server.gate = (what) =>
      what === 'read' ? new Promise((done) => (answer = done)) : Promise.resolve()
    const read = sheet.refresh()
    sheet.move(1)
    await settle()
    expect(server.viewed(3)).toBe(true)
    answer()
    await read
    expect(crosses()).toEqual([3])
  })
  it('brings no cross back that an undo took away', async () => {
    await open()
    sheet.decideAndMove('undecided')
    await settle()
    let answer = (): void => {}
    server.gate = (what) =>
      what === 'read' ? new Promise((done) => (answer = done)) : Promise.resolve()
    const read = sheet.refresh()
    await flushPromises()
    void sheet.undo()
    await settle()
    server.gate = null
    answer()
    await read
    await settle()
    expect(crosses()).toEqual([])
    expect(server.viewed(3)).toBe(false)
  })
  it('leaves no cross on a photo that another window kept', async () => {
    await open()
    // That window took a photo of the group out and put another in: as many are kept as before.
    await server.setDecision(ROLL, [2], 'keep')
    await sheet.refresh()
    await server.setDecision(ROLL, [2], 'undecided')
    await server.setDecision(ROLL, [4], 'keep')
    sheet.move(1)
    sheet.move(1)
    expect(crosses()).toEqual([3, 4])
    await settle()
    expect(crosses()).toEqual([3, 2]) // that window's X on 2 is a cross here too
    expect(state(4)).toBe('kept')
  })
  it('leaves none either when the page hides right after the move, to the other window', async () => {
    await open()
    await server.setDecision(ROLL, [3], 'keep')
    sheet.move(1)
    sheet.sendMarksNow()
    await flushPromises()
    expect(crosses()).toEqual([])
  })
  it('does not read the roll again after marks on photos that no window kept', async () => {
    await open()
    sheet.move(1)
    await settle()
    expect(server.log).toEqual(['viewed 3 true'])
  })
  it('shows what another window marked', async () => {
    await open()
    await server.setViewed(ROLL, [7], true)
    await sheet.refresh()
    expect(crosses()).toEqual([7])
  })
})

describe('a decision that went out after marks that failed', () => {
  const failOnce = (): void => {
    let left = 1
    server.refuse = (what) =>
      what.startsWith('viewed') && left-- > 0 ? new ApiError(0, 'unreachable', 'x') : null
  }
  it('has its cross back after an undo, though the server never heard of it', async () => {
    await open()
    sheet.move(1)
    sheet.move(-1) // 3 has a cross
    failOnce()
    sheet.decideAndMove('keep')
    await flushPromises()
    await sheet.undo()
    expect(state(3)).toBe('rejected')
    expect(sheet.toast?.text).toBe('Undone. DEMO0003 is rejected again.')
    await settle()
    expect(server.viewed(3)).toBe(true)
  })
  it('has no cross after an undo when it had none, though the server thinks it did', async () => {
    await open()
    sheet.decideAndMove('undecided')
    await settle()
    await sheet.undo() // the cross is gone here, and the server has it until the next send
    failOnce()
    sheet.decideAndMove('keep')
    await flushPromises()
    expect(server.decision(3)).toBe('keep')
    await sheet.undo()
    expect(state(3)).toBe('not_viewed')
    await settle()
    expect(server.viewed(3)).toBe(false)
  })
})

describe('the figures', () => {
  it('counts the three states at once', async () => {
    await open()
    expect(sheet.counts).toMatchObject({ shots: 8, kept: 0, not_kept: 8, not_viewed: 8 })
    sheet.decideAndMove('keep')
    sheet.move(1)
    expect(sheet.counts).toMatchObject({ kept: 1, not_kept: 7, not_viewed: 6 })
    expect(sheet.figures.notViewed).toBe(6)
  })
  it('sends the marks before an approval, which never waits on what was viewed', async () => {
    await open()
    sheet.decideAndMove('keep')
    sheet.move(1)
    sheet.beginApprove()
    // Another window looks at a shot meanwhile.
    await server.setViewed(ROLL, [11], true)
    fake.approve.mockResolvedValue({ roll: rollHead({ state: 'approved', reviewable: false }) })
    await sheet.confirmApprove()
    expect(sheet.approval.failed).toBeNull()
    expect(fake.approve).toHaveBeenCalledOnce()
    expect(server.log.indexOf('viewed 4 true')).toBeLessThan(server.log.indexOf('read'))
  })
})

describe('Kept only', () => {
  /** Shots 4, 7 and 11 are kept. */
  async function kept(): Promise<void> {
    await open()
    void sheet.decide('keep', [4, 7, 11])
    await settle()
  }
  const order = (): number[] => sheet.order.map(({ id }) => id)

  it('walks the kept shots alone, from the kept shot before the one with focus', async () => {
    await kept()
    sheet.focus(10)
    sheet.toggleKeptOnly()
    expect(order()).toEqual([4, 7, 11])
    expect(sheet.focusedId).toBe(7)
    sheet.move(1)
    expect(sheet.focusedId).toBe(11)
    sheet.move(1)
    expect(sheet.focusedId).toBe(11)
    expect(crosses()).toEqual([])
  })
  it('focuses the first kept shot when none comes before', async () => {
    await kept()
    sheet.toggleKeptOnly()
    expect(sheet.focusedId).toBe(4)
  })
  it('X takes the photo out and goes to the next, Undo brings it back with focus', async () => {
    await kept()
    sheet.toggleKeptOnly()
    sheet.decideAndMove('undecided')
    expect(order()).toEqual([7, 11])
    expect(sheet.focusedId).toBe(7)
    await sheet.undo()
    expect(order()).toEqual([4, 7, 11])
    expect(sheet.focusedId).toBe(4)
    await sheet.redo()
    expect(order()).toEqual([7, 11])
    expect(sheet.focusedId).toBe(7)
    sheet.toggleKeptOnly()
    expect(crosses()).toEqual([4])
  })
  it('X on the last photo goes to the one before', async () => {
    await kept()
    sheet.toggleKeptOnly()
    sheet.focus(11)
    sheet.decideAndMove('undecided')
    expect(sheet.focusedId).toBe(7)
  })
  it('has no shot for the keys once the last photo is out, and Undo brings one back', async () => {
    await open()
    sheet.decideAndMove('keep')
    await settle()
    sheet.focus(3)
    sheet.toggleKeptOnly()
    sheet.openLarge()
    sheet.decideAndMove('undecided')
    expect([order(), sheet.focused, sheet.large]).toEqual([[], null, false])
    sheet.decideAndMove('keep')
    await settle()
    expect(server.decision(3)).toBe('undecided')
    await sheet.undo()
    expect(sheet.focused?.id).toBe(3)
  })
  it('goes off for a shot that it hides: an address, "Show shot"', async () => {
    await kept()
    sheet.toggleKeptOnly()
    sheet.reveal(10)
    expect([sheet.keptOnly, sheet.focusedId]).toEqual([false, 10])
  })
  it('goes off at the first press of Approve roll, and stays off until the step ends', async () => {
    await kept()
    sheet.toggleKeptOnly()
    sheet.beginApprove()
    expect(sheet.keptOnly).toBe(false)
    sheet.toggleKeptOnly()
    expect(sheet.keptOnly).toBe(false)
  })
  it('gives the keys no shot that it hides, after a keep that was not saved', async () => {
    await kept()
    sheet.focus(10)
    server.refuse = (what) =>
      what === 'keep 10' || what === 'read' ? new ApiError(500, 'operation_failed', 'no') : null
    void sheet.decide('keep', [10])
    sheet.toggleKeptOnly()
    expect(sheet.focusedId).toBe(10)
    await settle()
    expect(order()).toEqual([4, 7, 11])
    server.refuse = null
    server.log.length = 0
    sheet.decideAndMove('undecided')
    await settle()
    expect(server.log.filter((what) => what !== 'read')).not.toContain('viewed 10 true')
    expect(order()).toContain(sheet.focusedId)
  })
  it('goes off when an undo goes back to a photo that it hides, and says its name', async () => {
    await kept()
    sheet.focus(10)
    sheet.decideAndMove('undecided') // X on a photo that is not kept
    sheet.toggleKeptOnly()
    await sheet.undo()
    expect([sheet.keptOnly, sheet.focusedId, sheet.focused?.id]).toEqual([false, 10, 10])
    expect(sheet.toast?.text).toContain(sheet.shot(10)!.name)
  })
  it('closes the large view once its only keep is refused, so F works again', async () => {
    await open()
    server.refuse = (what) =>
      what === 'keep 3' ? new ApiError(500, 'operation_failed', 'no') : null
    void sheet.decide('keep', [3])
    sheet.toggleKeptOnly()
    sheet.openLarge()
    expect(sheet.large).toBe(true)
    await settle()
    expect([sheet.order.length, sheet.large]).toEqual([0, false])
    sheet.toggleKeptOnly()
    expect(sheet.large).toBe(false)
  })
  it('is not remembered for another roll', async () => {
    await kept()
    sheet.toggleKeptOnly()
    await sheet.load('2026-12-12_other_01')
    expect(sheet.keptOnly).toBe(false)
  })
})

/**
 * Random reviews on a slow network that loses some of the marks. The model beside it knows only the
 * contract: which press sets a cross, and that an undo gives back what was there before.
 */
describe('many random reviews', () => {
  const random = (seed: number) => () =>
    (seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296

  it.each(Array.from({ length: 40 }, (_, i) => i + 1))('review %i', async (seed) => {
    await open()
    const next = random(seed)
    server.gate = () => new Promise((done) => setTimeout(done, next() * 700))
    server.refuse = (what) =>
      what.startsWith('viewed') && next() < 0.25 ? new ApiError(0, 'unreachable', 'x') : null
    const ids = sheet.all.map(({ id }) => id)
    type Mark = 'kept' | 'rejected' | 'not_viewed'
    const model = new Map<number, Mark>(ids.map((id) => [id, 'not_viewed']))
    const past: { id: number; before: Mark }[] = []
    const presses: string[] = []
    const leave = (id: number): void => {
      if (model.get(id) === 'not_viewed') model.set(id, 'rejected')
    }
    for (let i = 0; i < 40; i += 1) {
      const from = sheet.focusedId!
      const roll = next()
      if (roll < 0.25) {
        presses.push('P')
        if (model.get(from) !== 'kept') past.push({ id: from, before: model.get(from)! })
        else past.push({ id: from, before: 'kept' })
        model.set(from, 'kept')
        sheet.decideAndMove('keep')
      } else if (roll < 0.45) {
        presses.push('X')
        past.push({ id: from, before: model.get(from)! })
        model.set(from, 'rejected')
        sheet.decideAndMove('undecided')
      } else if (roll < 0.6) {
        presses.push('Z')
        await Promise.all([sheet.undo(), vi.advanceTimersByTimeAsync(60_000)])
        const last = past.pop()
        if (last) model.set(last.id, last.before)
      } else {
        presses.push(roll < 0.8 ? 'L' : 'H')
        sheet.move(roll < 0.8 ? 1 : -1)
        if (sheet.focusedId !== from || (roll < 0.8 && from === ids.at(-1))) leave(from)
      }
      const shown = new Map(sheet.all.map((each) => [each.id, stateIs(each)]))
      expect([presses.join(''), shown]).toEqual([presses.join(''), model])
      if (next() < 0.3) await vi.advanceTimersByTimeAsync(next() * 2000)
    }
    server.refuse = null
    sheet.move(1)
    sheet.move(-1)
    await vi.advanceTimersByTimeAsync(60_000)
    // Every shot that is not kept: the server holds what the screen shows.
    for (const each of sheet.all.filter(({ decision }) => decision !== 'keep')) {
      expect([seed, each.id, server.viewed(each.id)]).toEqual([seed, each.id, each.viewed])
    }
  })
})
