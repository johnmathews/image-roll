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
 * 5. Between the two presses of Approve roll nothing changes a decision: a decision and an undo
 *    are not taken, and a change that arrives all the same (a refusal, a read) cancels the step.
 * 6. A decision the server refused stays on screen until it is retried or dismissed, and the
 *    roll cannot be approved while it does.
 * 7. A rating is a keep of one shot with its stars (mockup 261216-star-ratings): it goes through
 *    the same queue, draws its stars as a decision draws its state, and is undone with it.
 * 8. A press that had nothing to change and moved on, X on a shot that is not kept say, is an action too, and
 *    ⌘Z goes back to its shot. The server knows nothing of it: `movedOn` keeps it in its place among
 *    the server's own actions, until the roll is left or the page is loaded again.
 * 9. R turns the photo and A sets its exposure (mockup 261228-turn-and-auto): each is an edit that is
 *    saved at once, through the same queue. A turn shows at the press, `PhotoTurns` says by how much,
 *    and a picture is drawn turned for it until the server's own has come (`shotPicture.ts`).
 * 10. A shot that is not kept has a cross once it was viewed (docs/frontend.md §6.4). Only a move that
 *    the reviewer made, X and a decision mark one: `move`, `goTo`, `moveOn` and `send`. `focus` and
 *    `reveal` never do. The marks wait in `viewed.ts`, drawn over what the server confirmed as the
 *    waiting decisions are, and go out ahead of a decision, an undo or a redo.
 */
import { defineStore } from 'pinia'
import { computed, reactive, ref, shallowReactive, shallowRef, watch } from 'vue'

import { type ApiError, api, asApiError, isNotFound, isTimeout, isUnreachable } from '@/api/client'
import type {
  CannotBeFinished,
  Counts,
  Decision,
  EditDocument,
  EditResult,
  EditedPictures,
  Group,
  RollDetail,
  RollHead,
  RollSummary,
  Shot,
  ShotFull,
  UndoResult,
} from '@/api/types'
import * as copy from '@/lib/copy'
import {
  type ApproveFigures,
  type EditFigures,
  type ErrorCopy,
  type RefusedKind,
  approveFigures,
} from '@/lib/copy'
import { isEdited, stops } from '@/lib/edit'
import { serverSays } from '@/lib/failures'
import { isVideo, readingOrder, step } from '@/lib/navigation'
import { isKept, stateIs } from '@/lib/shot'
import { type Section, buildSections, onlyShots } from '@/lib/sections'

import { useRollsStore } from './rolls'
import { useMarks } from './viewed'

export interface Toast {
  /** Changes with every toast, so a new one restarts the 8 seconds. */
  id: number
  text: string
  /** True when the toast offers Undo. */
  undo: boolean
  /** True when it offers Redo: it says what an undo took back. */
  redo?: true
  /** What its Undo and ⌘Z do in place of the roll's undo: the way back to an edit. */
  act?: () => void
  /** The button's words when it is not Undo. No key does what such a button does. */
  label?: string
}

/** A failure shown above the sheet until it is dealt with. */
export interface Problem {
  copy: ErrorCopy
  retryLabel: string | null
  retry: (() => Promise<void>) | null
}

/**
 * A decision the server refused or did not answer. It stays until it is retried and saved, a
 * later decision on its shots is saved, or it is dismissed.
 */
export interface Refusal {
  id: number
  /** What it was about: the decision, the stars of a rating, a turn or an exposure. */
  kind: RefusedKind
  /** The shots it was for, which still show what the server last confirmed. */
  shotIds: readonly number[]
  copy: ErrorCopy
  /** Null where a second try could do it twice: a turn that got no answer. */
  retryLabel: string | null
}

/**
 * What was refused. A refused turn counts the presses that failed one after another, and its Retry
 * sends as many.
 */
type Refused =
  | {
      kind: 'decision'
      decision: Decision
      /** The stars it was to set, for a rating; absent for a decision. */
      rating?: number | null
    }
  | { kind: 'turn'; times: number }
  | { kind: 'exposure' }

/** The quarter turns of a shot's photo, for whoever draws it (`shotPicture.ts`). */
export interface PhotoTurns {
  /** The quarters that R has drawn so far. One that fails is taken off again. */
  drawn: number
  /** Those among them that the server's picture has not yet. */
  waiting: number
  /** How far the picture of the edit is turned from the photo as it was taken. Null: not known. */
  picture: number | null
}

/** What a shot's tile says beyond its decision. */
export interface ShotNote {
  /** The change the server refused for it: a decision, or its stars. */
  refused?: RefusedKind
  /** True when its files are in `_rejected/<roll>/`: the roll is closed and the shot was rejected. */
  setAside?: boolean
  /** True when those files have been deleted. */
  deleted?: boolean
}

/**
 * Where Approve roll is: before the first press, between the two presses, with the server, or
 * at the second confirmation of a roll with no shot kept.
 */
export type ApprovalStep = 'idle' | 'confirming' | 'confirmingNothing' | 'approving'

/** A request that changes a roll, from the press until the server has answered it. */
interface Write {
  roll: string
  /**
   * The decision it draws on its shots while it waits, and their stars: a number or null for a
   * rating, absent to leave them as they are. An undo and an approval draw nothing.
   */
  sets: Sets | null
  /** The shot whose edit it changes: a turn or an exposure. */
  edits?: number
  /** True for a press that only moved on: it sends nothing. */
  onlyMoves?: true
  /** False once a write of the same roll that was waiting ahead of it has failed. */
  clean: boolean
  /** Its place in the order they were made. `inTurn` sets it. */
  made: number
  /** True when the write right ahead of it was answered and had changed nothing. */
  afterNothing?: boolean
  /** Sends a decision without its turn, as the page goes. `inTurn` sets it. */
  goNow?: () => void
}

/** What became of a write: it worked or failed, or it worked and there was nothing to change. */
type Outcome = boolean | 'nothing'

/** A press that moved on with nothing to change. */
interface Moved {
  /** The shot it was for, and the one that got the focus. */
  from: number
  to: number
  /** How many of the server's actions came before it. */
  after: number
  /** Which write it was, in the order they were made. */
  made: number
  /** True when the press drew the cross on its shot: its undo takes it away. */
  marked: boolean
}

/** What a decision or a rating sets. `rating` absent leaves a keeper's stars as they are. */
interface Sets {
  ids: readonly number[]
  decision: Decision
  rating?: number | null
}

/** A shot's state as the server holds it: its decision, its stars and whether it was viewed. */
interface Held {
  decision: Decision
  rating: number | null
  viewed: boolean
}

/** The stars a shot holds after `sets`: none once it is not kept, else the new ones or the old. */
const ratingAfter = (sets: Sets, before: number | null): number | null =>
  sets.decision !== 'keep' ? null : sets.rating !== undefined ? sets.rating : before

const sameFigures = (one: ApproveFigures, other: ApproveFigures): boolean =>
  one.total === other.total && one.kept === other.kept && one.notKept === other.notKept

/** The same for the edits. A preset's name that came since is no other fact. */
const sameEdits = (one: ApproveFigures, other: ApproveFigures): boolean => {
  const facts = ({ edits }: ApproveFigures): string =>
    JSON.stringify([
      edits?.finishing ?? 0,
      (edits?.unfinished ?? []).map(({ shotId, kind }) => [shotId, kind]),
    ])
  return facts(one) === facts(other)
}

/**
 * Whether the edits are as the reviewer read them. An edit that waited for the disk and does so no
 * more is: the line gave it a finished photo all along. When it has another fault instead, or the
 * edit is gone, they are not.
 */
const editsAsRead = (read: ApproveFigures, now: ApproveFigures): boolean => {
  if (!read.edits) return sameEdits(read, now)
  const still = new Set((now.edits?.unfinished ?? []).map(({ shotId }) => shotId))
  const unfinished = read.edits.unfinished.filter(
    ({ kind, shotId }) => kind !== 'disk' || still.has(shotId),
  )
  return sameEdits({ ...read, edits: { ...read.edits, unfinished } }, now)
}

/**
 * What becomes of the edits on the shots marked keep. `edited` on a shot says that an edit of it is
 * stored, and the server lists those that can't become a finished photo as things are. That list is
 * of the last read, so a shot that is no longer kept leaves it here.
 */
function editsOf(
  shots: readonly Shot[],
  listed: readonly CannotBeFinished[],
  presets: ReadonlyMap<number, string | null>,
): EditFigures | null {
  const edited = new Set(
    shots.filter((shot) => shot.decision === 'keep' && shot.edited).map((shot) => shot.id),
  )
  if (edited.size === 0) return null
  const unfinished = listed
    .filter((each) => edited.has(each.shot_id))
    .map((each) => ({
      shotId: each.shot_id,
      name: each.name,
      kind: each.kind,
      ...(presets.has(each.shot_id) ? { preset: presets.get(each.shot_id)! } : {}),
    }))
  // With `disk` the photo is finished once the disk works: until then nothing is approved.
  const without = unfinished.filter(({ kind }) => kind !== 'disk').length
  return { finishing: edited.size - without, unfinished }
}

export const useSheetStore = defineStore('sheet', () => {
  const name = ref<string | null>(null)
  const status = ref<'idle' | 'loading' | 'ready' | 'missing' | 'failed'>('idle')
  const loadError = ref<ApiError | null>(null)
  const roll = ref<RollHead | null>(null)
  const groups = ref<Group[]>([])
  const notScored = ref<Shot[]>([])
  const focusedId = ref<number | null>(null)
  /**
   * True while the large view shows the focused shot over the screen E was pressed on
   * (components/LargeView/README.md). That screen stays mounted under it.
   */
  const large = ref(false)
  const toast = ref<Toast | null>(null)
  /** Goes up when a photo's edit was saved or undone: who shows an edit reads it again. */
  const editsChanged = ref(0)
  const problem = ref<Problem | null>(null)
  /** The kept shots alone on the sheet, and for H and L wherever they work (docs/frontend.md §5.2). */
  const keptOnly = ref(false)
  /** The decisions the server refused, the newest first. */
  const refused = ref<
    { id: number; what: Refused; shotIds: number[]; unknown: boolean; says: string | null }[]
  >([])
  const approval = reactive({
    step: 'idle' as ApprovalStep,
    failed: null as ErrorCopy | null,
    /** True when the approval happened on this screen, so the result is announced. */
    justApproved: false,
    /** The sheet's one filter, for the confirm step: every shot, or only the discarded shots. */
    showing: 'all' as 'all' | 'notKept',
  })
  /** How many writes of any roll are not answered yet. `waiting` holds them. */
  const unanswered = ref(0)

  let toastId = 0
  let refusalId = 0
  /** The figures on the confirm line when the first press was made. */
  let noted: ApproveFigures | null = null
  let saidReadOnly = false
  /** The writes not answered yet, in the order they were made. The first is with the server. */
  let waiting: Write[] = []
  /** Settles when the last write made so far has been answered. */
  let lastWrite: Promise<void> = Promise.resolve()
  /** The last write made before decisions passed each other (`sendAllNow`): no move up to it counts. */
  let placeless = 0
  /** Counts every write made, so a read can tell that a write began after it was asked. */
  let writesMade = 0
  /** True after an A that had nothing to change, until an undo has said so or something changed. */
  let needless = false
  /** Counts the presses that moved on with nothing to change: an older toast gives way to them. */
  const quietPresses = ref(0)
  /** Which write was the last to fail. */
  let lastFailed = 0
  /** The presses that moved on, for an undo, and those that were undone, for a redo. */
  const movedOn = shallowRef<readonly Moved[]>([])
  const movedBack = shallowRef<readonly Moved[]>([])
  /** How many of the server's actions to redo are older than a press that moved on. It ended them. */
  const ended = ref(0)
  /** True when the screen may not be the server's: the roll is read when no write is waiting. */
  let stale = false
  /** Each shot's decision and stars as the server last confirmed them: in a read, or an answer. */
  const confirmed = shallowReactive(new Map<number, Held>())
  /** Which shots the server holds as kept, as one text to compare: their ids, in order. */
  const keptShots = computed(() =>
    [...confirmed]
      .flatMap(([id, held]) => (held.decision === 'keep' ? [id] : []))
      .sort((one, other) => one - other)
      .join(),
  )
  /** The turns pressed on a shot, by its id. */
  const turns = shallowReactive(new Map<number, { drawn: number; waiting: number }>())
  /** How far an edited picture is turned, by its address, as far as an answer said so. */
  const turnOf = new Map<string, number>()
  /** The presets of the edits that can't be finished, as far as they were asked for. */
  const presetOf = ref<ReadonlyMap<number, string | null>>(new Map())

  /**
   * What the marks were as a decision went out, when they could not be sent before it, by the id of
   * its action. The server then recorded the wrong earlier value, and the undo puts it right.
   */
  const unsaid = new Map<string, ReadonlyMap<number, boolean>>()
  const marks = useMarks({
    inQueue: (sendMarks) => {
      lastWrite = lastWrite.then(sendMarks, sendMarks)
      void lastWrite.then(readWhenStale)
    },
    saved: (rollName, ids, viewed, kept) => {
      if (rollName !== name.value) return
      for (const id of ids) {
        const held = confirmed.get(id)
        if (held && held.decision !== 'keep') confirmed.set(id, { ...held, viewed })
      }
      // Another window kept one of them. Its cross is wrong, and the read takes it away.
      if (kept.some((id) => confirmed.get(id)?.decision !== 'keep')) readSoon()
    },
    refused: (rollName, ids) => {
      if (rollName !== name.value) return
      // The roll is approved, or it is not the one on screen any more: the read shows it.
      readSoon()
      draw(ids)
    },
  })

  /** Every shot of the roll, in reading order, whatever the sheet shows. */
  const all = computed<Shot[]>(() => readingOrder(groups.value, notScored.value))
  const byId = computed(() => new Map(all.value.map((shot) => [shot.id, shot])))
  const sections = computed<Section[]>(() => {
    const every = buildSections(groups.value, notScored.value)
    // The filter exists only in the confirm step, on a roll in review: discarded is not marked keep.
    return approval.showing === 'notKept'
      ? onlyShots(every, (shot) => shot.decision !== 'keep')
      : every
  })
  /** The shots the sheet shows, in the order L and H walk them. */
  const order = computed<Shot[]>(() => {
    if (approval.showing === 'notKept') return sections.value.flatMap((section) => section.shots)
    return keptOnly.value ? all.value.filter(isKept) : all.value
  })
  const shows = (id: number | null): boolean => order.value.some((each) => each.id === id)
  const reviewable = computed(() => roll.value?.reviewable ?? false)
  /** The server's count, as far as nothing ended them here. */
  const serverRedoes = computed(() => Math.max(0, (roll.value?.redoable ?? 0) - ended.value))
  /** True when ⇧⌘Z has something to bring back. */
  const canRedo = computed(
    () => reviewable.value && (serverRedoes.value > 0 || nextOf(movedBack.value) !== null),
  )
  /** The shot the keys act on. None while Kept only hides it, or has no photo left to show. */
  const focused = computed<Shot | null>(() =>
    focusedId.value === null || (keptOnly.value && !shows(focusedId.value))
      ? null
      : (byId.value.get(focusedId.value) ?? null),
  )

  /** The header's counts, from the shots on screen, so they follow a decision at once. */
  const counts = computed<Counts>(() => {
    // Past review the decisions no longer say what was kept: the API's counts do (§4.2).
    if (roll.value !== null && !roll.value.reviewable) return roll.value.counts
    const tally: Counts = {
      shots: 0,
      kept: 0,
      not_kept: 0,
      not_viewed: 0,
      deleted: 0,
      videos: 0,
    }
    for (const shot of all.value) {
      tally.shots += 1
      if (shot.decision === 'keep') tally.kept += 1
      else tally.not_kept += 1
      if (shot.decision !== 'keep' && !shot.viewed) tally.not_viewed += 1
      if (isVideo(shot)) tally.videos += 1
    }
    return tally
  })

  /**
   * What the approve line states. The counts are the API's own, from the last read of the roll
   * or the last write's answer. Only while a write is not answered yet, and the API has no
   * count to give, are they counted from the screen. The shots not viewed always are: their marks can
   * still be on their way.
   */
  const figures = computed<ApproveFigures>(() =>
    approveFigures(
      roll.value !== null && unanswered.value === 0
        ? { ...roll.value.counts, not_viewed: counts.value.not_viewed }
        : counts.value,
      roll.value?.retention_days ?? 0,
      reviewable.value
        ? editsOf(all.value, roll.value?.cannot_be_finished ?? [], presetOf.value)
        : null,
    ),
  )

  /** The refused decisions as the screen says them, the newest first. */
  const refusals = computed<Refusal[]>(() =>
    refused.value.map((each) => {
      const names = each.shotIds.map((id) => byId.value.get(id)?.name ?? String(id))
      const one = each.shotIds.length === 1 ? byId.value.get(each.shotIds[0]!) : undefined
      const kind = kindOf(each.what)
      const times = each.what.kind === 'turn' ? each.what.times : 1
      return {
        id: each.id,
        kind,
        shotIds: each.shotIds,
        copy: each.unknown
          ? copy.errors.refusedUnknown(kind, names, times)
          : copy.errors.refusedDecision(kind, names, one?.decision ?? null, each.says, times),
        retryLabel: each.unknown && kind === 'turn' ? null : copy.errors.retryRefused(kind),
      }
    }),
  )

  /**
   * How many changes were not saved and still have their message on screen: the refused
   * decisions, and an undo that failed. Approve roll is off while there is one.
   */
  const blocked = computed(
    () => refused.value.length + (problem.value !== null && reviewable.value ? 1 : 0),
  )

  /** What each shot's tile says beyond its decision. Only shots with something to say are in it. */
  const notes = computed(() => {
    const found = new Map<number, ShotNote>()
    // Oldest first, so the newest refusal of a shot is the one its tile names.
    for (const each of [...refused.value].reverse()) {
      for (const id of each.shotIds) found.set(id, { refused: kindOf(each.what) })
    }
    // What became of a shot's files is the API's to say (`outcome`), never guessed here.
    for (const shot of all.value) {
      if (shot.outcome === 'set_aside') found.set(shot.id, { setAside: true })
      else if (shot.outcome === 'deleted') found.set(shot.id, { deleted: true })
    }
    return found
  })

  const shot = (id: number): Shot | null => byId.value.get(id) ?? null

  /** A refusal names the stars when it was a rating, else its decision. */
  const kindOf = (what: Refused): RefusedKind =>
    what.kind !== 'decision' ? what.kind : what.rating !== undefined ? 'stars' : what.decision

  /** A shot's stars as the screen holds them: none unless it is marked keep. */
  const ratingOf = (each: Shot): number | null =>
    each.decision === 'keep' ? (each.rating ?? null) : null

  function show(text: string, offers: boolean | 'redo'): number {
    toastId += 1
    toast.value = { id: toastId, text, undo: offers === true }
    if (offers === 'redo') toast.value.redo = true
    return toastId
  }

  /**
   * How many actions the server can take back and bring back now. `action` is null when it had
   * nothing to change. With a new one nothing that was undone before it comes back.
   */
  function takeSteps(
    now: { undoable: number; redoable?: number; action?: string | null },
    isNew: boolean,
  ): void {
    if (roll.value === null) return
    roll.value.undoable = now.undoable
    // A server from before redo sends none.
    roll.value.redoable = now.redoable ?? 0
    if (isNew && now.action != null) {
      needless = false
      movedBack.value = []
      // Another window can have undone the actions before one of these.
      movedOn.value = movedOn.value.filter(({ after }) => after < now.undoable)
    }
    ended.value = Math.min(ended.value, roll.value.redoable)
  }

  /** A toast from outside the sheet: what became of an edit. `act` is what its Undo does. */
  function say(text: string, undo: boolean, act?: () => void): void {
    show(text, undo)
    if (act !== undefined && toast.value !== null) toast.value.act = act
  }

  /** The Edit view saved a photo's edit: its tile and the undo know it without a new read. */
  function takeEdit(
    id: number,
    edited: boolean,
    answer: {
      roll: string
      action: string | null
      undoable: number
      redoable?: number
      edited_pictures?: EditedPictures | null
      edit?: { document: Pick<EditDocument, 'turn'> }
    },
  ): void {
    if (answer.edited_pictures && answer.edit) knowTurn(answer.edited_pictures, answer.edit)
    if (answer.roll !== name.value) return
    takeSteps(answer, true)
    if (answer.action === null) needless = true
    // A save in the Edit view does not go through the queue.
    withdrawRetry()
    drawEdit(id, edited, answer.edited_pictures)
  }
  /**
   * A shot read by itself is newer than the roll. Its RAW file can have got ready while Edit was
   * open, and then its photo can be shown with its edit after all.
   */
  function takePictures(read: Pick<ShotFull, 'id' | 'edited' | 'edited_pictures'>): void {
    // It can have a turn that is on its way, which would then be drawn twice.
    if (editing(read.id)) return
    const drawn = byId.value.get(read.id)
    if (drawn?.edited && read.edited) drawn.edited_pictures = read.edited_pictures ?? null
  }
  function drawEdit(id: number, edited: boolean, pictures?: EditedPictures | null): void {
    const drawn = byId.value.get(id)
    if (drawn !== undefined) {
      drawn.edited = edited
      drawn.edited_pictures = pictures ?? null
    }
    editsChanged.value += 1
  }

  /** True while a turn or an exposure of the shot has no answer yet. */
  const editing = (id: number): boolean => waiting.some((write) => write.edits === id)
  /** Settles once what R and A changed on the shot is with the server, for who opens its edit. */
  const editSettled = (id: number): Promise<void> | null => (editing(id) ? lastWrite : null)

  function knowTurn(
    pictures: EditedPictures,
    edit: { document: Pick<EditDocument, 'turn'> },
  ): void {
    turnOf.set(pictures.thumb_url, edit.document.turn)
    turnOf.set(pictures.preview_url, edit.document.turn)
  }
  /** How a picture of the shot has to be turned. */
  function turnsOf({ id, edited_pictures }: Pick<Shot, 'id' | 'edited_pictures'>): PhotoTurns {
    const { drawn, waiting: left } = turns.get(id) ?? { drawn: 0, waiting: 0 }
    // Without an edit, or with a problem, it is the photo as it was taken.
    const plain = !edited_pictures || edited_pictures.problem !== null
    const picture = plain ? 0 : (turnOf.get(edited_pictures.preview_url) ?? null)
    return { drawn, waiting: left, picture }
  }

  /**
   * What the server said of the pictures that wait for a RAW file (`quickPictures.ts`). `asked` is the
   * address that each shot had as the question was sent: a shot whose edit changed since keeps its own.
   */
  function takeEditedPictures(
    asked: ReadonlyMap<number, string>,
    now: Readonly<Record<string, EditedPictures | null>>,
  ): void {
    for (const [id, address] of asked) {
      const drawn = byId.value.get(id)
      const pictures = now[id]
      if (drawn?.edited_pictures?.preview_url !== address || pictures === undefined) continue
      if (editing(id)) continue
      // The edit was taken off elsewhere.
      if (pictures === null) {
        drawEdit(id, false, null)
        continue
      }
      if (pictures.preview_url === address) continue
      // The same edit, so it has the same turn.
      const turn = turnOf.get(address)
      if (turn !== undefined) knowTurn(pictures, { document: { turn } })
      drawn.edited_pictures = pictures
    }
  }

  /** Clears the toast. With an id, only if that toast is still the one showing. */
  function dismissToast(id?: number): void {
    if (id === undefined || toast.value?.id === id) toast.value = null
  }

  /**
   * Takes shots out of the refusals of one kind: a decision that is saved settles no turn. With
   * `upTo`, a refusal that is newer stays. One left with no shot goes.
   */
  function resolveRefusals(
    ids: readonly number[],
    kind: Refused['kind'] = 'decision',
    upTo = Infinity,
  ): void {
    if (refused.value.length === 0) return
    refused.value = refused.value
      .map((each) =>
        each.what.kind !== kind || each.id > upTo
          ? each
          : { ...each, shotIds: each.shotIds.filter((id) => !ids.includes(id)) },
      )
      .filter((each) => each.shotIds.length > 0)
  }
  function refuse(what: Refused, shotIds: readonly number[], error: ApiError): void {
    refusalId += 1
    refused.value.unshift({
      id: refusalId,
      what,
      shotIds: [...shotIds],
      unknown: isTimeout(error),
      says: serverSays(error),
    })
  }

  /**
   * Only the server knows whether an edit can become a finished photo, and it says so of the shots
   * marked keep. So when an edited shot is kept, or a kept shot's edit is another one, the roll is
   * read again once no write waits.
   */
  function readForEdits(ids: readonly number[], editChanged = false): void {
    const matters = ids.some((id) => {
      const each = byId.value.get(id)
      return each?.decision === 'keep' && (editChanged || each.edited === true)
    })
    if (matters) stale = true
  }

  /** True while a write of the roll on screen has not been answered. */
  const writing = (): boolean => waiting.some((write) => write.roll === name.value)

  /**
   * Draws shots as they stand: the waiting decisions and ratings on the shot, in order, over what
   * the server last confirmed. A mark that waits lies between the two. This is the only place where a
   * shot's decision, stars or mark change on screen.
   */
  function draw(ids: Iterable<number>): void {
    for (const id of ids) {
      const drawn = byId.value.get(id)
      if (drawn === undefined) continue
      const held = confirmed.get(id)
      let decision = held?.decision ?? drawn.decision
      let rating = held ? held.rating : ratingOf(drawn)
      let viewed =
        (name.value === null ? undefined : marks.waiting(name.value, id)) ??
        held?.viewed ??
        drawn.viewed
      for (const write of waiting) {
        if (write.roll === name.value && write.sets?.ids.includes(id)) {
          decision = write.sets.decision
          rating = ratingAfter(write.sets, rating)
          viewed = true
        }
      }
      drawn.decision = decision
      drawn.rating = rating
      drawn.viewed = decision === 'keep' || viewed
    }
  }

  /**
   * The reviewer moves on from a shot: one that is not kept is rejected from then on. Answers whether
   * that is new. Nothing is marked on a roll past review or from Approve roll's first press on.
   */
  function leave(id: number | null): boolean {
    const left = byId.value.get(id ?? -1)
    if (left === undefined || name.value === null) return false
    if (!reviewable.value || approval.step !== 'idle') return false
    if (left.decision === 'keep' || left.viewed) return false
    mark(left.id, true)
    return true
  }
  function mark(id: number, viewed: boolean): void {
    if (name.value === null) return
    marks.set(name.value, id, viewed)
    draw([id])
  }

  /**
   * Shows a roll as the server answered it, with the marks and the decisions still waiting drawn over
   * it. `asked` is when it was asked for: a mark that was saved since is newer than the answer.
   */
  function take(detail: RollDetail, asked = marks.now()): void {
    roll.value = detail.roll
    ended.value = Math.min(ended.value, detail.roll.redoable ?? 0)
    groups.value = detail.groups
    notScored.value = detail.not_scored
    confirmed.clear()
    for (const each of all.value) {
      // A server from before ratings sends none: the shot has no stars.
      each.rating = each.rating ?? null
      const viewed = marks.savedSince(detail.roll.name, each.id, asked) ?? each.viewed ?? false
      confirmed.set(each.id, { decision: each.decision, rating: each.rating, viewed })
    }
    // Past review the approval decided, and no mark waits any more.
    if (detail.roll.reviewable) draw(all.value.map((each) => each.id))
    else marks.forget(detail.roll.name, [...byId.value.keys()])
    if (!detail.roll.reviewable) {
      // Nothing can be retried on a roll past review, and nothing is waiting to be confirmed.
      refused.value = []
      leaveConfirm()
    }
    if (keptOnly.value) focusShown()
    else if (!shows(focusedId.value)) focusedId.value = order.value[0]?.id ?? null
    void namePresets(detail.roll.cannot_be_finished ?? [])
  }

  /**
   * The roll says which photo can't be finished, and not the name of its preset, which only the shot
   * itself has. The approve line names it when it is about one photo alone, so no more are asked for.
   * Without an answer the line says the same with no name.
   */
  async function namePresets(listed: readonly CannotBeFinished[]): Promise<void> {
    const rollName = name.value
    for (const kind of ['preset_gone', 'preset_damaged'] as const) {
      const [only, another] = listed.filter((each) => each.kind === kind)
      if (only === undefined || another !== undefined) continue
      try {
        const found = await api.getShot(only.shot_id)
        if (name.value !== rollName) return
        const preset = found.edit?.document.preset ?? null
        presetOf.value = new Map(presetOf.value).set(only.shot_id, preset)
      } catch {
        // The line has words without it.
      }
    }
  }

  /**
   * Takes what the server says of the finished photos while they are made, and of the upload beside
   * them (`useFinishedPhotos`). No shot changes by it, and neither do focus and scroll. The result
   * is read out once, as the approval ends: from here on it changes in silence.
   */
  function takeProgress(now: Partial<RollSummary>): void {
    if (roll.value === null) return
    approval.justApproved = false
    roll.value = { ...roll.value, ...now }
  }

  /** A retry of an undo would now take back a newer action, and not what it was meant for. */
  function withdrawRetry(): void {
    if (problem.value?.retry) problem.value = { ...problem.value, retryLabel: null, retry: null }
  }

  /** A write that draws nothing. */
  const writeOf = (rollName: string): Write => ({
    roll: rollName,
    sets: null,
    clean: true,
    made: 0,
  })

  /**
   * Sends a write once every write made before it has been answered. `send` is told whether
   * all of those worked and which write it is, and answers whether this one did. When the last write has been
   * answered and the screen may differ from the server, the roll is read again. As the page goes, a
   * decision no longer waits for its turn (`sendAllNow`).
   */
  function inTurn(
    write: Write,
    send: (clean: boolean, made: number) => Promise<Outcome>,
  ): Promise<void> {
    waiting.push(write)
    unanswered.value = waiting.length
    writesMade += 1
    write.made = writesMade
    withdrawRetry()
    if (write.sets) draw(write.sets.ids)

    const run = async (): Promise<void> => {
      let worked: Outcome = false
      // Their answers can come in any order now, and the last one need not be the newest.
      if (waiting[0] !== write) stale = true
      try {
        worked = await send(write.clean, write.made)
      } finally {
        waiting = waiting.filter((each) => each !== write)
        const next = waiting.find((each) => each.roll === write.roll)
        if (next !== undefined) next.afterNothing = worked === 'nothing'
        if (!worked) {
          lastFailed = Math.max(lastFailed, write.made)
          for (const later of waiting) if (later.roll === write.roll) later.clean = false
        }
        // Its shots now show the next waiting decision, or what the server confirmed.
        if (write.sets) draw(write.sets.ids)
        unanswered.value = waiting.length
      }
    }
    const before = lastWrite
    if (write.sets === null) {
      lastWrite = before.then(run, run)
      return lastWrite.then(readWhenStale)
    }
    const goes = new Promise<void>((resolve) => (write.goNow = resolve))
    const turn = Promise.race([before, goes]).then(run, run)
    // What comes after it waits for all of them, in whatever order they are answered.
    lastWrite = Promise.allSettled([before, turn]).then(() => undefined)
    return turn.then(readWhenStale)
  }
  const readWhenStale = (): Promise<void> | void =>
    stale && status.value === 'ready' && !writing() ? refresh() : undefined
  /** Reads the roll once the writes so far are answered: the server holds something else. */
  function readSoon(): void {
    stale = true
    void lastWrite.then(readWhenStale)
  }

  /**
   * The page goes: it closes, or another one takes its place. It would never send what still waits for
   * an answer, so the marks and the decisions that may pass go out at once. The server can then get
   * them in any order, and undo takes back its newest action. So this is not for a page that is only
   * hidden, where ⌘Z has to take back the last press. Should the browser bring the page back, the
   * presses that only moved on have lost their place among the server's actions.
   */
  function sendAllNow(): void {
    marks.sendNow()
    const passing = waiting.slice(1).filter((write) => write.goNow && mayPass(write))
    if (passing.length === 0) return
    placeless = writesMade
    movedOn.value = []
    movedBack.value = []
    for (const write of passing) write.goNow?.()
  }

  /**
   * Whether a write may go out ahead of those of its roll that wait before it: a decision or stars,
   * past other shots' changes. An undo, a redo or an approval before it holds it back, for each acts
   * on what came before it, and so does a write of its own shot.
   */
  function mayPass(write: Write): boolean {
    const { sets } = write
    if (sets === null) return false
    return waiting
      .slice(0, waiting.indexOf(write))
      .every(
        (ahead) =>
          ahead.roll !== write.roll ||
          ahead.onlyMoves === true ||
          (ahead.edits !== undefined && !sets.ids.includes(ahead.edits)) ||
          (ahead.sets !== null && !ahead.sets.ids.some((id) => sets.ids.includes(id))),
      )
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
      const moment = marks.now()
      let detail: RollDetail
      try {
        detail = await api.getRoll(rollName)
      } catch (failure) {
        if (name.value !== rollName) return null
        stale = true
        return asApiError(failure)
      }
      if (name.value !== rollName) return null
      if (writesMade === asked) take(detail, moment)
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
    // A roll that failed to load and is tried again keeps the presses that moved on.
    if (name.value !== rollName) {
      movedOn.value = []
      movedBack.value = []
      ended.value = 0
      needless = false
    }
    name.value = rollName
    let failure: ApiError | null = null
    if (sameRoll) {
      // Back from a shot's detail view. A write still waiting keeps its place on screen.
      failure = await reread()
    } else {
      status.value = 'loading'
      large.value = false
      keptOnly.value = false
      roll.value = null
      groups.value = []
      notScored.value = []
      confirmed.clear()
      presetOf.value = new Map()
      toast.value = null
      problem.value = null
      refused.value = []
      saidReadOnly = false
      leaveConfirm()
      approval.failed = null
      approval.justApproved = false
      // A write of this roll can still be waiting: the roll failed to load and is tried again.
      stale = writing()
      const moment = marks.now()
      try {
        const detail = await api.getRoll(rollName)
        if (name.value !== rollName) return // another roll was opened meanwhile
        take(detail, moment)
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
    if (focus !== undefined) reveal(focus)
    // What an earlier try left: a session that ended, a server that was away.
    marks.schedule()
  }

  /** Puts focus on a shot that shows. It marks nothing: the reviewer did not move there. */
  function focus(id: number): void {
    if (shows(id)) focusedId.value = id
  }
  /** The same for a shot that was asked for by name. Kept only gives way when it hides that one. */
  function reveal(id: number): void {
    if (keptOnly.value && !shows(id) && byId.value.has(id)) keptOnly.value = false
    focus(id)
  }

  /**
   * Moves focus as the reviewer asked, which rejects the shot that is left unless it is kept. With
   * `held` a key that is held down moved it: nobody saw the shot it flies past, so it gets no mark.
   */
  function goTo(id: number | null, held = false): void {
    if (id === null || id === focusedId.value || !shows(id)) return
    if (!held && shows(focusedId.value)) leave(focusedId.value)
    focusedId.value = id
  }
  const beside = (id: number | null, delta: 1 | -1): number | null =>
    step(
      order.value.map((each) => each.id),
      id,
      delta,
    )
  /**
   * L and H (→ and ←): the next or the previous shot, across groups. L on the last shot stays there
   * and leaves it all the same: the reviewer has gone through the roll (brand design call 200).
   */
  function move(delta: 1 | -1, held = false): void {
    const next = beside(focusedId.value, delta)
    if (delta === 1 && next === focusedId.value && !held) leave(next)
    else goTo(next, held)
  }
  /** Where a key that decides on this shot moves on to. */
  const nextAfter = (id: number): number => beside(id, 1) ?? id
  /**
   * Moves on from a shot that has its decision. It is asked for before the decision is drawn, for one
   * that X takes out of Kept only has no next shot any more. After the last one comes the one before.
   */
  function afterDecision(id: number): () => void {
    const next = nextAfter(id)
    const previous = beside(id, -1)
    return () => {
      focusedId.value = shows(next) || previous === null ? next : previous
      // Nothing is left to show.
      if (keptOnly.value && order.value.length === 0) large.value = false
    }
  }

  /** Kept only came on, or its shots changed: focus goes to the kept shot before, else to the first. */
  function focusShown(): void {
    if (shows(focusedId.value)) return
    const at = all.value.findIndex((each) => each.id === focusedId.value)
    const before = all.value.slice(0, at + 1).filter((each) => shows(each.id))
    focusedId.value = (before.at(-1) ?? order.value[0])?.id ?? focusedId.value
  }
  // A keep that was not saved, or another window, can take the shot in focus out of Kept only.
  watch(order, () => {
    if (!keptOnly.value) return
    focusShown()
    // Nothing is left to show, and the keys of the sheet wait for the large view to close.
    if (order.value.length === 0) large.value = false
  })
  /** F: the kept shots alone, and all of them again. Off for use in the confirm step. */
  function toggleKeptOnly(): void {
    if (status.value !== 'ready' || approval.step !== 'idle') return
    keptOnly.value = !keptOnly.value
    if (keptOnly.value) focusShown()
  }

  /** P, U and ⌘Z on a roll past review do nothing, and say why the first time. */
  function sayReadOnly(): void {
    if (saidReadOnly) return
    saidReadOnly = true
    show(copy.toast.readOnly, false)
  }

  /**
   * Keep, or clear a keep: the focused shot, or the shots named. The screen changes at once. If the
   * server refuses or does not answer, the shots show what the server last confirmed and an
   * error says why. Clearing a keep takes the shot's stars with it.
   */
  async function decide(decision: Decision, ids?: readonly number[]): Promise<void> {
    if (!canDecide()) return
    const wanted = ids ?? (focusedId.value === null ? [] : [focusedId.value])
    const targets = wanted
      .map((id) => byId.value.get(id))
      .filter((each): each is Shot => each !== undefined && each.decision !== decision)
    if (targets.length === 0) return
    const text = copy.toast.decided(
      decision,
      targets.map((each) => each.name),
      targets.length === 1 ? ratingOf(targets[0]!) : null,
    )
    await send({ ids: targets.map((each) => each.id), decision }, text)
  }

  /** True when the shot has these stars already: 0 on one without, or its own again. */
  function ratesNothing(target: Shot, stars: number): boolean {
    const before = ratingOf(target)
    return stars === 0 ? before === null : before === stars
  }

  /**
   * 1 to 5, and 0 for none: the stars of one shot, which keep it too (mockup 261216-star-ratings).
   * The rating a shot already has changes nothing, and so does 0 on a shot with no stars: no
   * request and no toast. A rating that is not 1 to 5 is no rating.
   */
  async function rate(stars: number, id?: number): Promise<void> {
    if (!canDecide()) return
    const target = byId.value.get(id ?? focusedId.value ?? -1)
    if (target === undefined || !Number.isInteger(stars) || stars < 0 || stars > 5) return
    if (ratesNothing(target, stars)) return
    const rating = stars === 0 ? null : stars
    const wasKept = target.decision === 'keep'
    const before = ratingOf(target)
    const text = copy.toast.rated(target.name, wasKept, before, rating)
    await send({ ids: [target.id], decision: 'keep', rating }, text)
  }

  /**
   * True when the roll on screen takes a decision now. When it does not, the toast says why: a
   * roll past review, or Approve roll between its presses. An approval on its way says nothing.
   */
  function canDecide(): boolean {
    if (name.value === null || roll.value === null) return false
    if (!reviewable.value) {
      sayReadOnly()
      return false
    }
    // The approval was confirmed with the decisions as they were.
    if (approval.step === 'approving') return false
    // The confirm line was read with the decisions as they are.
    if (approval.step !== 'idle') {
      sayConfirming()
      return false
    }
    return true
  }

  /**
   * Sends a decision or a rating in its turn, with its toast. When the server saves it, its shots
   * hold it; when it refuses or does not answer, they show what the server last confirmed and a
   * message says what wasn't saved.
   */
  async function send(sets: Sets, text: string): Promise<void> {
    const rollName = name.value
    if (rollName === null) return
    const targetIds = sets.ids
    const shown = show(text, true)
    // Of the moment of the press: the page may hide while this waits for the writes before it.
    const hiding = marks.hiding()

    await inTurn({ ...writeOf(rollName), sets }, async (_clean, made) => {
      try {
        const missed = await sendMarksFirst(rollName, targetIds, hiding)
        const result =
          sets.rating !== undefined
            ? await api.setDecision(rollName, targetIds, sets.decision, { rating: sets.rating })
            : await api.setDecision(rollName, targetIds, sets.decision)
        if (name.value !== rollName) return true
        for (const id of targetIds) {
          const change = result.changed?.find((each) => each.shot_id === id)
          const before = confirmed.get(id)?.rating ?? null
          confirmed.set(id, {
            viewed: true,
            decision: sets.decision,
            // The server's own figure when it gives one; else what the write set.
            rating: change?.to_rating !== undefined ? change.to_rating : ratingAfter(sets, before),
          })
        }
        marks.forget(rollName, targetIds)
        if (result.action !== null && missed.size > 0) unsaid.set(result.action, missed)
        // Another window had cleared the keep: the server left the shot as it was, marked or not.
        if (sets.decision !== 'keep') {
          for (const id of result.unchanged ?? []) marks.set(rollName, id, true)
        }
        takeSteps(result, true)
        if (roll.value) roll.value.counts = result.counts
        // The shots now hold a decision the reviewer made after any refusal for them.
        resolveRefusals(targetIds)
        readForEdits(targetIds)
        if (result.action !== null) return true
        // Another window had done it already. An undo then goes back to the shot, and leaves the
        // action before alone.
        const [only, another] = targetIds
        if (only !== undefined && another === undefined) {
          recordMove(only, nextAfter(only), made, false)
          return true
        }
        dismissToast(shown)
        needless = true
        return 'nothing'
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
          // The newest refusal of a shot is the one that stands for it.
          resolveRefusals(targetIds)
          const rating = sets.rating !== undefined ? { rating: sets.rating } : {}
          refuse({ kind: 'decision', decision: sets.decision, ...rating }, targetIds, error)
        }
        return false
      }
    })
  }

  /**
   * P and U, and every control that stands for them: decide the focused shot, then move focus to
   * the next shot in order, across groups, as J does (mockup 261213-keyboard-review-flow, 1A). A
   * shot that already has the decision is left alone, with no toast, and focus still moves, which
   * an undo takes back (`moveOn`). On the last shot focus stays. When no decision can be taken (a
   * roll past review, the confirm step, an approval on its way) focus stays where it is and the
   * toast says why.
   */
  function decideAndMove(decision: Decision): void {
    const target = focused.value
    if (target === null || !canDecide()) return
    if (target.decision === decision) return moveOn(target.id)
    const moveAfter = afterDecision(target.id)
    void decide(decision, [target.id])
    moveAfter()
  }

  /**
   * 1 to 5 and 0, and every star that stands for them: rate the focused shot, then move on as P
   * does (mockup 261216-star-ratings, question 4). The rating it already has moves on too.
   */
  function rateAndMove(stars: number): void {
    const target = focused.value
    if (target === null || !canDecide()) return
    if (ratesNothing(target, stars)) return moveOn(target.id)
    const moveAfter = afterDecision(target.id)
    void rate(stars, target.id)
    moveAfter()
  }

  /**
   * A press with nothing to change, which moves on. It waits for the writes ahead of it, for its place
   * is among the actions that they turn out to be.
   */
  function moveOn(from: number): void {
    const rollName = name.value
    if (rollName === null) return
    // X on a shot that is not kept: the cross is all it changes.
    const marked = leave(from)
    const to = nextAfter(from)
    focusedId.value = to
    // What a toast on screen offers to take back is no longer the last thing done.
    dismissToast()
    quietPresses.value += 1
    void inTurn({ ...writeOf(rollName), onlyMoves: true }, async (_clean, made) => {
      if (name.value === rollName && made > placeless) recordMove(from, to, made, marked)
      return true
    })
  }
  /** Gives a press that changed nothing its place after the server's actions so far. */
  function recordMove(from: number, to: number, made: number, marked: boolean): void {
    if (roll.value === null) return
    const after = roll.value.undoable
    const before = movedOn.value.filter((each) => each.after <= after)
    movedOn.value = [...before, { from, to, after, made, marked }]
    movedBack.value = []
    ended.value = roll.value.redoable ?? 0
    needless = false
  }
  /** The press that moved on and comes next, or null when an action of the server does. */
  const nextOf = (list: readonly Moved[]): Moved | null =>
    list.filter(({ after }) => after === roll.value?.undoable).at(-1) ?? null

  /** The shot that R or A is for, or null: then a toast says why, where there is something to say. */
  function toEdit(id: number | null): Shot | null {
    const target = byId.value.get(id ?? -1)
    if (target === undefined || !canDecide()) return null
    if (!isVideo(target)) return target
    show(copy.edit.noVideos, false)
    return null
  }
  /** One of the turns pressed on a shot has its answer. One that failed is drawn no more. */
  function turnAnswered(id: number, saved: boolean): void {
    const { drawn, waiting: left } = turns.get(id)!
    turns.set(id, { drawn: saved ? drawn : drawn - 1, waiting: left - 1 })
  }

  /**
   * R: turns the photo a quarter clockwise and saves it. It shows at once, and the shot stays. Every
   * press is a turn of its own, sent in its place in the queue, for the server turns the photo as it
   * is saved then.
   */
  async function turnPhoto(id: number | null = focusedId.value): Promise<void> {
    const target = toEdit(id)
    if (target === null) return
    const { drawn, waiting: left } = turns.get(target.id) ?? { drawn: 0, waiting: 0 }
    turns.set(target.id, { drawn: drawn + 1, waiting: left + 1 })
    const shown = show(copy.edit.toast.turned(target.name), true)
    const refusedBefore = refusalId
    await sendEdit(target, 'turn', shown, async (mine) => {
      let answer: EditResult
      try {
        answer = await api.turnPhoto(target.id)
      } catch (failure) {
        turnAnswered(target.id, false)
        throw failure
      }
      // First the count and then the picture, for a picture that is there already shows at once.
      turnAnswered(target.id, true)
      if (!mine()) return answer
      takeEdit(target.id, isEdited(answer.edit.document), answer)
      resolveRefusals([target.id], 'turn', refusedBefore)
      readForEdits([target.id], true)
      return answer
    })
  }

  /**
   * A: the exposure that the server works out for the photo, saved. Only its answer has the figure,
   * so the toast waits for it, and is not shown over that of a later change: its Undo would take back
   * that one.
   */
  async function autoExposure(id: number | null = focusedId.value): Promise<void> {
    const target = toEdit(id)
    if (target === null) return
    await sendEdit(target, 'exposure', null, async (mine, made) => {
      const answer = await api.setAutoExposure(target.id)
      if (!mine()) return answer
      resolveRefusals([target.id], 'exposure')
      const { toast: T } = copy.edit
      const last = writesMade === made
      if (!answer.changed) {
        const words = answer.held_back ? T.exposedNot : T.exposedAlready
        if (last) show(words(target.name), false)
        return answer
      }
      takeEdit(target.id, isEdited(answer.edit.document), answer)
      readForEdits([target.id], true)
      if (last) show(T.exposed(target.name, stops(answer.exposure)), true)
      return answer
    })
  }

  /** Sends R or A in its turn. One that fails says so until it is dealt with, as a decision does. */
  async function sendEdit(
    target: Shot,
    kind: 'turn' | 'exposure',
    shown: number | null,
    run: (mine: () => boolean, made: number) => Promise<EditResult>,
  ): Promise<void> {
    const rollName = name.value
    if (rollName === null) return
    const mine = (): boolean => name.value === rollName
    const made = writesMade + 1
    await inTurn({ ...writeOf(rollName), edits: target.id }, async () => {
      try {
        const { action } = await run(mine, made)
        if (action !== null) return true
        if (mine()) needless = true
        return 'nothing'
      } catch (failure) {
        if (!mine()) return false
        const error = asApiError(failure)
        stale = true
        if (shown !== null) dismissToast(shown)
        if (error.code === 'roll_not_reviewable') {
          const words = copy.errors.editOnApprovedRoll
          problem.value = { copy: words, retryLabel: null, retry: null }
          return false
        }
        refuseEdit(target.id, kind, error)
        return false
      }
    })
  }
  /** A turn that fails after another one adds to its message, so that Retry makes up for both. */
  function refuseEdit(id: number, kind: 'turn' | 'exposure', error: ApiError): void {
    if (kind === 'exposure') {
      resolveRefusals([id], 'exposure')
      return refuse({ kind }, [id], error)
    }
    const before = refused.value.find(
      ({ what, shotIds, unknown }) =>
        what.kind === 'turn' && shotIds[0] === id && unknown === isTimeout(error),
    )
    if (before !== undefined) dismissRefusal(before.id)
    const times = before?.what.kind === 'turn' ? before.what.times + 1 : 1
    refuse({ kind, times }, [id], error)
  }

  /** E: the large view of the focused shot. */
  function openLarge(): void {
    if (status.value === 'ready' && focused.value !== null) large.value = true
  }

  /** E or Esc in the large view: back to the screen it was opened from. */
  function closeLarge(): void {
    large.value = false
  }

  /**
   * Sends a refused decision again. It goes when the server saves it, and also when nothing is
   * left to change: the server had saved it after all.
   */
  async function retryRefusal(id: number): Promise<void> {
    const refusal = refused.value.find((each) => each.id === id)
    if (refusal === undefined) return
    if (approval.step !== 'idle') return sayConfirming()
    const { what } = refusal
    if (what.kind === 'turn') {
      const [of] = refusal.shotIds
      dismissRefusal(id)
      await Promise.all(Array.from({ length: what.times }, () => turnPhoto(of)))
      return
    }
    if (what.kind === 'exposure') return autoExposure(refusal.shotIds[0])
    const holds = (each: number): boolean => {
      const now = byId.value.get(each)
      if (now?.decision !== what.decision) return false
      return what.rating === undefined || ratingOf(now) === what.rating
    }
    const left = refusal.shotIds.filter((each) => !holds(each))
    if (left.length === 0) return dismissRefusal(id)
    if (what.rating !== undefined) await rate(what.rating ?? 0, left[0])
    else await decide(what.decision, left)
    // A shot that got the decision some other way meanwhile has nothing left to retry.
    if (left.length < refusal.shotIds.length) {
      resolveRefusals(refusal.shotIds.filter((each) => !left.includes(each)))
    }
  }

  /** Takes a refused decision's message away. Its shots stand as the server has them. */
  function dismissRefusal(id: number): void {
    refused.value = refused.value.filter((each) => each.id !== id)
  }

  /** Puts focus on the first shot of a refused decision. */
  function showRefusal(id: number): void {
    const first = refused.value.find((each) => each.id === id)?.shotIds[0]
    if (first === undefined) return
    if (!shows(first)) approval.showing = 'all'
    reveal(first)
  }

  /** Takes away the message of an undo that failed, or of a decision on an approved roll. */
  function dismissProblem(): void {
    problem.value = null
  }

  /** ⌘Z: takes back the last action, whatever it was, and focuses its shot. */
  async function undo(): Promise<void> {
    const act = toast.value?.act
    if (act !== undefined) {
      dismissToast()
      return act()
    }
    await stepInTurn('undo')
  }
  /** ⇧⌘Z: brings back what the last undo took back, and moves on where its key did. */
  async function redo(): Promise<void> {
    await stepInTurn('redo')
  }

  async function stepInTurn(way: 'undo' | 'redo'): Promise<void> {
    const rollName = name.value
    if (rollName === null || roll.value === null) return
    if (!reviewable.value) return sayReadOnly()
    if (approval.step === 'approving') return
    if (approval.step !== 'idle') return sayConfirming()

    const undoing = way === 'undo'
    const words = undoing ? copy.toast.noUndo : copy.toast.noRedo
    const write = writeOf(rollName)
    await inTurn(write, async (clean) => {
      if (name.value !== rollName || roll.value === null) return false
      const moved = nextOf(undoing ? movedOn.value : movedBack.value)
      // A press that moved on after the failed change is the last action all the same.
      if (!clean && !(undoing && moved !== null && moved.made > lastFailed)) {
        // It was pressed to follow a change that was never saved. Sending it would take back, or
        // bring back, another action.
        show(words.dropped, false)
        return false
      }
      if (write.afterNothing || (undoing && needless)) {
        // The same for a change that turned out to be none, which has no action to take back.
        needless = false
        show(words.needless, false)
        return 'nothing'
      }
      if (moved !== null) {
        stepMoved(moved, undoing)
        return true
      }
      if (undoing ? roll.value.undoable === 0 : serverRedoes.value === 0) {
        show(words.nothing, false)
        return true
      }
      try {
        await marks.send(rollName)
        const result = undoing ? await api.undo(rollName) : await api.redo(rollName)
        if (name.value === rollName) takeStep(result, undoing)
        return true
      } catch (failure) {
        if (name.value !== rollName) return false
        const error = asApiError(failure)
        if (error.code === 'nothing_to_undo' || error.code === 'nothing_to_redo') {
          // Another window was there first.
          stale = true
          if (roll.value) roll.value[undoing ? 'undoable' : 'redoable'] = 0
          show(words.nothing, false)
          return true
        }
        stale = true
        if (error.code === 'roll_not_reviewable') {
          sayReadOnly()
        } else if (isTimeout(error)) {
          dismissToast()
          // No retry: if the server did it, a second one would go one action further.
          const unknown = undoing ? copy.errors.undoUnknown : copy.errors.redoUnknown
          problem.value = { copy: unknown, retryLabel: null, retry: null }
        } else {
          dismissToast()
          const retries = writesMade === write.made
          problem.value = {
            copy: (undoing ? copy.errors.undo : copy.errors.redo)(serverSays(error)),
            // Not once something was pressed after it (`inTurn`).
            retryLabel: retries ? (undoing ? copy.errors.retryUndo : copy.errors.retryRedo) : null,
            retry: retries ? () => stepInTurn(way) : null,
          }
        }
        return false
      }
    })
  }

  /** A press that only moved on is gone back over, or gone over again. */
  function stepMoved(moved: Moved, undoing: boolean): void {
    needless = false
    const whose = byId.value.get(moved.from)
    const [from, to] = undoing ? [movedOn, movedBack] : [movedBack, movedOn]
    from.value = from.value.filter((each) => each !== moved)
    to.value = [...to.value, moved]
    problem.value = null
    // Kept only gives way when it hides that shot: the toast names it.
    reveal(undoing ? moved.from : moved.to)
    if (whose === undefined) return
    if (moved.marked && whose.decision !== 'keep') mark(whose.id, !undoing)
    if (undoing) show(copy.toast.backTo(whose.name, stateIs(whose), ratingOf(whose)), 'redo')
    else show(copy.toast.movedOn(whose.name), true)
  }

  /** The roll as an undo or a redo left it, with the words and the focus that go with it. */
  function takeStep(result: UndoResult, undoing: boolean): void {
    needless = false
    const { restored } = result
    const ids = restored.map((change) => change.shot_id)
    const [only, another] = ids
    // Where the redo of one decision moves on to, as its key did.
    const moveAfter =
      !undoing && only !== undefined && another === undefined ? afterDecision(only) : null
    // The undo has the last word on a mark, but for one that the server never got.
    marks.forget(result.roll, ids)
    const missed = undoing ? unsaid.get(result.action) : undefined
    for (const change of restored) {
      const id = change.shot_id
      const viewed = change.to_viewed
      confirmed.set(id, {
        decision: change.to,
        rating: change.to === 'keep' ? (change.to_rating ?? null) : null,
        viewed: viewed || change.to === 'keep',
      })
      const was = missed?.get(id)
      if (was !== undefined && was !== viewed && change.to !== 'keep')
        marks.set(result.roll, id, was)
    }
    draw(ids)
    takeSteps(result, false)
    if (roll.value) roll.value.counts = result.counts
    problem.value = null
    readForEdits(ids)
    const offers = undoing ? 'redo' : true
    if (result.edit) {
      const { shot_id, edited, edited_pictures } = result.edit
      drawEdit(shot_id, edited, edited_pictures)
      readForEdits([shot_id], true)
      const whose = byId.value.get(shot_id)
      if (whose === undefined) return
      const { undone, redone } = copy.edit.toast
      show((undoing ? undone : redone)(whose.name, edited), offers)
      reveal(whose.id)
      return
    }
    const [first] = restored
    if (first === undefined) return
    const one = restored.length === 1 ? byId.value.get(first.shot_id) : undefined
    const states = new Set(ids.flatMap((id) => (shot(id) ? [stateIs(shot(id)!)] : [])))
    const [state] = states
    if (state === undefined) return
    const same = states.size === 1 ? state : null
    const { undoneOne, undoneMany } = copy.toast
    show(
      one
        ? undoneOne(one.name, state, first.to_rating ?? null, !undoing)
        : undoneMany(restored.length, same, !undoing),
      offers,
    )
    // The keys that decide on one shot move on from it, and "Keep suggested photos" stays where it was.
    if (undoing) {
      focus(first.shot_id)
      // An undone keep has left Kept only.
      if (keptOnly.value) focusShown()
    } else moveAfter?.()
  }

  /**
   * Sends the marks that wait, but holds nothing back once the page hides. Answers those of the
   * shots that are not known to be saved.
   */
  async function sendMarksFirst(
    rollName: string,
    ids: readonly number[],
    hiding: Promise<void>,
  ): Promise<ReadonlyMap<number, boolean>> {
    await Promise.race([marks.send(rollName), hiding])
    return new Map(
      ids.flatMap((id) => {
        const viewed = marks.waiting(rollName, id)
        return viewed === undefined ? [] : [[id, viewed] as const]
      }),
    )
  }

  /** P, U or ⌘Z between the two presses of Approve roll: nothing changes, and a toast says why. */
  function sayConfirming(): void {
    show(copy.toast.confirming, false)
  }

  /** Ends the confirm step, whichever way it ended. The sheet shows every shot again. */
  function leaveConfirm(): void {
    approval.step = 'idle'
    approval.showing = 'all'
    noted = null
  }

  /**
   * The first press of Approve roll. Nothing is sent: the second step asks once more. It is not
   * taken while a change that wasn't saved still has its message on screen: the roll would be
   * approved with a decision the reviewer did not mean.
   */
  function beginApprove(): void {
    if (!reviewable.value || approval.step !== 'idle') return
    if (blocked.value > 0) {
      show(copy.approve.blocked(blocked.value), false)
      return
    }
    approval.failed = null
    noted = { ...figures.value }
    // Its own filter is "Show discarded".
    keptOnly.value = false
    approval.step = 'confirming'
  }

  function cancelApprove(): void {
    if (approval.step === 'confirming' || approval.step === 'confirmingNothing') leaveConfirm()
  }

  /** "Show discarded" and "Show all shots": the confirm step's look at what will be deleted. */
  function toggleNotKept(): void {
    if (approval.step !== 'confirming' && approval.step !== 'confirmingNothing') return
    approval.showing = approval.showing === 'all' ? 'notKept' : 'all'
    if (!order.value.some((each) => each.id === focusedId.value)) {
      focusedId.value = order.value[0]?.id ?? null
    }
  }

  // Between the two presses the confirm line must stay as it was read. No decision and no undo
  // is taken then, so a change of the figures came from elsewhere: a decision made before the
  // first press was refused, or a read showed another window's change. A change that was not
  // saved (a refusal, a failed undo) ends it too, whatever the figures. The step closes and a
  // message says why.
  watch(
    () => [figures.value, blocked.value] as const,
    ([now, unsaved]) => {
      if (approval.step !== 'confirming' && approval.step !== 'confirmingNothing') return
      const same = noted !== null && sameFigures(now, noted) && unsaved === 0
      if (same && editsAsRead(noted!, now)) return
      leaveConfirm()
      approval.failed = same ? copy.errors.approvalEditsCancelled : copy.errors.approvalCancelled
    },
    { flush: 'sync' },
  )

  /** True when the server answered an approval with `no_shot_kept`: ask the reviewer once more. */
  let askNothing = false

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
   * The approval's turn. Approving cannot be undone, and every shot that is not marked keep is
   * deleted after it, so it is sent only when every write before it worked and the server holds
   * the decisions the reviewer confirmed. Answers whether the roll is approved.
   */
  async function approveInTurn(
    rollName: string,
    confirmedFigures: ApproveFigures,
    clean: boolean,
    keepNothing: boolean,
  ): Promise<boolean> {
    if (name.value !== rollName) return false
    if (!clean) {
      approval.failed = copy.errors.approvalDropped
      return false
    }
    await marks.send(rollName)
    const detail = await readInTurn(rollName)
    if (name.value !== rollName) return false
    if (detail instanceof Error) {
      approval.failed = copy.errors.approval(serverSays(detail))
      return false
    }
    const serverShots = readingOrder(detail.groups, detail.not_scored)
    const asConfirmed =
      sameFigures(
        confirmedFigures,
        approveFigures(detail.roll.counts, detail.roll.retention_days),
      ) &&
      serverShots.length === all.value.length &&
      serverShots.every((each) => byId.value.get(each.id)?.decision === each.decision)
    take(detail)
    if (!detail.roll.reviewable) return true // approved from another window: the screen says so
    if (!asConfirmed) {
      approval.failed = copy.errors.approvalChanged
      return false
    }
    // The decisions are the ones that were confirmed, and so are the photos that go without edits.
    const nowFigures = approveFigures(
      detail.roll.counts,
      detail.roll.retention_days,
      editsOf(serverShots, detail.roll.cannot_be_finished ?? [], presetOf.value),
    )
    if (!editsAsRead(confirmedFigures, nowFigures)) {
      approval.failed = copy.errors.approvalEditsChanged
      return false
    }
    try {
      const result = keepNothing
        ? await api.approve(rollName, { keepNothing: true })
        : await api.approve(rollName)
      if (name.value !== rollName) return true
      roll.value = { ...result.roll, undoable: 0, redoable: 0 }
      // The decisions were read a moment ago and are what the server approved: a shot marked
      // keep is kept, and every other shot is not (the app never asks to keep everything).
      // The next read of the roll brings the server's own answer.
      for (const shot of all.value) shot.outcome = shot.decision === 'keep' ? 'kept' : 'not_kept'
      approval.justApproved = true
      refused.value = []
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
      if (error.code === 'no_shot_kept' && !keepNothing) {
        // Nothing was approved. The server asks for an explicit confirmation that nothing of
        // the roll is kept, so the app asks the reviewer once more (docs/api.md §4.9).
        askNothing = true
        return true
      }
      if (error.code === 'shots_kept' && roll.value !== null) {
        // The confirmation went stale: a shot is marked keep now. The roll was read again.
        approval.failed = copy.errors.approvalShotsKept(roll.value.counts)
        return false
      }
      approval.failed = isTimeout(error)
        ? copy.errors.approvalUnknown
        : copy.errors.approval(serverSays(error))
      return false
    }
  }

  /** The second press. Approving cannot be undone, so it never runs without the first. */
  async function confirmApprove(): Promise<void> {
    const rollName = name.value
    if (rollName === null || !reviewable.value) return
    if (approval.step !== 'confirming' && approval.step !== 'confirmingNothing') return
    // The press at the second confirmation says that nothing of the roll is kept.
    const keepNothing = approval.step === 'confirmingNothing'
    // What the confirm line said when it was pressed.
    const confirmedFigures = { ...figures.value }
    approval.step = 'approving'
    approval.showing = 'all'
    askNothing = false

    await inTurn(writeOf(rollName), async (clean) => {
      try {
        return await approveInTurn(rollName, confirmedFigures, clean, keepNothing)
      } finally {
        if (name.value === rollName) {
          if (askNothing && reviewable.value && blocked.value === 0) {
            noted = { ...figures.value }
            approval.step = 'confirmingNothing'
          } else {
            leaveConfirm()
          }
        }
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
    large,
    toast,
    editsChanged,
    turnsOf,
    editing,
    editSettled,
    turnPhoto,
    autoExposure,
    takePictures,
    takeEditedPictures,
    say,
    takeEdit,
    takeProgress,
    problem,
    refusals,
    blocked,
    sayReadOnly,
    notes,
    approval,
    sections,
    order,
    all,
    counts,
    figures,
    reviewable,
    keptShots,
    focused,
    shot,
    load,
    refresh,
    focus,
    reveal,
    goTo,
    move,
    keptOnly,
    toggleKeptOnly,
    sendMarksNow: marks.sendNow,
    sendAllNow,
    decide,
    decideAndMove,
    rate,
    rateAndMove,
    openLarge,
    closeLarge,
    undo,
    redo,
    canRedo,
    quietPresses,
    retryRefusal,
    dismissRefusal,
    showRefusal,
    dismissProblem,
    beginApprove,
    cancelApprove,
    toggleNotKept,
    confirmApprove,
    dismissToast,
  }
})
