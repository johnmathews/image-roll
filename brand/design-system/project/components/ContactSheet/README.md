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
| L, H or →, ← | Move to the next or the previous shot, in reading order, across groups |
| J, K or ↓, ↑ | Move to the shot below or above, by where the tiles sit |
| P | Keep the focused shot |
| U, X | Clear the keep: the focused shot is undecided again |
| 1 to 5, 0 | Rate the focused shot, clear its stars |
| E | Fill the window with the focused shot, in the LargeView |
| ⇧E | Edit the focused shot, in the EditView |
| R | Turn the focused shot's photo a quarter clockwise. Focus stays |
| A | Set the focused shot's exposure. Focus stays |
| ⏎ | Open the focused shot in the ShotDetail |
| ⌘Z or Z | Take back the last action, with focus on its shot |
| ⇧⌘Z or ⇧Z | Put it back. A decision moves focus on, an edit doesn't |
| ⌘K | Open the CommandPalette |

Exactly one shot has focus. A click or a tap on a shot moves focus to it. A click or a tap on the focused shot opens it in the ShotDetail.

## States

- **In review:** as above.
- **Being analysed:** shots appear as they are copied. A shot the analysis has not reached says "Not scored yet".
- **Approved, uploaded or closed:** read-only. P, U, the stars' keys, ⇧E, R and A do nothing, and the ShortcutBar and the PhoneActionBar drop them. On a closed roll the ShotTile of a rejected shot says "Set aside", and "Deleted" once its files are gone.
- **Between the two presses of ApproveRoll:** P, U, X, R, A, Undo and Redo do nothing and a Toast says why. The ShortcutBar drops Keep and Clear, and the PhoneActionBar keeps "Open shot" alone. H, J, K, L, the arrows and ⏎ work as usual.
- **Showing the discarded shots:** ApproveRoll's "Show discarded" leaves only the undecided shots on the grid, in their groups. One line above the grid, in `caption` and `ink-secondary` with `role="status"`, says "Showing the 31 discarded shots. To change a decision, cancel first." A group's line says how many of its shots show: "Burst · 2 of 5 shots · 14:02". A group with none is absent. H and L walk the shots that show. "Show all shots", Cancel or the approval brings every shot back. It is the sheet's only filter.
- **A decision that wasn't saved:** its InlineError is pinned above the grid, and stays in view while the sheet scrolls.
- **A roll with one failure:** an InlineError sits above the grid.
- **An uploaded or closed roll with files not in Immich:** the NotInImmich note sits above the grid, where a refused decision's InlineError sits, and scrolls with the sheet. With none, the sheet is as above.

## You provide

The roll's groups and their shots.

## In the app

The grid needs `subgrid`. Focus moves with Reka UI's `RovingFocusGroup` or a small composable, with one tab stop for the whole sheet.
