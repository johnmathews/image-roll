/**
 * The marks on their way to the server (docs/frontend.md §6.4): which shots the reviewer moved on from,
 * and which had that mark taken away again. The sheet draws each at once. Here they wait for about a
 * second, so that a walk along the sheet is one request and not one a shot.
 *
 * A failed send says nothing to anyone: its marks wait for the next one. A server that refuses them,
 * because the roll is approved or a shot is gone, will never take them, so they are dropped.
 */
import { api, asApiError } from '@/api/client'

/** How long the first mark waits for others. */
export const MARKS_PAUSE_MS = 1000
/** The most shots the route takes in one request (docs/api.md §4.27). */
export const MARKS_AT_ONCE = 500

/** The answers that another try can change, among those that are a refusal. */
const FOR_LATER: ReadonlySet<number> = new Set([401, 408, 429])

export interface Marks {
  /** Notes a shot as viewed, or as not viewed any more, and sends it with the others. */
  set: (roll: string, id: number, viewed: boolean) => void
  /** What waits for the shot, or undefined. */
  waiting: (roll: string, id: number) => boolean | undefined
  /** Drops what waits for these shots: something later settled them. */
  forget: (roll: string, ids: readonly number[]) => void
  /** Sends what waits, of one roll or of all, and settles once it is answered. It never fails. */
  send: (roll?: string) => Promise<void>
  /** Sends everything at once, in requests that outlive the page. */
  sendNow: () => void
  /** Settles as the page next hides: a decision that waits for marks has to leave before it does. */
  hiding: () => Promise<void>
  /** Sends what an earlier try left, in about a second. */
  schedule: () => void
  /** A moment, for `savedSince`. */
  now: () => number
  /** What was saved for the shot after that moment, or undefined. */
  savedSince: (roll: string, id: number, moment: number) => boolean | undefined
}

export function useMarks(on: {
  /** Puts a send in the queue of the writes: no decision crosses it. */
  inQueue: (send: () => Promise<void>) => void
  /** `kept` names those of the shots that the server holds as kept: a mark means nothing on them. */
  saved: (roll: string, ids: readonly number[], viewed: boolean, kept: readonly number[]) => void
  /** The server will not have these. */
  refused: (roll: string, ids: readonly number[]) => void
}): Marks {
  const pending = new Map<string, Map<number, boolean>>()
  const saved = new Map<string, Map<number, { viewed: boolean; at: number }>>()
  let moment = 0
  let timer: ReturnType<typeof setTimeout> | undefined
  /** Every request without its answer. */
  const away = new Set<Promise<boolean>>()
  /**
   * The requests that were away as the page hid, which the queue no longer waits for. A page that
   * shows again waits for them here: a late one would put back a mark that an undo took away.
   */
  let beside: Promise<unknown> = Promise.resolve()
  /** Settles as the page hides. */
  let letGo: () => void = () => undefined
  let hides = new Promise<void>((resolve) => (letGo = resolve))

  const of = <T>(all: Map<string, Map<number, T>>, roll: string): Map<number, T> => {
    const found = all.get(roll) ?? new Map<number, T>()
    all.set(roll, found)
    return found
  }

  function schedule(): void {
    if (![...pending.values()].some((marks) => marks.size > 0)) return
    timer ??= setTimeout(() => {
      timer = undefined
      on.inQueue(() => Promise.race([send(), hides]))
    }, MARKS_PAUSE_MS)
  }

  /** What waits for a roll, as the requests it takes. */
  function batches(roll: string): { ids: number[]; viewed: boolean }[] {
    const marks = [...of(pending, roll)]
    return [true, false].flatMap((viewed) => {
      const ids = marks.filter(([, each]) => each === viewed).map(([id]) => id)
      return Array.from({ length: Math.ceil(ids.length / MARKS_AT_ONCE) }, (_, at) => ({
        ids: ids.slice(at * MARKS_AT_ONCE, (at + 1) * MARKS_AT_ONCE),
        viewed,
      }))
    })
  }

  /** Sends one request. Answers whether another one is worth a try now. */
  function post(...request: Parameters<typeof sendOne>): Promise<boolean> {
    const answer = sendOne(...request)
    away.add(answer)
    void answer.finally(() => away.delete(answer))
    return answer
  }

  async function sendOne(
    roll: string,
    ids: readonly number[],
    viewed: boolean,
    options?: { keepalive: true },
  ): Promise<boolean> {
    const marks = of(pending, roll)
    // One that changed while the request was away still has to go.
    const settled = (): void => {
      for (const id of ids) if (marks.get(id) === viewed) marks.delete(id)
    }
    let kept: readonly number[]
    try {
      // A server from before says nothing of the kept ones.
      kept = (await api.setViewed(roll, ids, viewed, options)).kept ?? []
    } catch (failure) {
      const { status } = asApiError(failure)
      if (status < 400 || status >= 500 || FOR_LATER.has(status)) return false
      settled()
      on.refused(roll, ids)
      return true
    }
    moment += 1
    for (const id of ids) of(saved, roll).set(id, { viewed, at: moment })
    settled()
    on.saved(roll, ids, viewed, kept)
    return true
  }

  async function send(roll?: string): Promise<void> {
    await beside
    for (const each of roll === undefined ? [...pending.keys()] : [roll]) {
      for (const { ids, viewed } of batches(each)) {
        if (!(await post(each, ids, viewed))) return
      }
    }
  }

  return {
    set(roll, id, viewed) {
      of(pending, roll).set(id, viewed)
      schedule()
    },
    waiting: (roll, id) => pending.get(roll)?.get(id),
    forget(roll, ids) {
      for (const id of ids) pending.get(roll)?.delete(id)
    },
    send,
    hiding: () => hides,
    sendNow() {
      beside = Promise.all([
        beside,
        ...away,
        ...[...pending.keys()].flatMap((roll) =>
          batches(roll).map(({ ids, viewed }) => post(roll, ids, viewed, { keepalive: true })),
        ),
      ])
      letGo()
      hides = new Promise<void>((resolve) => (letGo = resolve))
    },
    schedule,
    now: () => moment,
    savedSince(roll, id, since) {
      const last = saved.get(roll)?.get(id)
      return last !== undefined && last.at > since ? last.viewed : undefined
    },
  }
}
