One sentence about what just changed, with Undo beside it.

## Use

- On `panel` with a 1px `control-border`, `radius-md` corners and `shadow-overlay`. `space-2` of padding, `space-3` before the text, `space-3` between the text and the button.
- The text is one sentence in `body`, a fact in the past tense. A decision on one shot names it, because focus has already moved on to the next shot: "Kept DSCF4135.", "Cleared the keep on DSCF4135." A decision on many shots at once counts them: "Kept 3 shots." Stars say what changed (mockup `261216-star-ratings`): "Kept DSCF4128 with 3 stars." on a shot not kept before, "Rated DSCF4128 3 stars." on a keeper, "Cleared the stars on DSCF4128." ("the star" for one) for 0, and "Cleared the keep and the 3 stars on DSCF4128." for U on a rated keeper.
- **R and A** (mockup `261228-turn-and-auto`) name the shot too, although it stays on screen, on the contact sheet, in the ShotDetail and in the LargeView:

| After | Says | Undo |
| --- | --- | --- |
| R | "Turned DSCF4133 a quarter clockwise." | Yes. Then "Undone. DSCF4133 has its earlier edits again.", or "Undone. DSCF4133 has no edits again." |
| A | "Set the exposure of DSCF4129 to +1.3 EV." The figure is the slider's own: a sign and one place, and "0.0 EV" | The same |
| A, and nothing changed | "The exposure of DSCF4135 needed no change." | None |
| A on a dark photo that stays dark | "DSCF4135 stays as it is: a lighter exposure would turn too much of it white." | None |
| Z pressed before the answer to an A that then changed nothing | "Nothing was undone, because the press before it changed nothing." An older change is left alone | None |

- The button is a secondary Button, 26px tall, "Undo" with the Z Keycap.
- It sits at the bottom right of the sheet, above the ShortcutBar, and in the LargeView above its bar. Below 640px it spans the width above the PhoneActionBar. On the contact sheet the focused shot scrolls clear of it.
- One toast at a time. A new decision replaces the last toast: after two quick presses of P it names the second shot, the one Z undoes. Opening or leaving the LargeView moves the toast with it, and its 8 seconds go on.
- **On the PresetsScreen** it says that changes were left unsaved: "Left Warm evening’s changes unsaved." Undo and Z go back to the DefineScreen with the changes as they were. The same toast shows on whichever screen the person went to.
- **On the DefineScreen** it says what one press took away: "Removed point 1 of 2.", "Reset the curve.", "Reset Warm evening." Undo and Z bring it back. The next change takes the toast away, because Z then undoes that one.
- **In and after the EditView:**

| When | Says | Undo |
| --- | --- | --- |
| Save edits | "Saved the edits on DSCF4133." | Puts the edits back as they were before: "Undone. DSCF4133 has its earlier edits again.", or "Undone. DSCF4133 has no edits again." |
| Cancel, with changes | "Discarded 3 changes on DSCF4133." | Opens the EditView again with the changes |
| Reset edits | "Reset the edits on DSCF4133." | Brings them back, in crop mode too |
| A save that failed after the reader left the view | "The edits on DSCF4133 weren’t saved. The server didn’t answer." The second sentence is the reason: the server's own words, "They were changed in another tab." or "You were logged out." | "Open edits" in its place, without a key. It opens the EditView with the edits as they were |
| The first change of a tone | "DSCF4116 now uses its RAW file, without the camera’s look." | Takes that change back |
| Every tone back at 0 | "DSCF4116 shows the camera’s JPG again." | None: the reader's own change did it |

- **Without a key:** a button that Z does not press has no keycap. That is "Open edits" everywhere, and in the EditView the Undo of another photo's Cancel, for Z there is the photo's own step back.
- **Near a panel** it stands clear of it: at its left, or above a panel at the foot. In the ShotDetail that is the side panel, from the width at which it stands beside the photo. It never covers a button that the reader may press next.
- A press that changes nothing has no toast: P on a kept shot, U on an undecided one, a star key on a shot that already has that rating, 0 on a shot with no stars. Focus still moves on. A is the exception: the shot stays, so only the toast can say that the key was heard.
- It stays for 8 seconds. Z still undoes the last decision after the toast has gone.

## States

- **After a decision:** the fact, naming the shot, and Undo.
- **After Undo:** the fact alone, with no button: "Undone. DSCF4129 is undecided again.", "Undone. DSCF4128 is kept with 3 stars again." or "Undone. DSCF4128 is kept again." for a keeper with no stars.
- **After ⇧E, R or A on a video:** one sentence and no button, because nothing changed: "Videos aren’t edited."

## Never

An error in a toast. An error stays on screen in an InlineError until it is dealt with. A toast as the only place a fact appears: the caption under the photo already holds it. Changes left unsaved are the one exception to both, because nothing on the screen after them can say it: the reader left them, or their save failed after the reader left. That last Toast comes before any other, on every page, and after a login too.

## You provide

The sentence, and the action to undo.

## In the app

Reka UI's `ToastRoot`, with `role="status"`.
