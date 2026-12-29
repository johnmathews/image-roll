/**
 * The app's one keyboard map (mockup 261213-shortcut-sheet, docs/frontend.md §5): every key, its
 * group, its name, a note where it works on one screen only or does more, and its keycaps. The
 * shortcut sheet lists it; the shortcut bar and the command palette take their keycaps from it.
 * A new key is one row here, and its handler on its screen or in App.vue.
 *
 * A key is listed only once its screen exists. The moves are vim's beside the arrows: H and L the
 * previous and the next shot, J and K the shot below and above (brand-design.md §10, call 87).
 */
import * as copy from './copy'

/** A key as the keyboard prints it, with its name for a screen reader and more words that find it. */
export interface Keycap {
  readonly k: string
  /** What a screen reader says for a symbol: "Enter", "Shift A". */
  readonly name?: string
  /** More words the sheet's filter finds it by: "escape" for Esc. */
  readonly words?: string
  /** True for a step that is words, not a key: "⌘K then Log out". */
  readonly plain?: boolean
}

/** One way to press a shortcut: one keycap, or a sequence read with "then" between its steps. */
export type KeyWay = readonly Keycap[]

export type GroupId =
  | 'moving'
  | 'deciding'
  | 'viewing'
  | 'going'
  | 'editing'
  | 'cropping'
  | 'presets'
  | 'define'
  | 'app'

export type ShortcutId =
  | 'nextShot'
  | 'previousShot'
  | 'rowMove'
  | 'keep'
  | 'rate'
  | 'clearStars'
  | 'reject'
  | 'undo'
  | 'redo'
  | 'approve'
  | 'edit'
  | 'turn'
  | 'autoExposure'
  | 'open'
  | 'fullScreen'
  | 'largerPhotos'
  | 'smallerPhotos'
  | 'keptOnly'
  | 'groupRows'
  | 'overlayObjects'
  | 'overlayMask'
  | 'overlayDepth'
  | 'back'
  | 'rollList'
  | 'lastSheet'
  | 'settings'
  | 'profile'
  | 'nextRoll'
  | 'previousRoll'
  | 'search'
  | 'editSlide'
  | 'editChoose'
  | 'editPreset'
  | 'editNextTab'
  | 'editPutBack'
  | 'editAuto'
  | 'editClipping'
  | 'editCrop'
  | 'editOriginal'
  | 'editUndo'
  | 'editRedo'
  | 'editReset'
  | 'editSave'
  | 'editCancel'
  | 'cropMove'
  | 'cropStraighten'
  | 'cropVertical'
  | 'cropHorizontal'
  | 'cropTurn'
  | 'cropRatio'
  | 'cropSwap'
  | 'cropReset'
  | 'cropApply'
  | 'cropCancel'
  | 'presetPhotoNext'
  | 'presetPhotoPrevious'
  | 'presetMove'
  | 'presetFlip'
  | 'presetSplit'
  | 'presetMap'
  | 'presetSpot'
  | 'presetZoom'
  | 'presetFit'
  | 'presetPan'
  | 'presetDefine'
  | 'defineSide'
  | 'defineClipping'
  | 'defineUndo'
  | 'defineRedo'
  | 'curveMove'
  | 'curveRemove'
  | 'shortcuts'
  | 'commands'
  | 'theme'
  | 'logOut'

export interface Shortcut {
  readonly id: ShortcutId
  readonly group: GroupId
  readonly label: string
  readonly note?: string
  /** The ways to press it, read with "or" between them. */
  readonly ways: readonly KeyWay[]
  /**
   * True when its one way is a range, its first and last key read with "to" between them: "1 to
   * 5" stands for every key from 1 to 5 (components/Keycap/README.md).
   */
  readonly range?: boolean
}

export interface ShortcutGroup {
  readonly id: GroupId
  readonly title: string
  readonly rows: readonly Shortcut[]
}

export interface KeymapContext {
  /** ⌘K on a Mac, Ctrl K elsewhere. */
  paletteKey: Keycap
  /** The theme ⇧T leads to. */
  otherTheme: 'light' | 'dark'
  /** True on a server that asks for a login: only then is Log out listed. */
  canLogOut: boolean
}

/** The keycaps, as every place that draws a key draws them. */
export const CAPS = {
  a: { k: 'A' },
  h: { k: 'H' },
  j: { k: 'J' },
  k: { k: 'K' },
  l: { k: 'L' },
  right: { k: '→', name: 'Right arrow' },
  left: { k: '←', name: 'Left arrow' },
  down: { k: '↓', name: 'Down arrow' },
  up: { k: '↑', name: 'Up arrow' },
  p: { k: 'P' },
  zero: { k: '0' },
  one: { k: '1' },
  five: { k: '5' },
  u: { k: 'U' },
  x: { k: 'X' },
  z: { k: 'Z' },
  shiftZ: { k: '⇧Z', name: 'Shift Z' },
  e: { k: 'E' },
  o: { k: 'O' },
  d: { k: 'D' },
  g: { k: 'G' },
  r: { k: 'R' },
  c: { k: 'C' },
  s: { k: 'S' },
  f: { k: 'F' },
  w: { k: 'W' },
  plus: { k: '+', name: 'Plus' },
  minus: { k: '−', name: 'Minus' },
  shiftLeft: { k: '⇧←', name: 'Shift Left arrow' },
  shiftRight: { k: '⇧→', name: 'Shift Right arrow' },
  shiftUp: { k: '⇧↑', name: 'Shift Up arrow' },
  shiftDown: { k: '⇧↓', name: 'Shift Down arrow' },
  enter: { k: '⏎', name: 'Enter', words: 'return' },
  esc: { k: 'Esc', words: 'escape' },
  backspace: { k: '⌫', name: 'Backspace', words: 'delete' },
  question: { k: '?', name: 'Question mark' },
  slash: { k: '/', name: 'Slash', words: 'slash' },
  shiftA: { k: '⇧A', name: 'Shift A' },
  shiftE: copy.edit.keycap,
  shiftR: { k: '⇧R', name: 'Shift R' },
  shift: { k: '⇧', name: 'Shift' },
  t: { k: 'T' },
  v: { k: 'V' },
  backslash: { k: '\\', name: 'Backslash', words: 'backslash' },
  shiftJ: { k: '⇧J', name: 'Shift J' },
  shiftK: { k: '⇧K', name: 'Shift K' },
  shiftT: { k: '⇧T', name: 'Shift T' },
} as const satisfies Record<string, Keycap>

const onMac = (): boolean => /mac|iphone|ipad/i.test(navigator.platform || navigator.userAgent)

/** The key signs of a Mac, each with the word that a key has on any other computer. */
const SIGNS: Readonly<Record<string, string>> = {
  '⏎': 'Enter',
  '⇧': 'Shift',
  '⌫': 'Backspace',
  '⇥': 'Tab',
}
/**
 * A keycap or a sentence as this machine writes its keys. Off a Mac a sign comes from a pale fallback
 * font and can't be read, so "⇧E" is "Shift E" and "⏎" is "Enter". The arrows stay. On a Mac nothing
 * changes. The map holds the signs, and only what draws a key or a note calls this.
 */
export function printed(text: string): string {
  if (onMac()) return text
  return text.replace(
    /([⏎⇧⌫⇥])(?=([^\s])?)/g,
    (_, sign: string, next?: string) =>
      `${SIGNS[sign]}${next && /[\p{L}←→↑↓]/u.test(next) ? ' ' : ''}`,
  )
}

/** What the palette's keycap shows on this machine. */
export function paletteCap(): Keycap {
  return onMac() ? { k: '⌘K', name: 'Command K' } : { k: 'Ctrl K', name: 'Control K' }
}
/** The keycaps of undo and redo on this machine: a button shows them, though Z and ⇧Z work too. */
export function undoCap(): Keycap {
  return onMac() ? { k: '⌘Z', name: 'Command Z' } : { k: 'Ctrl Z', name: 'Control Z' }
}
export function redoCap(): Keycap {
  return onMac() ? { k: '⇧⌘Z', name: 'Shift Command Z' } : { k: 'Ctrl ⇧Z', name: 'Control Shift Z' }
}

const GROUPS: readonly GroupId[] = [
  'moving',
  'deciding',
  'viewing',
  'going',
  'editing',
  'cropping',
  'presets',
  'define',
  'app',
]

/** Every row of the map, in the sheet's order. */
export function shortcutList(context: KeymapContext): Shortcut[] {
  const { notes } = copy.shortcuts
  const E = copy.edit
  const undoWays: readonly KeyWay[] = [[undoCap()], [CAPS.z]]
  const redoWays: readonly KeyWay[] = [[redoCap()], [CAPS.shiftZ]]
  const rows: Shortcut[] = [
    {
      id: 'nextShot',
      group: 'moving',
      label: copy.actions.nextShot,
      ways: [[CAPS.l], [CAPS.right]],
    },
    {
      id: 'previousShot',
      group: 'moving',
      label: copy.actions.previousShot,
      ways: [[CAPS.h], [CAPS.left]],
    },
    {
      id: 'rowMove',
      group: 'moving',
      label: copy.actions.shotBelowOrAbove,
      note: notes.contactSheet,
      ways: [[CAPS.j], [CAPS.k], [CAPS.down], [CAPS.up]],
    },
    {
      id: 'keep',
      group: 'deciding',
      label: copy.actions.keepShot,
      note: notes.thenNext,
      ways: [[CAPS.p]],
    },
    // Stars on keepers (mockup 261216-star-ratings): a star keeps the shot too, and moves on.
    {
      id: 'rate',
      group: 'deciding',
      label: copy.actions.rateShot,
      note: notes.rate,
      ways: [[CAPS.one, CAPS.five]],
      range: true,
    },
    {
      id: 'clearStars',
      group: 'deciding',
      label: copy.actions.clearStars,
      note: notes.clearStars,
      ways: [[CAPS.zero]],
    },
    {
      id: 'reject',
      group: 'deciding',
      label: copy.actions.rejectShot,
      note: notes.reject,
      ways: [[CAPS.x], [CAPS.u]],
    },
    {
      id: 'undo',
      group: 'deciding',
      label: copy.actions.undo,
      note: notes.undo,
      ways: undoWays,
    },
    { id: 'redo', group: 'deciding', label: copy.actions.redo, ways: redoWays },
    {
      id: 'approve',
      group: 'deciding',
      label: copy.header.approve,
      note: notes.approve,
      ways: [[CAPS.shiftA]],
    },
    {
      id: 'edit',
      group: 'deciding',
      label: copy.edit.shot,
      ways: [[CAPS.shiftE]],
    },
    // R and A save at once, and the shot stays (mockup 261228-turn-and-auto).
    {
      id: 'turn',
      group: 'deciding',
      label: copy.actions.turnPhoto,
      note: notes.turn,
      ways: [[CAPS.r]],
    },
    {
      id: 'autoExposure',
      group: 'deciding',
      label: copy.actions.autoExposure,
      ways: [[CAPS.a]],
    },
    {
      id: 'open',
      group: 'viewing',
      label: copy.actions.openShot,
      note: notes.contactSheet,
      ways: [[CAPS.enter]],
    },
    {
      id: 'fullScreen',
      group: 'viewing',
      label: copy.actions.fullScreen,
      note: notes.leaveLarge,
      ways: [[CAPS.e]],
    },
    // How the sheet shows (mockup 261229-rows-and-picks). + is the = key, with or without ⇧.
    {
      id: 'largerPhotos',
      group: 'viewing',
      label: copy.actions.largerPhotos,
      note: notes.contactSheet,
      ways: [[CAPS.plus]],
    },
    {
      id: 'smallerPhotos',
      group: 'viewing',
      label: copy.actions.smallerPhotos,
      note: notes.contactSheet,
      ways: [[CAPS.minus]],
    },
    {
      id: 'keptOnly',
      group: 'viewing',
      label: copy.header.keptOnly,
      note: notes.contactSheet,
      ways: [[CAPS.f]],
    },
    {
      id: 'groupRows',
      group: 'viewing',
      label: copy.header.rows,
      note: notes.rows,
      ways: [[CAPS.v]],
    },
    // The composition overlay (mockup 261218-composition-overlay, A): one layer at a time. S alone
    // is the subject mask; after G it is Settings (call 93).
    {
      id: 'overlayObjects',
      group: 'viewing',
      label: copy.actions.overlayObjects,
      note: notes.overlay,
      ways: [[CAPS.o]],
    },
    {
      id: 'overlayMask',
      group: 'viewing',
      label: copy.actions.overlayMask,
      note: notes.overlay,
      ways: [[CAPS.s]],
    },
    {
      id: 'overlayDepth',
      group: 'viewing',
      label: copy.actions.overlayDepth,
      note: notes.overlay,
      ways: [[CAPS.d]],
    },
    {
      id: 'back',
      group: 'viewing',
      label: copy.actions.backToSheet,
      note: notes.backToSheet,
      ways: [[CAPS.esc], [CAPS.g]],
    },
    { id: 'rollList', group: 'going', label: copy.actions.rollList, ways: [[CAPS.g, CAPS.r]] },
    {
      id: 'lastSheet',
      group: 'going',
      label: copy.actions.contactSheet,
      note: notes.lastRoll,
      ways: [[CAPS.g, CAPS.c]],
    },
    { id: 'settings', group: 'going', label: copy.account.settings, ways: [[CAPS.g, CAPS.s]] },
    { id: 'profile', group: 'going', label: copy.account.profile, ways: [[CAPS.g, CAPS.p]] },
    {
      id: 'nextRoll',
      group: 'going',
      label: copy.actions.nextRoll,
      note: notes.rollOrder,
      ways: [[CAPS.shiftJ]],
    },
    { id: 'previousRoll', group: 'going', label: copy.actions.previousRoll, ways: [[CAPS.shiftK]] },
    {
      id: 'search',
      group: 'going',
      label: copy.search.title,
      note: copy.search.note,
      ways: [[CAPS.slash]],
    },
    // The Edit view, and its crop mode, where some of these keys do other things.
    {
      id: 'editSlide',
      group: 'editing',
      label: E.actions.slide,
      note: E.notes.slide,
      ways: [[CAPS.left], [CAPS.right], [CAPS.h], [CAPS.l]],
    },
    {
      id: 'editChoose',
      group: 'editing',
      label: E.actions.choose,
      ways: [[CAPS.up], [CAPS.down], [CAPS.k], [CAPS.j]],
    },
    { id: 'editPreset', group: 'editing', label: E.actions.preset, ways: [[CAPS.p]] },
    { id: 'editNextTab', group: 'editing', label: E.actions.nextTab, ways: [[CAPS.t]] },
    {
      id: 'editPutBack',
      group: 'editing',
      label: E.actions.putBack,
      note: E.notes.putBack,
      ways: [[CAPS.backspace]],
    },
    { id: 'editAuto', group: 'editing', label: copy.actions.autoExposure, ways: [[CAPS.a]] },
    { id: 'editClipping', group: 'editing', label: E.actions.clipping, ways: [[CAPS.c]] },
    { id: 'editCrop', group: 'editing', label: E.cropPhoto, ways: [[CAPS.r]] },
    { id: 'editOriginal', group: 'editing', label: E.actions.original, ways: [[CAPS.backslash]] },
    {
      id: 'editUndo',
      group: 'editing',
      label: copy.actions.undo,
      note: E.notes.undo,
      ways: undoWays,
    },
    { id: 'editRedo', group: 'editing', label: copy.actions.redo, ways: redoWays },
    { id: 'editReset', group: 'editing', label: E.reset, ways: [[CAPS.shiftR]] },
    { id: 'editSave', group: 'editing', label: E.save, ways: [[CAPS.enter]] },
    {
      id: 'editCancel',
      group: 'editing',
      label: E.cancel,
      note: E.notes.cancel,
      ways: [[CAPS.esc]],
    },
    {
      id: 'cropMove',
      group: 'cropping',
      label: E.actions.moveCrop,
      note: E.notes.moveCrop,
      ways: [[CAPS.left], [CAPS.right], [CAPS.up], [CAPS.down]],
    },
    { id: 'cropStraighten', group: 'cropping', label: E.names.straighten, ways: [[CAPS.s]] },
    { id: 'cropVertical', group: 'cropping', label: E.names.vertical, ways: [[CAPS.v]] },
    { id: 'cropHorizontal', group: 'cropping', label: E.names.horizontal, ways: [[CAPS.h]] },
    {
      id: 'cropTurn',
      group: 'cropping',
      label: copy.actions.turnPhoto,
      note: notes.turn,
      ways: [[CAPS.r]],
    },
    { id: 'cropRatio', group: 'cropping', label: E.actions.nextRatio, ways: [[CAPS.a]] },
    { id: 'cropSwap', group: 'cropping', label: E.actions.swap, ways: [[CAPS.o]] },
    { id: 'cropReset', group: 'cropping', label: E.resetCrop, ways: [[CAPS.backspace]] },
    { id: 'cropApply', group: 'cropping', label: E.applyCrop, ways: [[CAPS.enter]] },
    {
      id: 'cropCancel',
      group: 'cropping',
      label: E.actions.leaveCrop,
      note: E.notes.leaveCrop,
      ways: [[CAPS.esc]],
    },
    // The Presets page (mockup 261223-preset-comparison, C). Some of these keys do other things
    // on a roll: the two never show together (brand-design.md §10, call 100).
    {
      id: 'presetPhotoNext',
      group: 'presets',
      label: copy.presets.actions.next,
      ways: [[CAPS.l], [CAPS.right]],
    },
    {
      id: 'presetPhotoPrevious',
      group: 'presets',
      label: copy.presets.actions.previous,
      ways: [[CAPS.h], [CAPS.left]],
    },
    {
      id: 'presetMove',
      group: 'presets',
      label: copy.presets.actions.preset,
      ways: [[CAPS.j], [CAPS.k], [CAPS.down], [CAPS.up]],
    },
    {
      id: 'presetFlip',
      group: 'presets',
      label: copy.presets.actions.flip,
      note: notes.hold,
      ways: [[CAPS.f]],
    },
    {
      id: 'presetSplit',
      group: 'presets',
      label: copy.presets.actions.split,
      ways: [[CAPS.s]],
    },
    { id: 'presetMap', group: 'presets', label: copy.presets.actions.map, ways: [[CAPS.d]] },
    {
      id: 'presetSpot',
      group: 'presets',
      label: copy.presets.actions.spot,
      note: notes.spot,
      ways: [[CAPS.w]],
    },
    {
      id: 'presetZoom',
      group: 'presets',
      label: copy.presets.actions.zoom,
      ways: [[CAPS.plus], [CAPS.minus]],
    },
    { id: 'presetFit', group: 'presets', label: copy.presets.actions.fit, ways: [[CAPS.zero]] },
    {
      id: 'presetPan',
      group: 'presets',
      label: copy.presets.actions.pan,
      note: notes.zoomed,
      ways: [[CAPS.shiftLeft], [CAPS.shiftRight], [CAPS.shiftUp], [CAPS.shiftDown]],
    },
    {
      id: 'presetDefine',
      group: 'presets',
      label: copy.presets.actions.define,
      ways: [[CAPS.a]],
    },
    {
      id: 'defineSide',
      group: 'define',
      label: copy.presets.actions.side,
      note: notes.defineView,
      ways: [[CAPS.s]],
    },
    {
      id: 'defineClipping',
      group: 'define',
      label: copy.presets.actions.clipping,
      ways: [[CAPS.c]],
    },
    {
      id: 'defineUndo',
      group: 'define',
      label: copy.actions.undo,
      ways: undoWays,
    },
    { id: 'defineRedo', group: 'define', label: copy.actions.redo, ways: redoWays },
    {
      id: 'curveMove',
      group: 'define',
      label: copy.presets.actions.movePoint,
      note: notes.onCurve,
      ways: [[CAPS.left], [CAPS.right], [CAPS.up], [CAPS.down]],
    },
    {
      id: 'curveRemove',
      group: 'define',
      label: copy.presets.actions.removePoint,
      note: notes.onCurvePoint,
      ways: [[CAPS.backspace]],
    },
    {
      id: 'shortcuts',
      group: 'app',
      label: copy.actions.keyboardShortcuts,
      note: notes.thisList,
      ways: [[CAPS.question]],
    },
    {
      id: 'commands',
      group: 'app',
      label: copy.app.commands,
      note: notes.everyCommand,
      ways: [[context.paletteKey]],
    },
    {
      id: 'theme',
      group: 'app',
      label: copy.actions.switchTheme(context.otherTheme),
      ways: [[CAPS.shiftT]],
    },
  ]
  if (context.canLogOut) {
    rows.push({
      id: 'logOut',
      group: 'app',
      label: copy.actions.logOut,
      ways: [[context.paletteKey, { k: copy.actions.logOut, plain: true }]],
    })
  }
  return rows
}

/** The map in its groups, for the sheet. */
export function shortcutGroups(context: KeymapContext): ShortcutGroup[] {
  const rows = shortcutList(context)
  return GROUPS.map((id) => ({
    id,
    title: copy.shortcuts.groups[id],
    rows: rows
      .filter((row) => row.group === id)
      .map((row) => (row.note === undefined ? row : { ...row, note: printed(row.note) })),
  }))
}

const STATIC: KeymapContext = {
  paletteKey: { k: '⌘K', name: 'Command K' },
  otherTheme: 'light',
  canLogOut: true,
}

/** A row's ways, for a place that shows keys and not the row: the palette. */
export function keysOf(id: ShortcutId): readonly KeyWay[] {
  return shortcutList(STATIC).find((row) => row.id === id)?.ways ?? []
}

/** A row's first keycap, for the shortcut bar: "P", "⇧E". */
export function keycap(id: ShortcutId): Keycap {
  const first = keysOf(id)[0]?.[0]
  if (!first) throw new Error(`The keyboard map has no key for ${id}.`)
  return first
}

/** Where G goes: each row pressed as G then one key, with that key and the row's name. */
export function goPlaces(): { id: ShortcutId; key: Keycap; label: string }[] {
  return shortcutList(STATIC).flatMap((row) => {
    const way = row.ways.find((each) => each.length === 2 && each[0]?.k === CAPS.g.k)
    const second = way?.[1]
    return second ? [{ id: row.id, key: second, label: row.label }] : []
  })
}

const queryOf = (query: string): string => query.trim().toLowerCase()

/** True when one typed character names this keycap: "g" finds G, "j" finds J and ⇧J. */
export function isFound(cap: Keycap, query: string): boolean {
  const q = queryOf(query)
  if (cap.plain || [...q].length !== 1) return false
  const k = cap.k.toLowerCase()
  return k === q || k === `⇧${q}`
}

const capsOf = (row: Shortcut): Keycap[] => row.ways.flat().filter((cap) => !cap.plain)

/** True when one typed digit falls inside a range row's keys: "3" finds "1 to 5". */
function inRange(row: Shortcut, query: string): boolean {
  const [first, last] = row.range ? (row.ways[0] ?? []) : []
  if (!first || !last || !/^\d$/.test(query)) return false
  return first.k <= query && query <= last.k
}

/** Everything a row is found by: its name, note, group and each key with its names. */
function textOf(row: Shortcut, title: string): string {
  const keys = capsOf(row).map((cap) => `${cap.k} ${cap.name ?? ''} ${cap.words ?? ''}`)
  return [row.label, row.note ?? '', title, ...keys].join(' ').toLowerCase()
}

/**
 * The rows that match what was typed. One character finds its key; two or more find words, each
 * somewhere in the row. Groups with no row left go.
 */
export function filterShortcuts(groups: readonly ShortcutGroup[], query: string): ShortcutGroup[] {
  const q = queryOf(query)
  if (!q) return [...groups]
  const one = [...q].length === 1
  const words = q.split(/\s+/)
  return groups
    .map((group) => ({
      ...group,
      rows: group.rows.filter((row) =>
        one
          ? capsOf(row).some((cap) => isFound(cap, q)) || inRange(row, q)
          : words.every((word) => textOf(row, group.title).includes(word)),
      ),
    }))
    .filter((group) => group.rows.length > 0)
}

/**
 * A row's name or note in pieces, the words typed marked, for the sheet to draw as text. One
 * character marks nothing: it finds a key, not a word.
 */
export function marks(text: string, query: string): { text: string; hit: boolean }[] {
  const words = queryOf(query)
    .split(/\s+/)
    .filter((word) => word.length > 1)
  const lower = text.toLowerCase()
  const hit = new Array<boolean>(text.length).fill(false)
  for (const word of words) {
    for (let at = lower.indexOf(word); at !== -1; at = lower.indexOf(word, at + 1)) {
      hit.fill(true, at, at + word.length)
    }
  }
  const pieces: { text: string; hit: boolean }[] = []
  for (let at = 0; at < text.length; at += 1) {
    const last = pieces.at(-1)
    if (last && last.hit === hit[at]) last.text += text[at]
    else pieces.push({ text: text[at]!, hit: hit[at]! })
  }
  return pieces.length > 0 ? pieces : [{ text, hit: false }]
}
