/**
 * Every sentence the app says, in one place, in the voice of
 * `brand/design-system/project/voice.md`: plain words, figures for numbers, no exclamation
 * marks, a button is a verb and its object, an error says what failed, what is safe and what to
 * do. `src/__tests__/copy.spec.ts` holds these strings to the design system's banned words.
 *
 * A message with two or more facts is never one string: it is a heading, one fact per item and
 * what to do (`ListCopy`, `ResultCopy`, `ErrorCopy`), drawn as a heading and a list (voice.md,
 * foundations.md "Lists", brand-design.md §10, call 62). A shot that is not marked keep is
 * Rejected once it was viewed and Not viewed until then (calls 176, 177). "Discarded" is the approve
 * step's word for the two together. The app's own tip is a suggestion, never a pick (call 179).
 */
import type {
  Counts,
  Decision,
  FinishedPhotoFailure,
  FinishedPhotoFault,
  FinishedPhotos,
  FoundState,
  GroupKind,
  Preset,
  PresetEndPoints,
  PresetLimits,
  PresetSliders,
  PresetState,
  ReadyToEdit,
  RollState,
  RollSummary,
} from '@/api/types'

import { clock, count, localClock, localDay } from './format'
import { countOf, type Step } from './presets'

const shots = (n: number): string => count(n, 'shot')

/** What still works while a RAW file is prepared, and what becomes of an edit saved earlier. */
const WAIT_FOR_BOTH = 'Presets and tones wait. Crop works now.'
const WAIT_FOR_TONES = 'Tones wait. Crop works now.'
const TONES_NEED_RAW = 'Crop works now. Tones need the RAW file first.'
const KEPT_WAITS = 'The saved edit is kept. It shows once the RAW file is ready.'

/**
 * One fact of a list. A folder or a command in it is set in IBM Plex Mono: `code`, between
 * `before` and `after`.
 */
export type Fact = string | { before: string; code: string; after: string }
/** A fact that changes while it is on screen: its `id` is the one to find it by. */
export type NamedFact = { id: string; text: string }

/** The facts of a message, then what to do as one line, with a command at its end. */
export interface Facts {
  /** One fact per item. Two or more are drawn as a list; one is a line with no bullet. */
  items: readonly Fact[]
  /** What to do, a line after the facts. */
  closing?: string
  /** A command to run on the server, at the end of the closing line. */
  command?: string
}

/** A message with several facts: a heading, then its facts. */
export interface ListCopy extends Facts {
  heading: string
}

export const app = {
  name: 'image-roll',
  rolls: 'Rolls',
  /** ⌘K's name (mockup 261213-search, decision 5): `/` is Search, ⌘K runs commands. */
  commands: 'Commands',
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

/** The settings file's own words for where a value is changed: "Change it in the settings file: X". */
const inSettingsFile = (setting: string): Fact => ({
  before: 'Change it in the settings file: ',
  code: setting,
  after: '',
})

/**
 * The account: the side column's three rows, the Profile page and its password form
 * (components/ProfileScreen/README.md, mockup 261213-account-settings-profile).
 */
export const account = {
  /** What a screen reader calls the three rows. */
  rows: 'Account',
  presets: 'Presets',
  profile: 'Profile',
  settings: 'Settings',
  openPresets: 'Open presets',
  /** More words that find "Open presets" in the palette. */
  presetsWords: 'lightroom compare colours',
  openProfile: 'Open profile',
  openSettings: 'Open settings',
  /** More words that find "Open profile" in the palette. */
  profileWords: 'password account',
  /** The Profile page's title on a server with no login. */
  noLogin: 'No login',
  login: 'Login',
  userName: 'User name',
  userWhere: inSettingsFile('IMAGE_ROLL_LOGIN_USER'),
  noUser: 'None. This server asks for no login.',
  noUserWhere: {
    before: 'Set one in the settings file: ',
    code: 'IMAGE_ROLL_LOGIN_USER',
    after: '',
  } satisfies Fact,
  password: 'Password',
  fromSettingsFile: 'The one set in the settings file',
  fromSettingsFileWhere: 'Change it below. The catalogue then holds it.',
  /** "Changed here on 13 Dec at 14:02" */
  changedHere: (when: string): string => `Changed here on ${when}`,
  /** A password set with `image-roll reset-password`. */
  resetOnServer: (when: string): string => `Reset on the server on ${when}`,
  inCatalogueWhere: 'The catalogue holds it now. The settings file’s password no longer logs in.',
  /** "13 Dec at 14:02" */
  when: (day: string, time: string): string => `${day} at ${time}`,
  changePassword: 'Change password',
  changing: 'Changing…',
  current: 'Current password',
  new: 'New password',
  again: 'New password again',
  /** The hint under "New password". */
  atLeast: (min: number): string => `At least ${min} characters.`,
  /** The result note after a change (InlineError's plain sibling). */
  changed: {
    heading: 'Password changed.',
    items: [
      'This browser stays logged in.',
      'Every other browser and device is logged out.',
      'Each of them logs in again with the new password.',
    ],
  } satisfies ListCopy,
  retryProfile: 'Retry profile',
} as const

/** The Settings page (components/SettingsScreen/README.md). */
export const settings = {
  /** "image-roll 0.1.0" */
  title: (version: string | null): string =>
    version === null ? app.name : `${app.name} ${version}`,
  yourAccount: 'Your account',
  depthColours: 'Depth colours',
  /** The two sets, by what they do (mockup 261218-overlay-depth-fill, D39). */
  depthColourName: { hues: 'Three hues', ramp: 'Pale to deep: far to near' },
  /** The one button names the other set. */
  useDepthColours: { hues: 'Use three hues', ramp: 'Use pale-to-deep colours' },
  /** Kept on the server for the account (D38), and why the second set exists. */
  depthColoursWhere:
    'Kept for your account, on every browser. Pale to deep is easier to tell apart with red-green colour blindness.',
  saving: 'Saving…',
  thisBrowser: 'This browser',
  theme: 'Theme',
  themeName: { dark: 'Dark', light: 'Light' },
  themeWhere: 'Kept in this browser only. The command palette switches it too.',
  server: 'The server',
  note: {
    heading: 'Set on the server, not here',
    items: [
      {
        before: 'image-roll reads them from its settings file, ',
        code: '/etc/image-roll/image-roll.env',
        after: '.',
      },
      {
        before: 'To change one, edit that file on the server, then restart image-roll: ',
        code: 'sudo systemctl restart image-roll-web.service',
        after: '',
      },
    ],
  } satisfies ListCopy,
  /** What a screen reader calls the note. */
  noteLabel: 'Where these settings come from',
  inSettingsFile,
  /** Where several settings change one fact. */
  inSettingsFileMany: 'Change them in the settings file: ',
  photos: 'Photos',
  immich: 'Immich server',
  apiKey: 'Immich API key',
  docs: 'Documentation server',
  retention: 'Rejected shots',
  sessions: 'Sessions',
  notSet: 'Not set.',
  answered: (time: string): string => `Answered at ${time}.`,
  didNotAnswer: (time: string): string => `Didn’t answer at ${time}.`,
  didNotAnswerMeans: 'An upload started now would fail. Approved shots wait in the outbox.',
  keySet: 'Set. It is never shown.',
  docsSet: (link: string): { before: string; code: string; after: string } => ({
    before: 'Set. Passages link to ',
    code: link,
    after: '.',
  }),
  docsNotSet: 'Not set. The search finds shots only.',
  deletedAfter: (days: number): string => `Deleted ${days} days after the upload finishes`,
  sessionsEnd: (idle: number, lifetime: number): string =>
    `End after ${idle} days unused, and ${lifetime} days after the login`,
  fixedNoSetting: 'Fixed in image-roll. No setting changes it.',
  fixed: 'Fixed in image-roll.',
  loading: 'Loading…',
  retry: 'Retry settings',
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
/** A figure that stands alone, as in the header: "1,844". */
export const figure = thousands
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
  /** The time until the card can be removed, while a card that the server unmounts is read. */
  removeIn: (seconds: number | null): string =>
    seconds === null ? 'Measuring the speed' : `The card can be removed in ${timeLeft(seconds)}`,
  /** The time left of the analysis, or of a copy from a card that a person mounted by hand. */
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
  /** Under "<roll> is ready for review.": its shots and the card, then what not to do yet. */
  readyFacts(n: number | null, removable: boolean): Facts {
    const items = n === null ? [] : [`It holds ${many(n, 'shot')}.`]
    return removable ? { items: [...items, card.removable], closing: card.noFormat } : { items }
  },
  nothingNew: 'The card holds no new files.',
  /** Under "The card holds no new files.". */
  nothingNewFacts: (removable: boolean): Facts => ({
    items: removable ? ['No roll was made.', 'The card can be removed.'] : ['No roll was made.'],
  }),
  openRoll: 'Open roll',
  dismiss: 'Dismiss message',
  /** In place of the time left, for a run whose record has not changed for a while. */
  noProgress: (minutes: number): string => `No progress for ${count(minutes, 'minute')}`,
  /** What is safe while a copy has stalled. The command that shows why follows the closing line. */
  stalledCopy: {
    items: ['The card reader may have stopped answering.', 'Nothing on the card changed.'],
    closing: 'To see why, on the server run:',
  } satisfies Facts,
  stalledAnalysis: {
    items: ['The analysis may have stopped.', 'The roll’s files are safe.'],
    closing: 'To see why, on the server run:',
  } satisfies Facts,
} as const

export const empty = {
  /** Kept only, with nothing kept. */
  noneKept: 'You haven’t kept a photo yet.',
  showAllPhotos: 'Show all photos',
  noRolls:
    'No rolls yet. Plug a card into the server and the roll appears here once the copy is verified.',
  notAnalysed: 'This roll hasn’t been analysed yet. Scores and groups appear once it has.',
  notAnalysedCommand: 'To start the analysis by hand, on the server run',
  /**
   * The server runs analysis through a root-owned helper with no network, so the by-hand run
   * goes through it too.
   */
  analyseCommand: (roll: string): string => `sudo image-roll-analyse ${roll}`,
} as const

export const header = {
  crumb: 'Contact sheet',
  approve: 'Approve roll',
  approving: 'Approving…',
  cancel: 'Cancel',
  /** The confirm step's filter: a look at the shots that go. */
  showDiscarded: 'Show discarded',
  showAll: 'Show all shots',
  /** How the sheet shows (mockup 261229-rows-and-picks). */
  size: 'Photo size',
  keptOnly: 'Kept only',
  rows: 'One group per row',
  /** The line above the grid while only the kept photos show. */
  showingKept: (n: number): string =>
    `Showing the ${thousands(n)} ${n === 1 ? 'photo' : 'photos'} you kept.`,
  counts: {
    shots: (n: number): string => (n === 1 ? 'shot' : 'shots'),
    kept: 'kept',
    /** Past review this is every shot that the approval did not keep. */
    rejected: 'rejected',
    notViewed: 'not viewed',
    videos: (n: number): string => (n === 1 ? 'video' : 'videos'),
  },
  /**
   * What follows the figure of the kept photos that Edit opens at once: "of 17 ready to edit". At
   * most one reason why the rest stands still, then the photos that failed. What a person has to put
   * right goes first: the end of the quiet hours alone would change nothing then. Nor does it with
   * nothing left to prepare, and the server names it all the same.
   */
  ready: (now: ReadyToEdit): string => {
    const { ready, of, given_up: failed, waits_until: until, held_up_by: why } = now
    const still =
      why !== null
        ? ({
            no_room: ', no room on the server for more',
            program: ', a program on the server is missing or wrong',
            not_started: ', the server hasn’t started on the rest',
          }[why] ?? '')
        : until !== null && ready + failed < of
          ? `, more from ${clock(until)}`
          : ''
    const lost = failed > 0 ? `, ${thousands(failed)} couldn’t be prepared` : ''
    return `of ${thousands(of)} ready to edit${still}${lost}`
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
  /** How many of those the reviewer never viewed. It is said, and stops nothing. */
  notViewed: number
  /** How many days a rejected shot stays set aside before it is deleted. */
  days: number
  /** What becomes of the kept shots' edits. Absent when no kept shot is edited. */
  edits?: EditFigures
}

/** The kept shots with edits: how many get a finished photo, and which can't. */
export interface EditFigures {
  /** Kept shots whose edits become a finished photo. One that waits for the disk counts too. */
  finishing: number
  /** Kept shots whose edits can't become one as things are. */
  unfinished: readonly Unfinished[]
}

export interface Unfinished {
  shotId: number
  name: string
  kind: FinishedPhotoFault
  /** The preset of its edits. Null without one, and absent while nobody has asked. */
  preset?: string | null
}

/**
 * The figures of the approve line, from the counts and the `retention_days` the API gave.
 *
 * This function and `approve` below are the only places that know what Approve does with each
 * decision: a shot marked keep goes to Immich and the library, and every other shot is set
 * aside and deleted (ADR-0013). A change to that rule changes these two and their tests in
 * `copy.spec.ts`, and nothing else.
 */
export function approveFigures(
  counts: Counts,
  retentionDays: number,
  edits: EditFigures | null = null,
): ApproveFigures {
  return {
    total: counts.shots,
    kept: counts.kept,
    notKept: counts.not_kept,
    notViewed: counts.not_viewed,
    days: retentionDays,
    ...(edits === null ? {} : { edits }),
  }
}

const days = (n: number): string => count(n, 'day')
const are = (n: number): string => (n === 1 ? 'is' : 'are')
/** A figure as the lists write it: "936", "1,838". */
const many = (n: number, one: string, more = `${one}s`): string =>
  `${thousands(n)} ${n === 1 ? one : more}`

const FINAL = 'Decisions on this roll can no longer change.'
const AFTER_UPLOAD = 'after the upload finishes'
const AFTER_CLOSE = 'after the roll is closed'

/** "3 kept photos go to Immich and the library." */
function going({ kept }: ApproveFigures): string {
  return `${many(kept, 'kept photo')} ${kept === 1 ? 'goes' : 'go'} to Immich and the library.`
}

/** "9 of those you haven’t viewed.", after the photos that are deleted. Absent at 0. */
const unseen = ({ notViewed: n }: ApproveFigures): string[] =>
  n === 0 ? [] : [`${thousands(n)} of those you haven’t viewed.`]

/** "31 other photos are deleted 14 days after the upload finishes." Nothing with every shot kept. */
function others(figures: ApproveFigures): string[] {
  const { notKept: n, days: d } = figures
  if (n === 0) return []
  return [
    `${many(n, 'other photo')} ${are(n)} deleted ${days(d)} ${AFTER_UPLOAD}.`,
    ...unseen(figures),
  ]
}

/** How many shots or photos a line names before it counts the rest. */
const NAMED = 3
/** "DSCF4127", "DSCF4127 and DSCF4130", "DSCF4127, DSCF4130, DSCF4133 and 5 more". */
export function named(names: readonly string[]): string {
  const said = names.slice(0, NAMED)
  if (names.length > NAMED) return `${said.join(', ')} and ${thousands(names.length - NAMED)} more`
  return said.length < 2 ? said.join('') : `${said.slice(0, -1).join(', ')} and ${said.at(-1)}`
}

/** With `disk` the approval itself is refused (docs/api.md §4.22). */
const stopsApproval = ({ kind }: Unfinished): boolean => kind === 'disk'
const namesOf = (photos: readonly Unfinished[]): string => named(photos.map((each) => each.name))

/** "DSCF4127 goes without its edits: its preset, Warm evening, is gone." One line for each cause. */
function without(photos: readonly Unfinished[]): string[] {
  const lines: string[] = []
  const say = (which: readonly Unfinished[], one: string, more: string): void => {
    if (which.length === 0) return
    const goes = which.length === 1 ? 'goes without its edits' : 'go without their edits'
    lines.push(`${namesOf(which)} ${goes}: ${which.length === 1 ? one : more}.`)
  }
  const gone = photos.filter(({ kind }) => kind === 'preset_gone')
  const damaged = photos.filter(({ kind }) => kind === 'preset_damaged')
  const rest = photos.filter((each) => !gone.includes(each) && !damaged.includes(each))
  const called = ([first]: readonly Unfinished[]): string => first?.preset ?? ''
  say(
    gone,
    called(gone) ? `its preset, ${called(gone)}, is gone` : 'its preset is gone',
    'their presets are gone',
  )
  say(
    damaged,
    called(damaged)
      ? `its preset, ${called(damaged)}, is damaged on the server`
      : 'the LUT they need is damaged on the server',
    'the LUTs they need are damaged on the server',
  )
  say(rest, 'they can’t be read', 'they can’t be read')
  return lines
}

/** What becomes of the kept shots' edits, one fact per item. Nothing without edits. */
function edited({ kept, edits }: ApproveFigures): string[] {
  if (edits === undefined) return []
  const { finishing: n, unfinished } = edits
  const refused = unfinished.filter(stopsApproval)
  return [
    ...(refused.length === 0
      ? []
      : [
          `The server can’t approve the roll now: its disk doesn’t give what the edits of ${namesOf(refused)} need.`,
        ]),
    ...(n === 0
      ? []
      : n === 1
        ? [
            `${kept === 1 ? 'It' : '1 of them'} is edited. It gets a finished photo on top of its originals.`,
          ]
        : [
            `${thousands(n)} of them are edited. Each gets a finished photo on top of its originals.`,
          ]),
    ...without(unfinished.filter((each) => !stopsApproval(each))),
  ]
}

/** What to do about edits that can't become a finished photo. */
function aboutEdits({ edits }: ApproveFigures, confirming: boolean): { closing?: string } {
  const unfinished = edits?.unfinished ?? []
  if (unfinished.some(stopsApproval)) {
    return { closing: 'Check that the photos dataset is mounted on the server, then approve.' }
  }
  const [first] = unfinished
  if (!confirming || first === undefined) return {}
  const one = unfinished.length === 1
  const another = unfinished.every(
    ({ kind, preset }) =>
      kind === 'preset_gone' || (kind === 'preset_damaged' && typeof preset === 'string'),
  )
  if (another) {
    return {
      closing: one
        ? `To give ${first.name} another preset, cancel and open Edit.`
        : 'To give them other presets, cancel and open Edit.',
    }
  }
  return { closing: `To change ${one ? 'its' : 'their'} edits, cancel and open Edit.` }
}

/** A roll with no shot kept, before the approval: nothing goes, and all of it is deleted. */
function nothingKept(figures: ApproveFigures): string[] {
  const { total, days: d } = figures
  const every = total === 1 ? 'The 1 photo is' : `All ${thousands(total)} photos are`
  return [
    'Nothing goes to Immich.',
    `${every} deleted ${days(d)} ${AFTER_CLOSE}.`,
    ...unseen(figures),
  ]
}

/** "31 shots are rejected." and when they are deleted, counted from `after`. */
function rejected(n: number, d: number, after: string): string[] {
  if (n === 0) return []
  return n === 1
    ? ['1 shot is rejected.', `The rejected shot is deleted ${days(d)} ${after}.`]
    : [`${many(n, 'shot')} are rejected.`, `Rejected shots are deleted ${days(d)} ${after}.`]
}

/** "All 48 shots are rejected.", "The 1 shot is rejected.": a roll with no shot kept. */
const allRejected = (total: number): string =>
  total === 1 ? 'The 1 shot is rejected.' : `All ${thousands(total)} shots are rejected.`

/** What the header says once a roll is past review: a heading and the facts of the roll. */
export interface ResultCopy extends Omit<ListCopy, 'items'> {
  items: readonly (Fact | NamedFact)[]
}

export const approve = {
  /**
   * The line under the button, before any press. It always gives the count that is deleted.
   * With every shot kept and none edited it holds one fact, so it is one sentence.
   */
  note(figures: ApproveFigures): string | ListCopy {
    const { kept, notKept } = figures
    const heading = 'Approving this roll'
    if (kept === 0) return { heading, items: nothingKept(figures) }
    const edits = edited(figures)
    if (notKept === 0 && edits.length === 0)
      return `Approving sends ${many(kept, 'kept photo')} to Immich and the library.`
    return {
      heading,
      items: [going(figures), ...edits, ...others(figures)],
      ...aboutEdits(figures, false),
    }
  },
  /** The line of the second step. Approving is the one action Undo cannot reverse. */
  confirmNote(figures: ApproveFigures): ListCopy {
    const heading = 'This can’t be undone.'
    if (figures.kept === 0) return { heading, items: nothingKept(figures) }
    return {
      heading,
      items: [going(figures), ...edited(figures), ...others(figures)],
      ...aboutEdits(figures, true),
    }
  },
  confirm: ({ kept }: ApproveFigures): string =>
    kept === 0 ? 'Approve and upload nothing' : `Approve ${shots(kept)}`,
  /** The line of the second confirmation, for a roll with no shot kept. */
  confirmNothingNote: (figures: ApproveFigures): ListCopy => ({
    heading: 'No photo on this roll is kept.',
    items: nothingKept(figures),
    closing: 'Press again to approve.',
  }),
  confirmNothing: 'Approve and keep nothing',
  /** The line above the grid while only the discarded shots show. */
  showing: ({ notKept: n }: ApproveFigures): string =>
    `Showing the ${many(n, 'discarded shot')}. To change a decision, cancel first.`,
  /** Under the button while a change that wasn't saved still has its message on screen. */
  blocked: (unsaved: number): string =>
    unsaved === 1
      ? 'Approve roll is off: 1 change wasn’t saved. Retry it, or dismiss its message, first.'
      : `Approve roll is off: ${unsaved} changes weren’t saved. Retry each, or dismiss its message, first.`,
  /**
   * What became of a roll that is past review, or null while it is in review. One case for
   * each state: a new state does not compile until it has its words here. The counts of a
   * roll past review are what the approval did, read from the files' stages (docs/api.md §4.2).
   * `left` is true once the server took the roll off its list while it was on screen.
   */
  result(roll: RollSummary, left = false): ResultCopy | null {
    const line = finished.line(roll.finished_photos ?? null, roll.state === 'closed', left)
    const photos: NamedFact[] = line === null ? [] : [{ id: 'finished-photos-line', text: line }]
    const figures = approveFigures(roll.counts, roll.retention_days)
    const { total, kept, notKept, days: d } = figures
    switch (roll.state) {
      case 'ingested':
      case 'analysed':
        return null
      case 'approved': {
        // A failed upload is said beside this line, so the shots are then "in the outbox".
        const where =
          roll.upload.status === 'failed' ? 'in the outbox' : 'queued for upload to Immich'
        return {
          heading: 'Approved.',
          items: [
            `${many(kept, 'shot')} ${are(kept)} ${where}.`,
            ...photos,
            ...rejected(notKept, d, AFTER_UPLOAD),
            FINAL,
          ],
        }
      }
      case 'nothing_kept':
        return {
          heading: 'Approved.',
          items: [
            'Nothing goes to Immich.',
            allRejected(total),
            total === 1
              ? `It is deleted ${days(d)} ${AFTER_CLOSE}.`
              : `Rejected shots are deleted ${days(d)} ${AFTER_CLOSE}.`,
            FINAL,
          ],
        }
      case 'uploaded':
        return {
          heading: 'Uploaded.',
          items: [
            `${many(kept, 'shot')} ${are(kept)} in Immich.`,
            ...photos,
            ...(left ? [] : ['The roll isn’t closed yet.']),
            ...rejected(notKept, d, AFTER_CLOSE),
          ],
        }
      case 'closed': {
        const uploaded =
          kept > 0 ? `${many(kept, 'shot')} ${are(kept)} in Immich.` : 'Nothing was uploaded.'
        const aside = roll.set_aside
        if (aside === null) {
          // Nothing is in `_rejected/`: every shot was kept, or the files of the rejected
          // shots are deleted already. `counts.deleted` says which.
          const gone = roll.counts.deleted
          return {
            heading: 'Closed.',
            items: [
              uploaded,
              ...photos,
              gone === 0
                ? 'No shot is rejected.'
                : gone === 1
                  ? 'The 1 rejected shot was deleted.'
                  : `The ${thousands(gone)} rejected shots were deleted.`,
            ],
          }
        }
        // The files' stages say what was set aside, never the decisions (docs/api.md §4.2.1).
        const which =
          kept > 0
            ? aside.shots === 1
              ? '1 shot is rejected.'
              : `${many(aside.shots, 'shot')} are rejected.`
            : allRejected(total)
        const one = kept > 0 ? aside.shots === 1 : total === 1
        return {
          heading: 'Closed.',
          items: [
            uploaded,
            ...photos,
            which,
            {
              before: `${one ? 'Its' : 'Their'} ${many(aside.files, 'file')} ${are(aside.files)} in `,
              code: `${aside.path}/`,
              after: ' on the server.',
            },
            `${aside.files === 1 ? 'It is' : 'They are'} deleted on ${localDay(aside.delete_after)}.`,
          ],
          closing: 'To rescue one, copy it out of that folder before then.',
        }
      }
      default:
        return unreachable(roll.state)
    }
  },
} as const

/** The kinds that stop a photo before there is a file of it. The others can come later too. */
const NOT_MADE: ReadonlySet<FinishedPhotoFault> = new Set<FinishedPhotoFault>([
  'program',
  'no_room',
  'memory',
  'preset_gone',
  'preset_damaged',
  'original',
  'no_picture',
  'recipe',
])
const finishedPhotos = (n: number): string => many(n, 'finished photo')

/** How many finished photos are still to come: being made, or waiting. */
export const toCome = ({ making, waiting }: FinishedPhotos): number => making + waiting

/** What the message about the failed photos says of the roll they are from. */
export interface FailedOn {
  state: RollState
  /** False when immich-go left an original of one of them out of the upload. */
  originalsInImmich: boolean
}

/**
 * The finished photos of a roll's edits, once it is approved (components/ApproveRoll/README.md, "The
 * finished photos"): one line in the result while they are made, and a message with "Try again" when
 * some could not be made. Everything here is from `finished_photos` (docs/api.md §4.22).
 */
export const finished = {
  /**
   * The line in the result. Null when there is nothing to say in it: no finished photo, or only
   * failed ones left, which have the message.
   */
  line(photos: FinishedPhotos | null, closed: boolean, left = false): string | null {
    if (photos === null) return null
    const { in_immich: there, making, waiting, failed } = photos
    const total = there + making + waiting + failed
    const rest = toCome(photos)
    if (total === 0 || (rest === 0 && failed > 0)) return null
    const alone = total === 1
    if (rest === 0) {
      return alone ? 'The finished photo is in Immich.' : `${finishedPhotos(total)} are in Immich.`
    }
    if (left) {
      const were = alone
        ? 'The finished photo wasn’t in Immich yet'
        : there === 0
          ? `None of the ${finishedPhotos(total)} was in Immich yet`
          : `${thousands(there)} of ${finishedPhotos(total)} ${there === 1 ? 'was' : 'were'} in Immich`
      return `${were} when the server took this roll off its list. The server goes on with ${rest === 1 ? 'it' : 'them'}.`
    }
    if (!closed) {
      return `${finishedPhotos(rest)} ${rest === 1 ? 'is' : 'are'} made once the roll is closed.`
    }
    const until = photos.waits_until === null ? null : clock(photos.waits_until)
    /** What the waiting ones do. */
    const wait = (verb: 'wait' | 'waits'): string =>
      until === null ? verb : `${verb} until ${until}, while the server’s disks sleep`
    // Its service does not come, so nothing is on its way.
    const stands = until !== null || photos.not_started !== null
    if (alone) {
      if (making > 0) return 'The finished photo is being made.'
      if (until !== null) return `The finished photo ${wait('waits')}.`
      return stands
        ? 'The finished photo waits to be made.'
        : 'The finished photo is on its way to Immich.'
    }
    const so =
      there === 0
        ? `None of the ${finishedPhotos(total)} is in Immich yet.`
        : `${thousands(there)} of ${finishedPhotos(total)} ${are(there)} in Immich.`
    if (making > 0 && waiting > 0) {
      return `${so} ${making} ${are(making)} being made, and ${thousands(waiting)} ${wait(waiting === 1 ? 'waits' : 'wait')}.`
    }
    const which =
      failed > 0
        ? thousands(rest)
        : rest === 1
          ? 'The last one'
          : there === 0
            ? 'They'
            : `The other ${thousands(rest)}`
    if (making > 0) return `${so} ${which} ${are(making)} being made.`
    return `${so} ${which} ${stands ? wait(rest === 1 ? 'waits' : 'wait') : `${are(rest)} on ${rest === 1 ? 'its' : 'their'} way`}.`
  },
  /** What a screen reader hears when the last one arrives while the page is open. */
  allThere: (n: number): string =>
    n === 1 ? 'The finished photo is in Immich.' : `All ${finishedPhotos(n)} are in Immich.`,

  /** The message for the ones that failed. Each has its name and the server's reason under it. */
  failed(photos: FinishedPhotos, on: FailedOn): ErrorCopy {
    const failures = photos.failures
    const n = failures.length
    const one = n === 1
    const kinds = new Set(failures.map(({ kind }) => kind))
    const all = (which: (kind: FinishedPhotoFault) => boolean): boolean => [...kinds].every(which)
    const what = all((kind) => NOT_MADE.has(kind))
      ? 'couldn’t be made'
      : all((kind) => kind === 'in_trash')
        ? `${are(n)} in Immich’s trash`
        : `${one ? 'isn’t' : 'aren’t'} in Immich`
    const their = one ? 'Its' : 'Their'
    const originals = whereOriginalsAre(on, kinds)
    const there = photos.in_immich
    const stuck = failures.filter((each) => !each.can_retry)
    return {
      failed: `${finishedPhotos(n)} ${what}.`,
      items: [
        ...(originals === null ? [] : [`${their} originals ${originals}.`]),
        // A damaged row in the catalogue has this kind, and nobody knows its edits then.
        ...(kinds.has('no_picture') ? [] : [`${their} edits are kept.`]),
        // While others are to come, the result's line counts these.
        ...(there === 0 || toCome(photos) > 0
          ? []
          : [`${there} other finished ${there === 1 ? 'photo is' : 'photos are'} in Immich.`]),
        ...byItself(photos),
      ],
      ...(stuck.length === 0 ? {} : { closing: noHelp(stuck, n) }),
    }
  },
  /** The service that makes them does not come. The server's sentences, and what is safe. */
  notStarted: ({ message, hint }: { message: string; hint: string }, on: FailedOn): ErrorCopy => {
    const originals = whereOriginalsAre(on, new Set())
    return {
      failed: message,
      items: [
        ...(originals === null ? [] : [`The originals ${originals}.`]),
        'The edits are kept.',
      ],
      hint,
    }
  },
  retry: 'Try again',
  retrying: 'Trying again…',
  /** The toast after the press. It is one sentence. */
  retried: (n: number): string =>
    n === 0
      ? 'No finished photo was left to try again.'
      : `Put ${finishedPhotos(n)} back in the queue.`,
  /** The press that did not get through, or that the server refused. */
  notRetried: (why: 'silent' | 'late' | { serverSays: string }): ErrorCopy => {
    if (why === 'late') {
      return {
        failed: 'It isn’t known whether the server tries again.',
        items: [SERVER_LATE, 'A second press does no harm.'],
      }
    }
    const failed = 'No photo was tried again.'
    return why === 'silent'
      ? {
          failed,
          items: [SERVER_SILENT, 'Nothing is lost.'],
          closing: 'Check that image-roll is running on the server, then try again.',
        }
      : { failed, items: ['Nothing is lost.'], reason: why.serverSays }
  },
  more: (n: number): string => `and ${n} more`,
  showAll: (n: number): string => `Show all ${n} photos`,
  /** How many failed ones show before "Show all". */
  shown: 10,
} as const

/** "are in Immich and in the library". Only what is true of every failed one, or null. */
function whereOriginalsAre(
  { state, originalsInImmich }: FailedOn,
  kinds: ReadonlySet<FinishedPhotoFault>,
): string | null {
  if (state === 'approved') return 'go to Immich all the same'
  // The kind `original`: the library's copy is gone, or is not what it was.
  const places = [
    ...(originalsInImmich ? ['in Immich'] : []),
    ...(state === 'closed' && !kinds.has('original') ? ['in the library'] : []),
  ]
  return places.length === 0 ? null : `are ${places.join(' and ')}`
}

/** Which ones the server tries again with nobody's help, and from when: not in the quiet hours. */
function byItself({ failures, waits_until: until }: FinishedPhotos): string[] {
  const times = failures.flatMap(({ next_try_at: at }) => (at === null ? [] : [Date.parse(at)]))
  if (times.length === 0) return []
  const n = times.length
  const which =
    failures.length === 1 ? 'it' : n === failures.length ? 'them' : `${thousands(n)} of them`
  const next = Math.min(...times)
  if (until !== null && Date.parse(until) >= next) {
    return [`The server tries ${which} again by itself, after ${clock(until)}.`]
  }
  if (next <= Date.now()) return [`The server tries ${which} again by itself, with its next run.`]
  const at = new Date(next).toISOString()
  const day = localDay(at)
  const when = `${day === localDay(new Date().toISOString()) ? '' : `${day}, `}${localClock(at)}`
  return [`The server tries ${which} again by itself, after ${when}.`]
}

/** For those that Try again leaves as they are: their reasons say what helps. */
function noHelp(stuck: readonly FinishedPhotoFailure[], all: number): string {
  const one = stuck.length === 1
  const which = stuck.length === all ? '' : ` ${named(stuck.map((each) => each.name))}`
  return `Trying again won’t help${which}. The ${one ? 'reason below says' : 'reasons below say'} what will.`
}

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
  detail(n: number, archived: boolean): Facts {
    const one = n === 1
    const what = one
      ? 'The upload didn’t put it in Immich.'
      : 'The upload didn’t put them in Immich.'
    if (archived) {
      return one
        ? {
            items: [what, 'It’s in the library with the other kept files.'],
            closing: 'To put it in Immich, upload it from there by hand.',
          }
        : {
            items: [what, 'They’re in the library with the other kept files.'],
            closing: 'To put one in Immich, upload it from there by hand.',
          }
    }
    return one
      ? {
          items: [
            what,
            'It goes into the library with the other kept files when the roll is closed.',
            'The list gives its path in the roll.',
          ],
          closing: 'Once it’s there, upload it by hand to put it in Immich.',
        }
      : {
          items: [
            what,
            'They go into the library with the other kept files when the roll is closed.',
            'The list gives their paths in the roll.',
          ],
          closing: 'Once they’re there, upload one by hand to put it in Immich.',
        }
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

/** The three states of a shot, as every screen writes them. */
export const STATE_WORDS: Readonly<Record<FoundState, string>> = {
  kept: 'Kept',
  rejected: 'Rejected',
  not_viewed: 'Not viewed',
}

/**
 * What a refused write was about: a decision, a shot's stars (mockup 261216-star-ratings), or R and A
 * (mockup 261228-turn-and-auto). A rating is a keep too, but its message names the stars, which is
 * what the reviewer pressed.
 */
export type RefusedKind = Decision | 'stars' | 'turn' | 'exposure'

const REFUSED: Record<RefusedKind, string> = {
  keep: 'Keep wasn’t saved',
  undecided: 'Change wasn’t saved',
  stars: 'Stars weren’t saved',
  turn: 'Turn wasn’t saved',
  exposure: 'Exposure wasn’t set',
}

/**
 * A kept shot's stars, 1 to 5 (mockup 261216-star-ratings, John's picks of 2026-12-16). Always a
 * figure and "stars", "1 star" for one.
 */
export const stars = {
  count: (n: number): string => (n === 1 ? '1 star' : `${n} stars`),
  /** The shot detail's section. */
  heading: 'Stars',
  /** A rating control's name for a screen reader: "Stars for DSCF4128". */
  control: (name: string): string => `Stars for ${name}`,
} as const

/** "the 3 stars", "the star". */
const theStars = (n: number): string => (n === 1 ? 'the star' : `the ${n} stars`)

export const tile = {
  score: 'Score',
  /** The app's tip: the best of its group. The reviewer is the one who picks. */
  suggested: 'Suggested',
  /** The analysis saw a clear failure. A hint, never a state. */
  suggestedSkip: 'Suggested skip',
  notScored: 'Not scored',
  notScoredYet: 'Not scored yet',
  noPreview: 'No preview',
  previewFailed: 'Preview didn’t load.',
  retryPreview: 'Retry preview',
  /** In the photo's place on a closed roll, for a shot whose files are in `_rejected/`. */
  setAside: 'Set aside',
  /** In the photo's place once those files are deleted. */
  deleted: 'Deleted',
  /** The caption's line for a change the server refused: "Keep wasn’t saved", "Stars weren’t saved". */
  refused: (kind: RefusedKind): string => REFUSED[kind],
  rank: (rank: number, of: number): string => `${rank} of ${of}`,
} as const

export const keys = {
  move: 'Move',
  nextAndPrevious: 'Next and previous',
  keep: 'Keep',
  /** X, and U: no keep, no stars, and viewed. */
  reject: 'Reject',
  /** 1 to 5: the stars, which keep the shot too. */
  rate: 'Rate',
  open: 'Open',
  /** E: the large view (mockup 261213-keyboard-review-flow, 2A). */
  fullScreen: 'Full screen',
  /** R and A, in the large view's bar (mockup 261228-turn-and-auto, 1B). */
  turn: 'Turn',
  autoExposure: 'Auto exposure',
  back: 'Back',
  commands: 'Commands',
  run: 'Run',
  close: 'Close',
  undo: 'Undo',
  redo: 'Redo',
  /** ?: the shortcut sheet. */
  shortcuts: 'Shortcuts',
  /** /: the search panel. */
  search: 'Search',
  /** Between the steps of a sequence, "G then R", and between alternatives, "L or →". */
  then: 'then',
  or: 'or',
  /** Between the ends of a range of keys: "1 to 5". */
  to: 'to',
  /** After G: Esc ends the wait. */
  cancel: 'Cancel',
} as const

export const actions = {
  keepShot: 'Keep shot',
  /** X or U, in the shortcut sheet. */
  rejectShot: 'Reject shot',
  /** The same on a kept shot, on a button and in the palette. */
  clearKeep: 'Clear keep',
  /** 1 to 5: the shortcut sheet's row. */
  rateShot: 'Rate shot',
  /** The palette's row for each rating: "Rate shot 3 stars". */
  rateShotWith: (n: number): string => `Rate shot ${stars.count(n)}`,
  /** 0: the stars go and the shot stays kept. */
  clearStars: 'Clear stars',
  openShot: 'Open shot',
  nextShot: 'Next shot',
  previousShot: 'Previous shot',
  /** R and A: saved at once, and the shot stays. */
  turnPhoto: 'Turn photo',
  autoExposure: 'Auto exposure',
  /** ⌘Z and ⇧⌘Z: whatever the last action was. */
  undo: 'Undo',
  redo: 'Redo',
  keepSuggested: 'Keep suggested photos',
  /** How the sheet shows (mockup 261229-rows-and-picks). */
  largerPhotos: 'Larger photos',
  smallerPhotos: 'Smaller photos',
  showKeptOnly: 'Show kept only',
  showAllPhotos: 'Show all photos',
  rowPerGroup: 'Give each group its own row',
  shareRows: 'Let groups share a row',
  openSuggestions: 'Open suggestions',
  closeSuggestions: 'Close suggestions',
  backToSheet: 'Back to contact sheet',
  showRolls: 'Show rolls',
  logOut: 'Log out',
  switchTheme: (to: 'light' | 'dark'): string => `Switch to ${to} theme`,
  /** E: the focused shot over the whole window. */
  viewLarge: 'View full screen',
  /** Esc in the large view: back to where E was pressed. */
  leaveLarge: 'Leave full screen',
  /** G then R. */
  rollList: 'Roll list',
  /** G then C: the contact sheet of the last roll open. */
  contactSheet: 'Contact sheet',
  /** ⇧J and ⇧K. */
  nextRoll: 'Next roll',
  previousRoll: 'Previous roll',
  /** ?, and the palette's Help row. */
  keyboardShortcuts: 'Keyboard shortcuts',
  fullScreen: 'Full screen',
  shotBelowOrAbove: 'Shot below or above',
  /** O, S and D: a layer of the composition overlay, one at a time. */
  overlayObjects: 'Show or hide objects',
  overlayMask: 'Show or hide the subject mask',
  overlayDepth: 'Show or hide depth',
} as const

/** The shortcut sheet (components/ShortcutSheet/README.md, mockup 261213-shortcut-sheet). */
export const shortcuts = {
  title: 'Keyboard shortcuts',
  find: 'Find a shortcut',
  placeholder: 'full screen',
  close: 'Close',
  groups: {
    moving: 'Moving',
    deciding: 'Deciding',
    viewing: 'Viewing',
    going: 'Going to',
    editing: 'Editing',
    cropping: 'Cropping',
    presets: 'Presets',
    define: 'Define preset',
    app: 'App',
  },
  /** The notes under a row's name, where a key works on one screen only or does more. */
  notes: {
    contactSheet: 'Contact sheet',
    thenNext: 'Then moves to the next shot',
    rate: '1 to 5 stars. Keeps the shot too. Then moves to the next shot',
    clearStars: 'The shot stays kept. Then moves to the next shot',
    reject: 'Clears a keep and its stars too. Then moves to the next shot',
    rows: 'Contact sheet. Off, groups share a row',
    approve: '⏎ approves, Esc cancels',
    turn: 'A quarter clockwise',
    undo: 'Your last action, whatever it was',
    leaveLarge: 'E or Esc to leave',
    /** Back to contact sheet: Esc in the shot view, G there and in full screen (call 88). */
    backToSheet: 'Shot view and full screen. G also starts Going to',
    lastRoll: 'The last roll open',
    rollOrder: 'In the roll list’s order',
    thisList: 'This list',
    everyCommand: 'Every command, with a key or without',
    /** O, S and D: on a photo that has an overlay. */
    overlay: 'Overlay. The same key again hides it',
    hold: 'Or hold to look',
    spot: 'At 4×',
    /** S, F, L and H, and the zoom in the view that defines a preset. */
    defineView: 'With a photo open',
    /** The arrows on a point of the curve. */
    onCurve: 'On the curve. With ⇧ by 10',
    onCurvePoint: 'On the curve',
    zoomed: 'When zoomed',
  },
  none: (query: string): string => `No shortcut matches “${query}”.`,
  /** After the nothing-found line, before the palette's keycap. */
  noneWhere: 'Every command, with a key or without, is in Commands:',
  /** Announced as the filter narrows. */
  found: (n: number): string => (n === 1 ? '1 shortcut' : `${n} shortcuts`),
} as const

/** The large view (components/LargeView/README.md). */
export const large = {
  /** The dialog's name: "DSCF4133, full screen". */
  label: (name: string): string => `${name}, full screen`,
  /** "Group 8 · 1 of 4" */
  place: (groupName: string, index: number, of: number): string =>
    `${groupName} · ${index} of ${of}`,
  /** What the bar's L and H buttons do, for a screen reader. */
  next: 'Next shot',
  previous: 'Previous shot',
} as const

/** What a shot is, in a toast: "is kept", "is kept with 3 stars", "is rejected", "has no mark". */
const isNow = (now: FoundState, rating: number | null, many = false): string => {
  if (now === 'not_viewed') return many ? 'have no mark' : 'has no mark'
  const what = now === 'kept' && rating !== null ? `kept with ${stars.count(rating)}` : now
  return `${many ? 'are' : 'is'} ${what}`
}
const steppedWord = (redone: boolean): string => (redone ? 'Redone.' : 'Undone.')

export const toast = {
  /**
   * "Kept DSCF4135.", "Cleared the keep on DSCF4135.": one shot is named, because focus has moved
   * on to the next shot by the time the toast shows. Many shots at once are counted: "Kept 3 shots."
   */
  decided: (decision: Decision, names: readonly string[], stars: number | null = null): string => {
    const what = names.length === 1 ? names[0]! : shots(names.length)
    if (decision === 'keep') return `Kept ${what}.`
    // The keep of a rated shot takes its stars with it.
    return names.length === 1 && stars !== null
      ? `Cleared the keep and ${theStars(stars)} on ${what}.`
      : `Cleared the keep on ${what}.`
  },
  /**
   * A star key, or 0 (mockup 261216-star-ratings, the words). "Kept DSCF4128 with 3 stars." on a
   * shot not kept before, "Rated DSCF4128 3 stars." on a keeper, and for 0 "Cleared the stars on
   * DSCF4128.", "the star" for one. `from` is the rating the shot had, `to` the new one.
   */
  rated: (name: string, wasKept: boolean, from: number | null, to: number | null): string => {
    if (to === null) return `Cleared ${from === 1 ? 'the star' : 'the stars'} on ${name}.`
    return wasKept ? `Rated ${name} ${stars.count(to)}.` : `Kept ${name} with ${stars.count(to)}.`
  },
  /**
   * "Undone. DSCF4135 has no mark again.", "Undone. DSCF4136 is rejected again.", "Undone. DSCF4128 is
   * kept with 3 stars again.", and after a redo "Redone. DSCF4129 is kept again."
   */
  undoneOne: (
    name: string,
    now: FoundState,
    rating: number | null = null,
    redone = false,
  ): string => `${steppedWord(redone)} ${name} ${isNow(now, rating)} again.`,
  /** "Undone. 3 shots have no mark again." When they differ, `now` is null. */
  undoneMany: (n: number, now: FoundState | null, redone = false): string =>
    now === null
      ? `${steppedWord(redone)} ${shots(n)} are ${redone ? 'changed again' : 'back as they were'}.`
      : `${steppedWord(redone)} ${shots(n)} ${isNow(now, null, true)} again.`,
  /**
   * An undo of a press that changed no decision and moved on. Where that press drew the cross, the
   * undo takes it away: "Back to DSCF4136. It has no mark again."
   */
  backTo: (name: string, now: FoundState, rating: number | null): string =>
    now === 'not_viewed'
      ? `Back to ${name}. It has no mark again.`
      : `Back to ${name}. It was ${isNow(now, rating).slice(3)} already.`,
  /** The redo of such a press. */
  movedOn: (name: string): string => `Moved on from ${name}.`,
  /**
   * An undo that takes back nothing. `dropped`: it was pressed after a decision that then failed, and
   * was meant to follow it. `needless`: before the answer to an A, say, that had nothing to change.
   */
  noUndo: {
    nothing: 'Nothing to undo.',
    dropped: 'Nothing was undone, because a change before it wasn’t saved.',
    needless: 'Nothing was undone, because the press before it changed nothing.',
  },
  noRedo: {
    nothing: 'Nothing to redo.',
    dropped: 'Nothing was redone, because a change before it wasn’t saved.',
    needless: 'Nothing was redone, because the press before it changed nothing.',
  },
  readOnly: 'Decisions on this roll can no longer change.',
  /** P, U or ⌘Z between the two presses of Approve roll. The confirm line stays as it was read. */
  confirming: 'Approve roll is waiting for its second press. Cancel it to change a decision.',
  /** What a screen reader calls the place toasts appear. */
  label: 'Notification',
  /** How to do it for someone who cannot reach the button in time. */
  undoAlt: 'Press Z to undo',
  redoAlt: 'Press Shift Z to redo',
} as const

/** The edits of one photo: the way in, and the Edit view (components/EditView/README.md). */
export const edit = {
  /** The button and the palette row. */
  shot: 'Edit shot',
  /** The shortcut bar's verb. */
  key: 'Edit',
  /** Its key, ⇧E, as a keycap with its name for a screen reader (call 66). */
  keycap: { k: '⇧E', name: 'Shift E' },
  /** ⇧E on a video. */
  noVideos: 'Videos aren’t edited.',
  /** The tag on a photo that is drawn with its edits, and the word in a tile's name. */
  tag: 'Edited',
  /** In its place while the picture is made from the JPG: on a tile, and on a large photo. */
  quickTile: 'Quick version',
  quick: 'Edited, quick version',
  /** In its place, and on a search row, while the plain photo stands in for a reason. */
  notShown: 'Edit not shown',
  /** The panel, its tabs and the palette's heading. */
  label: 'Edits',
  heading: 'Edit',
  tabs: { preset: 'Preset', light: 'Light', curve: 'Curve' },
  phoneTabs: {
    preset: 'Preset',
    light: 'Light',
    curve: 'Curve',
    clipping: 'Clipping',
    crop: 'Crop',
  },

  cancel: 'Cancel',
  save: 'Save edits',
  saving: 'Saving…',
  /** The count of what is not saved, in the head. */
  unsaved: (n: number): string => (n === 0 ? 'No changes' : `${count(n, 'change')} not saved`),

  file: 'File',
  /** The quarter turns, in the shot view's list. */
  turned: 'Turned',
  preset: 'Preset',
  none: 'None',
  off: {
    no_raw: 'Off: no RAW file',
    no_preset_fits: 'Off: another camera',
    damaged: 'Off: damaged on the server',
  },
  noPreset: 'No preset',

  crop: 'Crop',
  notCropped: 'Not cropped',
  cropPhoto: 'Crop photo',
  original: 'Show original',
  reset: 'Reset edits',
  /** The line above the photo when it is not the edited one. */
  showing: {
    original: (format: string | null): string =>
      format === null ? 'Showing the original' : `Showing the original, the camera’s ${format}`,
    clipped: 'Showing what is clipped',
  },
  /** Before the first change of a tone, while the photo is on its JPG. */
  firstChange: 'The first change switches to the RAW file, and the camera’s look goes.',

  /** The button beside the name "Exposure". Its name for a screen reader is that of A. */
  auto: 'Auto',
  /** What it is for, heard after it: beside the slider the eye has the word already. */
  autoOf: 'exposure',

  names: {
    exposure: 'Exposure',
    contrast: 'Contrast',
    shadows: 'Shadows',
    highlights: 'Highlights',
    straighten: 'Straighten',
    vertical: 'Vertical',
    horizontal: 'Horizontal',
  },
  hints: {
    exposure: 'Right makes the whole photo lighter.',
    contrast: 'Right spreads all tones further apart.',
    shadows: 'Right makes the dark parts lighter.',
    highlights: 'Left makes the bright parts darker.',
    straighten: 'Right turns the photo clockwise.',
    vertical: 'Right makes the top wider: for a building that leans back.',
    horizontal: 'Right makes the right side taller.',
  },

  /** Crop mode. */
  ratio: 'Ratio',
  size: 'Size',
  swap: { portrait: 'Swap to portrait', landscape: 'Swap to landscape' },
  resetCrop: 'Reset crop',
  applyCrop: 'Apply crop',
  /** The crop's own name: "Crop, 5410 × 4057". */
  cropBox: (size: string | null): string => (size === null ? 'Crop' : `Crop, ${size}`),
  /** Heard after a turn in crop mode: how the photo lies now, by the degrees of the shot view's list. */
  heardTurn: (degrees: string | null): string =>
    degrees === null ? 'Not turned.' : `Turned ${degrees} clockwise.`,
  handles: {
    nw: 'Top left corner of the crop',
    n: 'Top edge of the crop',
    ne: 'Top right corner of the crop',
    e: 'Right edge of the crop',
    se: 'Bottom right corner of the crop',
    s: 'Bottom edge of the crop',
    sw: 'Bottom left corner of the crop',
    w: 'Left edge of the crop',
  },

  /** One photo's curve and points (components/ToneCurve and ClippingControls, "one photo"). */
  curve: {
    photo: 'This photo',
    /** What the preset makes of the tone under "In". */
    alone: (preset: string, tone: number | null): string =>
      tone === null ? `${preset} gives no tone here.` : `${preset} alone gives ${tone} here.`,
    /** A curve's row in the detail's list: "2 points". */
    points: (n: number): string => (n === 0 ? 'Changed' : count(n, 'point')),
  },
  /** After a point's value: "20 · from Warm evening", "45 · Warm evening 20". */
  point: {
    /** `own` is null where the value is the preset's. */
    beside: (
      preset: string,
      itsPoint: number,
      own: number | null,
    ): [before: string, name: string, after: string] | null => {
      if (own === null) return itsPoint === 0 ? null : ['from', preset, '']
      if (own === 0 && itsPoint === 0) return null
      return ['', preset, itsPoint === 0 ? 'off' : String(itsPoint)]
    },
  },

  /** The notices at the top of the panel (components/PanelNotice/README.md). */
  notice: {
    /** `presets` is false for a camera that no preset fits: only tones wait then. */
    preparing: (presets: boolean, kept: boolean): ListCopy => ({
      heading: 'Preparing the RAW file',
      items: [
        'It takes about a minute, once for each photo.',
        ...(kept ? [KEPT_WAITS] : []),
        presets ? WAIT_FOR_BOTH : WAIT_FOR_TONES,
      ],
    }),
    analysis: (done: number, total: number, presets: boolean, kept: boolean): ListCopy => ({
      heading: 'The RAW file waits for an analysis',
      items: [
        `The server is analysing another roll: ${done} of ${shots(total)}.`,
        'The RAW file comes next, by itself.',
        ...(kept ? [KEPT_WAITS] : []),
        presets ? WAIT_FOR_BOTH : WAIT_FOR_TONES,
      ],
    }),
    /** `silent`: no answer came, so there is no reason of the server's to show. */
    failed: (kept: boolean, silent: boolean): ListCopy => ({
      heading: 'The RAW file couldn’t be prepared.',
      items: [
        ...(silent ? [SERVER_SILENT] : []),
        'The original is safe on the server.',
        ...(kept ? ['The saved edit is kept. It can’t be shown now.'] : []),
        'Crop still works.',
      ],
      ...(silent ? { closing: CHECK_RUNNING } : {}),
    }),
    retry: 'Retry RAW file',
    ready: 'The RAW file is ready.',
    noRaw: (name: string, format: string): ListCopy => ({
      heading: 'Presets need a RAW file',
      items: [`${name} has only a ${format} file.`, 'Tones and crop work on it.'],
    }),
    otherCamera: (name: string, camera: string | null, ready: boolean): ListCopy => ({
      heading: 'No preset fits this camera',
      items: [
        'The presets are made for another camera.',
        ...(camera === null ? [] : [`${name} is from a ${camera}.`]),
        ready ? 'Tones and crop work on it.' : TONES_NEED_RAW,
      ],
    }),
    check: (name: string, format: string): ListCopy => ({
      heading: 'Check the crop',
      items: [
        `The ${format} and the RAW file of ${name} couldn’t be lined up.`,
        'The RAW file may show a little more or less of the scene.',
        'Presets and tones work.',
      ],
    }),
    /** Some LUTs of this camera are damaged. The server's reason under it names their presets. */
    damaged: (ready: boolean): ListCopy => ({
      heading: 'Check the presets',
      items: [
        'The server has damaged LUTs for this camera.',
        'A preset with a damaged LUT isn’t in the list.',
        ready ? 'Tones and crop work.' : TONES_NEED_RAW,
      ],
    }),
    /** `why`: no answer came, another tab saved first, or the server said no and gives its reason. */
    notSaved: (name: string, why: 'silent' | 'elsewhere' | 'refused'): ListCopy => ({
      heading: `The edits on ${name} weren’t saved.`,
      items: [
        ...(why === 'silent' ? [SERVER_SILENT] : []),
        ...(why === 'elsewhere' ? ['They were changed in another tab since you opened them.'] : []),
        'They are still here, as you set them.',
      ],
      ...(why === 'silent'
        ? { closing: 'Check that image-roll is running on the server, then save again.' }
        : {}),
      ...(why === 'elsewhere' ? { closing: 'Save again to put yours in their place.' } : {}),
    }),
    /** A, when no figure came. `silent`: no answer came. */
    notExposed: (name: string, silent: boolean): ListCopy => ({
      heading: `The exposure of ${name} wasn’t set.`,
      items: [...(silent ? [SERVER_SILENT] : []), 'The slider is where it was.'],
    }),
  },

  /** The browser could not draw the photo. */
  notDrawn: (name: string, why: 'preset' | 'damaged' | 'browser'): ListCopy => ({
    heading: `The edits on ${name} can’t be shown.`,
    items: [
      why === 'preset'
        ? 'Its preset is not there any more.'
        : why === 'damaged'
          ? 'Its preset can’t be used now.'
          : 'The browser couldn’t draw them.',
      'The original is safe on the server.',
      'The edits are still here, as you set them.',
    ],
  }),
  drawAgain: 'Try again',

  toast: {
    saved: (name: string): string => `Saved the edits on ${name}.`,
    /** The server had it so already: another tab saved the same, say. */
    alreadySaved: (name: string, edited: boolean): string =>
      `${name} already had ${edited ? 'these' : 'no'} edits.`,
    undone: (name: string, edited: boolean): string =>
      `Undone. ${name} has ${edited ? 'its earlier edits' : 'no edits'} again.`,
    redone: (name: string, edited: boolean): string =>
      `Redone. ${name} has ${edited ? 'its later edits' : 'no edits'} again.`,
    /** In crop mode the steps are the crop's own. */
    nothingToUndoInCrop: 'Nothing to undo in this crop.',
    nothingToRedoInCrop: 'Nothing to redo in this crop.',
    /** R and A. They name the shot, though it stays on screen. */
    turned: (name: string): string => `Turned ${name} a quarter clockwise.`,
    exposed: (name: string, stops: string): string => `Set the exposure of ${name} to ${stops}.`,
    /** Nothing was saved, so there is no Undo. */
    exposedAlready: (name: string): string => `The exposure of ${name} needed no change.`,
    /** The photo is dark, and has to stay so (call 169). */
    exposedNot: (name: string): string =>
      `${name} stays as it is: a lighter exposure would turn too much of it white.`,
    discarded: (n: number, name: string): string => `Discarded ${count(n, 'change')} on ${name}.`,
    /** A save that failed after its view was left. `why` is a whole sentence. */
    notSaved: (name: string, why: string): string => `The edits on ${name} weren’t saved. ${why}`,
    why: {
      silent: 'The server didn’t answer.',
      elsewhere: 'They were changed in another tab.',
      loggedOut: 'You were logged out.',
    },
    open: 'Open edits',
    reset: (name: string): string => `Reset the edits on ${name}.`,
    usesRaw: (name: string): string => `${name} now uses its RAW file, without the camera’s look.`,
    usesCamera: (name: string, format: string): string =>
      `${name} shows the camera’s ${format} again.`,
  },

  /** The ShortcutBar's words. */
  keys: {
    preset: 'Preset',
    nextTab: 'Next tab',
    choose: 'Choose',
    adjust: 'Adjust',
    clipping: 'Clipping',
    crop: 'Crop',
    original: 'Original',
    undo: 'Undo',
    save: 'Save',
    cancel: 'Cancel',
    move: 'Move',
    further: 'Move further',
    sliders: 'Straighten, Vertical, Horizontal',
    turn: 'Turn',
    autoExposure: 'Auto exposure',
    ratio: 'Ratio',
    swap: 'Swap',
    resetCrop: 'Reset crop',
    apply: 'Apply',
    back: 'Back',
  },
  /** The shortcut sheet's rows. */
  actions: {
    slide: 'Move the slider',
    choose: 'Choose a slider or preset',
    preset: 'Preset tab',
    nextTab: 'Next tab',
    putBack: 'Put the slider back',
    clipping: 'Show or hide the clipped tones',
    original: 'Show the original',
    moveCrop: 'Move the crop',
    nextRatio: 'Next ratio',
    swap: 'Swap portrait and landscape',
    leaveCrop: 'Back to the edits',
  },
  notes: {
    slide: 'With ⇧ by 5 steps',
    putBack: 'To 0, or to the preset’s point',
    cancel: 'Undo brings the changes back',
    moveCrop: 'With ⇧ further. Or the slider in focus',
    leaveCrop: 'Puts the crop back',
    undo: 'One change at a time, in crop mode too',
  },
} as const

export const detail = {
  about: 'About this shot',
  score: 'Score',
  rank: 'Rank in its group',
  reasons: 'Reasons',
  noReasons: 'No problems found.',
  signals: 'Signals',
  files: 'Files',
  edits: 'Edits',
  videosNotScored: 'Videos are not scored.',
  notScored: 'Not scored',
  notScoredYet: 'Not scored yet',
  noPreview: 'No preview',
  setAside: 'Set aside',
  deleted: 'Deleted',
  /** Under "Deleted": the shot was rejected, and its files are gone. */
  deletedWhy: [
    'This shot was rejected.',
    'Its files were deleted after the roll was closed.',
  ] as readonly Fact[],
  /** Under "Set aside": where the shot's files are, and the day they are deleted. */
  setAsideWhere: (path: string, deleteAfter: string): readonly Fact[] => [
    { before: 'The files are in ', code: `${path}/`, after: ' on the server.' },
    `They are deleted on ${localDay(deleteAfter)}.`,
  ],
  loading: 'Loading…',
  /** "Group 8 · Similar · shot 1 of 4" */
  where: (groupName: string, kind: string | null, index: number, of: number): string =>
    [groupName, kind, `shot ${index} of ${of}`].filter((part) => part !== null).join(' · '),
} as const

/** The overlay's three layers, as lib/overlay.ts names them. */
export type OverlayLayerId = 'objects' | 'mask' | 'depth'
type Role = 'subject' | 'supporting' | 'competing'
type Band = 'foreground' | 'middle' | 'background'
type Side = 'top' | 'right' | 'bottom' | 'left'

/** A box's tag names its role alone: the detector's class names misled (D33, D37). */
const ROLE_WORDS: Record<Role, string> = {
  subject: 'Subject',
  supporting: 'Supports',
  competing: 'Competes',
}
const BAND_WORDS: Record<Band, string> = {
  foreground: 'Foreground',
  middle: 'Middle',
  background: 'Background',
}
const LAYER_IN_NAME: Record<OverlayLayerId, string> = {
  objects: 'the objects',
  mask: 'the subject mask',
  depth: 'the depth',
}
/** The depth layer's two sets of colours, as Settings and the legend name them (D36, D39). */
type DepthColours = 'hues' | 'ramp'
const percent = (share: number): string => `${Math.round(share * 100)}%`

/**
 * The composition overlay (components/CompositionOverlay/README.md, mockups
 * 261218-composition-overlay, A, and 261218-overlay-depth-fill). It explains a score; no word of
 * it says what to keep or skip.
 */
export const overlay = {
  /** The row's name, and the group's name for a screen reader. */
  heading: 'Overlay',
  layers: {
    objects: 'Objects',
    mask: 'Subject mask',
    depth: 'Depth',
  } satisfies Record<OverlayLayerId, string>,
  /** A reason's button: "Show" or "Hide" before its layer's key. */
  show: 'Show',
  hide: 'Hide',
  /** A reason's button's name: "Subject cut off, show the subject mask". */
  reasonName: (reason: string, layer: OverlayLayerId, shown: boolean): string =>
    `${reason}, ${shown ? 'hide' : 'show'} ${LAYER_IN_NAME[layer]}`,
  /** Under every legend. */
  why: 'The overlay explains the score. It keeps and skips nothing.',
  /** The legend's lines, beside a sample of each. */
  samples: {
    subject: 'Subject',
    supports: 'Supports the subject',
    competes: 'Competes with the subject',
    mask: 'The subject, as the analysis sees it',
    edge: 'Where it meets the edge of the photo',
  },
  /** A box's tag: its role and nothing else, "Subject", "Supports", "Competes". */
  roleTag: (role: Role): string => ROLE_WORDS[role],
  /** The boxes of one role for a screen reader: "Subject: 3 boxes.", "Competes: 1 box." */
  roleSaid: (role: Role, count: number): string =>
    `${ROLE_WORDS[role]}: ${count} ${count === 1 ? 'box' : 'boxes'}.`,
  subjectTag: 'Subject',
  /** By the heavier line: "Cut off at the right edge" with the reason, "At the bottom edge" without. */
  edgeTag: (side: Side, cutOff: boolean): string =>
    cutOff ? `Cut off at the ${side} edge` : `At the ${side} edge`,
  /** The mask for a screen reader: "The subject mask. Cut off at the right edge." */
  maskSaid: (edges: readonly string[]): string =>
    [
      'The subject mask.',
      ...(edges.length > 0 ? edges.map((edge) => `${edge}.`) : ['It meets no edge.']),
    ].join(' '),
  /** A band's tag, after its colour chip: "Background 46%", "Middle 37% · subject". */
  bandTag: (band: Band, share: number, subject: boolean): string =>
    `${BAND_WORDS[band]} ${percent(share)}${subject ? ' · subject' : ''}`,
  /** The same for a screen reader: "Middle: 37% of the photo, with the subject." */
  bandSaid: (band: Band, share: number, subject: boolean): string =>
    `${BAND_WORDS[band]}: ${percent(share)} of the photo${subject ? ', with the subject' : ''}.`,
  /** A band's line in the legend, beside its chip: "Middle", "37%", ", with the subject". */
  bandLegend: (
    band: Band,
    share: number,
    subject: boolean,
  ): { name: string; share: string; after: string } => ({
    name: BAND_WORDS[band],
    share: percent(share),
    after: subject ? ', with the subject' : '',
  }),
  /** The facts under a legend's lines. */
  facts: {
    competing: (n: number): string =>
      n === 0
        ? 'Nothing competes with the subject.'
        : n === 1
          ? '1 object competes with the subject.'
          : `${n} objects compete with the subject.`,
    /** Several boxes on the subject, each drawn as found. */
    subjectBoxes: (n: number): string => `${n} boxes mark the subject.`,
    /** Under the objects: a thing the detector has no class for has no box (D33). */
    detectorKnows: 'Only what the detector knows has a box.',
    noSubject: 'No subject was found in this shot.',
    noObjects: 'No objects were read for this shot.',
    cutOff: 'The subject is cut off.',
    atEdge: 'The subject meets the edge of the photo.',
    noEdge: 'The subject meets no edge.',
    noDepth: 'No depth was read for this shot.',
    inBand: (band: Band): string => `The subject is in the ${band} band.`,
    noBand: 'No band holds the subject.',
    /** The colours in use, and where they change (D36). */
    colours: (colours: DepthColours): string =>
      `Colours: ${colours === 'ramp' ? 'pale to deep' : 'three hues'}. Change them in Settings.`,
  },
} as const

export const palette = {
  label: app.commands,
  placeholder: 'approve roll',
  list: 'Commands',
  sections: {
    shot: 'Shot',
    roll: 'Roll',
    goTo: 'Go to',
    theme: 'Theme',
    login: 'Login',
    help: 'Help',
  },
  /** More words that find the Help row besides its name. */
  helpWords: 'keys help',
  /** More words that find "Turn photo" besides its name. */
  turnWords: 'rotate',
  /** More words that find the rating rows besides their names. */
  rateWords: 'rating',
  /** What finds "Keep suggested photos" besides its name: the tag read "Pick" until 2026-12-29. */
  suggestedWords: 'pick picks',
  none: (query: string): string => `No command or roll matches “${query}”.`,
} as const

/**
 * The search panel `/` opens (components/SearchPanel/README.md, mockup 261213-search, A). The
 * snippets, the answer and the docs' titles are the documentation server's words, never these.
 */
export const search = {
  /** The dialog's name, and the field's label with no prefix. */
  title: 'Search',
  /** The field's label after `docs:`, and after `file:` or `image:`. */
  labelDocs: 'Search docs',
  labelShots: 'Search shots',
  placeholder: 'how is a shot scored',
  /** With no documentation server set every search is of shots. */
  placeholderNoDocs: 'DSCF4127',
  results: 'Results',
  /** The help, nothing typed: what search finds, then the prefixes. */
  help: {
    by: 'Search by',
    fileName: 'File name: ',
    fileExample: 'DSCF4127',
    date: 'Date: ',
    dateExample: '2026-12-11',
    camera: 'Camera: ',
    cameraExample: 'X100VI',
    reason: 'Reason or state: ',
    reasonExample: 'Blurry, Soft, Exact duplicate, Kept',
    question: 'A question about image-roll: ',
    questionExample: 'how is a shot scored',
    kinds: 'Search one kind',
    docsOnly: 'documentation only',
    or: ' or ',
    shotsOnly: 'shots only, two names for the same',
    noPrefix: 'No prefix: ',
    both: 'shots and documentation',
  },
  /** A prefix and nothing after it. */
  typeDocs: 'Type a question or a few words about image-roll.',
  typeShots: 'Type a file name, a date, a camera or a reason.',
  docsNotSet: 'No documentation server is set, so there are no docs to search.',
  shotsHere: 'Shots in this roll',
  shotsAll: 'Shots in all rolls',
  docs: 'Docs',
  ask: (question: string): string => `Ask: ${question}`,
  askMeta: 'Written answer',
  showAll: (n: number): string => `Show all ${n} shots`,
  allRolls: 'Search all rolls',
  moreMatches: (n: number): string => (n === 1 ? '1 more match' : `${n} more matches`),
  answerFrom: 'Answer from the documentation server',
  /**
   * The steps while Ask works (mockup 261214-ask-answer, 2B), now and done. The words and the
   * path are the chat's, set by the panel as text: the words in curly quotes, the path in code.
   */
  steps: {
    asking: 'Asking the documentation server…',
    searching: { now: 'Searching the docs for', done: 'Searched the docs for' },
    searchingNoWords: { now: 'Searching the docs…', done: 'Searched the docs' },
    reading: { now: 'Reading', done: 'Read' },
    writing: 'Writing the answer…',
    /** What follows the step now's words or path. */
    nowEnd: '…',
  },
  stop: 'Stop',
  sources: 'Sources',
  /** The answer didn't arrive: a stream that ended early, an error, no answer in time. */
  noAnswer: 'The documentation server didn’t finish the answer.',
  askAgain: 'Press ⏎ to ask again.',
  /** The button beside it, for a pointer and a phone. */
  retry: 'Ask again',
  docsDown: 'The documentation server didn’t answer, so no docs are listed.',
  shotsDown: 'The server didn’t answer, so no shots are listed.',
  /** Nothing found, by the kind searched. */
  none: (query: string, kind: 'both' | 'docs' | 'shots'): string =>
    kind === 'docs'
      ? `No doc matches “${query}”.`
      : kind === 'shots'
        ? `No shot matches “${query}”.`
        : `No shot or doc matches “${query}”.`,
  /** The foot's verb for the highlighted row. */
  verbs: {
    shot: 'Open shot',
    doc: 'Open in a new tab',
    ask: 'Ask',
    more: 'Show all',
    scope: 'Search all rolls',
  },
  back: 'Back to results',
  close: 'Close',
  /** The keyboard map's note on `/`. */
  note: 'Shots and the docs',
} as const

/**
 * What an error panel says: what failed, then what is safe or why (one fact is a line, two or
 * more a list), then what to do with a command at its end, then the server's own words.
 */
export interface ErrorCopy extends Facts {
  /** The first line, the heading, in `error-ink`. */
  failed: string
  items: readonly string[]
  /** A line after the facts: the reason in the server's own words, as it wrote them. */
  reason?: string
  /** A last line: what the server says to do. */
  hint?: string
}

const REFUSED_NOUN: Record<RefusedKind, string> = {
  keep: 'keep',
  undecided: 'change',
  stars: 'stars',
  turn: 'turn',
  exposure: 'auto exposure',
}
const lowerFirst = (text: string): string => text.slice(0, 1).toLowerCase() + text.slice(1)

/** Whether what was refused is one thing: "wasn’t", or "weren’t" for stars and for several turns. */
const isMany = (kind: RefusedKind, times: number): boolean => kind === 'stars' || times > 1
/** What the server does with it: an exposure is set, and all else is saved. */
const doneWith = (kind: RefusedKind): string => (kind === 'exposure' ? 'set' : 'saved')

/**
 * "The keep for DSCF4129", "The change to 3 shots", "The stars for DSCF4128", "The turn of
 * DSCF4133", "2 turns of DSCF4133".
 */
function refusedWhat(decision: RefusedKind, names: readonly string[], times = 1): string {
  const whom = names.length === 1 ? names[0] : shots(names.length)
  if (decision === 'turn') return times === 1 ? `The turn of ${whom}` : `${times} turns of ${whom}`
  if (decision === 'exposure') return `The exposure of ${whom}`
  return decision === 'undecided'
    ? `The change to ${whom}`
    : `The ${REFUSED_NOUN[decision]} for ${whom}`
}

const SERVER_SILENT = 'The server didn’t answer.'
const SERVER_LATE = 'The server didn’t answer in time.'
const NOTHING_CHANGED = 'Nothing on it has changed.'
const AS_IT_WAS = 'Every decision is as it was.'
const ALL_AS_IT_WAS = 'Every decision and edit is as it was.'
const CHECK_RUNNING = 'Check that image-roll is running on the server.'

/** An undo or a redo that the server refused, or did not get. */
const stepFailed = (what: 'undone' | 'redone', serverSays: string | null): ErrorCopy => ({
  failed: `The last action wasn’t ${what}.`,
  ...(serverSays === null
    ? {
        items: [SERVER_SILENT, ALL_AS_IT_WAS],
        closing: 'Check that the server is running, then try again.',
      }
    : { items: [ALL_AS_IT_WAS], reason: serverSays }),
})

export const errors = {
  retryRolls: 'Retry rolls',
  retryRoll: 'Retry roll',
  retryShot: 'Retry shot',
  retryUndo: 'Retry undo',
  retryRedo: 'Retry redo',
  rollsUnreachable: {
    failed: 'The rolls didn’t load.',
    items: [SERVER_SILENT, NOTHING_CHANGED],
    closing: CHECK_RUNNING,
  } satisfies ErrorCopy,
  rollsFailed: (serverSays: string): ErrorCopy => ({
    failed: 'The rolls didn’t load.',
    items: [NOTHING_CHANGED],
    reason: serverSays,
  }),
  datasetNotReady: {
    failed: 'The photos dataset isn’t set up.',
    items: ['The server is running.', 'It has no catalogue yet.'],
    closing: 'Check that the dataset is mounted, then on the server run',
    command: 'image-roll init',
  } satisfies ErrorCopy,
  rollUnreachable: (name: string): ErrorCopy => ({
    failed: `The roll ${name} didn’t load.`,
    items: [SERVER_SILENT, NOTHING_CHANGED],
  }),
  rollFailed: (name: string, serverSays: string): ErrorCopy => ({
    failed: `The roll ${name} didn’t load.`,
    items: [NOTHING_CHANGED],
    reason: serverSays,
  }),
  unknownRoll: (name: string): ErrorCopy => ({
    failed: `There is no roll named ${name}.`,
    items: ['It may have been renamed or removed on the server. Choose a roll from the list.'],
  }),
  unknownShot: (id: string, roll: string): ErrorCopy => ({
    failed: `There is no shot ${id} on the roll ${roll}.`,
    items: ['The link may be old. Every shot of the roll is on its contact sheet.'],
  }),
  unknownPage: (path: string): ErrorCopy => ({
    failed: `There is no page at ${path}.`,
    items: ['Nothing is wrong with the rolls. Choose one from the list.'],
  }),
  shotDetails: (name: string, serverSays: string | null): ErrorCopy => ({
    failed: `The details for ${name} didn’t load.`,
    items: serverSays === null ? [SERVER_SILENT, NOTHING_CHANGED] : [NOTHING_CHANGED],
    ...(serverSays === null ? {} : { reason: serverSays }),
  }),
  preview: (name: string): ErrorCopy => ({
    failed: `The preview for ${name} didn’t load.`,
    items: ['The original is safe on the server.'],
  }),
  /**
   * A decision the server refused. It names the decision and the shot, and says what the shot
   * is now, which is what an approval would act on. `now` is the one shot's state.
   */
  refusedDecision(
    decision: RefusedKind,
    names: readonly string[],
    now: Decision | null,
    serverSays: string | null,
    times = 1,
  ): ErrorCopy {
    const one = names.length === 1 && now !== null
    const still =
      decision === 'turn' || decision === 'exposure'
        ? // Other turns of the photo may be saved, and so may a turn when its exposure is not.
          `${names[0]} shows only the changes that were saved.`
        : one
          ? now === 'keep'
            ? `${names[0]} is still kept.`
            : `${names[0]} isn’t kept.`
          : `The ${shots(names.length)} are as the server has them.`
    return {
      failed: `${refusedWhat(decision, names, times)} ${isMany(decision, times) ? 'weren’t' : 'wasn’t'} ${doneWith(decision)}.`,
      ...(serverSays === null
        ? { items: [still, SERVER_SILENT], closing: 'Check that it is running, then retry.' }
        : { items: [still], reason: serverSays }),
    }
  },
  /** A decision the server did not answer in time. It may have saved it all the same. */
  refusedUnknown: (decision: RefusedKind, names: readonly string[], times = 1): ErrorCopy => ({
    failed: `It isn’t known whether ${lowerFirst(refusedWhat(decision, names, times))} ${isMany(decision, times) ? 'were' : 'was'} ${doneWith(decision)}.`,
    ...(names.length === 1
      ? {
          items: [SERVER_LATE, `${names[0]} shows what the server last confirmed.`],
          closing:
            // It has no Retry, for a turn that was saved after all would be made twice.
            decision === 'turn'
              ? 'Check it, then turn it again or dismiss this message.'
              : 'Check it, then retry or dismiss this message.',
        }
      : {
          items: [SERVER_LATE, `The ${shots(names.length)} show what the server last confirmed.`],
          closing: 'Check them, then retry or dismiss this message.',
        }),
  }),
  /** "Retry keep", "Retry change", "Retry stars", "Retry turn", "Retry auto exposure". */
  retryRefused: (decision: RefusedKind): string => `Retry ${REFUSED_NOUN[decision]}`,
  showShot: 'Show shot',
  dismiss: 'Dismiss message',
  /** What a screen reader calls the place the refused decisions are listed. */
  refusedLabel: 'Changes that weren’t saved',
  decisionOnApprovedRoll: {
    failed: 'The decision wasn’t saved.',
    items: ['This roll has been approved, and its decisions can no longer change.'],
  } satisfies ErrorCopy,
  /** R or A on a roll that was approved from another window meanwhile. */
  editOnApprovedRoll: {
    failed: 'The edit wasn’t saved.',
    items: ['This roll has been approved, and its photos can no longer be edited.'],
  } satisfies ErrorCopy,
  undo: (serverSays: string | null): ErrorCopy => stepFailed('undone', serverSays),
  redo: (serverSays: string | null): ErrorCopy => stepFailed('redone', serverSays),
  /** An undo the server did not answer in time. Undoing twice would take back two actions. */
  undoUnknown: {
    failed: 'It isn’t known whether the last action was undone.',
    items: [SERVER_LATE, 'The shots show what the server last confirmed.'],
    closing: 'Check them, then undo again if the change is still there.',
  } satisfies ErrorCopy,
  redoUnknown: {
    failed: 'It isn’t known whether the last action was redone.',
    items: [SERVER_LATE, 'The shots show what the server last confirmed.'],
    closing: 'Check them, then redo again if the change isn’t there.',
  } satisfies ErrorCopy,
  /** An approval that was never sent, because a write made before it failed. */
  approvalDropped: {
    failed: 'The roll wasn’t approved.',
    items: ['A change made just before it wasn’t saved. Check the counts, then approve again.'],
  } satisfies ErrorCopy,
  /** An approval that was never sent, because the server's decisions are not the ones confirmed. */
  approvalChanged: {
    failed: 'The roll wasn’t approved.',
    items: [
      'The server holds other decisions than the ones on screen when Approve was pressed.',
      'The counts now show the server’s.',
    ],
    closing: 'Check them, then approve again.',
  } satisfies ErrorCopy,
  /** The same for the edits: another photo can't be finished now than the line said. */
  approvalEditsChanged: {
    failed: 'The roll wasn’t approved.',
    items: [
      'The edits or their presets are not as they were when Approve was pressed.',
      'The line under Approve roll now says what the server has.',
    ],
    closing: 'Check it, then approve again.',
  } satisfies ErrorCopy,
  /** The confirm step closed by itself for the edits. */
  approvalEditsCancelled: {
    failed: 'Approve roll was cancelled.',
    items: [
      'The edits changed while it waited for the second press. Check the line, then approve again.',
    ],
  } satisfies ErrorCopy,
  /** The confirm step closed by itself: a decision changed between the two presses. */
  approvalCancelled: {
    failed: 'Approve roll was cancelled.',
    items: [
      'The decisions changed while it waited for the second press. Check the counts, then approve again.',
    ],
  } satisfies ErrorCopy,
  /** The server refused the confirmation that nothing is kept: a shot is marked keep now. */
  approvalShotsKept: (counts: Counts): ErrorCopy => ({
    failed: 'The roll wasn’t approved.',
    items: [
      `A shot is kept now: the server holds ${count(counts.kept, 'kept shot')}.`,
      'The counts show the server’s.',
    ],
    closing: 'Check them, then approve again.',
  }),
  /** An approval the server did not answer in time. It may still be copying the files. */
  approvalUnknown: {
    failed: 'It isn’t known whether the roll was approved.',
    items: [SERVER_LATE, 'It may still be copying the files.', AS_IT_WAS],
    closing: 'Wait a minute, then approve again.',
  } satisfies ErrorCopy,
  approval: (serverSays: string | null): ErrorCopy =>
    serverSays === null
      ? {
          failed: 'The roll wasn’t approved.',
          items: [SERVER_SILENT, AS_IT_WAS],
          closing: 'Check that the server is running, then approve again.',
        }
      : {
          failed: 'The roll wasn’t approved.',
          items: [`${AS_IT_WAS} Check the cause on the server, then approve again.`],
          reason: serverSays,
        },
  /** A failed upload. The server's reason names the command itself. Without one, this does. */
  upload(name: string, sending: number, reason: string | null): ErrorCopy {
    const safe = `The ${shots(sending)} ${sending === 1 ? 'is' : 'are'} safe in the outbox.`
    return reason === null
      ? {
          failed: 'The upload to Immich failed.',
          items: [safe],
          closing: 'On the server, run',
          command: `image-roll upload ${name} --retry`,
        }
      : { failed: 'The upload to Immich failed.', items: [safe], reason }
  },
  /** A wrong user name or password. It never says which of the two: the server does not either. */
  loginFailed: {
    failed: 'The login didn’t work.',
    items: ['The user name or the password is wrong. Check both, then log in again.'],
  } satisfies ErrorCopy,
  /** Log in pressed with a field empty. Nothing was sent. */
  loginEmpty: {
    failed: 'The login wasn’t sent.',
    items: ['The user name or the password is empty. Fill in both, then log in.'],
  } satisfies ErrorCopy,
  /**
   * The server takes no login for a while, after failed logins in a row. `afterFailures` is
   * the server's own count of the failures that start a wait. `checked` is false for a login
   * the server refused without checking it. The seconds left are counted under these lines.
   */
  loginPaused: (afterFailures: number, checked: boolean): ErrorCopy => {
    const wait = `After ${afterFailures} failed logins in a row, the server makes the next one wait.`
    return checked
      ? {
          failed: 'The login is paused.',
          items: ['The user name or the password is wrong.', wait],
          closing: 'Check both, then log in again when the time is up.',
        }
      : {
          failed: 'The login is paused.',
          items: ['This login wasn’t checked.', wait],
          closing: 'Log in again when the time is up.',
        }
  },
  /** The server turned the login away unchecked: too many are waiting their turn. */
  loginBusy: {
    failed: 'The login wasn’t checked.',
    items: [
      'Other logins are already waiting their turn on the server. Wait a minute, then log in again.',
    ],
  } satisfies ErrorCopy,
  loginUnreachable: {
    failed: 'The login didn’t reach the server.',
    items: [`${SERVER_SILENT} Check that image-roll is running on the server, then log in again.`],
  } satisfies ErrorCopy,
  /** A login the server did not answer in time. It may have started the session all the same. */
  loginUnknown: {
    failed: 'It isn’t known whether the login worked.',
    items: [`${SERVER_LATE} Check that image-roll is running on the server, then log in again.`],
  } satisfies ErrorCopy,
  /** Any other refusal, in the server's own words. */
  loginRefused: (serverSays: string): ErrorCopy => ({
    failed: 'The login didn’t work.',
    items: ['No session was started.'],
    reason: serverSays,
  }),
  retryLogOut: 'Retry log out',
  /** A logout the server did not confirm. The session is still good. */
  logOut: (serverSays: string | null): ErrorCopy =>
    serverSays === null
      ? {
          failed: 'The logout didn’t work.',
          items: [SERVER_SILENT, 'This browser is still logged in.'],
          closing: 'Check that image-roll is running on the server, then log out again.',
        }
      : {
          failed: 'The logout didn’t work.',
          items: ['This browser is still logged in.'],
          reason: serverSays,
        },
  /** A new password the browser or the server turned down: one fact under the heading. */
  passwordNotChanged: (fact: string): ErrorCopy => ({
    failed: 'The password wasn’t changed.',
    items: [fact],
  }),
  passwordFacts: {
    wrong: 'The current password is wrong. Type it again, then change the password.',
    empty: 'A field is empty. Fill in all three, then change the password.',
    differ: 'The two new passwords aren’t the same. Type the new password in both fields again.',
    short: (characters: number, min: number): string =>
      `The new password has ${characters} characters. It needs at least ${min}.`,
    long: (characters: number, max: number): string =>
      `The new password has ${characters} characters. It can have at most ${max}.`,
  },
  /**
   * The server holds the change back, as it holds logins after failures in a row: the current
   * password counts toward the same wait. The seconds left are counted under these lines.
   */
  passwordPaused: (afterFailures: number, checked: boolean): ErrorCopy => {
    const wait = `After ${afterFailures} failed logins in a row, the server makes the next one wait.`
    return checked
      ? {
          failed: 'The password change is paused.',
          items: ['The current password is wrong.', wait],
          closing: 'Type it again when the time is up.',
        }
      : {
          failed: 'The password change is paused.',
          items: ['This change wasn’t checked.', wait],
          closing: 'Change the password again when the time is up.',
        }
  },
  /** A change the server did not answer. It may have stored the new password all the same. */
  passwordUnknown: {
    failed: 'It isn’t known whether the password changed.',
    items: [SERVER_SILENT],
    closing:
      'Check that image-roll is running on the server. Then log in elsewhere with the new password to see whether it took.',
  } satisfies ErrorCopy,
  /** Any other refusal, in the server's own words. */
  passwordRefused: (serverSays: string): ErrorCopy => ({
    failed: 'The password wasn’t changed.',
    items: ['The password that logs in is as it was.'],
    reason: serverSays,
  }),
  /** The Profile page could not read the account. */
  profile: (serverSays: string | null): ErrorCopy =>
    serverSays === null
      ? { failed: 'The profile didn’t load.', items: [SERVER_SILENT], closing: CHECK_RUNNING }
      : { failed: 'The profile didn’t load.', items: ['Nothing has changed.'], reason: serverSays },
  /** The Presets page could not read the check. What it showed before stays on screen. */
  presets: (serverSays: string | null, shown: boolean): ErrorCopy => {
    const items = shown ? ['The results below are from before.'] : []
    return serverSays === null
      ? {
          failed: 'The presets didn’t load.',
          items: [SERVER_SILENT, ...items],
          closing: CHECK_RUNNING,
        }
      : { failed: 'The presets didn’t load.', items, reason: serverSays }
  },
  /** The last check stopped. What it found stays, and the next run goes on from there. */
  presetsStopped: (serverSays: string): ErrorCopy => ({
    failed: 'The last preset check stopped.',
    items: ['What it found so far is below.', 'The next run carries on where it stopped.'],
    reason: serverSays,
  }),
  /** The sliders and the curve of a preset weren't saved. They stay as the reader set them. */
  sliders: (serverSays: string | null): ErrorCopy => ({
    failed: 'The changes weren’t saved.',
    ...(serverSays === null
      ? {
          items: [SERVER_SILENT, 'They are still here, as you set them.'],
          closing: CHECK_RUNNING,
        }
      : { items: ['They are still here, as you set them.'], reason: serverSays }),
  }),
  /** The Settings page could not read the server's settings. */
  settings: (serverSays: string | null): ErrorCopy =>
    serverSays === null
      ? {
          failed: 'The settings didn’t load.',
          items: [SERVER_SILENT, 'Nothing has changed.'],
          closing: CHECK_RUNNING,
        }
      : {
          failed: 'The settings didn’t load.',
          items: ['Nothing has changed.'],
          reason: serverSays,
        },
  /** The depth colours weren't kept: the overlay keeps the colours it had. */
  depthColours: (serverSays: string | null): ErrorCopy =>
    serverSays === null
      ? {
          failed: 'The depth colours weren’t changed.',
          items: [SERVER_SILENT, 'The overlay keeps the colours it had.'],
          closing: CHECK_RUNNING,
        }
      : {
          failed: 'The depth colours weren’t changed.',
          items: ['The overlay keeps the colours it had.'],
          reason: serverSays,
        },
  /** A card copy that failed. The card is said to be free only when the server says so. */
  cardCopy: (failure: { removable: boolean; message: string; hint: string | null }): ErrorCopy => ({
    failed: 'The card wasn’t copied.',
    ...(failure.removable
      ? {
          items: ['Nothing on the card changed.', 'The card can be removed.'],
          closing: 'Put it back in to copy it again.',
        }
      : { items: ['Nothing on the card changed.'] }),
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
    items: failure.removable
      ? ['The roll is saved.', 'The card can be removed.']
      : ['The roll is saved.'],
    reason: failure.message,
    ...(failure.hint ? { hint: failure.hint } : {}),
  }),
  /** An approved roll whose upload needs a hand, in the server's words. */
  uploadWaiting: (reason: string): ErrorCopy => ({
    failed: 'The upload isn’t finished.',
    items: ['The roll is approved.', 'Every original is safe on the server.'],
    reason,
  }),
} as const

/** What a screen reader hears for a shot: what the eye reads on its tile. */
export function shotLabel(parts: {
  number: number
  name: string
  state: string
  /** A kept shot's stars, said after its state: "3 stars". */
  stars?: number | null
  edited?: boolean
  /** Why its photo lacks the edit, in the server's own sentence, which is said last. */
  editProblem?: string | null
  /** True while its picture is a quick version. */
  quick?: boolean
  score: number | null
  rank: string | null
  suggestion: string | null
  video: boolean
  /** "set aside", "keep wasn’t saved": what the tile says beyond its caption's first lines. */
  notes?: readonly string[]
}): string {
  const all = [
    `Shot ${parts.number}`,
    parts.name,
    parts.video ? 'video' : null,
    parts.state.toLowerCase(),
    parts.stars == null ? null : stars.count(parts.stars),
    parts.edited
      ? (parts.editProblem ? edit.notShown : parts.quick ? edit.quick : edit.tag).toLowerCase()
      : null,
    parts.score === null ? 'not scored' : `score ${parts.score}`,
    parts.rank === null ? null : `${parts.rank} in its group`,
    parts.suggestion?.toLowerCase() ?? null,
    ...(parts.notes ?? []).map((note) => note.toLowerCase()),
  ]
    .filter((part) => part !== null)
    .join(', ')
  return parts.editProblem ? `${all}. ${parts.editProblem}` : all
}

/** A signal's name and what it measures, beside its slider (components/WeightSlider/README.md). */
export interface SignalCopy {
  name: string
  hint: string
}

const SIGNALS: Record<string, SignalCopy> = {
  sharpness: {
    name: 'Sharpness, whole photo',
    hint: 'How crisp the whole photo is, against the rest of the roll.',
  },
  exposure: {
    name: 'Exposure',
    hint: 'How well the photo is lit, from blown highlights to crushed shadows.',
  },
  subject_sharpness: {
    name: 'Subject sharpness',
    hint: 'How crisp the main subject is, even when the background is soft.',
  },
  closed_eyes: {
    name: 'Closed eyes',
    hint: 'Lowers the score of a shot with closed eyes and suggests a skip. A hint: you decide.',
  },
  placement: {
    name: 'Subject placement',
    hint: 'Where the subject sits: centred or on a third scores high, elsewhere lower, cut off by an edge lowest.',
  },
  subject_size: {
    name: 'Subject size',
    hint: 'How much of the frame the subject fills. At 0 it scores nothing: turn it up to count it.',
  },
  aesthetic: {
    name: 'Aesthetic score',
    hint: 'How good the photo looks, from a model trained on photo ratings. Kept low: it rests on a thin sample.',
  },
  subject_prominence: {
    name: 'Subject prominence',
    hint: 'How clearly the subject stands out: alone or with supporting things scores high, with things that compete lower.',
  },
  depth: {
    name: 'Depth',
    hint: 'How clearly the frame splits into near, middle and far, and whether the subject sits in the sharpest layer.',
  },
}

const UNSAVED_FILE = 'The tuning file is as it was.'
const SAVED_ONES = 'The sheet shows the saved suggestions.'
const groups = (n: number): string => count(n, 'group')

/**
 * The Suggestions panel beside the contact sheet (mockups 261217-weight-sliders, A, and
 * 261229-rows-and-picks). It holds the scoring weights, and Save weights saves them. A weight counts
 * against the others, so nothing here calls one a percentage or a share.
 */
export const weights = {
  /** The header's button that shows and hides the panel. */
  toggle: 'Suggestions',
  title: 'Suggestions',
  /** The button's tooltip. */
  about:
    'These sliders set which photo the app suggests in each group. They hide no photo and change nothing you kept.',
  legend: 'Weight of each signal',
  /** A signal the server lists and the app has no words for yet is named from its key. */
  signal: (name: string): SignalCopy =>
    SIGNALS[name] ?? {
      name: name.slice(0, 1).toUpperCase() + name.slice(1).replaceAll('_', ' '),
      hint: 'A signal the server scores. It counts against the other weights.',
    },
  floor: {
    name: 'Blur floor',
    hint: 'Below this sharpness a photo reads Blurry and is a suggested skip.',
  } satisfies SignalCopy,
  /** "0.80": a slider's value, with the places of its step. */
  value: (value: number): string => value.toFixed(2),
  /** After the value of a moved slider: "· was 0.20". */
  was: (saved: number): string => `· was ${saved.toFixed(2)}`,
  /** The same for a value that has its sign: "· was +20" and "was +20". */
  wasText: (saved: string): string => `· was ${saved}`,
  wasHeard: (saved: string): string => `was ${saved}`,
  /** What a screen reader hears for a slider's value: "0.45", or "0.45, was 0.20". */
  valueText: (value: number, saved: number | null): string =>
    saved === null ? value.toFixed(2) : `${value.toFixed(2)}, was ${saved.toFixed(2)}`,
  reset: 'Reset to defaults',
  save: 'Save weights',
  saving: 'Saving…',
  loading: 'Loading the weights…',
  retry: 'Retry weights',
  note: 'The weights belong to the whole dataset. They change suggestions only: no weight moves, keeps or removes a shot.',
  ratio: 'Each weight counts against the others, so only how they compare matters.',
  /** The disclosure under the preview's message. */
  showWhich: (n: number): string => `Show which groups (${n})`,
  /** A group whose suggestion the preview moves, on the sheet and in the panel's list. */
  move(from: number | null, to: number | null): string {
    if (from !== null && to !== null) return `The suggestion moves from shot ${from} to shot ${to}`
    if (to !== null) return `Shot ${to} becomes the suggestion`
    return from !== null ? `Shot ${from} is no longer the suggestion` : ''
  },
  unchanged: {
    heading: 'No change to the suggestions',
    items: ['The weights are the saved ones.', 'Move a slider to see which suggestions change.'],
  } satisfies ListCopy,
  checking: {
    heading: 'Checking which suggestions change…',
    items: ['Nothing is saved until Save weights.'],
  } satisfies ListCopy,
  /**
   * The preview: how many groups' suggestions change, and how many photos read Blurry when the floor
   * moved that count. `blurry` is null when the count is the same.
   */
  preview(
    changed: number,
    total: number,
    blurry: { now: number; was: number; shots: number } | null,
  ): ListCopy {
    const kept = total - changed
    const items = [
      kept === 1
        ? '1 group keeps its suggested photo.'
        : `${groups(kept)} keep their suggested photo.`,
      ...(blurry ? [`Blurry photos: ${blurry.now} of ${blurry.shots}, was ${blurry.was}.`] : []),
      'Your keeps stay as they are.',
    ]
    return {
      heading:
        changed === 0
          ? 'No change to the suggestions'
          : `Suggestions change in ${changed} of ${groups(total)}`,
      items,
      closing: 'A suggestion is a hint. You decide each shot.',
    }
  },
  savingNote: {
    heading: 'Saving the weights…',
    items: ['The roll is re-ranked as the weights are written.'],
  } satisfies ListCopy,
  /** `total` is null when the save was found written by a read after it got no answer. */
  saved: (roll: string, total: number | null): ListCopy => ({
    heading: 'Saved',
    items: [
      'The weights are in the tuning file.',
      total === null
        ? `The sheet shows the ranking the server holds for ${roll}.`
        : total === 1
          ? `1 group on ${roll} was re-ranked.`
          : `${upperFirst(groups(total))} on ${roll} were re-ranked.`,
      'Your keeps did not change.',
    ],
    closing: 'Other rolls keep their ranking until they are re-ranked. On the server run',
    command: 'image-roll analyse --rerank <roll>',
  }),
  loadFailed: (serverSays: string | null): ErrorCopy => ({
    failed: 'The weights didn’t load.',
    items: serverSays === null ? [SERVER_SILENT, SAVED_ONES] : [SAVED_ONES],
    ...(serverSays === null ? { closing: CHECK_RUNNING } : { reason: serverSays }),
  }),
  previewFailed: (serverSays: string | null): ErrorCopy => ({
    failed: 'The preview didn’t work.',
    items: [...(serverSays === null ? [SERVER_SILENT] : []), 'Nothing was saved.', SAVED_ONES],
    ...(serverSays === null ? {} : { reason: serverSays }),
  }),
  /**
   * Why a save failed, by the API's code (§3, §4.8). The server checks the roll and every value
   * before it writes, so a refusal leaves the tuning file as it was. `unknown` is a save with no
   * answer whose outcome a read of the tuning could not tell.
   */
  saveFailed(
    why:
      | 'invalid'
      | 'past_review'
      | 'not_analysed'
      | 'unknown_roll'
      | 'not_saved'
      | 'unknown'
      | 'other',
    serverSays: string | null,
  ): ErrorCopy {
    const facts: Record<typeof why, string[]> = {
      invalid: ['The server turned down a value.', UNSAVED_FILE],
      past_review: ['This roll is past review, so its ranking is fixed.', UNSAVED_FILE],
      not_analysed: ['This roll isn’t analysed yet, so it has nothing to re-rank.', UNSAVED_FILE],
      unknown_roll: ['The roll isn’t on the server any more.', UNSAVED_FILE],
      not_saved: [SERVER_SILENT, UNSAVED_FILE],
      unknown: [SERVER_SILENT, 'It isn’t known whether the weights were written.'],
      other: ['The sliders keep their places.'],
    }
    return {
      failed: 'The weights weren’t saved.',
      items: facts[why],
      ...(why === 'unknown'
        ? { closing: 'Save weights again: the same values write the same file.' }
        : {}),
      ...(serverSays === null ? {} : { reason: serverSays }),
    }
  },
} as const

const PRESET_WORDS = {
  passes: 'Passes',
  fails: 'Fails',
  photo_missing: 'Export missing',
  chart_missing: 'Chart missing',
  not_judged: 'Not judged',
} as const
/** What a running check has not come to is on its way. After one that stopped it is not. */
const waitingWord = (running: boolean): string => (running ? 'Rendering' : 'Not finished')
const photos = (n: number): string => `${n} ${n === 1 ? 'photo' : 'photos'}`

/** "Each photo’s darkest tones move towards black, and reach it at 100." */
/** Whose tones a point moves: those of every photo with a preset, or of the one that is edited. */
type Whose = 'Each photo' | 'This photo'

const clippingSays = (
  whose: Whose,
  which: 'darkest' | 'lightest',
  point: number,
  end: string,
): string => {
  if (point === 0) return `Off. ${whose} keeps its own ${which} tones.`
  if (point === 100) return `${whose}’s ${which} tones become ${end}.`
  return `${whose}’s ${which} tones move towards ${end}, and reach it at 100.`
}

/**
 * The Presets page (components/PresetsScreen/README.md, mockups 261223-preset-comparison, C, and
 * 261225-preset-verdict, B). Every limit in these words is the check's own (docs/api.md §4.19).
 */
export const presets = {
  title: 'Presets',
  photos: 'Photos',
  noPreset: 'No preset',
  /** A photo's result, or why it has none. */
  photoWord: (photo: { state: PresetState; badly: boolean }, running: boolean): string => {
    if (photo.state === 'waiting') return waitingWord(running)
    if (photo.state === 'not_judged') return 'Not compared'
    return photo.badly ? 'Fails badly' : PRESET_WORDS[photo.state]
  },
  /** A preset's verdict, or why it has none. "No preset" is not judged as one, so it has none. */
  presetWord: (preset: Preset, running: boolean): string => {
    if (preset.name !== null || preset.verdict === null) {
      return preset.state === 'waiting' ? waitingWord(running) : PRESET_WORDS[preset.state]
    }
    return preset.photos.some((photo) => photo.state === 'waiting') ? waitingWord(running) : ''
  },
  /** What stands in a photo's place when there is no picture of it, or of a preset without photos. */
  noPicture: (state: PresetState, hasPhoto: boolean, running: boolean): string => {
    const { none } = presets.view
    if (state === 'waiting') return running ? none.rendering : none.waiting
    if (!hasPhoto) return none.photos
    return state === 'passes' || state === 'fails' ? '' : none[state]
  },
  /** What follows the word and counts it: "13 of 15" pass, "5 of 15" fail, "1 badly". */
  countWord: (preset: Preset): string => {
    const count = countOf(preset)
    if (count === null) return ''
    return 'badly' in count ? `${count.badly} badly` : `${count.n} of ${count.of}`
  },
  /** After the count of "No preset" in the title, where no word stands before it. */
  pass: 'pass',
  counts: {
    presets: (n: number): string => (n === 1 ? 'preset' : 'presets'),
    pass: (n: number): string => (n === 1 ? 'passes' : 'pass'),
    fail: (n: number): string => (n === 1 ? 'fails' : 'fail'),
    unfinished: 'not finished',
  },
  /** The mark of a preset with a saved look, after its count: "13 of 15 · adjusted". */
  adjusted: (count: string): string => (count === '' ? 'adjusted' : `${count} · adjusted`),
  /** "Checked on 24 Dec at 14:02" */
  checked: (when: string): string => `Checked on ${when}`,
  look: 'Check for new results',
  looking: 'Checking…',
  found: { new: 'New results.', none: 'No new results.' },
  running: 'A preset check is running. This page updates by itself.',
  loading: 'Loading…',
  retry: 'Load presets again',

  empty: {
    heading: 'No results yet',
    items: [
      'Export the chart and your RAW photos from Lightroom with no preset.',
      'Export the chart and the same photos with each preset.',
      {
        before: 'Copy ',
        code: 'lightroom-exports',
        after: ' to the server, and the folder with the RAW files beside it.',
      },
    ],
    closing:
      'Then run the preset check on the server. Every step is in docs/presets.md, §2 and §7.',
  } satisfies ListCopy,

  view: {
    group: 'View',
    ours: 'image-roll',
    /** image-roll's version with the preset's sliders and curve on it. */
    adjusted: 'image-roll, adjusted',
    lightroom: 'Lightroom',
    map: 'Difference map',
    /** The map's tag for an adjusted preset: the check compared the photo without its look. */
    mapWithout: 'Difference map, without the changes',
    showLightroom: 'Show Lightroom',
    split: 'Split',
    spot: 'Worst spot',
    zoomIn: 'Zoom in',
    zoomOut: 'Zoom out',
    fit: 'Fit',
    zoom: (times: number): string => `${times}×`,
    splitLabel: 'Where the split sits: Lightroom at the left, image-roll at the right',
    /** What the two pictures and the map are, for who cannot see them. */
    oursAlt: (photo: string): string => `${photo}, rendered by image-roll`,
    lightroomAlt: (photo: string): string => `${photo}, exported from Lightroom`,
    mapAlt: (photo: string): string => `The difference map of ${photo}`,
    /** The tag and the description of the grey picture that shows what is clipped. */
    clipping: 'Clipping',
    clippingAlt: (photo: string): string => `The clipped tones of ${photo}`,
    legend: {
      within: (to: PresetLimits, share: string): string =>
        `${to.typical} or less, ${share} of the photo`,
      seen: (to: PresetLimits, share: string): string => `${to.typical} to ${to.worst}, ${share}`,
      over: (to: PresetLimits, share: string): string => `Over ${to.worst}, ${share}`,
    },
    /** "66%", or "under 1%" for a share that rounds to nothing. */
    share: (percent: number | 'less'): string => (percent === 'less' ? 'under 1%' : `${percent}%`),
    /** Why there is no picture, in the picture's place. */
    none: {
      photo_missing: 'No export',
      chart_missing: 'No chart',
      not_judged: 'Not compared',
      waiting: 'Not finished',
      rendering: 'Rendering…',
      photos: 'No photos',
    },
    /** One of a photo's pictures did not arrive: said in their place. */
    failed: 'The pictures didn’t load.',
    retry: 'Load the pictures again',
    previous: 'Previous photo',
    next: 'Next photo',
    /** "1 of 2" */
    place: (at: number, of: number): string => `${at} of ${of}`,
  },

  score: {
    heading: 'Score',
    typical: 'Typical',
    worst: 'Worst spots',
    typicalCovers: 'Half of the photo differs by no more than this.',
    worstCovers: '95% of the photo differs by no more than this.',
    step: {
      none: 'No difference to the eye',
      just: 'Just visible',
      glance: 'Visible at a glance',
      another: 'Another colour',
    } satisfies Record<Step, string>,
    limit: (score: number, limit: number, badly: number): string => {
      if (score <= limit) return `limit ${limit}`
      if (score <= badly) return `over the limit of ${limit}`
      return badly === 2 * limit
        ? `more than twice the limit of ${limit}`
        : `over ${badly}, where a photo fails badly`
    },
    /** The same photo without the preset, which tells the preset's fault from the rendering's. */
    plain: (typical: string, worst: string, passes: boolean): string =>
      `With no preset this photo has ${typical} and ${worst}: it ${passes ? 'passes' : 'fails'}.`,
    presetIsCause: 'The preset is the cause.',
  },

  where: {
    heading: 'Where it differs',
    /** "image-roll is redder and paler" */
    way: (direction: string): string => `image-roll is ${direction}`,
    note: 'The typical score of each kind of colour, the furthest off first.',
  },

  /** Why a preset passes or fails: what decides it first. */
  reasons: {
    passes: (preset: string): string => `Why ${preset} passes`,
    fails: (preset: string): string => `Why ${preset} fails`,
    notYet: (preset: string): string => `${preset} has no verdict yet`,
    none: (preset: string): string => `${preset} has no verdict`,
    done: (n: number, of: number): string =>
      `${n} of ${photos(of)} ${n === 1 ? 'is' : 'are'} done.`,
    /** "DSCF4121 fails badly: Typical is 7.0, over 6." */
    badly: (photo: string, name: string, score: string, limit: number): string =>
      `${photo} fails badly: ${name} is ${score}, over ${limit}.`,
    moreBadly: (n: number): string =>
      n === 1 ? '1 more photo fails badly.' : `${n} more photos fail badly.`,
    noneMay: 'No photo may fail badly.',
    noneBadly: (soFar: boolean): string => `None fails badly${soFar ? ' so far' : ''}.`,
    failing: (n: number, soFar: boolean): string =>
      `${n === 0 ? 'No photo' : photos(n)} ${n > 1 ? 'fail' : 'fails'}${soFar ? ' so far' : ''}.`,
    uncompared: (n: number): string =>
      `${photos(n)} can’t be compared, and ${n === 1 ? 'counts' : 'count'} as failing.`,
    missing: (n: number): string =>
      `${photos(n)} ${n === 1 ? 'has no export, and counts' : 'have no export, and count'} as failing.`,
    makes: (n: number): string => `That makes ${n}.`,
    may: (n: number, of: number): string =>
      n === 0 ? `None of ${of} may.` : `Up to ${n} of ${of} may.`,
  },

  /** The rule, in the numbers of the check. */
  rule: {
    preset: 'When a preset passes',
    presetItems: (oneIn: number, share: { n: number; of: number } | null): string[] => [
      `At most 1 in ${oneIn} photos fail${share === null ? '' : `: ${share.n} of ${share.of}`}.`,
      'No photo fails badly.',
      'A photo that can’t be compared, or has no export, counts as failing.',
    ],
    photo: 'When a photo passes',
    photoItems: ({ typical, worst, badly }: PresetLimits): string[] => [
      `Typical is ${typical} or less.`,
      `Worst spots is ${worst} or less.`,
      `It fails badly when Typical is over ${badly.typical}, or Worst spots over ${badly.worst}.`,
    ],
  },

  /** What the facts say of a photo with no scores. The server's reason follows. */
  why: {
    photoMissing: (photo: string, preset: string | null): string =>
      preset === null ? `${photo} has no export` : `${photo} has no export with ${preset}`,
    photoMissingDo: 'Export the photo under its own name, then run the preset check again.',
    chartMissing: (preset: string | null): string =>
      preset === null ? 'The chart has no export' : `The chart has no export with ${preset}`,
    chartMissingDo: 'Export the chart with this preset, then run the preset check again.',
    notCompared: (photo: string): string => `${photo} can’t be compared`,
    noPhotos: (preset: string): string => `${preset} has no photos`,
    nothingYet: 'No photo is judged yet',
    waiting: (photo: string): string => `${photo} is not finished`,
    waitingDo: 'Run the preset check again on the server.',
    rendering: (photo: string): string => `${photo} is on its way`,
    step: {
      rendering: 'image-roll is rendering the RAW copies.',
      fitting: 'image-roll is matching its colours to Lightroom’s.',
      judging: 'image-roll is judging the photos.',
    },
    renderingDo: 'The scores and the pictures come by themselves.',
  },

  /** The facts of a preset with a saved look, which come first. */
  adjustedFacts: {
    heading: (preset: string): string => `${preset} is adjusted`,
    /** "Shadows +20", "Darkest tone 30" */
    item: (part: string, value: string | number): string => `${part} ${value}`,
    /** A point of the curve: "Point 1 of 2, 72 to 74" */
    point: (name: string, toneIn: number, toneOut: number): string =>
      `${name}, ${toneIn} to ${toneOut}`,
    closing: 'The check compared it without the changes.',
  },

  /** The view that defines a preset (components/DefineScreen/README.md). */
  define: {
    open: 'Define preset',
    title: (preset: string): string => `Define ${preset}`,
    back: 'Back to presets',
    which: 'Lightroom above, image-roll with your changes below. Press a photo to see it large.',
    whichClipped:
      'Lightroom above, what image-roll clips below: black, white, and grey for the rest.',
    /** A pair's name: "Open DSCF4103, Passes" */
    pair: (photo: string, word: string): string => `Open ${photo}, ${word}`,
    all: 'Show all photos',
    side: 'Side by side',
    /** Heard when a key brings another photo and the focus stays in the panel. */
    came: (photo: string, word: string, place: string): string => `${photo}, ${word}, ${place}`,
    /** The toast after leaving. Undo goes back to the changes. */
    left: (preset: string): string => `Left ${preset}’s changes unsaved.`,
    /** The toast after "Reset all". */
    reset: (preset: string): string => `Reset ${preset}.`,
    /** There is no preset with the address's id, or it is the one with no preset. */
    gone: {
      heading: 'There is no preset to define here',
      items: ['The last preset check has no preset with this address.'],
      closing: 'Choose one on the Presets page.',
    } satisfies ListCopy,
  },
  /** The panel that defines a preset: its tabs, its buttons and what it says. */
  panel: {
    label: 'Look',
    tabs: { sliders: 'Sliders', curve: 'Curve' },
    /** A phone shows one part at a time, so the one under the curve has a tab too. */
    phoneTabs: { sliders: 'Sliders', curve: 'Curve', clipping: 'Clipping' },
    names: {
      shadows: 'Shadows',
      midtone_contrast: 'Midtone contrast',
      highlights: 'Highlights',
    } satisfies Record<keyof PresetSliders, string>,
    hints: {
      shadows: 'Right makes the dark parts lighter.',
      midtone_contrast: 'Right spreads the middle greys further apart.',
      highlights: 'Left makes the bright parts darker.',
    } satisfies Record<keyof PresetSliders, string>,
    hold: 'Hold to see without',
    zero: 'Reset all',
    save: 'Save changes',
    saving: 'Saving…',
    said: {
      none: 'No change yet.',
      changed: 'Not saved yet.',
      saved: 'Saved.',
      justSaved: (preset: string): string => `Saved for every photo with ${preset}.`,
    },
    note: (preset: string): string =>
      `For every photo with ${preset}. Its scores, Passes and Fails stay as they are.`,
  },

  /** The curve (components/ToneCurve/README.md). */
  curve: {
    heading: 'Curve',
    graph: 'Curve, dark tones at the left, light tones at the right',
    ends: { darkest: 'Darkest tone', lightest: 'Lightest tone' },
    /** "Point 1 of 3" */
    point: (at: number, of: number): string => `Point ${at} of ${of}`,
    /** What a screen reader hears for a point's value. */
    value: (toneIn: number, toneOut: number): string => `in ${toneIn}, out ${toneOut}`,
    /** The two number fields, and each one's whole name: "Point 1 of 3, in" */
    in: 'In',
    out: 'Out',
    field: (point: string, side: 'in' | 'out'): string => `${point}, ${side}`,
    add: 'Add point',
    remove: 'Remove point',
    reset: 'Reset curve',
    /** The toasts of a press that takes something away. */
    removed: (point: string): string => `Removed ${point.toLowerCase()}.`,
    didReset: 'Reset the curve.',
    /** While a slider is not at 0: the line shows the points alone, so a straight one is said. */
    slidersToo: (moved: readonly string[]): string =>
      `The line leaves out the sliders: ${moved.join(', ')}.`,
    before: 'Before',
    after: 'After',
    /** Whose tones the histogram counts, when it is not one photo by its name. */
    all: (n: number, of: number): string =>
      n === of ? (of === 1 ? 'its photo' : `all ${of} photos`) : `${n} of ${of} photos`,
    /** Between the two shares: "Clipped 0.4% to black, 0% to white" */
    clipped: { before: 'Clipped', black: 'to black,', white: 'to white' },
    /** "0%", "<0.1%", "3.2%", "14%" */
    share: (percent: number): string => {
      if (percent === 0) return '0%'
      if (percent < 0.05) return '<0.1%'
      return `${percent < 10 ? percent.toFixed(1) : Math.round(percent)}%`
    },
  },

  /** The black and white points (components/ClippingControls/README.md). */
  clipping: {
    heading: 'Clipping',
    names: { black_point: 'Black point', white_point: 'White point' } satisfies Record<
      keyof PresetEndPoints,
      string
    >,
    value: (point: number): string => (point === 0 ? 'Off' : String(point)),
    /** What a point does now. `end` is the tone the curve gives its darkest or lightest tones. */
    says: {
      black_point: (point: number, end: number, whose: Whose = 'Each photo'): string =>
        clippingSays(whose, 'darkest', point, end <= 5 ? 'black' : `tone ${end}`),
      white_point: (point: number, end: number, whose: Whose = 'Each photo'): string =>
        clippingSays(whose, 'lightest', point, end >= 250 ? 'white' : `tone ${end}`),
    },
    /** Pictures that did not load: a point does nothing to those photos. */
    unread: (n: number): string =>
      n === 1
        ? '1 photo can’t be read, and gets no black or white point.'
        : `${n} photos can’t be read, and get no black or white point.`,
    show: 'Show clipping',
    /** Heard when C is pressed: its button can be on a tab that is not shown. */
    heard: (shows: boolean): string => (shows ? 'Clipping shown' : 'Clipping hidden'),
  },

  leftOut: {
    heading: 'What the scores leave out',
    items: [
      'Off in both pictures, because a LUT can’t hold them: Clarity, Texture, Dehaze, Grain, vignetting, sharpening and noise reduction.',
      'Copied only roughly, because they depend on the photo: Highlights, Shadows, Whites, Blacks, Auto and masks.',
      'Not copied: a preset’s camera profile and its white balance in Kelvin.',
    ],
    closing:
      'A preset that uses the first group looks different in Lightroom, also when it passes here.',
  } satisfies ListCopy,

  means: {
    heading: 'What the scores mean',
    lead: 'A score says how far apart two colours look.',
    scale: [
      ['under 1', 'No difference to the eye'],
      ['1 to 2', 'Just visible, side by side'],
      ['2 to 5', 'Visible at a glance'],
      ['over 5', 'Another colour'],
    ],
    measure: 'The measure is CIEDE2000.',
  },

  /** The ShortcutBar's words. */
  keys: {
    photo: 'Photo',
    preset: 'Preset',
    flip: 'Switch, or hold to look',
    zoom: 'Zoom',
    pan: 'Move when zoomed',
    clipping: 'Clipping',
    define: 'Define',
  },
  /** The shortcut sheet's rows. */
  actions: {
    next: 'Next photo',
    previous: 'Previous photo',
    preset: 'Next or previous preset',
    flip: 'Switch to Lightroom’s version',
    split: 'Show or hide the split line',
    map: 'Show or hide the difference map',
    spot: 'Go to the worst spot',
    zoom: 'Zoom in or out',
    fit: 'Fit the photo',
    pan: 'Move the photo',
    define: 'Define preset',
    side: 'Show two pictures or one',
    clipping: 'Show or hide the clipped tones',
    movePoint: 'Move the chosen point',
    removePoint: 'Remove the chosen point',
  },
} as const
