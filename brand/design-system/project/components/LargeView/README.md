One shot's photo filling the app's window, to judge it before keeping it.

## Use

- **Opening it:** E on the contact sheet or in the ShotDetail, a click on the ShotDetail's photo from 640px up, or the CommandPalette's "View full screen". It shows the focused shot.
- **The page:** `canvas` over the whole window, the roll list and the header included. It is the app's own view, never the browser's full screen: the browser's full screen (⌃⌘F, F11) makes it larger still.
- **The photo** is fitted whole in the space above the bar, with `space-4` round it, and is drawn clean as in the ShotDetail (call 13): no PencilMark, no tag. A video shows its poster with the play disc. A shot with no photo says "No preview", "Set aside" or "Deleted" in `ink-secondary` where the photo would be, as the ShotDetail does.
- **The bar** along the bottom is drawn like the ShortcutBar: a `line` rule above, `space-2` above and below, `space-5` at the sides, `canvas` behind.
  1. On the left, the shot in words: its number in `code` and `ink`, its file name in `code` and `ink-secondary`, its state word with its glyph (`caption-strong` in `keep` for Kept, `caption` in `ink-secondary` otherwise), and its place in its group in `caption` and `ink-secondary`: "Group 8 · 1 of 4".
  2. On the right, the keys: L H Next and previous, P Keep, U Clear, E Esc Back. Each is a button drawn as the hint: no border, the Keycap and the verb, a `tile` fill on hover and the `focus` ring on focus. L and H are two buttons, the next and the previous shot. A held ⏎ on one presses it once, as on a Button.
- **The Toast** sits at the bottom right, above the bar, as it sits above the ShortcutBar. It is the screen's own toast, moved into the view and back: opening or leaving the view neither replaces it nor starts its 8 seconds again.
- **A decision the server refused** shows at the top of the view, as it is pinned under the SheetHeader on the contact sheet: the InlineError's "A refused decision", one panel each, the newest first, `space-3` apart, on `canvas` with `space-3` round them and a 1px `line` rule below. A failed undo sits there too. Past half the window's height the stack scrolls in itself. The photo is fitted in the space left. "Retry keep" and "Dismiss message" work as on the sheet, and "Show shot" shows the refused shot, still large. On leaving, the same message is on the screen under the view.

## Keys

- L and H, or → and ←, move without deciding. J and K, like ↓ and ↑, do nothing here. P keeps and U or X clears the keep, then the next shot in order shows, still large (the move after a decision, below). Z undoes the last decision and shows the shot it undid.
- E or Esc goes back to where E was pressed, the contact sheet or the ShotDetail, with the shot now on screen focused. G goes back to the contact sheet at once, from over the ShotDetail too, and starts the G keys with the same press (call 88).
- A click on the photo goes back too. The bar's keys are buttons for a mouse.
- ⇧E says "Edit is coming. Nothing changed.", as everywhere else. ⌘K opens the CommandPalette over it, with "Leave full screen" (Esc).

## The move after a decision

P keeps the shot and moves to the next shot in order, across groups. U clears the keep and moves on. On a shot already kept P changes nothing and moves on with no toast, and so does U on an undecided shot. On the last shot of the roll the decision is made and focus stays. A held P acts once. The same rule holds on the contact sheet and in the ShotDetail.

## States

- **In review:** the four keys.
- **On a roll past review, and between the two presses of ApproveRoll:** P Keep and U Clear are absent, as in the ShortcutBar. The state word says Kept or Rejected.
- **A video:** its poster and the play disc. An undecided video's state word is "Video", as on its tile.
- **A decision the server refused:** its InlineError at the top of the view, above the photo, with its three actions.
- **Below 640px:** the bar's sides are `space-3`, and the keys wrap under the shot's words. Each key takes presses over 44px of height and looks as it does above 640px: the rows of keys sit `space-6` apart and the bar has `space-3` below them, so no two targets meet. A phone reaches the view only from the palette: "Open shot" already shows the photo the full width of the screen, so a tap on the ShotDetail's photo does nothing new there.

## Accessibility

A modal dialog named by the shot's file name: "DSCF4133, full screen". Focus moves into it on opening and back to the focused shot on leaving, unless a command has put it elsewhere meanwhile: "Approve roll" from the palette leaves it on Cancel. The shot's words in the bar are the dialog's live description, so a move reads the next shot's name. The L and H buttons are named "L Next shot" and "H Previous shot": each name starts with the key it shows. A refused decision's panel carries `role="alert"`, as everywhere.

## You provide

The focused shot, its place in its group, whether the roll takes decisions, the refused decisions and a failed undo, and the actions for next, previous, keep, clear and back.

## In the app

Reka UI's `DialogRoot`, as the CommandPalette: `LargeView.vue`, mounted by the contact sheet and the shot detail view.
