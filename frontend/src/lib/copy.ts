/**
 * Every sentence the app says, in one place, in the voice of
 * `brand/design-system/project/voice.md`: plain words, figures for numbers, no exclamation
 * marks, a button is a verb and its object, an error says what failed, what is safe and what to
 * do. `src/__tests__/copy.spec.ts` holds these strings to the design system's banned words.
 */
import type { Counts, Decision, GroupKind, RollState, RollSummary } from '@/api/types'

import { count, localDay } from './format'

const shots = (n: number): string => count(n, 'shot')

export const app = {
  name: 'image-roll',
  rolls: 'Rolls',
  commands: 'Commands',
  searchAndCommands: 'Search and commands',
  noRolls: 'No rolls yet',
  loadingRolls: 'Loading rolls…',
  /** Before the app knows whether to show the login screen. */
  loading: 'Loading…',
} as const

/** The login screen (components/LoginScreen/README.md). */
export const login = {
  username: 'User name',
  password: 'Password',
  submit: 'Log in',
  submitting: 'Logging in…',
  /** The count under a paused login. The figure is the server's, counted down. */
  secondsLeft: (seconds: number): string =>
    seconds === 1 ? '1 second left' : `${seconds} seconds left`,
  /** Read out when the count reaches zero. The screen shows it by switching the button on. */
  waitOver: 'The wait is over. Log in again.',
} as const

/**
 * The second line of a roll in the list. `error` marks the one state drawn in `error-ink`.
 * `analysing` is the figures of the roll's running analysis, from GET /api/progress.
 */
export function rollStatus(
  roll: RollSummary,
  analysing?: { done: number; total: number },
): { text: string; error: boolean } {
  if (analysing !== undefined) {
    return { text: card.analysing(analysing.done, analysing.total), error: false }
  }
  const n = shots(roll.counts.shots)
  const states: Record<RollState, string> = {
    ingested: `${n} · waiting for analysis`,
    analysed: `${n} · in review`,
    approved: `${n} · waiting for upload`,
    uploaded: `${n} · uploaded`,
    nothing_kept: `${n} · nothing kept`,
    closed: `${n} · closed`,
  }
  if (roll.state === 'approved' && roll.upload.status === 'failed') {
    return { text: 'Upload failed', error: true }
  }
  return { text: states[roll.state], error: false }
}

const thousands = (n: number): string => n.toLocaleString('en-GB')
const upperFirst = (text: string): string => text.slice(0, 1).toUpperCase() + text.slice(1)

/**
 * A time left in words, as people say it and never as a clock: "about 22 minutes", down to
 * "about 2 minutes", "about 1 minute" and "under a minute"; over an hour "about 1 hour 5
 * minutes", to the nearest 5 minutes.
 */
export function timeLeft(seconds: number): string {
  if (seconds >= 3600) {
    const fives = Math.round(seconds / 300) * 5
    const hours = Math.floor(fives / 60)
    const minutes = fives % 60
    return `about ${count(hours, 'hour')}${minutes ? ` ${count(minutes, 'minute')}` : ''}`
  }
  if (seconds >= 90) return `about ${Math.round(seconds / 60)} minutes`
  if (seconds >= 60) return 'about 1 minute'
  return 'under a minute'
}

/** An amount in a unit: one decimal under 100, a whole number from there. */
const amount = (value: number): string =>
  value < 100 ? value.toFixed(1) : thousands(Math.round(value))

/** The card copy's band (components/CardProgress/README.md, docs/frontend.md §11). */
export const card = {
  /** The band's name for a screen reader. */
  name: 'Card copy',
  bar: { copy: 'Card copy', analysis: 'Analysis' },
  steps: {
    scanning: 'Listing the card’s files',
    checking: 'Checking for files already in a roll',
    copying: 'Copying the card',
    reading_metadata: 'Grouping the files into shots',
    saving: 'Saving the roll',
  },
  /** The time until the card can be removed, while the card is read. */
  removeIn: (seconds: number | null): string =>
    seconds === null ? 'Measuring the speed' : `The card can be removed in ${timeLeft(seconds)}`,
  /** The analysis's own time left. */
  left: (seconds: number | null): string =>
    seconds === null ? 'Measuring the speed' : `${upperFirst(timeLeft(seconds))} left`,
  files: (done: number, total: number): string =>
    `${thousands(done)} of ${thousands(total)} ${total === 1 ? 'file' : 'files'}`,
  /** "4.8 of 109 GB", in the unit the total needs. */
  bytes: (done: number, total: number): string => {
    const [size, unit] = total >= 1e9 ? [1e9, 'GB'] : total >= 1e6 ? [1e6, 'MB'] : [1e3, 'kB']
    return `${amount(done / size)} of ${amount(total / size)} ${unit}`
  },
  speed: (bytesPerSecond: number): string => `${thousands(Math.round(bytesPerSecond / 1e6))} MB/s`,
  /** The figures of an analysis, in the band and in the roll list. */
  analysing: (done: number, total: number): string =>
    `Analysing ${thousands(done)} of ${thousands(total)} ${total === 1 ? 'shot' : 'shots'}`,
  /** Follows the figures of an analysis in the band, before the roll's name. */
  ofRoll: 'of',
  removable: 'The card can be removed.',
  noFormat: 'Don’t format it until the roll is in Immich.',
  /** Follows the roll's name. */
  saved: 'is saved.',
  analysisNext: 'The analysis starts next.',
  /** Follows the roll's name. */
  ready: 'is ready for review.',
  shots: (n: number): string => shots(n),
  nothingNew: 'The card holds no new files.',
  noRoll: 'No roll was made.',
  openRoll: 'Open roll',
  dismiss: 'Dismiss message',
  /** In place of the time left, for a run whose record has not changed for a while. */
  noProgress: (minutes: number): string => `No progress for ${count(minutes, 'minute')}`,
  stalledCopy: 'The card reader may have stopped answering. Nothing on the card changed.',
  stalledAnalysis: 'The analysis may have stopped. The roll’s files are safe.',
  seeWhy: 'To see why, on the server run:',
} as const

export const empty = {
  noRolls:
    'No rolls yet. Plug a card into the server and the roll appears here once the copy is verified.',
  notAnalysed: 'This roll hasn’t been analysed yet. Scores and groups appear once it has.',
  notAnalysedCommand: 'To start the analysis by hand, on the server run',
  analyseCommand: (roll: string): string => `image-roll analyse ${roll}`,
} as const

export const header = {
  crumb: 'Contact sheet',
  approve: 'Approve roll',
  approving: 'Approving…',
  cancel: 'Cancel',
  /** The one filter of the sheet: the confirm step's look at the shots that are not kept. */
  showNotKept: 'Show not kept',
  showAll: 'Show all shots',
  counts: {
    shots: (n: number): string => (n === 1 ? 'shot' : 'shots'),
    kept: 'kept',
    /** Every shot not marked keep, while the roll is in review. */
    undecided: 'undecided',
    /** The same count once the roll is approved: what the approval did not keep. */
    notKept: 'not kept',
    videos: (n: number): string => (n === 1 ? 'video' : 'videos'),
  },
} as const

/**
 * What approving a roll does, in figures. Every sentence about Approve is built from these.
 */
export interface ApproveFigures {
  /** Every shot on the roll. */
  total: number
  /** The shots marked keep: they go to Immich and the library. */
  kept: number
  /** Every other shot: set aside when the roll is closed, then deleted. */
  notKept: number
  /** How many days a shot that is not kept stays set aside before it is deleted. */
  days: number
}

/**
 * The figures of the approve line, from the counts and the `retention_days` the API gave.
 *
 * This function and `approve` below are the only places that know what Approve does with each
 * decision: a shot marked keep goes to Immich and the library, and every other shot is set
 * aside and deleted (ADR-0013). A change to that rule changes these two and their tests in
 * `copy.spec.ts`, and nothing else.
 */
export function approveFigures(counts: Counts, retentionDays: number): ApproveFigures {
  return {
    total: counts.shots,
    kept: counts.kept,
    notKept: counts.not_kept,
    days: retentionDays,
  }
}

const days = (n: number): string => count(n, 'day')
const are = (n: number): string => (n === 1 ? 'is' : 'are')
/** "45 shots not kept", "1 shot not kept". */
const shotsNotKept = (n: number): string => `${shots(n)} not kept`

/** " 45 shots are not kept: they are set aside and deleted 14 days after the upload finishes." */
function notKept({ notKept: n, days: d }: ApproveFigures): string {
  if (n === 0) return ''
  return ` ${shots(n)} ${are(n)} not kept: ${n === 1 ? 'it is' : 'they are'} set aside and deleted ${days(d)} after the upload finishes.`
}

/** " 45 shots not kept are set aside when the upload finishes, and deleted 14 days later." */
function notKeptWhen({ notKept: n, days: d }: ApproveFigures, when: string): string {
  if (n === 0) return ''
  return ` ${shotsNotKept(n)} ${are(n)} set aside ${when}, and deleted ${days(d)} later.`
}

/** A roll with no shot kept. `when` says when the shots are set aside, if that is known. */
function nothingKept({ total, days: n }: ApproveFigures, when = ''): string {
  const aside = when === '' ? 'set aside and' : `set aside ${when}, and`
  return total === 1
    ? `The 1 shot is not kept: it is ${aside} deleted ${days(n)} later.`
    : `No shot is kept: all ${total} shots are ${aside} deleted ${days(n)} later.`
}

/** "3 kept shots go to Immich and the library." */
function going({ kept }: ApproveFigures): string {
  return `${count(kept, 'kept shot')} ${kept === 1 ? 'goes' : 'go'} to Immich and the library.`
}

/** What the header says once a roll is past review. `path` is set in the mono face. */
export interface ResultCopy {
  text: string
  /** The folder that holds the set-aside files, relative to the photos root. */
  path?: string
  /** What follows the folder. */
  rest?: string
}

export const approve = {
  /** The line under the button, before any press. It always gives the count that is deleted. */
  note(figures: ApproveFigures): string {
    const { kept } = figures
    if (kept === 0) return `Approving sends nothing to Immich. ${nothingKept(figures)}`
    return `Approving sends ${count(kept, 'kept shot')} to Immich and the library.${notKept(figures)}`
  },
  /** The line of the second step. Approving is the one action Undo cannot reverse. */
  confirmNote(figures: ApproveFigures): string {
    if (figures.kept === 0) {
      return `This can’t be undone. Nothing goes to Immich. ${nothingKept(figures)}`
    }
    return `This can’t be undone. ${going(figures)}${notKept(figures)}`
  },
  confirm: ({ kept }: ApproveFigures): string =>
    kept === 0 ? 'Approve and upload nothing' : `Approve ${shots(kept)}`,
  /** The line of the second confirmation, for a roll with no shot kept. */
  confirmNothingNote({ total, days: n }: ApproveFigures): string {
    const every =
      total === 1
        ? 'The 1 shot on this roll is not kept. Nothing goes to Immich, and it is'
        : `No shot on this roll is kept. Nothing goes to Immich, and all ${total} shots are`
    return `${every} set aside and deleted ${days(n)} later. Press again to approve.`
  },
  confirmNothing: 'Approve and keep nothing',
  /** The line above the grid while only the shots that are not kept show. */
  showing: ({ notKept: n }: ApproveFigures): string =>
    `Showing the ${shotsNotKept(n)}. To change a decision, cancel first.`,
  /** Under the button while a change that wasn't saved still has its message on screen. */
  blocked: (unsaved: number): string =>
    unsaved === 1
      ? 'Approve roll is off: 1 change wasn’t saved. Retry it, or dismiss its message, first.'
      : `Approve roll is off: ${unsaved} changes weren’t saved. Retry each, or dismiss its message, first.`,
  /**
   * What became of a roll that is past review, or null while it is in review. One case for
   * each state: a new state does not compile until it has a sentence here. The counts of a
   * roll past review are what the approval did, read from the files' stages (docs/api.md §4.2).
   */
  result(roll: RollSummary): ResultCopy | null {
    const figures = approveFigures(roll.counts, roll.retention_days)
    const { total, kept } = figures
    switch (roll.state) {
      case 'ingested':
      case 'analysed':
        return null
      case 'approved': {
        // A failed upload is said beside this line, so the shots are then "in the outbox".
        const where =
          roll.upload.status === 'failed' ? 'in the outbox' : 'queued for upload to Immich'
        return {
          text:
            `Approved. ${shots(kept)} ${are(kept)} ${where}.` +
            `${notKeptWhen(figures, 'when the upload finishes')} Decisions on this roll can no longer change.`,
        }
      }
      case 'nothing_kept':
        return {
          text: `Approved. Nothing goes to Immich. ${nothingKept(figures, 'when the roll is closed')}`,
        }
      case 'uploaded':
        return {
          text:
            `Uploaded ${shots(kept)} to Immich. The roll isn’t closed yet` +
            (figures.notKept === 0 ? '.' : `:${notKeptWhen(figures, 'when it is')}`),
        }
      case 'closed': {
        const aside = roll.set_aside
        if (aside === null) {
          // Nothing is in `_rejected/`: every shot was kept, or the files of the shots that
          // were not kept are deleted already. `counts.deleted` says which.
          const gone = roll.counts.deleted
          const uploaded = kept > 0 ? `Uploaded ${shots(kept)} to Immich.` : 'Nothing was uploaded.'
          return {
            text:
              gone === 0
                ? `${uploaded} Nothing is set aside.`
                : gone === 1
                  ? `${uploaded} The 1 shot not kept was deleted.`
                  : `${uploaded} The ${shotsNotKept(gone)} were deleted.`,
          }
        }
        // The files' stages say what was set aside, never the decisions (docs/api.md §4.2.1).
        const uploaded = kept
        const files = `(${count(aside.files, 'file')})`
        const text =
          uploaded > 0
            ? `Uploaded ${shots(uploaded)} to Immich. ${shotsNotKept(aside.shots)} ${files} ${are(aside.shots)} in`
            : total === 1
              ? `Nothing was uploaded. The 1 shot ${files} is in`
              : `Nothing was uploaded. All ${total} shots ${files} are in`
        return {
          text,
          path: `${aside.path}/`,
          rest: `on the server until ${localDay(aside.delete_after)}, then deleted. To rescue one, copy it out of that folder before then.`,
        }
      }
      default:
        return unreachable(roll.state)
    }
  },
} as const

/**
 * The note of an uploaded or closed roll's files that immich-go left out of the upload
 * (components/NotInImmich/README.md, brand-design.md §10, calls 60 and 61). What happened, what
 * is safe and what to do. Nothing failed, so it never says "warning".
 */
export const notInImmich = {
  label: 'Files not in Immich',
  title: (n: number): string =>
    n === 1 ? '1 file isn’t in Immich' : `${n} files aren’t in Immich`,
  /** `archived` is false while a file is not in the library yet: the roll is not closed. */
  detail(n: number, archived: boolean): string {
    const one = n === 1
    const what = one
      ? 'immich-go left it out of the upload.'
      : 'immich-go left them out of the upload.'
    if (archived) {
      return one
        ? `${what} It’s in the library with the other kept files. To put it in Immich, upload it from there by hand.`
        : `${what} They’re in the library with the other kept files. To put one in Immich, upload it from there by hand.`
    }
    return one
      ? `${what} It goes into the library with the other kept files when the roll is closed. Once it’s there, upload it by hand to put it in Immich. The list gives the path in the roll.`
      : `${what} They go into the library with the other kept files when the roll is closed. Once they’re there, upload one by hand to put it in Immich. The list gives their paths in the roll.`
  },
  more: (n: number): string => `and ${n} more`,
  showAll: (n: number): string => `Show all ${n} files`,
  /** How many files show before "Show all". */
  shown: 10,
} as const

/** Stops the build when a `switch` leaves out a case. */
function unreachable(value: never): never {
  throw new Error(`unhandled value: ${String(value)}`)
}

const KINDS: Record<GroupKind, string> = { burst: 'Burst', similar: 'Similar', single: 'Single' }

export const group = {
  name: (position: number): string => `Group ${position + 1}`,
  kind: (kind: GroupKind): string => KINDS[kind],
  /** While some of a group's shots are hidden: "Burst · 3 of 6 shots · 14:02". */
  metaShowing(kind: string | null, shown: number, of: number, time: string | null): string {
    const some = of === 1 ? null : `${shown} of ${shots(of)}`
    return [kind, some, time].filter((part) => part !== null).join(' · ')
  },
  /** "Burst · 5 shots · 14:02", "Single · 14:30". */
  meta(kind: GroupKind, n: number, time: string | null): string {
    return [KINDS[kind], kind === 'single' ? null : shots(n), time]
      .filter((part) => part !== null)
      .join(' · ')
  },
  videos: 'Videos',
  videosMeta: (n: number): string => `${count(n, 'video')} · not scored`,
  waiting: 'Shots',
  waitingMeta: (n: number): string => `${shots(n)} · waiting for analysis`,
} as const

export const STATE_WORDS: Record<Decision, string> = {
  keep: 'Kept',
  undecided: 'Undecided',
}

const REFUSED: Record<Decision, string> = { keep: 'Keep', undecided: 'Change' }

export const tile = {
  score: 'Score',
  pick: 'Pick',
  /** The analysis saw a clear failure. A hint, never a state: the shot stays undecided. */
  suggestedSkip: 'Suggested skip',
  video: 'Video',
  notScored: 'Not scored',
  notScoredYet: 'Not scored yet',
  noPreview: 'No preview',
  previewFailed: 'Preview didn’t load.',
  retryPreview: 'Retry preview',
  /** In the photo's place on a closed roll, for a shot whose files are in `_rejected/`. */
  setAside: 'Set aside',
  /** The state line of a shot on a roll past review that the approval did not keep. */
  notKept: 'Not kept',
  /** In the photo's place once those files are deleted. */
  deleted: 'Deleted',
  /** The caption's line for a decision the server refused: "Keep wasn’t saved". */
  refused: (decision: Decision): string => `${REFUSED[decision]} wasn’t saved`,
  rank: (rank: number, of: number): string => `${rank} of ${of}`,
} as const

export const keys = {
  move: 'Move',
  nextAndPrevious: 'Next and previous',
  keep: 'Keep',
  /** U: back to undecided. */
  clear: 'Clear',
  open: 'Open',
  back: 'Back',
  commands: 'Commands',
  run: 'Run',
  close: 'Close',
  undo: 'Undo',
} as const

export const actions = {
  keepShot: 'Keep shot',
  /** Puts a kept shot back to undecided. */
  clearKeep: 'Clear keep',
  openShot: 'Open shot',
  nextShot: 'Next shot',
  previousShot: 'Previous shot',
  undoLast: 'Undo last decision',
  keepPicks: 'Keep picks',
  backToSheet: 'Back to contact sheet',
  showRolls: 'Show rolls',
  logOut: 'Log out',
  switchTheme: (to: 'light' | 'dark'): string => `Switch to ${to} theme`,
} as const

const AGAIN: Record<Decision, string> = {
  keep: 'kept again',
  undecided: 'undecided again',
}

export const toast = {
  /** "Kept 1 shot.", "Cleared the keep on 3 shots." */
  decided: (decision: Decision, n: number): string =>
    decision === 'undecided' ? `Cleared the keep on ${shots(n)}.` : `Kept ${shots(n)}.`,
  /** "Undone. DSCF4129 is undecided again." */
  undoneOne: (name: string, now: Decision): string => `Undone. ${name} is ${AGAIN[now]}.`,
  /** "Undone. 3 shots are undecided again." When they differ, `now` is null. */
  undoneMany: (n: number, now: Decision | null): string =>
    now === null
      ? `Undone. ${shots(n)} are back as they were.`
      : `Undone. ${shots(n)} are ${AGAIN[now]}.`,
  nothingToUndo: 'Nothing to undo.',
  /** Z pressed after a decision or an undo that then failed: the undo was meant to follow it. */
  undoDropped: 'Nothing was undone, because the change before it wasn’t saved.',
  readOnly: 'Decisions on this roll can no longer change.',
  /** P, U or Z between the two presses of Approve roll. The confirm line stays as it was read. */
  confirming: 'Approve roll is waiting for its second press. Cancel it to change a decision.',
  /** What a screen reader calls the place toasts appear. */
  label: 'Notification',
  /** How to undo for someone who cannot reach the button in time. */
  undoAlt: 'Press Z to undo',
} as const

/** Edit, shown as coming until the edit view exists (issue #14). */
export const edit = {
  /** The button and the palette row. */
  shot: 'Edit shot',
  /** The shortcut bar's verb. */
  key: 'Edit',
  /** What a press says, in the toast. */
  message: 'Edit is coming. Nothing changed.',
  /** What a screen reader reads as the control's description. */
  description: 'Edit is coming.',
} as const

export const detail = {
  about: 'About this shot',
  score: 'Score',
  rank: 'Rank in its group',
  reasons: 'Reasons',
  noReasons: 'No problems found.',
  signals: 'Signals',
  files: 'Files',
  videosNotScored: 'Videos are not scored.',
  notScored: 'Not scored',
  notScoredYet: 'Not scored yet',
  noPreview: 'No preview',
  setAside: 'Set aside',
  deleted: 'Deleted',
  /** Under "Deleted": the shot was not kept, and its files are gone. */
  deletedWhy: 'This shot was not kept. Its files were deleted after the roll was closed.',
  /** Under "Set aside": where the shot's files are, and until when. */
  setAsideWhere: (path: string, deleteAfter: string): string =>
    `The files are in ${path}/ on the server until ${localDay(deleteAfter)}, then deleted.`,
  loading: 'Loading…',
  /** "Group 8 · Similar · shot 1 of 4" */
  where: (groupName: string, kind: string | null, index: number, of: number): string =>
    [groupName, kind, `shot ${index} of ${of}`].filter((part) => part !== null).join(' · '),
} as const

export const palette = {
  label: app.searchAndCommands,
  placeholder: 'approve roll',
  list: 'Commands',
  sections: { shot: 'Shot', roll: 'Roll', goTo: 'Go to', theme: 'Theme', login: 'Login' },
  none: (query: string): string => `No command or roll matches “${query}”.`,
} as const

/** What an error panel says: what failed, then what is safe or why, then what to do. */
export interface ErrorCopy {
  /** The first line, in `error-ink`. */
  failed: string
  /** The second line. */
  detail: string
  /** A command to run on the server, shown after the second line. */
  command?: string
  /** A third line: the reason in the server's own words. */
  reason?: string
  /** A last line: what the server says to do. */
  hint?: string
}

const REFUSED_NOUN: Record<Decision, string> = {
  keep: 'keep',
  undecided: 'change',
}
const lowerFirst = (text: string): string => text.slice(0, 1).toLowerCase() + text.slice(1)

/** "The keep for DSCF4129", "The change to 3 shots". */
function refusedWhat(decision: Decision, names: readonly string[]): string {
  const whom = names.length === 1 ? names[0] : shots(names.length)
  return decision === 'undecided'
    ? `The change to ${whom}`
    : `The ${REFUSED_NOUN[decision]} for ${whom}`
}

const SERVER_SILENT = 'The server didn’t answer.'
const SERVER_LATE = 'The server didn’t answer in time.'
const NOTHING_CHANGED = 'Nothing on it has changed.'

export const errors = {
  retryRolls: 'Retry rolls',
  retryRoll: 'Retry roll',
  retryShot: 'Retry shot',
  retryUndo: 'Retry undo',
  rollsUnreachable: {
    failed: 'The rolls didn’t load.',
    detail: `${SERVER_SILENT} ${NOTHING_CHANGED} Check that image-roll is running on the server.`,
  },
  rollsFailed: (serverSays: string): ErrorCopy => ({
    failed: 'The rolls didn’t load.',
    detail: NOTHING_CHANGED,
    reason: serverSays,
  }),
  datasetNotReady: {
    failed: 'The photos dataset isn’t set up.',
    detail:
      'The server is running and has no catalogue yet. Check that the dataset is mounted, then on the server run',
    command: 'image-roll init',
  },
  rollUnreachable: (name: string): ErrorCopy => ({
    failed: `The roll ${name} didn’t load.`,
    detail: `${SERVER_SILENT} ${NOTHING_CHANGED}`,
  }),
  rollFailed: (name: string, serverSays: string): ErrorCopy => ({
    failed: `The roll ${name} didn’t load.`,
    detail: NOTHING_CHANGED,
    reason: serverSays,
  }),
  unknownRoll: (name: string): ErrorCopy => ({
    failed: `There is no roll named ${name}.`,
    detail: 'It may have been renamed or removed on the server. Choose a roll from the list.',
  }),
  unknownShot: (id: string, roll: string): ErrorCopy => ({
    failed: `There is no shot ${id} on the roll ${roll}.`,
    detail: 'The link may be old. Every shot of the roll is on its contact sheet.',
  }),
  unknownPage: (path: string): ErrorCopy => ({
    failed: `There is no page at ${path}.`,
    detail: 'Nothing is wrong with the rolls. Choose one from the list.',
  }),
  shotDetails: (name: string, serverSays: string | null): ErrorCopy => ({
    failed: `The details for ${name} didn’t load.`,
    detail: serverSays === null ? `${SERVER_SILENT} ${NOTHING_CHANGED}` : NOTHING_CHANGED,
    ...(serverSays === null ? {} : { reason: serverSays }),
  }),
  preview: (name: string): ErrorCopy => ({
    failed: `The preview for ${name} didn’t load.`,
    detail: 'The original is safe on the server.',
  }),
  /**
   * A decision the server refused. It names the decision and the shot, and says what the shot
   * is now, which is what an approval would act on. `now` is the one shot's state.
   */
  refusedDecision(
    decision: Decision,
    names: readonly string[],
    now: Decision | null,
    serverSays: string | null,
  ): ErrorCopy {
    const one = names.length === 1 && now !== null
    return {
      failed: `${refusedWhat(decision, names)} wasn’t saved.`,
      detail:
        (one
          ? `${names[0]} is still ${STATE_WORDS[now].toLowerCase()}.`
          : `The ${shots(names.length)} are as the server has them.`) +
        (serverSays === null ? ` ${SERVER_SILENT} Check that it is running, then retry.` : ''),
      ...(serverSays === null ? {} : { reason: serverSays }),
    }
  },
  /** A decision the server did not answer in time. It may have saved it all the same. */
  refusedUnknown: (decision: Decision, names: readonly string[]): ErrorCopy => ({
    failed: `It isn’t known whether ${lowerFirst(refusedWhat(decision, names))} was saved.`,
    detail:
      names.length === 1
        ? `${SERVER_LATE} ${names[0]} shows what the server last confirmed. Check it, then retry or dismiss this message.`
        : `${SERVER_LATE} The ${shots(names.length)} show what the server last confirmed. Check them, then retry or dismiss this message.`,
  }),
  /** "Retry keep", "Retry change". */
  retryRefused: (decision: Decision): string => `Retry ${REFUSED_NOUN[decision]}`,
  showShot: 'Show shot',
  dismiss: 'Dismiss message',
  /** What a screen reader calls the place the refused decisions are listed. */
  refusedLabel: 'Changes that weren’t saved',
  decisionOnApprovedRoll: {
    failed: 'The decision wasn’t saved.',
    detail: 'This roll has been approved, and its decisions can no longer change.',
  },
  undo: (serverSays: string | null): ErrorCopy => ({
    failed: 'The last decision wasn’t undone.',
    detail:
      serverSays === null
        ? `${SERVER_SILENT} Every decision is as it was. Check that the server is running, then try again.`
        : 'Every decision is as it was.',
    ...(serverSays === null ? {} : { reason: serverSays }),
  }),
  /** An undo the server did not answer in time. Undoing twice would take back two actions. */
  undoUnknown: {
    failed: 'It isn’t known whether the last decision was undone.',
    detail: `${SERVER_LATE} The shots show what the server last confirmed. Check them, then press Z again if the decision is still there.`,
  },
  /** An approval that was never sent, because a write made before it failed. */
  approvalDropped: {
    failed: 'The roll wasn’t approved.',
    detail: 'A change made just before it wasn’t saved. Check the counts, then approve again.',
  },
  /** An approval that was never sent, because the server's decisions are not the ones confirmed. */
  approvalChanged: {
    failed: 'The roll wasn’t approved.',
    detail:
      'The server holds other decisions than the ones on screen when Approve was pressed. The counts now show the server’s. Check them, then approve again.',
  },
  /** The confirm step closed by itself: a decision changed between the two presses. */
  approvalCancelled: {
    failed: 'Approve roll was cancelled.',
    detail:
      'The decisions changed while it waited for the second press. Check the counts, then approve again.',
  },
  /** The server refused the confirmation that nothing is kept: a shot is marked keep now. */
  approvalShotsKept: (counts: Counts): ErrorCopy => ({
    failed: 'The roll wasn’t approved.',
    detail: `A shot is kept now: the server holds ${count(counts.kept, 'kept shot')}. The counts show the server’s. Check them, then approve again.`,
  }),
  /** An approval the server did not answer in time. It may still be copying the files. */
  approvalUnknown: {
    failed: 'It isn’t known whether the roll was approved.',
    detail: `${SERVER_LATE} It may still be copying the files. Every decision is kept. Wait a minute, then approve again.`,
  },
  approval: (serverSays: string | null): ErrorCopy => ({
    failed: 'The roll wasn’t approved.',
    detail:
      serverSays === null
        ? `${SERVER_SILENT} Every decision is kept. Check that the server is running, then approve again.`
        : 'Every decision is kept. Check the cause on the server, then approve again.',
    ...(serverSays === null ? {} : { reason: serverSays }),
  }),
  /** A failed upload. The server's reason names the command itself. Without one, this does. */
  upload(name: string, sending: number, reason: string | null): ErrorCopy {
    const safe = `The ${shots(sending)} ${sending === 1 ? 'is' : 'are'} safe in the outbox.`
    return reason === null
      ? {
          failed: 'The upload to Immich failed.',
          detail: `${safe} On the server, run`,
          command: `image-roll upload ${name} --retry`,
        }
      : { failed: 'The upload to Immich failed.', detail: safe, reason }
  },
  /** A wrong user name or password. It never says which of the two: the server does not either. */
  loginFailed: {
    failed: 'The login didn’t work.',
    detail: 'The user name or the password is wrong. Check both, then log in again.',
  },
  /** Log in pressed with a field empty. Nothing was sent. */
  loginEmpty: {
    failed: 'The login wasn’t sent.',
    detail: 'The user name or the password is empty. Fill in both, then log in.',
  },
  /**
   * The server takes no login for a while, after failed logins in a row. `afterFailures` is
   * the server's own count of the failures that start a wait. `checked` is false for a login
   * the server refused without checking it. The seconds left are counted under these lines.
   */
  loginPaused: (afterFailures: number, checked: boolean): ErrorCopy => ({
    failed: 'The login is paused.',
    detail: checked
      ? `The user name or the password is wrong. After ${afterFailures} failed logins in a row, the server makes the next one wait. Check both, then log in again when the time is up.`
      : `This login wasn’t checked. After ${afterFailures} failed logins in a row, the server makes the next one wait. Log in again when the time is up.`,
  }),
  /** The server turned the login away unchecked: too many are waiting their turn. */
  loginBusy: {
    failed: 'The login wasn’t checked.',
    detail:
      'Other logins are already waiting their turn on the server. Wait a minute, then log in again.',
  },
  loginUnreachable: {
    failed: 'The login didn’t reach the server.',
    detail: `${SERVER_SILENT} Check that image-roll is running on the server, then log in again.`,
  },
  /** A login the server did not answer in time. It may have started the session all the same. */
  loginUnknown: {
    failed: 'It isn’t known whether the login worked.',
    detail: `${SERVER_LATE} Check that image-roll is running on the server, then log in again.`,
  },
  /** Any other refusal, in the server's own words. */
  loginRefused: (serverSays: string): ErrorCopy => ({
    failed: 'The login didn’t work.',
    detail: 'No session was started.',
    reason: serverSays,
  }),
  retryLogOut: 'Retry log out',
  /** A logout the server did not confirm. The session is still good. */
  logOut: (serverSays: string | null): ErrorCopy => ({
    failed: 'The logout didn’t work.',
    detail:
      serverSays === null
        ? `${SERVER_SILENT} This browser is still logged in. Check that image-roll is running on the server, then log out again.`
        : 'This browser is still logged in.',
    ...(serverSays === null ? {} : { reason: serverSays }),
  }),
  /** A card copy that failed. The card is said to be free only when the server says so. */
  cardCopy: (failure: { removable: boolean; message: string; hint: string | null }): ErrorCopy => ({
    failed: 'The card wasn’t copied.',
    detail: failure.removable
      ? 'Nothing on the card changed, and the card can be removed. Put it back in to copy it again.'
      : 'Nothing on the card changed.',
    reason: failure.message,
    ...(failure.hint ? { hint: failure.hint } : {}),
  }),
  /** The analysis after a card copy failed. The roll is saved all the same. */
  cardAnalysis: (failure: {
    roll: string | null
    removable: boolean
    message: string
    hint: string | null
  }): ErrorCopy => ({
    failed:
      failure.roll === null
        ? 'The analysis didn’t finish.'
        : `The analysis of ${failure.roll} didn’t finish.`,
    detail: failure.removable
      ? 'The roll is saved, and the card can be removed.'
      : 'The roll is saved.',
    reason: failure.message,
    ...(failure.hint ? { hint: failure.hint } : {}),
  }),
  /** An approved roll whose upload needs a hand, in the server's words. */
  uploadWaiting: (reason: string): ErrorCopy => ({
    failed: 'The upload isn’t finished.',
    detail: 'The roll is approved, and every original is safe on the server.',
    reason,
  }),
} as const

/** What a screen reader hears for a shot: what the eye reads on its tile. */
export function shotLabel(parts: {
  number: number
  name: string
  state: string
  score: number | null
  rank: string | null
  suggestion: string | null
  video: boolean
  /** "set aside", "keep wasn’t saved": what the tile says beyond its caption's first lines. */
  notes?: readonly string[]
}): string {
  return [
    `Shot ${parts.number}`,
    parts.name,
    parts.video ? 'video' : null,
    parts.state.toLowerCase(),
    parts.score === null ? 'not scored' : `score ${parts.score}`,
    parts.rank === null ? null : `${parts.rank} in its group`,
    parts.suggestion?.toLowerCase() ?? null,
    ...(parts.notes ?? []).map((note) => note.toLowerCase()),
  ]
    .filter((part) => part !== null)
    .join(', ')
}
