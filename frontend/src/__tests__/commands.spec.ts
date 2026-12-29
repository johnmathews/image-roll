import { describe, expect, it, vi } from 'vitest'

import type { RollSummary } from '@/api/types'
import { type Command, type CommandContext, buildCommands, filterCommands } from '@/lib/commands'
import * as copy from '@/lib/copy'

import { rollHead } from './fixtures'

const noop = (): void => {}

function context(overrides: Partial<CommandContext> = {}): CommandContext {
  const other: RollSummary = { ...rollHead(), name: '2026-12-02_x100vi_02', state: 'uploaded' }
  return {
    screen: 'sheet',
    hasShot: true,
    focusedKept: false,
    focusedRating: null,
    canNext: true,
    canPrevious: true,
    reviewable: true,
    suggestedToKeep: 2,
    layout: null,
    rolls: [rollHead(), other],
    currentRoll: rollHead().name,
    otherTheme: 'light',
    canLogOut: false,
    large: false,
    keyboard: true,
    page: null,
    canEdit: true,
    canRedo: false,
    editing: null,
    actions: {
      keep: noop,
      clear: noop,
      rate: noop,
      edit: noop,
      turn: noop,
      autoExposure: noop,
      open: noop,
      next: noop,
      previous: noop,
      back: noop,
      undo: noop,
      redo: noop,
      keepSuggested: noop,
      toggleKeptOnly: noop,
      toggleRows: noop,
      growPhotos: noop,
      shrinkPhotos: noop,
      toggleSuggestions: noop,
      approve: noop,
      goTo: noop,
      switchTheme: noop,
      logOut: noop,
      viewLarge: noop,
      leaveLarge: noop,
      rollList: noop,
      shortcuts: noop,
      openPresets: noop,
      openProfile: noop,
      openSettings: noop,
    },
    ...overrides,
  }
}

const labels = (c: CommandContext): string[] =>
  buildCommands(c).flatMap((section) => section.commands.map((command) => command.label))

/** A command's keys as its row shows them: "P", "G then R". */
const capOf = (command: Command): string | undefined =>
  command.keys?.map((step) => step.k).join(' then ')

describe('the command palette’s list', () => {
  it('lists the actions of a roll in review under the design system’s headings', () => {
    const sections = buildCommands(context())
    expect(sections.map((section) => section.title)).toEqual([
      'Shot',
      'Roll',
      'Go to',
      'Theme',
      'Help',
    ])
    expect(labels(context())).toEqual([
      'Keep shot',
      'Rate shot 1 star',
      'Rate shot 2 stars',
      'Rate shot 3 stars',
      'Rate shot 4 stars',
      'Rate shot 5 stars',
      'View full screen',
      'Edit shot',
      'Turn photo',
      'Auto exposure',
      'Open shot',
      'Undo',
      'Keep suggested photos',
      'Approve roll',
      'Roll list',
      'Open presets',
      'Open profile',
      'Open settings',
      '2026-12-02_x100vi_02',
      'Switch to light theme',
      'Keyboard shortcuts',
    ])
  })

  it('lists Edit shot after the decisions, and leaves it out where nothing can be edited', () => {
    const edit = vi.fn()
    const sections = buildCommands(context({ actions: { ...context().actions, edit } }))
    const command = sections[0]!.commands.find((each) => each.id === 'edit')
    expect(command).toMatchObject({
      label: 'Edit shot',
      keys: [{ k: '⇧E', name: 'Shift E' }],
    })
    command!.run()
    expect(edit).toHaveBeenCalledOnce()
    const none = labels(context({ canEdit: false }))
    for (const label of ['Edit shot', 'Turn photo', 'Auto exposure']) {
      expect(none).not.toContain(label)
    }
  })

  it('turns the photo and sets its exposure, and finds the turn by “rotate”', () => {
    const [turn, autoExposure] = [vi.fn(), vi.fn()]
    const sections = buildCommands(
      context({ actions: { ...context().actions, turn, autoExposure } }),
    )
    const [found] = filterCommands(sections, 'rotate').flatMap(({ commands }) => commands)
    expect([found!.label, capOf(found!)]).toEqual(['Turn photo', 'R'])
    found!.run()
    expect(turn).toHaveBeenCalledOnce()
    const auto = sections[0]!.commands.find((each) => each.id === 'auto-exposure')!
    expect(capOf(auto)).toBe('A')
    auto.run()
    expect(autoExposure).toHaveBeenCalledOnce()
  })

  it('lists what the open Edit view does first, with its keys', () => {
    const save = vi.fn()
    const editing = {
      save,
      auto: noop,
      crop: noop,
      turn: null,
      original: noop,
      clipping: noop,
      undo: noop,
      redo: null as (() => void) | null,
      reset: noop,
      cancel: noop,
    }
    const inView = (over: Partial<typeof editing> | object = {}) =>
      buildCommands(context({ screen: 'other', editing: { ...editing, ...over } }))
    const [first] = inView()
    expect(first!.title).toBe('Edit')
    expect(first!.commands.map((command) => [command.label, capOf(command)])).toEqual([
      ['Save edits', '⏎'],
      ['Auto exposure', 'A'],
      ['Crop photo', 'R'],
      ['Show original', '\\'],
      ['Show clipping', 'C'],
      ['Undo', 'Ctrl Z'],
      ['Reset edits', '⇧R'],
      ['Cancel', 'Esc'],
    ])
    first!.commands[0]!.run()
    expect(save).toHaveBeenCalledOnce()
    // Nothing to reset or to undo, and the crop is open already.
    const inCrop = { undo: null, reset: null, auto: null, crop: null, turn: noop }
    const rows = inView(inCrop)[0]!.commands.map((command) => [command.label, capOf(command)])
    expect(rows).toEqual([
      ['Save edits', '⏎'],
      ['Turn photo', 'R'],
      ['Show original', '\\'],
      ['Show clipping', 'C'],
      ['Cancel', 'Esc'],
    ])
  })

  it('lists Redo after Undo, only while something was undone', () => {
    const redo = vi.fn()
    const actions = { ...context().actions, redo }
    expect(labels(context({ actions }))).not.toContain('Redo')
    const rows = buildCommands(context({ actions, canRedo: true })).flatMap((s) => s.commands)
    const at = rows.findIndex((each) => each.label === 'Undo')
    expect([rows[at + 1]!.label, capOf(rows[at + 1]!)]).toEqual(['Redo', 'Ctrl ⇧Z'])
    rows[at + 1]!.run()
    expect(redo).toHaveBeenCalledOnce()
    expect(labels(context({ actions, canRedo: true, reviewable: false }))).not.toContain('Redo')
  })

  it('offers Clear keep with U only when the focused shot is kept, after Keep shot', () => {
    const shot = (focusedKept: boolean) =>
      buildCommands(context({ focusedKept }))[0]!.commands.map((c) => [c.label, capOf(c)])
    expect(shot(true).slice(0, 9)).toEqual([
      ['Keep shot', 'P'],
      ['Rate shot 1 star', '1'],
      ['Rate shot 2 stars', '2'],
      ['Rate shot 3 stars', '3'],
      ['Rate shot 4 stars', '4'],
      ['Rate shot 5 stars', '5'],
      ['Clear keep', 'U'],
      ['View full screen', 'E'],
      ['Edit shot', '⇧E'],
    ])
    expect(shot(false).map(([label]) => label)).not.toContain('Clear keep')
  })

  it('offers a row per rating, with its digit, after Keep shot (W13, #7)', () => {
    const rate = vi.fn()
    const shot = buildCommands(context({ actions: { ...context().actions, rate } }))[0]!.commands
    const rows = shot.filter((each) => each.id.startsWith('rate-'))
    expect(rows.map((each) => [each.label, capOf(each)])).toEqual([
      ['Rate shot 1 star', '1'],
      ['Rate shot 2 stars', '2'],
      ['Rate shot 3 stars', '3'],
      ['Rate shot 4 stars', '4'],
      ['Rate shot 5 stars', '5'],
    ])
    rows[2]!.run()
    expect(rate).toHaveBeenCalledWith(3)
  })

  it('offers Clear stars with 0 only for a kept shot with stars, and runs it as a rating of 0', () => {
    const rate = vi.fn()
    const withStars = context({
      focusedKept: true,
      focusedRating: 3,
      actions: { ...context().actions, rate },
    })
    const clear = buildCommands(withStars)[0]!.commands.find((each) => each.id === 'clear-stars')
    expect(clear).toMatchObject({ label: 'Clear stars', keys: [{ k: '0' }] })
    clear!.run()
    expect(rate).toHaveBeenCalledWith(0)
    expect(labels(context({ focusedKept: true, focusedRating: null }))).not.toContain('Clear stars')
    expect(labels(context())).not.toContain('Clear stars')
  })

  it('finds the rating rows by “rate” and “stars”', () => {
    const found = filterCommands(buildCommands(context()), 'rate 4')
    expect(found.flatMap((section) => section.commands.map((each) => each.label))).toEqual([
      'Rate shot 4 stars',
    ])
  })

  it('leaves the rating rows out on an approved roll', () => {
    const approved = labels(context({ reviewable: false, focusedKept: true, focusedRating: 3 }))
    expect(approved.some((label) => label.startsWith('Rate') || label === 'Clear stars')).toBe(
      false,
    )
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
            expect(capOf(command), where).not.toBe('X')
          }
        }
      }
    }
  })

  it('leaves out keep, clear, undo and approve on an approved roll', () => {
    expect(labels(context({ canEdit: false, reviewable: false, focusedKept: true }))).toEqual([
      'View full screen',
      'Open shot',
      'Roll list',
      'Open presets',
      'Open profile',
      'Open settings',
      '2026-12-02_x100vi_02',
      'Switch to light theme',
      'Keyboard shortcuts',
    ])
  })

  it('leaves out a batch command with nothing to do', () => {
    expect(labels(context({ suggestedToKeep: 0 }))).not.toContain('Keep suggested photos')
    expect(labels(context({ suggestedToKeep: 1 }))).toContain('Keep suggested photos')
  })

  it('finds Keep suggested photos by “pick”, the word its tag had', () => {
    const found = filterCommands(buildCommands(context()), 'pick').flatMap((each) => each.commands)
    expect(found.map(({ label }) => label)).toEqual(['Keep suggested photos'])
  })

  it('changes how the sheet shows, and names what each row would do now', () => {
    const shows = (layout: Partial<NonNullable<CommandContext['layout']>>, over = {}) => {
      const all = {
        keptOnly: false,
        rows: true,
        canGrow: true,
        canShrink: true,
        suggestions: false,
      }
      const roll = buildCommands(context({ layout: { ...all, ...layout }, ...over })).find(
        ({ title }) => title === 'Roll',
      )!
      return roll.commands
        .filter(({ id }) => !['undo', 'keep-suggested', 'approve'].includes(id))
        .map((each) => [each.label, capOf(each)])
    }
    expect(shows({})).toEqual([
      ['Show kept only', 'F'],
      ['Let groups share a row', 'V'],
      ['Larger photos', '+'],
      ['Smaller photos', '−'],
      ['Open suggestions', undefined],
    ])
    expect(shows({ keptOnly: true, rows: null, canGrow: false, suggestions: true })).toEqual([
      ['Show all photos', 'F'],
      ['Smaller photos', '−'],
      ['Close suggestions', undefined],
    ])
    // Between the two presses of Approve roll, on a phone; and on a roll past review.
    const nothing = { keptOnly: null, rows: null, canGrow: false, canShrink: false }
    expect(shows({ ...nothing, suggestions: null })).toEqual([])
    expect(shows({ rows: false, suggestions: null }, { reviewable: false })[1]).toEqual([
      'Give each group its own row',
      'V',
    ])
  })

  it('offers the way back on the shot detail view', () => {
    const list = labels(context({ screen: 'detail' }))
    expect(list).toContain('Back to contact sheet')
    expect(list).not.toContain('Open shot')
  })

  it('offers the next and the previous shot on the shot detail view, with L and H', () => {
    const shot = buildCommands(context({ screen: 'detail', focusedKept: true }))[0]!
    expect(shot.commands.map((command) => [command.label, capOf(command)])).toEqual([
      ['Keep shot', 'P'],
      ['Rate shot 1 star', '1'],
      ['Rate shot 2 stars', '2'],
      ['Rate shot 3 stars', '3'],
      ['Rate shot 4 stars', '4'],
      ['Rate shot 5 stars', '5'],
      ['Clear keep', 'U'],
      ['View full screen', 'E'],
      ['Edit shot', '⇧E'],
      ['Turn photo', 'R'],
      ['Auto exposure', 'A'],
      ['Next shot', 'L'],
      ['Previous shot', 'H'],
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

  it('has no Next shot and no Previous shot on the contact sheet, where L and H move', () => {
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
      expect(command).toMatchObject({ label: 'View full screen', keys: [{ k: 'E' }] })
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
      expect(shot.map((command) => [command.label, capOf(command)])).toEqual([
        ['Keep shot', 'P'],
        ['Rate shot 1 star', '1'],
        ['Rate shot 2 stars', '2'],
        ['Rate shot 3 stars', '3'],
        ['Rate shot 4 stars', '4'],
        ['Rate shot 5 stars', '5'],
        ['Clear keep', 'U'],
        ['Leave full screen', 'Esc'],
        ['Edit shot', '⇧E'],
        ['Turn photo', 'R'],
        ['Auto exposure', 'A'],
        ['Next shot', 'L'],
        ['Previous shot', 'H'],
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
      'Help',
    ])
    expect(sections.at(-2)!.commands.map((command) => command.label)).toEqual(['Log out'])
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
    expect(found('KEEP')).toEqual(['Keep shot', 'Keep suggested photos'])
    expect(found('rating 2')).toEqual(['Rate shot 2 stars'])
    expect(found('reject')).toEqual([])
    expect(found('uploaded')).toEqual(['2026-12-02_x100vi_02'])
    expect(found('theme light')).toEqual(['Switch to light theme'])
    expect(found('aprove')).toEqual([])
    expect(found('  ')).toHaveLength(21)
  })
})

describe('the palette’s keys and its Help row (mockup 261213-shortcut-sheet, A)', () => {
  it('names the palette Commands', () => {
    expect(copy.palette.label).toBe('Commands')
  })

  it('shows each row’s keys from the keyboard map', () => {
    const rows = buildCommands(context({ canLogOut: true })).flatMap((section) => section.commands)
    const keyOf = (id: string) => capOf(rows.find((command) => command.id === id)!)
    expect(keyOf('keep')).toBe('P')
    expect(keyOf('approve')).toBe('⇧A')
    expect(keyOf('roll-list')).toBe('G then R')
    expect(keyOf('theme')).toBe('⇧T')
    expect(keyOf('shortcuts')).toBe('?')
    expect(keyOf('log-out')).toBeUndefined()
    expect(keyOf('keep-suggested')).toBeUndefined()
  })

  it('lists Roll list first under Go to, on every screen, and runs it', () => {
    const rollList = vi.fn()
    for (const screen of ['sheet', 'detail', 'other'] as const) {
      const c = context({ screen, rolls: [] })
      c.actions.rollList = rollList
      const goTo = buildCommands(c).find((section) => section.title === 'Go to')!
      expect(goTo.commands[0]!.label).toBe('Roll list')
      goTo.commands[0]!.run()
    }
    expect(rollList).toHaveBeenCalledTimes(3)
  })

  it('ends with Help · Keyboard shortcuts, which opens the sheet', () => {
    const shortcuts = vi.fn()
    const c = context()
    c.actions.shortcuts = shortcuts
    const help = buildCommands(c).at(-1)!
    expect(help.title).toBe('Help')
    expect(help.commands.map((command) => command.label)).toEqual(['Keyboard shortcuts'])
    help.commands[0]!.run()
    expect(shortcuts).toHaveBeenCalledOnce()
  })

  it('has no Help row on a phone, which has no keys', () => {
    const sections = buildCommands(context({ keyboard: false }))
    expect(sections.map((section) => section.title)).not.toContain('Help')
    expect(labels(context({ keyboard: false }))).not.toContain('Keyboard shortcuts')
  })

  it('finds Keyboard shortcuts by “short”, “keys” and “help”', () => {
    const sections = buildCommands(context())
    for (const query of ['short', 'keys', 'help', 'Help keys']) {
      const found = filterCommands(sections, query).flatMap((s) => s.commands.map((c) => c.label))
      expect(found, query).toEqual(['Keyboard shortcuts'])
    }
  })
})

describe('Open profile and Open settings (mockup 261213-account-settings-profile, 1A)', () => {
  const goTo = (c: CommandContext) =>
    buildCommands(c).find((section) => section.title === 'Go to')!.commands

  it('lists both under Go to after Roll list and Open presets, with G then P and G then S', () => {
    const rows = goTo(context())
    expect(rows.slice(0, 4).map((command) => [command.label, capOf(command)])).toEqual([
      ['Roll list', 'G then R'],
      ['Open presets', undefined],
      ['Open profile', 'G then P'],
      ['Open settings', 'G then S'],
    ])
  })

  it('runs the page each names', () => {
    const openProfile = vi.fn()
    const openSettings = vi.fn()
    const c = context({ screen: 'other' })
    c.actions.openProfile = openProfile
    c.actions.openSettings = openSettings
    const rows = goTo(c)
    rows.find((command) => command.id === 'open-profile')!.run()
    rows.find((command) => command.id === 'open-settings')!.run()
    expect(openProfile).toHaveBeenCalledOnce()
    expect(openSettings).toHaveBeenCalledOnce()
  })

  it('leaves each out on its own page, where it would do nothing', () => {
    expect(labels(context({ screen: 'other', page: 'profile' }))).not.toContain('Open profile')
    expect(labels(context({ screen: 'other', page: 'profile' }))).toContain('Open settings')
    expect(labels(context({ screen: 'other', page: 'settings' }))).not.toContain('Open settings')
    expect(labels(context({ screen: 'other', page: 'settings' }))).toContain('Open profile')
  })

  it('finds them by “profile”, “settings” and “password”', () => {
    const sections = buildCommands(context())
    const found = (query: string): string[] =>
      filterCommands(sections, query).flatMap((s) => s.commands.map((command) => command.label))
    expect(found('profile')).toEqual(['Open profile'])
    expect(found('settings')).toEqual(['Open settings'])
    expect(found('password')).toEqual(['Open profile'])
  })
})
