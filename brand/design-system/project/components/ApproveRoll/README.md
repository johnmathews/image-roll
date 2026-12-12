The action that ends a review: two presses, no dialog, and a result that says what happened.

## Use

1. **Before the press:** the primary Button "Approve roll" in the SheetHeader. Under it, one line in `caption` and `ink-secondary` says what approving does, with live figures: "Approving sends 17 kept shots to Immich and the library. 31 shots are not kept: they are set aside and deleted 14 days after the upload finishes."
2. **First press:** nothing is sent. The button gives way, in place, to three Buttons `space-2` apart: the primary "Approve 17 shots", the secondary "Show not kept" and the secondary "Cancel". The line under them turns to `ink` and says outright what is kept and what is deleted: "This can’t be undone. 17 kept shots go to Immich and the library. 31 shots are not kept: they are set aside and deleted 14 days after the upload finishes." Focus lands on Cancel. Cancel or Esc brings "Approve roll" back, with focus on it.
3. **Show not kept:** the ContactSheet shows the shots not kept alone, and the button reads "Show all shots" with `aria-pressed="true"`. It is the way to look over what will be deleted. The button is absent when every shot is kept and when none is.
4. **Second press:** "Approve 17 shots" gives way to one primary Button that reads "Approving…", carries `aria-busy="true"` and keeps full colour. The other buttons are gone. A further press does nothing.
5. **Approved:** the button and its line give way to the result in `body` and `ink`, with `role="status"`: "Approved. 17 shots are queued for upload to Immich. 31 shots not kept are set aside when the upload finishes, and deleted 14 days later. Decisions on this roll can no longer change."
6. **Uploaded, not closed yet:** "Uploaded 17 shots to Immich. The roll isn’t closed yet: 31 shots not kept are set aside when it is, and deleted 14 days later."
7. **Closed:** "Uploaded 17 shots to Immich. 31 shots not kept (52 files) are in `_rejected/2026-12-11_x100vi_01/` on the server until 2026-12-26, then deleted. To rescue one, copy it out of that folder before then." The folder is in `code-small`. The app has no Restore: the sentence is the whole of the rescue.

The result is plain `ink`. It is never green: `keep` means a kept shot and nothing else.

The second step's button names what the press sends.

## The line's figures

- The line names the kept shots, then every shot that is not kept. A shot is kept only when the reviewer marked it: an undecided shot is not kept, and the line counts it among the shots that are deleted. With every shot kept the second sentence is absent: "Approving sends 48 kept shots to Immich and the library." With one shot not kept: "1 shot is not kept: it is set aside and deleted 14 days after the upload finishes."
- Before the approval the line gives a number of days and never a date, because the days count from the end of the upload, which has not happened. A closed roll gives the date.
- Every figure, the days included, is the server's.

## While the second step shows

Nothing changes a decision: P, U and Z, the buttons of the PhoneActionBar and the ShotDetail, and the CommandPalette's commands do nothing, and a Toast says why: "Approve roll is waiting for its second press. Cancel it to change a decision." The ShortcutBar drops Keep and Clear, and the PhoneActionBar keeps "Open shot" alone. The line and the figure on the button stay as they were read.

When a decision changes all the same (one made just before the first press is refused, or another window changes one), the step closes by itself and an InlineError says so: "Approve roll was cancelled." "The decisions changed while it waited for the second press. Check the counts, then approve again."

## No shot kept

A roll with no shot kept takes one press more. Forgetting to mark a roll would otherwise delete all of it.

1. The line reads "Approving sends nothing to Immich. No shot is kept: all 48 shots are set aside and deleted 14 days later." The second step's button reads "Approve and upload nothing".
2. That press sends the approval. The server refuses it and asks for an explicit confirmation, so the buttons become "Approve and keep nothing" and "Cancel", with focus on Cancel, and the line reads "No shot on this roll is kept. Nothing goes to Immich, and all 48 shots are set aside and deleted 14 days later. Press again to approve."
3. The result reads "Approved. Nothing goes to Immich. No shot is kept: all 48 shots are set aside when the roll is closed, and deleted 14 days later." Once closed: "Nothing was uploaded. All 48 shots (80 files) are in `_rejected/2026-12-11_x100vi_01/` on the server until 2026-12-26, then deleted. To rescue one, copy it out of that folder before then."

## Why a second step, and why no dialog

Approving cannot be undone. The files are copied to the outbox and the upload starts by itself, and the files of every shot not kept are deleted some days after it. Undo covers every decision, so nothing else in the app asks twice. Approving is the one action it does not cover, and the one place a second step belongs.

The step stays in the header. No dialog opens and no scrim covers the sheet, so the photos and the counts stay in view while the line is read. The line states the consequence and the button repeats the figure, so the second press is the answer. The result offers no Undo because none exists.

## States

- **Off:** while a change that wasn’t saved still has its InlineError on screen, "Approve roll" is disabled and the line under it, in `ink`, says why: "Approve roll is off: 1 change wasn’t saved. Retry it, or dismiss its message, first." The line never fades.
- **The approval failed:** an InlineError under the header says which file stopped it and what to check. The "Approve roll" button comes back.
- **The upload failed:** an InlineError gives the command to run on the server. The roll stays approved.
- **Closed with nothing set aside:** "Uploaded 48 shots to Immich. Nothing is set aside." when every shot was kept. Once the set-aside files are deleted: "Uploaded 17 shots to Immich. The 31 shots not kept were deleted."

## You provide

The roll's counts, its state, its number of days, what was set aside and until when, and the reason when a step fails.
