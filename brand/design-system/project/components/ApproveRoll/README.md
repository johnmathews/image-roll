The action that ends a review: two presses, no dialog, and a result that says what happened.

## Use

Every line with two or more facts is a heading and a list (Foundations, Lists). A "/" below splits the heading from the items, and "·" one item from the next.

1. **Before the press:** the primary Button "Approve roll" in the SheetHeader. Under it, a caption-sized line in `ink-secondary` says what approving does, with live figures: "Approving this roll" in `caption-strong`, then "17 kept shots go to Immich and the library." · "31 discarded shots are deleted 14 days after the upload finishes." On a desktop the block sits at the right, where one line sat before, and its text starts at the left.
2. **First press:** nothing is sent. The button gives way, in place, to three Buttons `space-2` apart: the primary "Approve 17 shots", the secondary "Show discarded" and the secondary "Cancel". The line under them turns to `ink` and says outright what is kept and what is deleted: "This can’t be undone." / "17 kept shots go to Immich and the library." · "31 discarded shots are deleted 14 days after the upload finishes." Focus lands on Cancel. Cancel or Esc brings "Approve roll" back, with focus on it.
3. **Show discarded:** the ContactSheet shows the discarded shots alone, and the button reads "Show all shots" with `aria-pressed="true"`. It is the way to look over what will be deleted. The button is absent when every shot is kept and when none is.
4. **Second press:** "Approve 17 shots" gives way to one primary Button that reads "Approving…", carries `aria-busy="true"` and keeps full colour. The other buttons are gone. A further press does nothing.
5. **Approved:** the button and its line give way to the result, with `role="status"` on the whole block: the heading in `label`, the items in `body`, all in `ink`. "Approved." / "17 shots are queued for upload to Immich." · "31 shots are rejected." · "Rejected shots are deleted 14 days after the upload finishes." · "Decisions on this roll can no longer change." Once the upload has failed, the first item reads "17 shots are in the outbox."
6. **Uploaded, not closed yet:** "Uploaded." / "17 shots are in Immich." · "The roll isn’t closed yet." · "31 shots are rejected." · "Rejected shots are deleted 14 days after the roll is closed."
7. **Closed:** "Closed." / "17 shots are in Immich." · "31 shots are rejected." · "Their 52 files are in `_rejected/2026-12-11_x100vi_01/` on the server." · "They are deleted on 2026-12-26." Then the line after the list: "To rescue one, copy it out of that folder before then." The folder is in `code-small`. The app has no Restore: the line is the whole of the rescue.

The days count from the end of the upload, or from the close of a roll that uploads nothing, so the items say which. Before the close they give a number of days, after it a date.

The result is plain `ink`. It is never green: `keep` means a kept shot and nothing else.

The second step's button names what the press sends.

## The line's figures

- The line names the kept shots, then every discarded shot. A shot is kept only when the reviewer marked it: an undecided shot is discarded, and the line counts it among the shots that are deleted. With every shot kept there is one fact, so the line is one sentence with no heading: "Approving sends 48 kept shots to Immich and the library." With one discarded shot the second item reads "1 discarded shot is deleted 14 days after the upload finishes."
- Before the approval the line gives a number of days and never a date, because the days count from the end of the upload, which has not happened. A closed roll gives the date.
- Every figure, the days included, is the server's.

## While the second step shows

Nothing changes a decision: P, U and Z, the buttons of the PhoneActionBar and the ShotDetail, and the CommandPalette's commands do nothing, and a Toast says why: "Approve roll is waiting for its second press. Cancel it to change a decision." The ShortcutBar drops Keep and Clear, and the PhoneActionBar keeps "Open shot" alone. The line and the figure on the button stay as they were read.

When a decision changes all the same (one made just before the first press is refused, or another window changes one), the step closes by itself and an InlineError says so: "Approve roll was cancelled." "The decisions changed while it waited for the second press. Check the counts, then approve again."

## No shot kept

A roll with no shot kept takes one press more. Forgetting to mark a roll would otherwise delete all of it.

1. The line reads "Approving this roll" / "Nothing goes to Immich." · "All 48 shots are discarded." · "They are deleted 14 days after the roll is closed." The second step's button reads "Approve and upload nothing", and its line "This can’t be undone." with the same three items.
2. That press sends the approval. The server refuses it and asks for an explicit confirmation, so the buttons become "Approve and keep nothing" and "Cancel", with focus on Cancel, and the line reads "No shot on this roll is kept." / "Nothing goes to Immich." · "All 48 shots are deleted 14 days after the roll is closed." Then "Press again to approve."
3. The result reads "Approved." / "Nothing goes to Immich." · "All 48 shots are rejected." · "Rejected shots are deleted 14 days after the roll is closed." · "Decisions on this roll can no longer change." Once closed: "Closed." / "Nothing was uploaded." · "All 48 shots are rejected." · "Their 80 files are in `_rejected/2026-12-11_x100vi_01/` on the server." · "They are deleted on 2026-12-26." Then "To rescue one, copy it out of that folder before then."

## Why a second step, and why no dialog

Approving cannot be undone. The files are copied to the outbox and the upload starts by itself, and the files of every rejected shot are deleted some days after it. Undo covers every decision, so nothing else in the app asks twice. Approving is the one action it does not cover, and the one place a second step belongs.

The step stays in the header. No dialog opens and no scrim covers the sheet, so the photos and the counts stay in view while the line is read. The line states the consequence and the button repeats the figure, so the second press is the answer. The result offers no Undo because none exists.

## States

- **Off:** while a change that wasn’t saved still has its InlineError on screen, "Approve roll" is disabled and the line under it, in `ink`, says why, as one sentence: "Approve roll is off: 1 change wasn’t saved. Retry it, or dismiss its message, first." The line never fades.
- **The approval failed:** an InlineError under the header says which file stopped it and what to check. The "Approve roll" button comes back.
- **The upload failed:** an InlineError gives the command to run on the server. The roll stays approved.
- **Closed with nothing set aside:** "Closed." / "48 shots are in Immich." · "No shot is rejected." when every shot was kept. Once the set-aside files are deleted: "Closed." / "17 shots are in Immich." · "The 31 rejected shots were deleted."

## You provide

The roll's counts, its state, its number of days, what was set aside and until when, and the reason when a step fails.
