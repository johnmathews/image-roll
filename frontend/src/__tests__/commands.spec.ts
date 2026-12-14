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
    focusedKept: false,
    canNext: true,
    canPrevious: true,
    reviewable: true,
    picksToKeep: 2,
    rolls: [rollHead(), other],
    currentRoll: rollHead().name,
    otherTheme: 'light',
    canLogOut: false,
    large: false,
    actions: {
      keep: noop,
      clear: noop,
      edit: noop,
      open: noop,
      next: noop,
      previous: noop,
      back: noop,
      undo: noop,
      keepPicks: noop,
      approve: noop,
      goTo: noop,
      switchTheme: noop,
      logOut: noop,
      viewLarge: noop,
      leaveLarge: noop,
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
      'View full screen',
      'Edit shot',
      'Open shot',
      'Undo last decision',
      'Keep picks',
      'Approve roll',
      '2026-12-02_x100vi_02',
      'Switch to light theme',
    ])
  })

  it('lists Edit shot as coming, after the decisions, and runs the action that says so', () => {
    const edit = vi.fn()
    const sections = buildCommands(context({ actions: { ...context().actions, edit } }))
    const command = sections[0]!.commands.find((each) => each.id === 'edit')
    expect(command).toMatchObject({
      label: 'Edit shot',
      key: { k: '⇧E', name: 'Shift E' },
      soon: true,
    })
    command!.run()
    expect(edit).toHaveBeenCalledOnce()
  })

  it('marks no other command as coming', () => {
    const soon = buildCommands(context()).flatMap((section) =>
      section.commands.filter((command) => command.soon).map((command) => command.id),
    )
    expect(soon).toEqual(['edit'])
  })

  it('offers Clear keep with U only when the focused shot is kept, after Keep shot', () => {
    const shot = (focusedKept: boolean) =>
      buildCommands(context({ focusedKept }))[0]!.commands.map((c) => [c.label, c.key?.k])
    expect(shot(true).slice(0, 4)).toEqual([
      ['Keep shot', 'P'],
      ['Clear keep', 'U'],
      ['View full screen', 'E'],
      ['Edit shot', '⇧E'],
    ])
    expect(shot(false).map(([label]) => label)).not.toContain('Clear keep')
  })

  it('runs the clear action from Clear keep, and the keep action from Keep shot', () => {
    const keep = vi.fn()
    const clear = vi.fn()
    const c = context({ focusedKept: true })
    c.actions.keep = keep
    c.actions.clear = clear
    const commands = buildCommands(c).flatMap((section) => section.commands)
    commands.find((command) => command.id === 'clear')!.run()
    expect(clear).toHaveBeenCalledOnce()
    expect(keep).not.toHaveBeenCalled()
    commands.find((command) => command.id === 'keep')!.run()
    expect(keep).toHaveBeenCalledOnce()
  })

  it('has no command, id or key for rejecting, on any screen and any roll', () => {
    for (const screen of ['sheet', 'detail', 'other'] as const) {
      for (const reviewable of [true, false]) {
        for (const focusedKept of [true, false]) {
          const c = context({ screen, reviewable, focusedKept, canLogOut: true })
          const commands = buildCommands(c).flatMap((section) => section.commands)
          for (const command of commands) {
            const where = `${screen} ${command.id}`
            expect(command.label, where).not.toMatch(/reject/i)
            expect(command.id, where).not.toMatch(/reject/i)
            expect(command.key?.k, where).not.toBe('X')
          }
        }
      }
    }
  })

  it('leaves out keep, clear, undo and approve on an approved roll', () => {
    expect(labels(context({ reviewable: false, focusedKept: true }))).toEqual([
      'View full screen',
      'Open shot',
      '2026-12-02_x100vi_02',
      'Switch to light theme',
    ])
  })

  it('leaves out a batch command with nothing to do', () => {
    expect(labels(context({ picksToKeep: 0 }))).not.toContain('Keep picks')
    expect(labels(context({ picksToKeep: 1 }))).toContain('Keep picks')
  })

  it('offers the way back on the shot detail view', () => {
    const list = labels(context({ screen: 'detail' }))
    expect(list).toContain('Back to contact sheet')
    expect(list).not.toContain('Open shot')
  })

  it('offers the next and the previous shot on the shot detail view, with J and K', () => {
    const shot = buildCommands(context({ screen: 'detail', focusedKept: true }))[0]!
    expect(shot.commands.map((command) => [command.label, command.key?.k])).toEqual([
      ['Keep shot', 'P'],
      ['Clear keep', 'U'],
      ['View full screen', 'E'],
      ['Edit shot', '⇧E'],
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

  it('offers View full screen with E on the sheet and the shot detail view, and runs it', () => {
    const viewLarge = vi.fn()
    for (const screen of ['sheet', 'detail'] as const) {
      const c = context({ screen })
      c.actions.viewLarge = viewLarge
      const command = buildCommands(c)[0]!.commands.find((each) => each.id === 'view-large')
      expect(command).toMatchObject({ label: 'View full screen', key: { k: 'E' } })
      command!.run()
    }
    expect(viewLarge).toHaveBeenCalledTimes(2)
    expect(labels(context({ hasShot: false }))).not.toContain('View full screen')
    expect(labels(context({ screen: 'other', hasShot: false }))).not.toContain('View full screen')
  })

  it('offers Leave full screen with Esc over the large view, with next and previous, and no way to open or go back', () => {
    const leaveLarge = vi.fn()
    for (const screen of ['sheet', 'detail'] as const) {
      const c = context({ screen, large: true, focusedKept: true })
      c.actions.leaveLarge = leaveLarge
      const shot = buildCommands(c)[0]!.commands
      expect(shot.map((command) => [command.label, command.key?.k])).toEqual([
        ['Keep shot', 'P'],
        ['Clear keep', 'U'],
        ['Leave full screen', 'Esc'],
        ['Edit shot', '⇧E'],
        ['Next shot', 'J'],
        ['Previous shot', 'K'],
      ])
      shot.find((command) => command.id === 'leave-large')!.run()
    }
    expect(leaveLarge).toHaveBeenCalledTimes(2)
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
    expect(found('KEEP')).toEqual(['Keep shot', 'Keep picks'])
    expect(found('reject')).toEqual([])
    expect(found('uploaded')).toEqual(['2026-12-02_x100vi_02'])
    expect(found('theme light')).toEqual(['Switch to light theme'])
    expect(found('aprove')).toEqual([])
    expect(found('  ')).toHaveLength(9)
  })
})
