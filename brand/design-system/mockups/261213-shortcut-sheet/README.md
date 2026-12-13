# Keyboard shortcuts: the ? sheet and the full keyboard map

**Question:** what `?` and ⌘K open, now that the app is to be driven from the keyboard alone, and
what the sheet of keyboard shortcuts holds and looks like. ⌘K already opens the command palette
([CommandPalette](../../project/components/CommandPalette/README.md)), so one key has to give way.
Stays as it is: the contact sheet, the shot view, the palette's look, and every key of
[frontend.md](../../../../docs/frontend.md) §5 except E and where focus goes after P and U.

The owner's words, 2026-12-13: "generally we want this to be able to be completely keyboard driven
(like linear.app)." and "the `?` key (as well as cmnd-k) should bring up a modal of keyboard
shortcuts, on a wide desktop screen the modal can be arranged in columns to make good use of space.
it should have a search filter at the top too".

**Status:** decided (2026-12-14): A, with the recommended keys.

**Link:** https://claude.ai/artifact/6mv3ZP3DgD5jxJX1Gvtc7g (private, published 2026-12-13; slug `2ec31bd8-8dbb-4c70-add4-0f90edb42617`).

## Options

The owner answers by letter, and answers the four questions under "Questions besides the letter".

- **A. `?` opens the sheet, ⌘K stays the palette.** The palette gains a last heading, Help, with
  one row, "Keyboard shortcuts" and its `?`; "short", "keys" and "help" find it. The palette's rows
  show the new keys. The sheet's foot names the palette ("⌘K Search and commands"), so each leads
  to the other. The shortcut bar gains "? Shortcuts". Linear splits them the same way. Cost: two
  windows, one key each; the palette has six headings.
- **B. ⌘K and `?` both open the sheet; the palette moves to ⌘J.** What the owner's words say,
  taken literally. The palette is unchanged but for its key. Cost: ⌘K means "run a command" in
  Linear, Slack, GitHub and this app since its first build, so the habit breaks. Ctrl J opens the
  downloads list in Chrome on Windows and Linux, so the page must take it first. Every hint, test
  and doc that names ⌘K changes (the shortcut bar, the roll list's foot, the Keycap and palette
  cards, frontend.md §5, the end-to-end tests).
- **C. One window with two tabs, Commands and Shortcuts.** ⌘K opens it on Commands, `?` on
  Shortcuts. Inside, ⌘K goes to Commands and `?` in an empty field goes to Shortcuts. What is
  typed stays when the tab changes. Cost: the palette is rebuilt as a window across the screen,
  and its list flows into columns, where ↑ and ↓ are harder to follow than in one list. A `?`
  typed into a filled field is a character, so the key does two things inside the window.

Recommended: **A.** It keeps the palette as built and as every keyboard user expects it, gives the
sheet a key of its own that the owner asked for, and costs one row. The sheet and the palette point
at each other, so neither is a dead end.

## The sheet (every option)

1. A panel like the palette's: `panel`, a 1px `control-border`, `radius-lg`, `shadow-overlay`, no
   scrim (call 5). Up to 1240px wide, 56px from the top of the window.
2. The keys flow into columns at least 200px wide: five at 1440px, four at 1000px, one under
   640px. A group never breaks across columns. Five groups: Moving, Deciding, Viewing, Going to, App.
3. A row: the command's name in `body`; a note in `caption` and `ink-secondary` where the key works
   on one screen only or does more; the keys on the right. Alternatives read "J or →", sequences
   "G then R". Edit is faded to 40% with `aria-disabled` (call 48).
4. The filter, "Find a shortcut", has focus on open. Words narrow the rows to those holding every
   word in the name, the note, the group or a key's name ("escape", "shift", "slash"), set in
   weight 600 and underlined. One character finds its key: `g` lists every G sequence, and the
   found keycap takes an `ink` border. Groups with no row left go. Nothing found: "No shortcut
   matches “rotate”." and where the commands without a key are.
5. A list, not a menu: rows are not buttons and ⏎ runs nothing. It lists every key of the app, the
   same on every screen. Log out only on a server that asks for a login.
6. Close (a quiet button with Esc) or Esc closes it and gives focus back to the shot that had it.
7. **On a phone it is absent.** A phone has no keys, so no button, bar or palette row offers it,
   and the phone's buttons stay as they are (frontend.md §5.1). `?` still opens it in a window under
   640px that has a keyboard (a narrowed desktop browser, an iPad with a keyboard in split view):
   one column over the whole screen, with a Close button and the TextField's phone size (44px,
   16px text). The page draws that case as the phone.
8. **After G** the shortcut bar lists where G goes ("G then · R Roll list · C Contact sheet ·
   S Settings · P Profile · Esc Cancel") for 1.5 seconds or until the second key, in a polite live
   region.

## The full keyboard map

New or changed keys are marked. The rest is frontend.md §5 today.

| Group | Keys | Does |
| --- | --- | --- |
| Moving | J or →, K or ← | Next shot, previous shot |
| Moving | ↓ or ↑ | Shot below or above (contact sheet) |
| Deciding | P | Keep shot. **Changed:** then moves to the next shot |
| Deciding | U | Clear keep. **Changed:** then moves to the next shot |
| Deciding | Z | Undo last decision |
| Deciding | **⇧A** | **New:** Approve roll's first press; focus goes to the confirm button, ⏎ is the second press, Esc cancels |
| Deciding | **D** | Edit shot (coming). **Moved** off E (question 1) |
| Viewing | ⏎ | Open shot (contact sheet) |
| Viewing | **E** | **New:** full screen, from the sheet or the shot view; E or Esc leaves |
| Viewing | Esc | Back to contact sheet (shot view); cancels Approve roll's second step |
| Going to | **G then R, C, S, P** | **New:** roll list, the contact sheet of the last roll open, Settings, Profile |
| Going to | **⇧J, ⇧K** | **New:** next and previous roll, in the roll list's order (question 3) |
| Going to | **/** | **New:** search: shots, rolls and the docs; no tags or people for now |
| App | **?** | **New:** the keyboard shortcuts |
| App | ⌘K | Search and commands (option A and C; the sheet in B, with the palette on **⌘J**) |
| App | **⇧T** | **New:** switch theme (question 4) |
| App | ⌘K, then Log out | Log out has no key of its own; also on Profile |

Unchanged: no key runs while a field has the text or with ⌘, Ctrl or Alt held, except the
palette's; J, K and the arrows repeat when held, nothing else does.

## Questions besides the letter

1. **Edit's new key**, now that E is Full screen: D (recommended: Lightroom's key for its edit
   view, and free), ⇧E, or no key until editing is built.
2. **Approve roll from the keyboard**: ⇧A starts the two presses and ⏎ is the second
   (recommended), or no key, the palette's row only.
3. **Next and previous roll**: ⇧J and ⇧K (recommended: the shot keys one level up), or `]` and
   `[`, which need AltGr on some European keyboards.
4. **The theme**: ⇧T (recommended: a second press undoes it), or the palette only, as call 18 says
   today.

## The colour

No new value. The sheet is built from the palette's roles; the one new pairing is a found keycap's
border in `ink`. Measured on the page (dark, light):

| Pair | Minimum | Measure |
| --- | --- | --- |
| A row's name, `ink` on `panel` | 4.5 | 15.0, 16.6 |
| A note, a heading, "then", "or", `ink-secondary` on `panel` | 4.5 | 7.4, 7.2 |
| A keycap, `ink` on `tile` | 4.5 | 13.8, 13.5 |
| The panel's and a keycap's border, `control-border` on `panel` | 3 | 3.9, 4.0 |
| A found keycap's border, `ink` on `panel` | 3 | 15.0, 16.6 |
| The placeholder, `ink-secondary` on `canvas` | 4.5 | 7.8, 6.6 |
| The focus ring, `focus` on `panel` | 3 | 8.8, 6.1 |
| A: the palette's highlighted row, `ink` on `tile`; its marker, `accent` on `tile` | 4.5; 3 | 13.8, 13.5; 8.1, 4.9 |
| C: the selected tab, `ink` on `tile`; the other, `ink-secondary` on `panel` | 4.5 | 13.8, 13.5; 7.4, 7.2 |

The faded Edit row is below 4.5:1, which the contrast rule allows for a switched-off control (call 48).

## The words

| Where | Says |
| --- | --- |
| The sheet's title, A and B | Keyboard shortcuts |
| The field's label, placeholder | Find a shortcut; "full screen" |
| The close button | Close, with the Esc keycap |
| The foot, A (B) | ⌘K (⌘J) Search and commands |
| Nothing found | No shortcut matches “rotate”. Every command, with a key or without, is in Search and commands: ⌘K. (C: "is on the Commands tab.") |
| The palette's new row, A | Help · Keyboard shortcuts, with `?` |
| The tabs, C | Commands ⌘K · Shortcuts ? |
| The shortcut bar | J K Move, P Keep, U Clear, E Full screen, D Edit (faded), ⏎ Open, ? Shortcuts, ⌘K Commands |
| The bar after G | G then · R Roll list · C Contact sheet · S Settings · P Profile · Esc Cancel |
| Row notes | Then moves to the next shot; ⏎ approves, Esc cancels; Coming; Contact sheet; E or Esc to leave; Shot view; The last roll open; Your password; In the roll list's order; Shots, rolls and the docs; This list; Every command, with a key or without |

## Notes

1. **Screens this map reaches that do not exist yet.** Settings, Profile, full screen and `/`
   search are proposed by other mockups of the same review. The sheet lists a key only once its
   screen is built; until then the row is absent, like a palette command with nothing to do.
2. **One key, one meaning.** After G the next key is a place, so G then P goes to Profile and does
   not keep. A stray G times out after 1.5 seconds. ⇧A, ⇧J, ⇧K and ⇧T take Shift so a slip of one
   finger does not approve or leave the roll.
3. **`?` and `/` share a key** on a US keyboard; the app reads the character typed (`event.key`),
   so both work on any layout. Firefox's quick find on `/` is taken by the page.
4. **Accessibility for the build.** The sheet is a Reka `DialogRoot` like the palette, with
   `aria-labelledby` on its title (C: on the tab list). Each group is a `section` named by its
   heading; a row is a list item, and a keycap a `<kbd>` with its name ("Shift A", "G then R"). The
   count of rows found is announced politely as the filter narrows.
5. **The palette's headings** (Shot, Roll, Go to, Theme, Login) and the sheet's groups (Moving,
   Deciding, Viewing, Going to, App) differ on purpose: the palette sorts by what a command acts
   on, the sheet by what the hand does.

## What the pick adds to the design system (before any code)

- **Every option:** a new component, ShortcutSheet (README and preview in both themes, the states
  open, typed, one character and nothing found, and the narrow window); ShortcutBar's states gain
  "E Full screen", "D Edit", "? Shortcuts" and the bar after G; Keycap's README gains "then" for
  a sequence and "or" for alternatives; the copy joins `frontend/src/lib/copy.ts`; frontend.md §5
  gets the new map; brand-design.md §10 gains numbered calls for the sheet, G sequences and the keys
  above; docs/brand.md §4 lists this mockup.
- **A:** CommandPalette's README gains the Help heading and its row, and the new keycaps on its rows.
- **B:** every card and hint that shows ⌘K changes to ⌘J (Keycap, CommandPalette, AppShell's foot,
  ShortcutBar), and call 18's wording.
- **C:** CommandPalette is replaced by a window with two tabs: a new README and preview, its list
  in columns, and the tab row.

## Decision

**A.** `?` opens the shortcut sheet, and ⌘K stays the command palette, which gains a "Keyboard shortcuts" row. The palette runs commands; the sheet only lists the keys. New keys, all as recommended: ⇧A starts Approve roll and ⏎ confirms it, ⇧J and ⇧K go to the next and previous roll, ⇧T switches the theme, and G then R, C, S or P go to the roll list, the contact sheet, Settings and Profile. Edit's key is ⇧E (the keyboard review flow mockup), not D.

The owner's words, 2026-12-14: "3. what is the difference between the palette and the sheet? option A for now. (the app is able to be completely keyboard driven, but mouse/pointer is also possible)." Asked about the keys: "Yes, all recommended". Edit's key: "2. a." (⇧E).

## Rounds

- **1, 2026-12-13:** the first options, A, B and C, with the sheet and the full map.
- **Decided, 2026-12-14:** see Decision.

## How this mockup is built

`index.html` is the page. `screen.css`, `screen.js` and `photos.js` are links to the files in
[`../shared/`](../shared/README.md); the page draws its own tiles with every shot kept or undecided,
because the shared files still draw the withdrawn reject state. `proto.js` and `proto.css` draw the
sheet, the palette and the shortcut bar for the stills, and `try.html` wires them to the keyboard:
`?`, ⌘K (⌘J in B), the filter, Esc and G sequences, with a switch for the option and the theme.
Build and render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261213-shortcut-sheet
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261213-shortcut-sheet/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```

Open `dist/preview.html`, or `dist/try.html?option=a` to try it with a keyboard.
