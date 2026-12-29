/**
 * What the command palette lists: every action that works on this screen now, and every roll
 * (components/CommandPalette/README.md). A command that would do nothing is absent, so an
 * approved roll has no Keep shot, no Clear keep and no Approve roll, and a server with no
 * login has no Log out. A row's keys come from the one keyboard map (`keymap.ts`).
 */
import type { RollSummary } from '@/api/types'

import * as copy from './copy'
import { CAPS, type KeyWay, type ShortcutId, keysOf } from './keymap'

export interface Command {
  id: string
  label: string
  /** The keys that do the same: one keycap, or a sequence ("G then R"). */
  keys?: KeyWay
  /** More words that find it besides its label. */
  words?: string
  /** A roll's state, shown beside its name. */
  meta?: string
  /** True for a roll: its name is set in the mono face. */
  roll?: boolean
  run: () => void
}

export interface CommandSection {
  title: string
  commands: Command[]
}

/** The Edit view's own actions, as its buttons and keys do them. */
export interface EditCommands {
  save: () => void
  /** Null while it can't be done: no RAW file yet for a tone, crop mode is on already, no change was
   * made, or no edit is set. */
  auto: (() => void) | null
  crop: (() => void) | null
  /** Null outside crop mode. */
  turn: (() => void) | null
  original: () => void
  clipping: () => void
  undo: (() => void) | null
  redo: (() => void) | null
  reset: (() => void) | null
  cancel: () => void
}

export interface CommandContext {
  screen: 'sheet' | 'detail' | 'other'
  /** True when a shot has focus. */
  hasShot: boolean
  /** True when the focused shot is kept: only then is there a keep to clear. */
  focusedKept: boolean
  /** The focused shot's stars, or null: only a keeper with stars has stars to clear. */
  focusedRating: number | null
  /** True when a shot follows the focused one, in the order the sheet shows. */
  canNext: boolean
  /** True when a shot comes before the focused one. */
  canPrevious: boolean
  /** True while the roll on screen takes decisions. */
  reviewable: boolean
  /** True when an undone action can come back. */
  canRedo: boolean
  /** True when the focused shot can be edited now: no video, and nobody is approving the roll. */
  canEdit: boolean
  /** What the Edit view does, while it is on screen. Its commands take the shot's place. */
  editing: EditCommands | null
  /** How many photos that the app suggests are not kept yet. */
  suggestedToKeep: number
  /** How the contact sheet shows, while it is on screen. What can't change now is null or false. */
  layout: {
    /** Null between the two presses of Approve roll. */
    keptOnly: boolean | null
    /** Null while the kept photos show alone, and on a phone. */
    rows: boolean | null
    canGrow: boolean
    canShrink: boolean
    /** Whether the panel of suggestions shows. Null on a roll that has none. */
    suggestions: boolean | null
  } | null
  rolls: readonly RollSummary[]
  currentRoll: string | null
  /** The theme a switch leads to. */
  otherTheme: 'light' | 'dark'
  /** True when the server asks for a login and the reader is logged in. */
  canLogOut: boolean
  /** True while the large view shows the focused shot over the screen. */
  large: boolean
  /** False on a phone, which has no keys: the Help row is absent there. */
  keyboard: boolean
  /** The page on screen that is no roll, if any: its own row is absent there. */
  page: 'presets' | 'profile' | 'settings' | null
  actions: {
    keep: () => void
    /** X on a kept shot. */
    clear: () => void
    /** 1 to 5: the focused shot's stars, which keep it too. 0 clears them and keeps it. */
    rate: (stars: number) => void
    edit: () => void
    /** R and A: saved at once, and the shot stays. */
    turn: () => void
    autoExposure: () => void
    open: () => void
    next: () => void
    previous: () => void
    back: () => void
    undo: () => void
    redo: () => void
    keepSuggested: () => void
    toggleKeptOnly: () => void
    toggleRows: () => void
    growPhotos: () => void
    shrinkPhotos: () => void
    toggleSuggestions: () => void
    approve: () => void
    goTo: (roll: string) => void
    switchTheme: () => void
    logOut: () => void
    /** E: the focused shot over the whole window. */
    viewLarge: () => void
    /** Esc in the large view: back to where E was pressed. */
    leaveLarge: () => void
    /** G then R: the roll list. */
    rollList: () => void
    /** ?: the shortcut sheet. */
    shortcuts: () => void
    openPresets: () => void
    /** G then P: the Profile page. */
    openProfile: () => void
    /** G then S: the Settings page. */
    openSettings: () => void
  }
}

export const ENTER_KEY = CAPS.enter

/** The first way to press a shortcut of the map, as a palette row shows it. */
const keyOf = (id: ShortcutId): KeyWay | undefined => keysOf(id)[0]

export function buildCommands(context: CommandContext): CommandSection[] {
  const { actions, reviewable, hasShot, screen, large } = context
  const onShot = hasShot && screen !== 'other'
  const shot: Command[] = []
  if (hasShot && reviewable) {
    shot.push({ id: 'keep', label: copy.actions.keepShot, keys: keyOf('keep'), run: actions.keep })
    // A row per rating, each with its digit (mockup 261216-star-ratings): a phone has no digits.
    for (const stars of [1, 2, 3, 4, 5]) {
      shot.push({
        id: `rate-${stars}`,
        label: copy.actions.rateShotWith(stars),
        keys: [{ k: String(stars) }],
        words: copy.palette.rateWords,
        run: () => actions.rate(stars),
      })
    }
    if (context.focusedKept && context.focusedRating !== null) {
      shot.push({
        id: 'clear-stars',
        label: copy.actions.clearStars,
        keys: keyOf('clearStars'),
        run: () => actions.rate(0),
      })
    }
    if (context.focusedKept) {
      shot.push({
        id: 'clear',
        label: copy.actions.clearKeep,
        // U is the way of the map that the card gives this row: X says Reject.
        keys: [CAPS.u],
        run: actions.clear,
      })
    }
  }
  // The large view (mockup 261213-keyboard-review-flow, 2A) works on every roll: it decides nothing.
  if (onShot && large) {
    shot.push({
      id: 'leave-large',
      label: copy.actions.leaveLarge,
      keys: [CAPS.esc],
      run: actions.leaveLarge,
    })
  } else if (onShot) {
    shot.push({
      id: 'view-large',
      label: copy.actions.viewLarge,
      keys: keyOf('fullScreen'),
      run: actions.viewLarge,
    })
  }
  if (hasShot && context.canEdit) {
    shot.push({
      id: 'edit',
      label: copy.edit.shot,
      keys: keyOf('edit'),
      run: actions.edit,
    })
    shot.push({
      id: 'turn',
      label: copy.actions.turnPhoto,
      keys: keyOf('turn'),
      words: copy.palette.turnWords,
      run: actions.turn,
    })
    shot.push({
      id: 'auto-exposure',
      label: copy.actions.autoExposure,
      keys: keyOf('autoExposure'),
      run: actions.autoExposure,
    })
  }
  if (hasShot && screen === 'sheet' && !large) {
    shot.push({ id: 'open', label: copy.actions.openShot, keys: keyOf('open'), run: actions.open })
  }
  // On the sheet L and H move focus in view. On the shot view and in the large view they are the
  // only way to another shot, so a phone, which has no keys, finds them here too.
  if (hasShot && (screen === 'detail' || large)) {
    if (context.canNext) {
      shot.push({
        id: 'next',
        label: copy.actions.nextShot,
        keys: keyOf('nextShot'),
        run: actions.next,
      })
    }
    if (context.canPrevious) {
      shot.push({
        id: 'previous',
        label: copy.actions.previousShot,
        keys: keyOf('previousShot'),
        run: actions.previous,
      })
    }
  }
  if (screen === 'detail' && !large) {
    shot.push({
      id: 'back',
      label: copy.actions.backToSheet,
      keys: keyOf('back'),
      run: actions.back,
    })
  }

  const edit: Command[] = []
  if (context.editing !== null) {
    const { save, auto, crop, turn, original, clipping, undo, redo, reset, cancel } =
      context.editing
    edit.push({ id: 'edit-save', label: copy.edit.save, keys: keyOf('editSave'), run: save })
    if (auto !== null) {
      const label = copy.actions.autoExposure
      edit.push({ id: 'edit-auto', label, keys: keyOf('editAuto'), run: auto })
    }
    if (crop !== null) {
      edit.push({ id: 'edit-crop', label: copy.edit.cropPhoto, keys: keyOf('editCrop'), run: crop })
    }
    if (turn !== null) {
      edit.push({
        id: 'edit-turn',
        label: copy.actions.turnPhoto,
        keys: keyOf('cropTurn'),
        words: copy.palette.turnWords,
        run: turn,
      })
    }
    edit.push(
      {
        id: 'edit-original',
        label: copy.edit.original,
        keys: keyOf('editOriginal'),
        run: original,
      },
      {
        id: 'edit-clipping',
        label: copy.presets.clipping.show,
        keys: keyOf('editClipping'),
        run: clipping,
      },
    )
    if (undo !== null) {
      const label = copy.actions.undo
      edit.push({ id: 'edit-undo', label, keys: keyOf('editUndo'), run: undo })
    }
    if (redo !== null) {
      const label = copy.actions.redo
      edit.push({ id: 'edit-redo', label, keys: keyOf('editRedo'), run: redo })
    }
    if (reset !== null) {
      edit.push({ id: 'edit-reset', label: copy.edit.reset, keys: keyOf('editReset'), run: reset })
    }
    edit.push({
      id: 'edit-cancel',
      label: copy.edit.cancel,
      keys: keyOf('editCancel'),
      run: cancel,
    })
  }

  const roll: Command[] = []
  if (reviewable) {
    roll.push({ id: 'undo', label: copy.actions.undo, keys: keyOf('undo'), run: actions.undo })
    if (context.canRedo) {
      roll.push({ id: 'redo', label: copy.actions.redo, keys: keyOf('redo'), run: actions.redo })
    }
    if (context.suggestedToKeep > 0) {
      roll.push({
        id: 'keep-suggested',
        label: copy.actions.keepSuggested,
        words: copy.palette.suggestedWords,
        run: actions.keepSuggested,
      })
    }
    roll.push({
      id: 'approve',
      label: copy.header.approve,
      keys: keyOf('approve'),
      run: actions.approve,
    })
  }
  if (context.layout !== null) {
    const { keptOnly, rows, canGrow, canShrink, suggestions } = context.layout
    const { showAllPhotos, showKeptOnly, shareRows, rowPerGroup } = copy.actions
    if (keptOnly !== null) {
      roll.push({
        id: 'kept-only',
        label: keptOnly ? showAllPhotos : showKeptOnly,
        keys: keyOf('keptOnly'),
        run: actions.toggleKeptOnly,
      })
    }
    if (rows !== null) {
      roll.push({
        id: 'group-rows',
        label: rows ? shareRows : rowPerGroup,
        keys: keyOf('groupRows'),
        run: actions.toggleRows,
      })
    }
    if (canGrow) {
      roll.push({
        id: 'larger-photos',
        label: copy.actions.largerPhotos,
        keys: keyOf('largerPhotos'),
        run: actions.growPhotos,
      })
    }
    if (canShrink) {
      roll.push({
        id: 'smaller-photos',
        label: copy.actions.smallerPhotos,
        keys: keyOf('smallerPhotos'),
        run: actions.shrinkPhotos,
      })
    }
    if (suggestions !== null) {
      roll.push({
        id: 'suggestions',
        label: suggestions ? copy.actions.closeSuggestions : copy.actions.openSuggestions,
        run: actions.toggleSuggestions,
      })
    }
  }

  const goTo: Command[] = [
    {
      id: 'roll-list',
      label: copy.actions.rollList,
      keys: keyOf('rollList'),
      run: actions.rollList,
    },
  ]
  if (context.page !== 'presets') {
    goTo.push({
      id: 'open-presets',
      label: copy.account.openPresets,
      words: copy.account.presetsWords,
      run: actions.openPresets,
    })
  }
  // The account's pages (mockup 261213-account-settings-profile), each absent on itself.
  if (context.page !== 'profile') {
    goTo.push({
      id: 'open-profile',
      label: copy.account.openProfile,
      keys: keyOf('profile'),
      words: copy.account.profileWords,
      run: actions.openProfile,
    })
  }
  if (context.page !== 'settings') {
    goTo.push({
      id: 'open-settings',
      label: copy.account.openSettings,
      keys: keyOf('settings'),
      run: actions.openSettings,
    })
  }
  const others = context.rolls
    .filter((each) => each.name !== context.currentRoll)
    .map((each) => ({
      id: `roll:${each.name}`,
      label: each.name,
      meta: copy.rollStatus(each).text,
      roll: true,
      run: () => actions.goTo(each.name),
    }))
  goTo.push(...others)

  const theme: Command[] = [
    {
      id: 'theme',
      label: copy.actions.switchTheme(context.otherTheme),
      keys: keyOf('theme'),
      run: actions.switchTheme,
    },
  ]

  const login: Command[] = context.canLogOut
    ? [{ id: 'log-out', label: copy.actions.logOut, run: actions.logOut }]
    : []

  // The sheet's row, last (mockup 261213-shortcut-sheet, A). A phone has no keys to list.
  const help: Command[] = context.keyboard
    ? [
        {
          id: 'shortcuts',
          label: copy.actions.keyboardShortcuts,
          keys: keyOf('shortcuts'),
          words: copy.palette.helpWords,
          run: actions.shortcuts,
        },
      ]
    : []

  return [
    { title: copy.edit.heading, commands: edit },
    { title: copy.palette.sections.shot, commands: shot },
    { title: copy.palette.sections.roll, commands: roll },
    { title: copy.palette.sections.goTo, commands: goTo },
    { title: copy.palette.sections.theme, commands: theme },
    { title: copy.palette.sections.login, commands: login },
    { title: copy.palette.sections.help, commands: help },
  ].filter((section) => section.commands.length > 0)
}

/** The rows that match what was typed: every word of it is somewhere in the row. */
export function filterCommands(
  sections: readonly CommandSection[],
  query: string,
): CommandSection[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  if (words.length === 0) return [...sections]
  return sections
    .map((section) => ({
      title: section.title,
      commands: section.commands.filter((command) => {
        const text = `${command.label} ${command.meta ?? ''} ${command.words ?? ''}`.toLowerCase()
        return words.every((word) => text.includes(word))
      }),
    }))
    .filter((section) => section.commands.length > 0)
}
