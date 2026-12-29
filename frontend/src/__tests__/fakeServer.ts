/**
 * The server's side of a review, as docs/api.md §4.6, §4.7 and §4.27 say: decisions, whether a shot was
 * viewed, and an undo and a redo that give back both. A test can hold its answers, fail them, and
 * change what it has as another window would.
 */
import { ApiError } from '@/api/client'
import type {
  Counts,
  Decision,
  DecisionChange,
  RollDetail,
  Shot,
  UndoResult,
  ViewedResult,
} from '@/api/types'

interface Held {
  decision: Decision
  rating: number | null
  viewed: boolean
}
interface Action {
  id: string
  changes: { id: number; before: Held; after: Held }[]
}

export class FakeServer {
  /** Every request in the order it arrived: "viewed 3,4 true", "keep 7", "undo". */
  readonly log: string[] = []
  /** Answers a request later: a test that sets it lets each one through by calling what it was given. */
  gate: ((what: string) => Promise<void>) | null = null
  /** Refuses a request: what it answers in place of doing it. */
  refuse: ((what: string) => ApiError | null) | null = null
  private readonly held = new Map<number, Held>()
  private done: Action[] = []
  private undone: Action[] = []
  private count = 0

  constructor(private readonly detail: RollDetail) {
    for (const each of this.shots()) {
      const { decision, rating, viewed } = each
      this.held.set(each.id, { decision, rating, viewed })
    }
  }

  private shots(): Shot[] {
    return [...this.detail.groups.flatMap((group) => group.shots), ...this.detail.not_scored]
  }
  viewed(id: number): boolean {
    return this.held.get(id)!.viewed
  }
  decision(id: number): Decision {
    return this.held.get(id)!.decision
  }
  counts(): Counts {
    const all = [...this.held.values()]
    const kept = all.filter((each) => each.decision === 'keep').length
    return {
      ...this.detail.roll.counts,
      shots: all.length,
      kept,
      not_kept: all.length - kept,
      not_viewed: all.filter((each) => each.decision !== 'keep' && !each.viewed).length,
    }
  }
  private async arrive(what: string): Promise<void> {
    this.log.push(what)
    // The network first, then the server: what is held has not been done yet.
    await this.gate?.(what)
    const refusal = this.refuse?.(what)
    if (refusal) throw refusal
  }
  private steps(): { undoable: number; redoable: number } {
    return { undoable: this.done.length, redoable: this.undone.length }
  }

  readonly getRoll = async (): Promise<RollDetail> => {
    // A read is answered with what the server had when it was asked.
    const now = JSON.parse(JSON.stringify(this.detail)) as RollDetail
    for (const each of [...now.groups.flatMap((group) => group.shots), ...now.not_scored]) {
      Object.assign(each, this.held.get(each.id))
    }
    now.roll = { ...now.roll, counts: this.counts(), ...this.steps() }
    await this.arrive('read')
    return now
  }

  readonly setViewed = async (
    _roll: string,
    ids: readonly number[],
    viewed: boolean,
  ): Promise<ViewedResult> => {
    await this.arrive(`viewed ${[...ids].join()} ${viewed}`)
    for (const id of ids) {
      const each = this.held.get(id)!
      if (viewed || each.decision !== 'keep') each.viewed = viewed
    }
    return { counts: this.counts(), kept: ids.filter((id) => this.decision(id) === 'keep') }
  }

  private change(id: number, to: Held): DecisionChange {
    const from = this.held.get(id)!
    this.held.set(id, { ...to })
    return {
      shot_id: id,
      from: from.decision,
      to: to.decision,
      from_rating: from.rating,
      to_rating: to.rating,
      from_viewed: from.viewed,
      to_viewed: to.viewed,
    }
  }

  readonly setDecision = async (
    roll: string,
    ids: readonly number[],
    decision: Decision,
    options: { rating?: number | null } = {},
  ) => {
    await this.arrive(`${decision} ${[...ids].join()}`)
    const changes: Action['changes'] = []
    for (const id of ids) {
      const before = { ...this.held.get(id)! }
      const rating =
        decision !== 'keep' ? null : 'rating' in options ? options.rating! : before.rating
      if (before.decision === decision && before.rating === rating) continue
      changes.push({ id, before, after: { decision, rating, viewed: true } })
    }
    const changed = changes.map(({ id, after }) => this.change(id, after))
    let action: string | null = null
    if (changes.length > 0) {
      action = `a${(this.count += 1)}`
      this.done.push({ id: action, changes })
      this.undone = []
    }
    const unchanged = ids.filter((id) => !changes.some((each) => each.id === id))
    return { roll, action, decision, changed, unchanged, counts: this.counts(), ...this.steps() }
  }

  readonly undo = async (roll: string): Promise<UndoResult> => {
    await this.arrive('undo')
    const last = this.done.pop()
    if (!last) throw new ApiError(409, 'nothing_to_undo', 'Nothing to undo.')
    this.undone.push(last)
    const restored = last.changes.map(({ id, before }) => this.change(id, before))
    return { roll, action: last.id, restored, edit: null, counts: this.counts(), ...this.steps() }
  }

  readonly redo = async (roll: string): Promise<UndoResult> => {
    await this.arrive('redo')
    const last = this.undone.pop()
    if (!last) throw new ApiError(409, 'nothing_to_redo', 'Nothing to redo.')
    const changes = last.changes.map(({ id, after }) => ({
      id,
      before: { ...this.held.get(id)! },
      after,
    }))
    const restored = changes.map(({ id, after }) => this.change(id, after))
    const action = `a${(this.count += 1)}`
    this.done.push({ id: action, changes })
    return { roll, action, restored, edit: null, counts: this.counts(), ...this.steps() }
  }
}
