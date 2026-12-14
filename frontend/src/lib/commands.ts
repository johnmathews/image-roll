/**
 * What the command palette lists: every action that works on this screen now, and every roll
 * (components/CommandPalette/README.md). A command that would do nothing is absent, so an
 * approved roll has no Keep shot, no Clear keep and no Approve roll, and a server with no
 * login has no Log out.
 */
import type { RollSummary } from '@/api/types'

import * as copy from './copy'

export interface Command {
  id: string
  label: string
  /** The key that does the same, shown as a keycap. */
  key?: { k: string; name?: string }
  /** True for a command that is not built yet: faded, `aria-disabled`, and it says so. */
  soon?: boolean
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

export interface CommandContext {
  screen: 'sheet' | 'detail' | 'other'
  /** True when a shot has focus. */
  hasShot: boolean
  /** True when the focused shot is kept: only then is there a keep to clear. */
  focusedKept: boolean
  /** True when a shot follows the focused one, in the order the sheet shows. */
  canNext: boolean
  /** True when a shot comes before the focused one. */
  canPrevious: boolean
  /** True while the roll on screen takes decisions. */
  reviewable: boolean
  /** How many suggested picks are not marked keep yet. */
  picksToKeep: number
  rolls: readonly RollSummary[]
  currentRoll: string | null
  /** The theme a switch leads to. */
  otherTheme: 'light' | 'dark'
  /** True when the server asks for a login and the reader is logged in. */
  canLogOut: boolean
  /** True while the large view shows the focused shot over the screen. */
  large: boolean
  actions: {
    keep: () => void
    /** Puts the focused shot back to undecided. */
    clear: () => void
    edit: () => void
    open: () => void
    next: () => void
    previous: () => void
    back: () => void
    undo: () => void
    keepPicks: () => void
    approve: () => void
    goTo: (roll: string) => void
    switchTheme: () => void
    logOut: () => void
    /** E: the focused shot over the whole window. */
    viewLarge: () => void
    /** Esc in the large view: back to where E was pressed. */
    leaveLarge: () => void
  }
}

export const ENTER_KEY = { k: '⏎', name: 'Enter' } as const

export function buildCommands(context: CommandContext): CommandSection[] {
  const { actions, reviewable, hasShot, screen, large } = context
  const onShot = hasShot && screen !== 'other'
  const shot: Command[] = []
  if (hasShot && reviewable) {
    shot.push({ id: 'keep', label: copy.actions.keepShot, key: { k: 'P' }, run: actions.keep })
    if (context.focusedKept) {
      shot.push({
        id: 'clear',
        label: copy.actions.clearKeep,
        key: { k: 'U' },
        run: actions.clear,
      })
    }
  }
  // The large view (mockup 261213-keyboard-review-flow, 2A) works on every roll: it decides nothing.
  if (onShot && large) {
    shot.push({
      id: 'leave-large',
      label: copy.actions.leaveLarge,
      key: { k: 'Esc' },
      run: actions.leaveLarge,
    })
  } else if (onShot) {
    shot.push({
      id: 'view-large',
      label: copy.actions.viewLarge,
      key: { k: 'E' },
      run: actions.viewLarge,
    })
  }
  if (hasShot && reviewable) {
    shot.push({
      id: 'edit',
      label: copy.edit.shot,
      key: { ...copy.edit.keycap },
      soon: true,
      run: actions.edit,
    })
  }
  if (hasShot && screen === 'sheet' && !large) {
    shot.push({ id: 'open', label: copy.actions.openShot, key: ENTER_KEY, run: actions.open })
  }
  // On the sheet J and K move focus in view. On the shot view and in the large view they are the
  // only way to another shot, so a phone, which has no keys, finds them here too.
  if (hasShot && (screen === 'detail' || large)) {
    if (context.canNext) {
      shot.push({ id: 'next', label: copy.actions.nextShot, key: { k: 'J' }, run: actions.next })
    }
    if (context.canPrevious) {
      shot.push({
        id: 'previous',
        label: copy.actions.previousShot,
        key: { k: 'K' },
        run: actions.previous,
      })
    }
  }
  if (screen === 'detail' && !large) {
    shot.push({ id: 'back', label: copy.actions.backToSheet, key: { k: 'Esc' }, run: actions.back })
  }

  const roll: Command[] = []
  if (reviewable) {
    roll.push({ id: 'undo', label: copy.actions.undoLast, key: { k: 'Z' }, run: actions.undo })
    if (context.picksToKeep > 0) {
      roll.push({ id: 'keep-picks', label: copy.actions.keepPicks, run: actions.keepPicks })
    }
    roll.push({ id: 'approve', label: copy.header.approve, run: actions.approve })
  }

  const goTo: Command[] = context.rolls
    .filter((each) => each.name !== context.currentRoll)
    .map((each) => ({
      id: `roll:${each.name}`,
      label: each.name,
      meta: copy.rollStatus(each).text,
      roll: true,
      run: () => actions.goTo(each.name),
    }))

  const theme: Command[] = [
    { id: 'theme', label: copy.actions.switchTheme(context.otherTheme), run: actions.switchTheme },
  ]

  const login: Command[] = context.canLogOut
    ? [{ id: 'log-out', label: copy.actions.logOut, run: actions.logOut }]
    : []

  return [
    { title: copy.palette.sections.shot, commands: shot },
    { title: copy.palette.sections.roll, commands: roll },
    { title: copy.palette.sections.goTo, commands: goTo },
    { title: copy.palette.sections.theme, commands: theme },
    { title: copy.palette.sections.login, commands: login },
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
        const text = `${command.label} ${command.meta ?? ''}`.toLowerCase()
        return words.every((word) => text.includes(word))
      }),
    }))
    .filter((section) => section.commands.length > 0)
}
