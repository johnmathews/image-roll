The review screen: every group of a roll on one grid, with the toast and the shortcuts.

## Use

- **The grid:** as many equal columns as fit at the chosen photo size, `space-4` apart, and `space-4` between rows (mockup `261229-rows-and-picks`). Below 640px always two.
- **The photo size** is the least width of a column: 150, 180, 220, 270, 330 or 420px. 220px is where a browser starts. − and + in the SheetHeader and on the keyboard move one step, and the browser remembers it. The photos change and the text keeps its size. The focused shot stays in view.
- **Every ShotGroup has a row of its own** and takes the sheet's column tracks (`grid-template-columns: subgrid`), so every photo on the sheet is the same size. With "One group per row" off, groups share a row, each in its own box (ShotGroup). The browser remembers which.
- In a row of its own a group's side padding is cancelled by an equal negative margin, so the photos line up with the columns.
- Groups run in the order they were taken. The Videos group comes last.
- `space-4` above the grid and `space-6` at its sides. On a phone the sides are `space-3` plus the group's `space-1-5`.
- **The Toast** sits at the bottom right, `space-5` from the edge, above the ShortcutBar where there is one. The grid keeps 68px clear at its foot so the toast never covers a caption for good. Below 640px the toast spans the width above the PhoneActionBar.

## Keys

| Key | Does |
| --- | --- |
| L, H or →, ← | Move to the next or the previous shot, in reading order, across groups |
| J, K or ↓, ↑ | Move to the shot below or above, by where the tiles sit, in either layout |
| P | Keep the focused shot |
| X, U | Reject the focused shot: a keep and its stars go too. Focus moves on |
| 1 to 5, 0 | Rate the focused shot, clear its stars |
| E | Fill the window with the focused shot, in the LargeView |
| ⇧E | Edit the focused shot, in the EditView |
| R | Turn the focused shot's photo a quarter clockwise. Focus stays |
| A | Set the focused shot's exposure. Focus stays |
| ⏎ | Open the focused shot in the ShotDetail |
| ⌘Z or Z | Take back the last action, with focus on its shot |
| ⇧⌘Z or ⇧Z | Put it back. A decision moves focus on, an edit doesn't |
| − and + | Make the photos smaller or larger. + is the = key, with or without ⇧ |
| F | Show the kept photos only, and all of them again |
| V | One group per row, on and off |
| ⌘K | Open the CommandPalette |

Exactly one shot has focus. A click or a tap on a shot moves focus to it. A click or a tap on the focused shot opens it in the ShotDetail.

## Rejected by moving on

A shot that is not kept has its cross once the reviewer moves on from it: by L, H, J, K or an arrow, by a click on another shot, or by a decision that moves focus. A key held down marks the shot it starts from and none that it flies past. **On the last shot of the roll L and → mark it too,** though focus stays, for the reviewer has gone through the roll. A held key that arrives there doesn't. Focus alone draws nothing, and neither does a shot that a jump passed over, a change of photo size or layout, Kept only, a reload, or a press between the two presses of ApproveRoll. The mark is drawn at once and no toast says so. ⌘Z passes over it, because moving is no action.

## The suggested photo

In each group of two or more, the photo that the app suggests has a blue border and a large "Suggested" tag until it is kept or rejected (ShotTile, mockup `261229-suggested-border`, 1C). So the blue ones left are the groups still to look at. A photo alone in its group has neither. The border comes and goes without moving anything. There is none past review, nor with Kept only on.

## States

- **In review:** as above.
- **A window lower than 560px:** the SheetHeader scrolls away with the photos and the ShortcutBar is absent. The panel of suggestions stays beside the photos from 1000px and scrolls in itself.
- **Being analysed:** shots appear as they are copied. A shot the analysis has not reached says "Not scored yet".
- **Approved, uploaded or closed:** read-only. P, X, U, the stars' keys, ⇧E, R and A do nothing, and the ShortcutBar and the PhoneActionBar drop them. On a closed roll the ShotTile of a rejected shot says "Set aside", and "Deleted" once its files are gone. The photo size, One group per row and Kept only work as in review.
- **Between the two presses of ApproveRoll:** P, U, X, R, A, Undo and Redo do nothing and a Toast says why. Kept only is off for use. The ShortcutBar drops Keep, Reject, Rate, Edit and Kept only, and the PhoneActionBar keeps "Open shot" alone. H, J, K, L, the arrows and ⏎ work as usual.
- **Showing the discarded shots:** ApproveRoll's "Show discarded" leaves only the shots that are not kept on the grid, rejected and not viewed, in their groups. One line above the grid, in `caption` and `ink-secondary` with `role="status"`, says "Showing the 31 discarded shots. To change a decision, cancel first." A group's line says how many of its shots show: "Burst · 2 of 5 shots · 14:02". A group with none is absent. H and L walk the shots that show. "Show all shots", Cancel or the approval brings every shot back.
- **Kept only:** the kept photos alone, close together in one grid at the chosen size, with no band, no group and no order but the roll's. One line above them, in `caption` and `ink-secondary` with `role="status"`, says "Showing the 7 photos you kept." ("Showing the 1 photo you kept."). One group per row is off for use meanwhile. H and L walk these photos only, in the ShotDetail and the LargeView too. X takes the focused photo out and focus goes to the next one; Undo brings it back. When the focused shot is not kept as the filter comes on, focus goes to the kept shot before it, or else to the first. The browser does not remember it: a roll opens with every shot.
- **Kept only, with nothing kept:** an EmptyState in the grid's place, "You haven’t kept a photo yet." and the secondary Button "Show all photos".
- **A decision that wasn't saved:** its InlineError is pinned above the grid, and stays in view while the sheet scrolls.
- **A roll with one failure:** an InlineError sits above the grid.
- **An uploaded or closed roll with files not in Immich:** the NotInImmich note sits above the grid, where a refused decision's InlineError sits, and scrolls with the sheet. With none, the sheet is as above.

## You provide

The roll's groups and their shots, the photo size, the layout, and whether the kept photos show alone.

## In the app

The grid needs `subgrid`. Focus moves with Reka UI's `RovingFocusGroup` or a small composable, with one tab stop for the whole sheet.
