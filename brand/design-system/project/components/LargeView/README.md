One shot's photo filling the app's window, to judge it before keeping it.

## Use

- **Opening it:** E on the contact sheet or in the ShotDetail, a click on the ShotDetail's photo from 640px up, or the CommandPalette's "View full screen". It shows the focused shot.
- **The page:** `canvas` over the whole window, the roll list and the header included. It is the app's own view, never the browser's full screen: the browser's full screen (⌃⌘F, F11) makes it larger still.
- **The photo** is fitted whole in the space above the bar, with `space-4` round it, and is drawn clean as in the ShotDetail (call 13): no PencilMark, no tag. A shot with edits is drawn with them, and the bar says "Edited" in `caption` and `ink-secondary` after its state word. While a quick version stands in for the exact picture it says "Edited, quick version" there (mockup `261228-turn-and-auto`, 2A), and nothing else says so. When it can't be drawn with them, the plain photo shows, the bar says "Edit not shown" in that place (on a phone the shot's words wrap rather than cut its name), and a line of the bar's whole width above the rest gives the server's reason in `caption` and `ink`, with its hint under it in `ink-secondary`, as in the ShotDetail. A layer of the CompositionOverlay the reviewer turned on is drawn over it, as in the ShotDetail. A video shows its poster with the play disc. A shot with no photo says "No preview", "Set aside" or "Deleted" in `ink-secondary` where the photo would be, as the ShotDetail does.
- **The bar** along the bottom is drawn like the ShortcutBar: a `line` rule above, `space-2` above and below, `space-5` at the sides, `canvas` behind.
  1. On the left, the shot in words: its number in `code` and `ink`, its file name in `code` and `ink-secondary`, its state word with its glyph (`caption-strong` in `keep` for Kept and in `reject` for Rejected, `caption` in `ink-secondary` for Not viewed) and after "Kept" its stars as the ShotTile draws them, and its place in its group in `caption` and `ink-secondary`: "Group 8 · 1 of 4".
  2. On the right, the keys: L H Next and previous, P Keep, X Reject, "1 to 5" with the rating control, R Turn, A Auto exposure, ⇧E Edit, E Esc Back (mockup `261228-turn-and-auto`, 1B). The rating control is the ShotDetail's, smaller to fit the bar: five star buttons 22px square, each star 14px, lit in `keep` up to the rating and outlined in `ink-secondary` above it, after the "1 to 5" Keycaps (mockup `261216-star-ratings`). The key 0 clears the stars and has no place in the bar. Each is a button drawn as the hint: no border, the Keycap and the verb, a `tile` fill on hover and the `focus` ring on focus. L and H are two buttons, the next and the previous shot. A held ⏎ on one presses it once, as on a Button.
- **The Toast** sits at the bottom right, above the bar, as it sits above the ShortcutBar. Its button has the key of Undo and Redo, so the bar has neither. It is the screen's own toast, moved into the view and back: opening or leaving the view neither replaces it nor starts its 8 seconds again.
- **A decision the server refused** shows at the top of the view, as it is pinned under the SheetHeader on the contact sheet: the InlineError's "A refused decision", one panel each, the newest first, `space-3` apart, on `canvas` with `space-3` round them and a 1px `line` rule below. A failed undo or redo sits there too. Past half the window's height the stack scrolls in itself. The photo is fitted in the space left. "Retry keep" and "Dismiss message" work as on the sheet, and "Show shot" shows the refused shot, still large. On leaving, the same message is on the screen under the view.

## One row or two

The bar wraps to a second row where the window leaves no room. Measured with "DSCF4133", "Not viewed" and "Group 8 · 1 of 4":

| The bar says | One row from, on a Mac | Elsewhere, with "Shift E" |
| --- | --- | --- |
| No edits | 1161px | 1190px |
| "Edited" | 1208px | 1237px |
| "Edit not shown" | 1253px | 1282px |
| "Edited, quick version" | 1284px | 1313px |
| "Edited, quick version", kept with 5 stars | 1319px | 1348px |

Where the longer words alone need the second row, the photo grows a little as the exact picture comes. At 1280px that is so for a quick version of a shot not viewed yet and of a keeper with stars, and not on a Mac for "Edit not shown" too.

## Keys

- L and H, or → and ←, move without keeping: the shot they leave is Rejected from then on, unless it is kept. Held down, they mark only the shot they start from. With Kept only on they walk the kept photos. J and K, like ↓ and ↑, do nothing here. P keeps and X or U rejects the shot, its keep and its stars gone, then the next shot in order shows, still large (the move after a decision, below). 1 to 5 give the shot that many stars and keep it, and 0 clears its stars and keeps it; each then shows the next shot, as P does. ⌘Z or Z takes back the last action and shows its shot. ⇧⌘Z or ⇧Z puts it back: a decision then moves on to the next shot, and an edit stays.
- R turns the photo a quarter clockwise, and A sets its exposure. Both are saved at once as an edit, the shot on screen stays, and Undo takes them back. The Toast has the words.
- E or Esc goes back to where E was pressed, the contact sheet or the ShotDetail, with the shot now on screen focused. G goes back to the contact sheet at once, from over the ShotDetail too, and starts the G keys with the same press (call 88).
- A click on the photo goes back too. The bar's keys are buttons for a mouse. The stars are cleared with 0, or on the ShotDetail.
- O, S and D show or hide a layer of the CompositionOverlay, one at a time, as in the ShotDetail, on a shot that has an overlay. The layer stays on through L and H, and when the view closes over the ShotDetail; closed over the contact sheet, it turns off. The bar does not change.
- ⇧E opens the EditView, and Save edits or Cancel there comes back to this view with the same shot. ⌘K opens the CommandPalette over it, with "Leave full screen" (Esc).

## The move after a decision

P keeps the shot and moves to the next shot in order, across groups. X or U rejects the shot and moves on. 1 to 5 and 0 move on too. On a shot already kept P changes nothing and moves on with no toast, and so do X and U on a shot that is not kept, a star key on a shot that already has that rating, and 0 on a shot with no stars. On the last shot of the roll the decision is made and focus stays. A held P acts once. The same rule holds on the contact sheet and in the ShotDetail.

## States

- **In review:** the keys and the rating control.
- **On a roll past review, and between the two presses of ApproveRoll:** P Keep, X Reject, the rating control, R Turn, A Auto exposure and ⇧E Edit are absent, as in the ShortcutBar. The state word says Kept or Rejected, and a kept shot keeps its stars after it.
- **A video:** its poster and the play disc. R Turn, A Auto exposure and ⇧E Edit are absent. Its state word is a photo's, as on its tile.
- **A decision the server refused:** its InlineError at the top of the view, above the photo, with its three actions.
- **Below 640px:** the bar's sides are `space-3`, and the keys wrap under the shot's words. The rating control is absent: a phone sets stars under the ShotDetail, in the PhoneActionBar's star row. Each key takes presses over 44px of height and looks as it does above 640px: the rows of keys sit `space-6` apart and the bar has `space-3` below them, so no two targets meet. A phone reaches the view only from the palette: "Open shot" already shows the photo the full width of the screen, so a tap on the ShotDetail's photo does nothing new there.

## Accessibility

A modal dialog named by the shot's file name: "DSCF4133, full screen". Focus moves into it on opening and back to the focused shot on leaving, unless a command has put it elsewhere meanwhile: "Approve roll" from the palette leaves it on Cancel. The shot's words in the bar are the dialog's live description, so a move reads the next shot's name. The L and H buttons are named "L Next shot" and "H Previous shot": each name starts with the key it shows. The rating control is a `radiogroup` named "Stars for DSCF4133" of five `radio`s named "1 star" to "5 stars". A refused decision's panel carries `role="alert"`, as everywhere.

## You provide

The focused shot, its place in its group, whether the roll takes decisions, the refused decisions and a failed undo or redo, the shot's stars, and the actions for next, previous, keep, clear, rate, clear stars, turn, auto exposure and back. Whether the picture on screen is a quick version.

## In the app

Reka UI's `DialogRoot`, as the CommandPalette: `LargeView.vue`, mounted by the contact sheet and the shot detail view.
