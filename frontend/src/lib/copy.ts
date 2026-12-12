/**
 * Every sentence the app says, in one place, in the voice of
 * `brand/design-system/project/voice.md`: plain words, figures for numbers, no exclamation
 * marks, a button is a verb and its object, an error says what failed, what is safe and what to
 * do. `src/__tests__/copy.spec.ts` holds these strings to the design system's banned words.
 */
import type { Decision, GroupKind, RollState, RollSummary, UploadStatus } from '@/api/types'

import { count } from './format'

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

/** The second line of a roll in the list. `error` marks the one state drawn in `error-ink`. */
export function rollStatus(roll: RollSummary): { text: string; error: boolean } {
  const n = shots(roll.counts.shots)
  const states: Record<RollState, string> = {
    ingested: `${n} · waiting for analysis`,
    analysed: `${n} · in review`,
    approved: `${n} · waiting for upload`,
    uploaded: `${n} · uploaded`,
  }
  if (roll.state === 'approved' && roll.upload.status === 'failed') {
    return { text: 'Upload failed', error: true }
  }
  return { text: states[roll.state], error: false }
}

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
  counts: {
    shots: (n: number): string => (n === 1 ? 'shot' : 'shots'),
    kept: 'kept',
    rejected: 'rejected',
    undecided: 'undecided',
    videos: (n: number): string => (n === 1 ? 'video' : 'videos'),
  },
} as const

/** " 9 rejected shots stay in the inbox.", or nothing when no shot is rejected. */
function staying(rejected: number): string {
  if (rejected === 0) return ''
  return rejected === 1
    ? ' 1 rejected shot stays in the inbox.'
    : ` ${rejected} rejected shots stay in the inbox.`
}

const allRejected = (total: number): string =>
  total === 1
    ? 'The 1 shot is rejected and stays in the inbox.'
    : `All ${total} shots are rejected and stay in the inbox.`

export interface ApproveFigures {
  /** Every shot on the roll. */
  total: number
  /** The shots that go to Immich: every shot that is not rejected. */
  sending: number
  rejected: number
  undecided: number
}

export const approve = {
  /** The line under the button, before any press. */
  note({ total, sending, rejected, undecided }: ApproveFigures): string {
    if (sending === 0) return `Approving sends nothing to Immich. ${allRejected(total)}`
    const included = undecided > 0 ? ', undecided shots included' : ''
    return `Approving sends ${shots(sending)} to Immich${included}.${staying(rejected)}`
  },
  /** The line of the second step. Approving is the one action Undo cannot reverse. */
  confirmNote({ total, sending, rejected, undecided }: ApproveFigures): string {
    if (sending === 0) return `This can’t be undone. Nothing goes to Immich. ${allRejected(total)}`
    const included = undecided > 0 ? ', undecided shots included' : ''
    const verb = sending === 1 ? 'goes' : 'go'
    return `This can’t be undone. ${shots(sending)} ${verb} to Immich${included}.${staying(rejected)}`
  },
  confirm: ({ sending }: ApproveFigures): string =>
    sending === 0 ? 'Approve and upload nothing' : `Approve ${shots(sending)}`,
  /** A failed upload is said beside this line, so the shots are then "in the outbox". */
  approved({ total, sending, rejected }: ApproveFigures, upload?: UploadStatus): string {
    if (sending === 0) return `Approved. Nothing was uploaded. ${allRejected(total)}`
    const verb = sending === 1 ? 'is' : 'are'
    const where = upload === 'failed' ? 'in the outbox' : 'queued for upload to Immich'
    return (
      `Approved. ${shots(sending)} ${verb} ${where}.${staying(rejected)}` +
      ' Decisions on this roll can no longer change.'
    )
  },
  uploaded({ total, sending, rejected }: ApproveFigures): string {
    if (sending === 0) return `Nothing was uploaded. ${allRejected(total)}`
    return `Uploaded ${shots(sending)} to Immich.${staying(rejected)}`
  },
} as const

const KINDS: Record<GroupKind, string> = { burst: 'Burst', similar: 'Similar', single: 'Single' }

export const group = {
  name: (position: number): string => `Group ${position + 1}`,
  kind: (kind: GroupKind): string => KINDS[kind],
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
  reject: 'Rejected',
  undecided: 'Undecided',
}

export const tile = {
  score: 'Score',
  pick: 'Pick',
  suggestedReject: 'Suggested reject',
  video: 'Video',
  notScored: 'Not scored',
  notScoredYet: 'Not scored yet',
  noPreview: 'No preview',
  previewFailed: 'Preview didn’t load.',
  retryPreview: 'Retry preview',
  rank: (rank: number, of: number): string => `${rank} of ${of}`,
} as const

export const keys = {
  move: 'Move',
  nextAndPrevious: 'Next and previous',
  keep: 'Keep',
  reject: 'Reject',
  open: 'Open',
  back: 'Back',
  commands: 'Commands',
  run: 'Run',
  close: 'Close',
  undo: 'Undo',
} as const

export const actions = {
  keepShot: 'Keep shot',
  rejectShot: 'Reject shot',
  openShot: 'Open shot',
  undoLast: 'Undo last decision',
  keepPicks: 'Keep picks',
  rejectSuggested: 'Reject suggested rejects',
  backToSheet: 'Back to contact sheet',
  showRolls: 'Show rolls',
  logOut: 'Log out',
  switchTheme: (to: 'light' | 'dark'): string => `Switch to ${to} theme`,
} as const

const AGAIN: Record<Decision, string> = {
  keep: 'kept again',
  reject: 'rejected again',
  undecided: 'undecided again',
}

export const toast = {
  /** "Kept 1 shot.", "Rejected 3 shots." */
  decided: (decision: Decision, n: number): string =>
    decision === 'undecided' ? `Cleared ${shots(n)}.` : `${STATE_WORDS[decision]} ${shots(n)}.`,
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
  /** What a screen reader calls the place toasts appear. */
  label: 'Notification',
  /** How to undo for someone who cannot reach the button in time. */
  undoAlt: 'Press Z to undo',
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
}

const SERVER_SILENT = 'The server didn’t answer.'
const SERVER_LATE = 'The server didn’t answer in time.'
const NOTHING_CHANGED = 'Nothing on it has changed.'

export const errors = {
  retryRolls: 'Retry rolls',
  retryRoll: 'Retry roll',
  retryShot: 'Retry shot',
  retryDecision: 'Retry decision',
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
    detail: 'The original is safe in the inbox.',
  }),
  /** A decision the server refused. The shots on screen are back as the server has them. */
  decision: (names: readonly string[], serverSays: string | null): ErrorCopy => ({
    failed: names.length === 1 ? 'The decision wasn’t saved.' : 'The decisions weren’t saved.',
    detail:
      (names.length === 1
        ? `${names[0]} is back as it was.`
        : `${shots(names.length)} are back as they were.`) +
      (serverSays === null ? ` ${SERVER_SILENT} Check that it is running, then try again.` : ''),
    ...(serverSays === null ? {} : { reason: serverSays }),
  }),
  /** A decision the server did not answer in time. It may have saved it all the same. */
  decisionUnknown: (names: readonly string[]): ErrorCopy => ({
    failed:
      names.length === 1
        ? 'It isn’t known whether the decision was saved.'
        : 'It isn’t known whether the decisions were saved.',
    detail:
      names.length === 1
        ? `${SERVER_LATE} ${names[0]} shows what the server last confirmed. Check it, then try again.`
        : `${SERVER_LATE} The ${shots(names.length)} show what the server last confirmed. Check them, then try again.`,
  }),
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
  /** An approved roll whose upload needs a hand, in the server's words. */
  uploadWaiting: (reason: string): ErrorCopy => ({
    failed: 'The upload isn’t finished.',
    detail: 'The roll is approved, and the originals are safe in the inbox.',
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
}): string {
  return [
    `Shot ${parts.number}`,
    parts.name,
    parts.video ? 'video' : null,
    parts.state.toLowerCase(),
    parts.score === null ? 'not scored' : `score ${parts.score}`,
    parts.rank === null ? null : `${parts.rank} in its group`,
    parts.suggestion?.toLowerCase() ?? null,
  ]
    .filter((part) => part !== null)
    .join(', ')
}
