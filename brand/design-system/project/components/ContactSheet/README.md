The review screen: every group of a roll on one grid, with the toast and the shortcuts.

## Use

- **The grid:** five columns at 1000px and wider, four from 640px to 999px, two below 640px. `space-4` between columns and between rows, at every width.
- **A ShotGroup spans as many columns as it has shots**, five at most, and takes the sheet's own column tracks (`grid-template-columns: subgrid`). Every photo on the sheet is then the same size, and two short groups share a row. Below 1000px each group takes a full row.
- A group's side padding is cancelled by an equal negative margin, so the photos line up with the columns.
- Groups run in the order they were taken. The Videos group comes last.
- `space-4` above the grid and `space-6` at its sides. On a phone the sides are `space-3` plus the group's `space-1-5`.
- **The Toast** sits at the bottom right, `space-5` from the edge, above the ShortcutBar. The grid keeps 68px clear at its foot so the toast never covers a caption for good. Below 640px the toast spans the width above the PhoneActionBar.

## Keys

| Key | Does |
| --- | --- |
| J, K | Move to the next or the previous shot, in reading order, across groups |
| P | Keep the focused shot |
| X | Reject the focused shot |
| E | Edit the focused shot |
| ⏎ | Open the focused shot in the ShotDetail |
| Z | Undo the last decision |
| ⌘K | Open the CommandPalette |

Exactly one shot has focus. A click or a tap on a shot moves focus to it. A click or a tap on the focused shot opens it in the ShotDetail.

## States

- **In review:** as above.
- **Being analysed:** shots appear as they are copied. A shot the analysis has not reached says "Not scored yet".
- **Approved, uploaded or closed:** read-only. P, X and E do nothing, and the ShortcutBar and the PhoneActionBar drop them. On a closed roll a rejected shot's ShotTile says "Set aside".
- **Between the two presses of ApproveRoll:** P, X and Z do nothing and a Toast says why. The ShortcutBar drops Keep and Reject, and the PhoneActionBar keeps "Open shot" alone. J, K and ⏎ work as usual.
- **Showing the rejected shots:** ApproveRoll's "Show rejected" leaves only the rejected shots on the grid, in their groups, with their marks and their dimming. One line above the grid, in `caption` and `ink-secondary` with `role="status"`, says "Showing the 9 rejected shots. To change a decision, cancel first." A group's line says how many of its shots show: "Burst · 2 of 5 shots · 14:02". A group with none is absent. J and K walk the shots that show. "Show all shots", Cancel or the approval brings every shot back. It is the sheet's only filter.
- **A decision that wasn't saved:** its InlineError is pinned above the grid, and stays in view while the sheet scrolls.
- **A roll with one failure:** an InlineError sits above the grid.

## You provide

The roll's groups and their shots.

## In the app

The grid needs `subgrid`. Focus moves with Reka UI's `RovingFocusGroup` or a small composable, with one tab stop for the whole sheet.
