One sentence about what just changed, with Undo or Redo beside it.

## Use

- On `panel` with a 1px `control-border`, `radius-md` corners and `shadow-overlay`. `space-2` of padding, `space-3` before the text, `space-3` between the text and the button.
- The text is one sentence in `body`, a fact in the past tense. A decision on one shot names it, because focus has already moved on to the next shot: "Kept DSCF4135.", "Cleared the keep on DSCF4135." A decision on many shots at once counts them: "Kept 3 shots." Stars say what changed (mockup `261216-star-ratings`): "Kept DSCF4128 with 3 stars." on a shot not kept before, "Rated DSCF4128 3 stars." on a keeper, "Cleared the stars on DSCF4128." ("the star" for one) for 0, and "Cleared the keep and the 3 stars on DSCF4128." for X or U on a rated keeper.
- **R and A** (mockup `261228-turn-and-auto`) name the shot too, although it stays on screen, on the contact sheet, in the ShotDetail and in the LargeView:

| After | Says | Undo |
| --- | --- | --- |
| R | "Turned DSCF4133 a quarter clockwise." | Yes |
| A | "Set the exposure of DSCF4129 to +1.3 EV." The figure is the slider's own: a sign and one place, and "0.0 EV" | The same |
| A, and nothing changed | "The exposure of DSCF4135 needed no change." | None |
| A on a dark photo that stays dark | "DSCF4135 stays as it is: a lighter exposure would turn too much of it white." | None |
| Undo or Redo pressed before the answer to an A that then changed nothing | "Nothing was undone, because the press before it changed nothing.", or "Nothing was redone," with the same reason. An older change is left alone | None |

- The button is a secondary Button, 26px tall: "Undo" with the ⌘Z Keycap, or "Redo" with ⇧⌘Z (mockup `261228-undo-and-redo`, option A). On Windows and Linux they read "Ctrl Z" and "Ctrl Shift Z". On a phone the button has no Keycap.
- It sits at the bottom right of the sheet, above the ShortcutBar, and in the LargeView above its bar. Below 640px it spans the width above the PhoneActionBar. On the contact sheet the focused shot scrolls clear of it.
- One toast at a time. A new decision replaces the last toast: after two quick presses of P it names the second shot, the one Undo takes back. Opening or leaving the LargeView moves the toast with it, and its 8 seconds go on.
- **On the PresetsScreen** it says that changes were left unsaved: "Left Warm evening’s changes unsaved." Undo goes back to the DefineScreen with the changes as they were. The same toast shows on whichever screen the person went to.
- **On the DefineScreen** it says what one press took away: "Removed point 1 of 2.", "Reset the curve.", "Reset Warm evening." Undo brings it back. The next change takes the toast away, because Undo then takes back that one.
- **In and after the EditView:**

| When | Says | Undo |
| --- | --- | --- |
| Save edits | "Saved the edits on DSCF4133." | Puts the edits back as they were before |
| Cancel, with changes | "Discarded 3 changes on DSCF4133." | Opens the EditView again with the changes |
| Reset edits | "Reset the edits on DSCF4133." | Brings them back, in crop mode too |
| A save that failed after the reader left the view | "The edits on DSCF4133 weren’t saved. The server didn’t answer." The second sentence is the reason: the server's own words, "They were changed in another tab." or "You were logged out." | "Open edits" in its place, without a key. It opens the EditView with the edits as they were |
| The first change of a tone | "DSCF4116 now uses its RAW file, without the camera’s look." | Takes that change back |
| Every tone back at 0 | "DSCF4116 shows the camera’s JPG again." | None: the reader's own change did it |

- **Without a key:** a button that ⌘Z does not press has no keycap. That is "Open edits" everywhere, and in the EditView the Undo of another photo's Cancel, for ⌘Z there is the photo's own step back.
- **Near a panel** it stands clear of it: at its left, or above a panel at the foot. In the ShotDetail that is the side panel, from the width at which it stands beside the photo. It never covers a button that the reader may press next.
- A press that changes nothing has no toast: P on a kept shot, X or U on one that is not kept, a star key on a shot that already has that rating, 0 on a shot with no stars. Focus still moves on, and the cross on the photo says the rest: moving on never has a toast. A is the exception: the shot stays, so only the toast can say that the key was heard.
- It stays for 8 seconds. The keys still undo and redo after the toast has gone.

## Undo and redo

⌘Z or Z takes back the last action, whatever it was, and the next press the one before. ⇧⌘Z or ⇧Z puts it back. On Windows and Linux Ctrl stands for ⌘.

| Where | One step |
| --- | --- |
| A roll | One key or button: keep, stars, clear, turn, auto exposure, "Keep suggested photos", "Save edits". Also a press that changed no decision and moved on, such as X on a shot that is not kept |
| The EditView | One change. A drag, or a quick run on one slider, is one. "Apply crop" is one |
| Crop mode | One move, turn, ratio or straighten. A drag or a quick run is one |
| The DefineScreen | One change |

- **A new action after an undo** ends what Redo can put back.
- **Moving is no action:** Undo passes over H, J, K, L, the arrows and a click, and leaves the cross they drew.
- **Undo puts back what the shot said before:** "Not viewed" on a shot nobody had moved on from, "Rejected" on one that was rejected.
- **In a text field** ⌘Z is the browser's own, for what was typed. A NumberField is the exception: there it is the app's.
- **"Approve roll" can't be undone.**

| After | Says | Button |
| --- | --- | --- |
| Undo of a decision | "Undone. DSCF4135 has no mark again.", "Undone. DSCF4136 is rejected again.", "Undone. DSCF4128 is kept with 3 stars again." or, for a keeper with no stars, "Undone. DSCF4128 is kept again." | Redo |
| Redo of a decision | "Redone. DSCF4135 is kept again." | Undo |
| Many shots | "Undone. 3 shots have no mark again.", then "Redone. 3 shots are kept again." When they differ: "Undone. 3 shots are back as they were." and "Redone. 3 shots are changed again." | The other one |
| Undo of an edit | "Undone. DSCF4133 has its earlier edits again.", or "has no edits again." | Redo |
| Redo of an edit | "Redone. DSCF4133 has its later edits again.", or "has no edits again." | Undo |
| Undo of a press that only moved on | "Back to DSCF4136. It has no mark again." when that press drew its cross, or "Back to DSCF4136. It was rejected already." | Redo |
| Redo of that press | "Moved on from DSCF4136." | Undo |
| Nothing is left | "Nothing to undo." or "Nothing to redo.", and in crop mode "Nothing to undo in this crop." or "Nothing to redo in this crop." | None |

**In the EditView, crop mode and the DefineScreen** an undo or a redo says nothing, because the change shows in place. Only "Nothing is left" is said there.

## States

- **After a decision:** the fact, naming the shot, and Undo.
- **After an undo:** the fact, naming the shot, and Redo.
- **After a redo:** the fact, naming the shot, and Undo.
- **Nothing left to undo or redo:** one sentence and no button.
- **After ⇧E, R or A on a video:** one sentence and no button, because nothing changed: "Videos aren’t edited."

## Never

An error in a toast. An error stays on screen in an InlineError until it is dealt with. A toast as the only place a fact appears: the caption under the photo already holds it. Changes left unsaved are the one exception to both, because nothing on the screen after them can say it: the reader left them, or their save failed after the reader left. That last Toast comes before any other, on every page, and after a login too.

## You provide

The sentence, and the action to undo or redo.

## In the app

Reka UI's `ToastRoot`, with `role="status"`.
