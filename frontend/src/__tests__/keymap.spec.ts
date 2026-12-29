// W3 (mockup 261213-shortcut-sheet, A): one keyboard map that the shortcut sheet lists and the
// shortcut bar and the palette read their keycaps from.
import { describe, expect, it } from 'vitest'

import {
  type KeymapContext,
  type ShortcutGroup,
  filterShortcuts,
  goPlaces,
  isFound,
  keycap,
  keysOf,
  marks,
  shortcutGroups,
} from '@/lib/keymap'

const context = (overrides: Partial<KeymapContext> = {}): KeymapContext => ({
  paletteKey: { k: '⌘K', name: 'Command K' },
  otherTheme: 'light',
  canLogOut: false,
  ...overrides,
})

/** A row as the sheet reads it: "Keep shot (P)", "Roll list (G then R)". */
const said = (groups: readonly ShortcutGroup[]): string[] =>
  groups.flatMap((group) =>
    group.rows.map(
      (row) =>
        `${row.label} (${row.ways.map((way) => way.map((step) => step.k).join(row.range ? ' to ' : ' then ')).join(' or ')})`,
    ),
  )

describe('the keyboard map', () => {
  it('holds the mockup’s five groups, those of the Edit view and those of the two preset screens', () => {
    const groups = shortcutGroups(context())
    expect(groups.map((group) => group.title)).toEqual([
      'Moving',
      'Deciding',
      'Viewing',
      'Going to',
      'Editing',
      'Cropping',
      'Presets',
      'Define preset',
      'App',
    ])
    expect(said(groups)).toEqual([
      'Next shot (L or →)',
      'Previous shot (H or ←)',
      'Shot below or above (J or K or ↓ or ↑)',
      'Keep shot (P)',
      'Rate shot (1 to 5)',
      'Clear stars (0)',
      'Reject shot (X or U)',
      'Undo (Ctrl Z or Z)',
      'Redo (Ctrl ⇧Z or ⇧Z)',
      'Approve roll (⇧A)',
      'Edit shot (⇧E)',
      'Turn photo (R)',
      'Auto exposure (A)',
      'Open shot (⏎)',
      'Full screen (E)',
      'Larger photos (+)',
      'Smaller photos (−)',
      'Kept only (F)',
      'One group per row (V)',
      'Show or hide objects (O)',
      'Show or hide the subject mask (S)',
      'Show or hide depth (D)',
      'Back to contact sheet (Esc or G)',
      'Roll list (G then R)',
      'Contact sheet (G then C)',
      'Settings (G then S)',
      'Profile (G then P)',
      'Next roll (⇧J)',
      'Previous roll (⇧K)',
      'Search (/)',
      'Move the slider (← or → or H or L)',
      'Choose a slider or preset (↑ or ↓ or K or J)',
      'Preset tab (P)',
      'Next tab (T)',
      'Put the slider back (⌫)',
      'Auto exposure (A)',
      'Show or hide the clipped tones (C)',
      'Crop photo (R)',
      'Show the original (\\)',
      'Undo (Ctrl Z or Z)',
      'Redo (Ctrl ⇧Z or ⇧Z)',
      'Reset edits (⇧R)',
      'Save edits (⏎)',
      'Cancel (Esc)',
      'Move the crop (← or → or ↑ or ↓)',
      'Straighten (S)',
      'Vertical (V)',
      'Horizontal (H)',
      'Turn photo (R)',
      'Next ratio (A)',
      'Swap portrait and landscape (O)',
      'Reset crop (⌫)',
      'Apply crop (⏎)',
      'Back to the edits (Esc)',
      'Next photo (L or →)',
      'Previous photo (H or ←)',
      'Next or previous preset (J or K or ↓ or ↑)',
      'Switch to Lightroom’s version (F)',
      'Show or hide the split line (S)',
      'Show or hide the difference map (D)',
      'Go to the worst spot (W)',
      'Zoom in or out (+ or −)',
      'Fit the photo (0)',
      'Move the photo (⇧← or ⇧→ or ⇧↑ or ⇧↓)',
      'Define preset (A)',
      'Show two pictures or one (S)',
      'Show or hide the clipped tones (C)',
      'Undo (Ctrl Z or Z)',
      'Redo (Ctrl ⇧Z or ⇧Z)',
      'Move the chosen point (← or → or ↑ or ↓)',
      'Remove the chosen point (⌫)',
      'Keyboard shortcuts (?)',
      'Commands (⌘K)',
      'Switch to light theme (⇧T)',
    ])
  })

  it('lists / as Search, last under Going to, with its note (W7, mockup 261213-search)', () => {
    const going = shortcutGroups(context()).find((group) => group.id === 'going')!
    expect(going.rows.at(-1)).toMatchObject({
      id: 'search',
      label: 'Search',
      note: 'Shots and the docs',
      ways: [[{ k: '/', name: 'Slash', words: 'slash' }]],
    })
    expect(keycap('search')).toMatchObject({ k: '/', name: 'Slash' })
  })

  it('gives each row the mockup’s note, ', () => {
    const rows = shortcutGroups(context()).flatMap((group) => group.rows)
    const note = (label: string) => rows.find((row) => row.label === label)?.note
    expect(note('Keep shot')).toBe('Then moves to the next shot')
    expect(note('Approve roll')).toBe('Enter approves, Esc cancels')
    expect(note('Edit shot')).toBeUndefined()
    expect(note('Turn photo')).toBe('A quarter clockwise')
    expect(note('Auto exposure')).toBeUndefined()
    expect(note('Full screen')).toBe('E or Esc to leave')
    expect(note('Show or hide depth')).toBe('Overlay. The same key again hides it')
    expect(note('Back to contact sheet')).toBe('Shot view and full screen. G also starts Going to')
    expect(note('Contact sheet')).toBe('The last roll open')
    expect(note('Next roll')).toBe('In the roll list’s order')
    expect(note('Search')).toBe('Shots and the docs')
    expect(note('Show two pictures or one')).toBe('With a photo open')
    expect(note('Keyboard shortcuts')).toBe('This list')
    expect(note('Commands')).toBe('Every command, with a key or without')
  })

  it('lists Log out, through the palette, only on a server that asks for a login', () => {
    const groups = shortcutGroups(context({ canLogOut: true, otherTheme: 'dark' }))
    expect(said(groups).slice(-2)).toEqual([
      'Switch to dark theme (⇧T)',
      'Log out (⌘K then Log out)',
    ])
    const logOut = groups.at(-1)!.rows.at(-1)!
    expect(logOut.ways[0]![1]).toMatchObject({ k: 'Log out', plain: true })
  })

  it('shows the palette’s key as this machine prints it', () => {
    const groups = shortcutGroups(context({ paletteKey: { k: 'Ctrl K', name: 'Control K' } }))
    expect(said(groups)).toContain('Commands (Ctrl K)')
  })

  it('gives the bar and the palette their keycaps', () => {
    expect(keycap('keep')).toEqual({ k: 'P' })
    // Vim's moves lead their rows (call 87): the bar shows L and H, and X for Reject.
    expect(keycap('nextShot')).toEqual({ k: 'L' })
    expect(keycap('previousShot')).toEqual({ k: 'H' })
    expect(keycap('reject')).toEqual({ k: 'X' })
    expect(keysOf('rowMove')).toEqual([
      [{ k: 'J' }],
      [{ k: 'K' }],
      [{ k: '↓', name: 'Down arrow' }],
      [{ k: '↑', name: 'Up arrow' }],
    ])
    expect(keycap('edit')).toEqual({ k: '⇧E', name: 'Shift E' })
    expect(keycap('approve')).toMatchObject({ k: '⇧A', name: 'Shift A' })
    expect(keycap('shortcuts')).toMatchObject({ k: '?', name: 'Question mark' })
    expect(keysOf('rollList')).toEqual([[{ k: 'G' }, { k: 'R' }]])
    // G is Esc's second key back to the sheet (call 88); the bar and the palette show Esc.
    expect(keysOf('back')).toEqual([[{ k: 'Esc', words: 'escape' }], [{ k: 'G' }]])
    expect(keycap('back')).toEqual({ k: 'Esc', words: 'escape' })
  })

  it('lists where G goes, from the map', () => {
    expect(goPlaces().map((place) => [place.id, place.key.k, place.label])).toEqual([
      ['rollList', 'R', 'Roll list'],
      ['lastSheet', 'C', 'Contact sheet'],
      ['settings', 'S', 'Settings'],
      ['profile', 'P', 'Profile'],
    ])
  })
})

describe('Settings and Profile in the map (mockup 261213-account-settings-profile)', () => {
  it('gives the palette G then S and G then P for its two rows', () => {
    expect(keysOf('settings')).toEqual([[{ k: 'G' }, { k: 'S' }]])
    expect(keysOf('profile')).toEqual([[{ k: 'G' }, { k: 'P' }]])
  })

  it('finds both by name, and G then P by “p” beside Keep shot', () => {
    const groups = shortcutGroups(context())
    const found = (query: string): string[] =>
      filterShortcuts(groups, query).flatMap((group) => group.rows.map((row) => row.label))
    expect(found('settings')).toEqual(['Settings'])
    expect(found('profile')).toEqual(['Profile'])
    expect(found('p')).toEqual(['Keep shot', 'Profile', 'Preset tab'])
  })
})

describe('the star keys in the map (W13, mockup 261216-star-ratings)', () => {
  const deciding = () => shortcutGroups(context()).find((group) => group.id === 'deciding')!.rows

  it('lists Rate shot as the range 1 to 5 and Clear stars as 0, with the mockup’s notes', () => {
    const rate = deciding().find((row) => row.id === 'rate')!
    expect(rate).toMatchObject({
      label: 'Rate shot',
      note: '1 to 5 stars. Keeps the shot too. Then moves to the next shot',
      range: true,
      ways: [[{ k: '1' }, { k: '5' }]],
    })
    expect(deciding().find((row) => row.id === 'clearStars')).toMatchObject({
      label: 'Clear stars',
      note: 'The shot stays kept. Then moves to the next shot',
      ways: [[{ k: '0' }]],
    })
  })

  it('says that Reject shot takes the keep and the stars too', () => {
    expect(deciding().find((row) => row.id === 'reject')?.note).toBe(
      'Clears a keep and its stars too. Then moves to the next shot',
    )
  })

  it('finds Rate shot by any digit from 1 to 5, and Clear stars by 0', () => {
    const groups = shortcutGroups(context())
    for (const digit of ['1', '3', '5']) {
      expect(said(filterShortcuts(groups, digit))).toEqual(['Rate shot (1 to 5)'])
    }
    expect(said(filterShortcuts(groups, '0'))).toEqual(['Clear stars (0)', 'Fit the photo (0)'])
    expect(filterShortcuts(groups, '6')).toEqual([])
    expect(said(filterShortcuts(groups, 'stars'))).toEqual([
      'Rate shot (1 to 5)',
      'Clear stars (0)',
      'Reject shot (X or U)',
    ])
  })

  it('marks the end of the range a digit names, and neither end for one inside it', () => {
    expect(isFound({ k: '1' }, '1')).toBe(true)
    expect(isFound({ k: '5' }, '3')).toBe(false)
  })
})

describe('the sheet’s filter', () => {
  const groups = shortcutGroups(context())
  const found = (query: string) => said(filterShortcuts(groups, query))

  it('lists every row when nothing is typed', () => {
    expect(found('')).toEqual(said(groups))
    expect(found('   ')).toEqual(said(groups))
  })

  it('narrows to rows that hold every word, in the name, the note, the group or a key’s name', () => {
    expect(found('full')).toEqual(['Full screen (E)', 'Back to contact sheet (Esc or G)'])
    // A star keeps the shot too, and its note says so.
    expect(found('keep')).toEqual(['Keep shot (P)', 'Rate shot (1 to 5)', 'Reject shot (X or U)'])
    expect(found('escape')).toEqual([
      'Back to contact sheet (Esc or G)',
      'Cancel (Esc)',
      'Back to the edits (Esc)',
    ])
    expect(found('shift roll')).toEqual([
      'Approve roll (⇧A)',
      'Next roll (⇧J)',
      'Previous roll (⇧K)',
    ])
    expect(found('sheet')).toEqual([
      'Shot below or above (J or K or ↓ or ↑)',
      'Open shot (⏎)',
      'Larger photos (+)',
      'Smaller photos (−)',
      'Kept only (F)',
      'One group per row (V)',
      'Back to contact sheet (Esc or G)',
      'Contact sheet (G then C)',
    ])
    expect(found('deciding undo')).toEqual(['Undo (Ctrl Z or Z)'])
    expect(found('slash')).toEqual(['Search (/)', 'Show the original (\\)'])
    expect(found('docs')).toEqual(['Search (/)'])
    expect(found('KEEP')).toEqual(['Keep shot (P)', 'Rate shot (1 to 5)', 'Reject shot (X or U)'])
  })

  it('drops the groups that have no row left', () => {
    expect(filterShortcuts(groups, 'keep').map((group) => group.title)).toEqual(['Deciding'])
  })

  it('finds a key, not words, for one character', () => {
    expect(found('g')).toEqual([
      'Back to contact sheet (Esc or G)',
      'Roll list (G then R)',
      'Contact sheet (G then C)',
      'Settings (G then S)',
      'Profile (G then P)',
    ])
    expect(found('j')).toEqual([
      'Shot below or above (J or K or ↓ or ↑)',
      'Next roll (⇧J)',
      'Choose a slider or preset (↑ or ↓ or K or J)',
      'Next or previous preset (J or K or ↓ or ↑)',
    ])
    expect(found('l')).toEqual([
      'Next shot (L or →)',
      'Move the slider (← or → or H or L)',
      'Next photo (L or →)',
    ])
    expect(found('h')).toEqual([
      'Previous shot (H or ←)',
      'Move the slider (← or → or H or L)',
      'Horizontal (H)',
      'Previous photo (H or ←)',
    ])
    expect(found('x')).toEqual(['Reject shot (X or U)'])
    expect(found('?')).toEqual(['Keyboard shortcuts (?)'])
    expect(found('/')).toEqual(['Search (/)'])
    expect(found('a')).toEqual([
      'Approve roll (⇧A)',
      'Auto exposure (A)',
      'Auto exposure (A)',
      'Next ratio (A)',
      'Define preset (A)',
    ])
    expect(found(' e ')).toEqual(['Edit shot (⇧E)', 'Full screen (E)'])
  })

  it('finds nothing for words no row holds', () => {
    expect(filterShortcuts(groups, 'rotate')).toEqual([])
  })

  it('marks the keycap one character found', () => {
    expect(isFound({ k: 'G' }, 'g')).toBe(true)
    expect(isFound({ k: '⇧J' }, 'j')).toBe(true)
    expect(isFound({ k: 'R' }, 'g')).toBe(false)
    expect(isFound({ k: 'G' }, 'go')).toBe(false)
    expect(isFound({ k: 'Log out', plain: true }, 'l')).toBe(false)
  })
})

describe('the words found, in a row', () => {
  it('splits the text into pieces, the words typed marked, in any case', () => {
    expect(marks('Back to contact sheet', 'SHEET back')).toEqual([
      { text: 'Back', hit: true },
      { text: ' to contact ', hit: false },
      { text: 'sheet', hit: true },
    ])
  })

  it('marks nothing for one character or nothing typed', () => {
    expect(marks('Keep shot', 'k')).toEqual([{ text: 'Keep shot', hit: false }])
    expect(marks('Keep shot', '')).toEqual([{ text: 'Keep shot', hit: false }])
  })

  it('takes what was typed as text, never as a pattern', () => {
    expect(marks('Keep (shot)', '(shot)')).toEqual([
      { text: 'Keep ', hit: false },
      { text: '(shot)', hit: true },
    ])
    expect(marks('Keep shot', '.*')).toEqual([{ text: 'Keep shot', hit: false }])
  })
})
