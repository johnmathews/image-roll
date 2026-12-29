The keys for the current screen, in view along the bottom.

## Use

- A row of hints under a `line` rule, with `space-2` above and below and `space-5` at the sides.
- Each hint is one or two Keycaps and a verb in `caption` and `ink-secondary`, `space-1-5` apart. Hints sit `space-4` apart and wrap onto a second row when they must.
- The verb stands alone, because the key acts on the focused shot: "Keep", "Reject", "Rate".
- A range of keys is two Keycaps with "to" between them, `space-1` apart: "1 to 5 Rate" (Keycap).
- Shown at 640px and wider. Below that the PhoneActionBar takes its place.
- **Absent on the contact sheet in a window lower than 560px,** where it takes the room of the photos (SheetHeader, "In a low window"). Every key works there, and the ShortcutSheet lists them. The list after G is absent there too.
- Undo is absent on purpose on a roll: ⌘Z shows on the Toast after each action. The EditView, its crop mode and the DefineScreen are the exception, with "⌘Z Undo": most steps there have no toast.
- Redo is in no bar. The ShortcutSheet lists it, and the Toast offers it after an undo.
- 0 Clear stars is absent on purpose, as Undo and ⇧A are (mockup `261216-star-ratings`): with it the bar takes two rows below a window of about 1190px. 0 is in the ShortcutSheet and on the ShotDetail's "Clear stars" button.

- **R Turn and A Auto exposure are absent on the contact sheet and in the shot view** (brand design call 163), to keep the bar short. They are in the LargeView's bar, in the ShortcutSheet, in the CommandPalette and on the ShotDetail's buttons.

The bar has one row from:

| Screen | On a Mac | In a window with the side column | Not on a Mac | In a window with the side column |
| --- | --- | --- | --- | --- |
| Contact sheet | 1257px | 1465px | 1330px | 1538px |
| Shot detail view | 976px | 1184px | 1027px | 1235px |
| EditView, no side column | 988px | | 1032px | |
| EditView, crop mode | 1072px | | 1187px | |

R and A would make the first two about 187px longer. With the photo size, F and V the contact sheet's bar has two rows in a window under 1465px, and under 1538px where the keys are words (Keycap): "Enter Open", "Shift E Edit", "Ctrl K Commands".

## States

| Screen | Hints |
| --- | --- |
| Contact sheet | L H Move, P Keep, X Reject, 1 to 5 Rate, E Full screen, ⏎ Open, ⇧E Edit, − + Photo size, F Kept only, V One group per row, ? Shortcuts, / Search, ⌘K Commands |
| Shot detail view | L H Next and previous, P Keep, X Reject, 1 to 5 Rate, E Full screen, Esc Back, ⇧E Edit, ? Shortcuts, / Search, ⌘K Commands |
| An approved roll, and between the two presses of ApproveRoll | Keep, Reject, Rate and Edit are absent, and between the two presses Kept only too |
| Kept only is on | One group per row is absent |
| EditView | P Preset, T Next tab, ↑ ↓ Choose, ← → Adjust, A Auto exposure, C Clipping, R Crop, \ Original, ⌘Z Undo, ⏎ Save, Esc Cancel |
| EditView, crop mode | ← → ↑ ↓ Move, ⇧ Move further, S V H Straighten, Vertical, Horizontal, R Turn, A Ratio, O Swap, ⌘Z Undo, ⌫ Reset crop, ⏎ Apply, Esc Back |
| After G | G then · R Roll list · C Contact sheet · S Settings · P Profile · Esc Cancel, in place of the screen's hints |

A hint is listed only when its key works. No hint is ever faded.

"? Shortcuts" names the key of the ShortcutSheet, which lists every key of the app, "/ Search" the SearchPanel's, and "⌘K Commands" the CommandPalette's. "/ Search" stands before "⌘K Commands" on every screen, Profile and Settings included, because search works on each of them: the bar adds it itself. The EditView is the exception, with keys enough of its own: `?`, `/` and ⌘K work there and are not listed. The bar never shows on a phone, so neither does "? Shortcuts" or "/ Search": the top bar's "Search" button stands for `/` there (AppShell).

## After G

G starts a sequence: the next key is a place. For 1.5 seconds, or until that second key, the bar lists where G goes in place of the screen's hints: the G Keycap and "then" in `caption` and `ink`, then each second key and its place ("R Roll list", "C Contact sheet"), then "Esc Cancel". The places come from the app's keyboard map, so a place added there joins the bar. The bar is a polite live region while it shows them, so a screen reader hears the list once. Esc, any other key or the 1.5 seconds end it, and the screen's hints come back. A stray G does nothing else.

The LargeView draws its own bar in this style, with the shot's words on the left and its keys as buttons.

## The move after a decision

P keeps the focused shot and moves focus to the next shot in order, across groups, as L does. X, or U, rejects the shot, takes its keep and its stars, and moves on. 1 to 5 give the shot that many stars, keep it and move on; 0 clears the stars, keeps the shot and moves on. On a shot already kept P changes nothing and moves on with no toast, and so do X and U on a shot that is not kept. On the last shot of the roll focus stays. Undo puts focus back on the shot it undid, also when the press had changed nothing. Redo of one shot's decision moves on to the next shot, as its key did, and redo of an edit stays on the shot. E opens the LargeView of the focused shot.

## You provide

The screen's keys and their verbs.
