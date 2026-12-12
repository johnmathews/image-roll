import { describe, expect, it, vi } from 'vitest'

import type { RollSummary } from '@/api/types'
import { type CommandContext, buildCommands, filterCommands } from '@/lib/commands'

import { rollHead } from './fixtures'

const noop = (): void => {}

function context(overrides: Partial<CommandContext> = {}): CommandContext {
  const other: RollSummary = { ...rollHead(), name: '2026-12-02_x100vi_02', state: 'uploaded' }
  return {
    screen: 'sheet',
    hasShot: true,
    canNext: true,
    canPrevious: true,
    reviewable: true,
    picksToKeep: 2,
    rejectsToReject: 1,
    rolls: [rollHead(), other],
    currentRoll: rollHead().name,
    otherTheme: 'light',
    canLogOut: false,
    actions: {
      keep: noop,
      reject: noop,
      edit: noop,
      open: noop,
      next: noop,
      previous: noop,
      back: noop,
      undo: noop,
      keepPicks: noop,
      rejectSuggested: noop,
      approve: noop,
      goTo: noop,
      switchTheme: noop,
      logOut: noop,
    },
    ...overrides,
  }
}

const labels = (c: CommandContext): string[] =>
  buildCommands(c).flatMap((section) => section.commands.map((command) => command.label))

describe('the command palette’s list', () => {
  it('lists the actions of a roll in review under the design system’s headings', () => {
    const sections = buildCommands(context())
    expect(sections.map((section) => section.title)).toEqual(['Shot', 'Roll', 'Go to', 'Theme'])
    expect(labels(context())).toEqual([
      'Keep shot',
      'Reject shot',
      'Edit shot',
      'Open shot',
      'Undo last decision',
      'Keep picks',
      'Reject suggested rejects',
      'Approve roll',
      '2026-12-02_x100vi_02',
      'Switch to light theme',
    ])
  })

  it('lists Edit shot as coming, after Reject shot, and runs the action that says so', () => {
    const edit = vi.fn()
    const sections = buildCommands(context({ actions: { ...context().actions, edit } }))
    const command = sections[0]!.commands.find((each) => each.id === 'edit')
    expect(command).toMatchObject({ label: 'Edit shot', key: { k: 'E' }, soon: true })
    command!.run()
    expect(edit).toHaveBeenCalledOnce()
  })

  it('marks no other command as coming', () => {
    const soon = buildCommands(context()).flatMap((section) =>
      section.commands.filter((command) => command.soon).map((command) => command.id),
    )
    expect(soon).toEqual(['edit'])
  })

  it('leaves out keep, reject, undo and approve on an approved roll', () => {
    expect(labels(context({ reviewable: false }))).toEqual([
      'Open shot',
      '2026-12-02_x100vi_02',
      'Switch to light theme',
    ])
  })

  it('leaves out a batch command with nothing to do', () => {
    const list = labels(context({ picksToKeep: 0, rejectsToReject: 0 }))
    expect(list).not.toContain('Keep picks')
    expect(list).not.toContain('Reject suggested rejects')
  })

  it('offers the way back on the shot detail view', () => {
    const list = labels(context({ screen: 'detail' }))
    expect(list).toContain('Back to contact sheet')
    expect(list).not.toContain('Open shot')
  })

  it('offers the next and the previous shot on the shot detail view, with J and K', () => {
    const shot = buildCommands(context({ screen: 'detail' }))[0]!
    expect(shot.commands.map((command) => [command.label, command.key?.k])).toEqual([
      ['Keep shot', 'P'],
      ['Reject shot', 'X'],
      ['Edit shot', 'E'],
      ['Next shot', 'J'],
      ['Previous shot', 'K'],
      ['Back to contact sheet', 'Esc'],
    ])
  })

  it('leaves out Previous shot on the first shot and Next shot on the last', () => {
    const first = labels(context({ screen: 'detail', canPrevious: false }))
    expect(first).toContain('Next shot')
    expect(first).not.toContain('Previous shot')
    const last = labels(context({ screen: 'detail', canNext: false }))
    expect(last).toContain('Previous shot')
    expect(last).not.toContain('Next shot')
  })

  it('has no Next shot and no Previous shot on the contact sheet, where J and K move', () => {
    const list = labels(context())
    expect(list).not.toContain('Next shot')
    expect(list).not.toContain('Previous shot')
  })

  it('moves by one shot when Next shot or Previous shot is run', () => {
    const next = vi.fn()
    const previous = vi.fn()
    const c = context({ screen: 'detail' })
    c.actions.next = next
    c.actions.previous = previous
    const commands = buildCommands(c).flatMap((section) => section.commands)
    commands.find((command) => command.id === 'next')?.run()
    commands.find((command) => command.id === 'previous')?.run()
    expect(next).toHaveBeenCalledTimes(1)
    expect(previous).toHaveBeenCalledTimes(1)
  })

  it('goes to the roll a row names', () => {
    const goTo = vi.fn()
    const c = context()
    c.actions.goTo = goTo
    buildCommands(c)
      .flatMap((section) => section.commands)
      .find((command) => command.roll)
      ?.run()
    expect(goTo).toHaveBeenCalledWith('2026-12-02_x100vi_02')
  })

  it('offers Log out only on a server that asks for a login', () => {
    expect(labels(context())).not.toContain('Log out')

    const sections = buildCommands(context({ canLogOut: true }))
    expect(sections.map((section) => section.title)).toEqual([
      'Shot',
      'Roll',
      'Go to',
      'Theme',
      'Login',
    ])
    expect(sections.at(-1)!.commands.map((command) => command.label)).toEqual(['Log out'])
  })

  it('logs out when Log out is run', () => {
    const logOut = vi.fn()
    const c = context({ canLogOut: true })
    c.actions.logOut = logOut
    buildCommands(c)
      .flatMap((section) => section.commands)
      .find((command) => command.id === 'log-out')
      ?.run()
    expect(logOut).toHaveBeenCalledTimes(1)
  })

  it('narrows to the rows that match, by a roll’s state too', () => {
    const sections = buildCommands(context())
    const found = (query: string): string[] =>
      filterCommands(sections, query).flatMap((s) => s.commands.map((command) => command.label))

    expect(found('approve')).toEqual(['Approve roll'])
    expect(found('REJECT')).toEqual(['Reject shot', 'Reject suggested rejects'])
    expect(found('uploaded')).toEqual(['2026-12-02_x100vi_02'])
    expect(found('theme light')).toEqual(['Switch to light theme'])
    expect(found('aprove')).toEqual([])
    expect(found('  ')).toHaveLength(10)
  })
})
