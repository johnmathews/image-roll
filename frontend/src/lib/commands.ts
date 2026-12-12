/**
 * What the command palette lists: every action that works on this screen now, and every roll
 * (components/CommandPalette/README.md). A command that would do nothing is absent, so an
 * approved roll has no Keep shot, no Reject shot and no Approve roll, and a server with no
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
  /** True when a shot follows the focused one, in the order the sheet shows. */
  canNext: boolean
  /** True when a shot comes before the focused one. */
  canPrevious: boolean
  /** True while the roll on screen takes decisions. */
  reviewable: boolean
  /** How many suggested picks are not kept yet. */
  picksToKeep: number
  /** How many suggested rejects are not rejected yet. */
  rejectsToReject: number
  rolls: readonly RollSummary[]
  currentRoll: string | null
  /** The theme a switch leads to. */
  otherTheme: 'light' | 'dark'
  /** True when the server asks for a login and the reader is logged in. */
  canLogOut: boolean
  actions: {
    keep: () => void
    reject: () => void
    edit: () => void
    open: () => void
    next: () => void
    previous: () => void
    back: () => void
    undo: () => void
    keepPicks: () => void
    rejectSuggested: () => void
    approve: () => void
    goTo: (roll: string) => void
    switchTheme: () => void
    logOut: () => void
  }
}

export const ENTER_KEY = { k: '⏎', name: 'Enter' } as const

export function buildCommands(context: CommandContext): CommandSection[] {
  const { actions, reviewable, hasShot, screen } = context
  const shot: Command[] = []
  if (hasShot && reviewable) {
    shot.push(
      { id: 'keep', label: copy.actions.keepShot, key: { k: 'P' }, run: actions.keep },
      { id: 'reject', label: copy.actions.rejectShot, key: { k: 'X' }, run: actions.reject },
      { id: 'edit', label: copy.edit.shot, key: { k: 'E' }, soon: true, run: actions.edit },
    )
  }
  if (hasShot && screen === 'sheet') {
    shot.push({ id: 'open', label: copy.actions.openShot, key: ENTER_KEY, run: actions.open })
  }
  // On the sheet J and K move focus in view. On the shot view they are the only way to another
  // shot, so a phone, which has no keys, finds them here too.
  if (hasShot && screen === 'detail') {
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
  if (screen === 'detail') {
    shot.push({ id: 'back', label: copy.actions.backToSheet, key: { k: 'Esc' }, run: actions.back })
  }

  const roll: Command[] = []
  if (reviewable) {
    roll.push({ id: 'undo', label: copy.actions.undoLast, key: { k: 'Z' }, run: actions.undo })
    if (context.picksToKeep > 0) {
      roll.push({ id: 'keep-picks', label: copy.actions.keepPicks, run: actions.keepPicks })
    }
    if (context.rejectsToReject > 0) {
      roll.push({
        id: 'reject-suggested',
        label: copy.actions.rejectSuggested,
        run: actions.rejectSuggested,
      })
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
