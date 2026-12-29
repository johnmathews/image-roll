The action that ends a review: two presses, no dialog, and a result that says what happened.

## Use

Every line with two or more facts is a heading and a list (Foundations, Lists). A "/" below splits the heading from the items, and "·" one item from the next.

1. **Before the press:** the primary Button "Approve roll" in the SheetHeader. Under it, a caption-sized line in `ink-secondary` says what approving does, with live figures: "Approving this roll" in `caption-strong`, then "17 kept photos go to Immich and the library." · "31 other photos are deleted 14 days after the upload finishes." · "9 of those you haven’t viewed." On a desktop the block sits at the right, where one line sat before, and its text starts at the left.
2. **First press:** nothing is sent. The button gives way, in place, to three Buttons `space-2` apart: the primary "Approve 17 shots", the secondary "Show discarded" and the secondary "Cancel". The line under them turns to `ink` and says outright what is kept and what is deleted: "This can’t be undone." / "17 kept photos go to Immich and the library." · "31 other photos are deleted 14 days after the upload finishes." · "9 of those you haven’t viewed." Focus lands on Cancel. Cancel or Esc brings "Approve roll" back, with focus on it.
3. **Show discarded:** the ContactSheet shows the shots that are not kept alone, rejected and not viewed, and the button reads "Show all shots" with `aria-pressed="true"`. It is the way to look over what will be deleted. The button is absent when every shot is kept and when none is.
4. **Second press:** "Approve 17 shots" gives way to one primary Button that reads "Approving…", carries `aria-busy="true"` and keeps full colour. The other buttons are gone. A further press does nothing.
5. **Approved:** the button and its line give way to the result, with `role="status"` on the whole block: the heading in `label`, the items in `body`, all in `ink`. "Approved." / "17 shots are queued for upload to Immich." · "31 shots are rejected." · "Rejected shots are deleted 14 days after the upload finishes." · "Decisions on this roll can no longer change." Once the upload has failed, the first item reads "17 shots are in the outbox."
6. **Uploaded, not closed yet:** "Uploaded." / "17 shots are in Immich." · "The roll isn’t closed yet." · "31 shots are rejected." · "Rejected shots are deleted 14 days after the roll is closed."
7. **Closed:** "Closed." / "17 shots are in Immich." · "31 shots are rejected." · "Their 52 files are in `_rejected/2026-12-11_x100vi_01/` on the server." · "They are deleted on 26 Dec." Then the line after the list: "To rescue one, copy it out of that folder before then." The folder is in `code-small`. The app has no Restore: the line is the whole of the rescue.

The days count from the end of the upload, or from the close of a roll that uploads nothing, so the items say which. Before the close they give a number of days, after it a date.

The result is plain `ink`. It is never green: `keep` means a kept shot and nothing else.

The second step's button names what the press sends.

## The line's figures

- The line names the kept photos, then all the others. A shot is kept only when the reviewer marked it, so the others are the rejected and the not viewed together. With every shot kept there is one fact, so the line is one sentence with no heading: "Approving sends 48 kept photos to Immich and the library." With one other the item reads "1 other photo is deleted 14 days after the upload finishes."
- **Not viewed is said, never blocked** (mockup `261229-rows-and-picks`). "310 of those you haven’t viewed." comes straight after the photos that are deleted, in both steps, because it is what the reviewer can still act on. "1 of those you haven’t viewed." for one. With every other photo viewed the item is absent. The approval is the same either way.
- Before the approval the line gives a number of days and never a date, because the days count from the end of the upload, which has not happened. A closed roll gives the date.
- Every figure, the days included, is the server's.

## Edited shots

A kept shot with edits gets a finished photo, which goes to Immich on top of its originals. The line, the result and one message under the header say so. A roll with no edited shot kept has none of this and looks as it did.

- **The line, in both steps:** one fact straight after the kept photos. "4 of them are edited. Each gets a finished photo on top of its originals." For one: "1 of them is edited. It gets a finished photo on top of its originals." Only shots marked keep count.
- **An edit that can't become a finished photo:** a fact of its own, for each cause. "DSCF4127 goes without its edits: its preset, Warm evening, is gone." Several share one fact, which names three and counts the rest: "DSCF4127, DSCF4128, DSCF4129 and 2 more go without their edits: their presets are gone." The other causes are "its preset, Warm evening, is damaged on the server" and "they can’t be read". The first fact then counts the others alone: "3 of them are edited."
- **What to do** stands after the list in the second step: "To give DSCF4127 another preset, cancel and open Edit." Approve roll stays on.
- **A disk that the server can't read** is another matter, for the server then refuses the approval. The line says that: "The server can’t approve the roll now: its disk doesn’t give what the edits of DSCF4127 need." / "Check that the photos dataset is mounted on the server, then approve."
- When the edits change between the two presses, the step closes by itself as it does for a decision.

### The finished photos

After the approval one more item follows the uploaded shots, and it changes in place. Nothing else moves, and a screen reader hears only the last change.

| State | The item |
| --- | --- |
| The roll isn't closed yet | "4 finished photos are made once the roll is closed." |
| Being made | "3 of 4 finished photos are in Immich. The last one is being made." With more to come: "1 is being made, and 3 wait." |
| Waiting | "The last one is on its way." |
| The quiet hours | "The other 3 wait until 09:00, while the server’s disks sleep." |
| Nobody makes them | "The other 3 wait." and the message below |
| All there | "4 finished photos are in Immich." |
| Only failed ones left | No item: the message has it |
| The server took the roll off its list | "3 of 4 finished photos were in Immich when the server took this roll off its list. The server goes on with it." |

**A failed photo** has an InlineError under the header, with what is safe as its facts, then a row for each photo: its name in `code-small`, and the server's reason in `caption` and `ink-secondary` beside it, or under it below 640px. Ten rows show, then "and 3 more" and "Show all 13 photos". Then the secondary Button "Try again".

- "1 finished photo couldn’t be made." / "Its originals are in Immich and in the library." · "Its edits are kept." · "3 other finished photos are in Immich." The heading reads "isn’t in Immich" when sending it failed, and "is in Immich’s trash" when it was put there. "In Immich" is said of the originals only when no file of the roll was left out, and before the upload they "go to Immich all the same".
- **The server tries again by itself:** one fact more, "The server tries it again by itself, after 14:15." In the quiet hours it names their end when that is later: "after 09:00".
- **Another try can't help:** no button for a press that would do nothing. The line after the list reads "Trying again won’t help. The reason below says what will."
- **Try again** reads "Trying again…" with `aria-busy="true"` while it runs. Then the message goes and a Toast says "Put 1 finished photo back in the queue." A press that failed adds an InlineError: "No photo was tried again." / "The server didn’t answer." · "Nothing is lost."
- **The server hasn't started on them:** an InlineError in the server's words, with what is safe and what to check. It has no button.

## While the second step shows

Nothing changes a decision: P, X, U, Undo and Redo, the buttons of the PhoneActionBar and the ShotDetail, and the CommandPalette's commands do nothing, and a Toast says why: "Approve roll is waiting for its second press. Cancel it to change a decision." The ShortcutBar drops Keep, Reject, Rate, Edit and Kept only, and the PhoneActionBar keeps "Open shot" alone. The line and the figure on the button stay as they were read.

When a decision changes all the same (one made just before the first press is refused, or another window changes one), the step closes by itself and an InlineError says so: "Approve roll was cancelled." "The decisions changed while it waited for the second press. Check the counts, then approve again."

## No shot kept

A roll with no shot kept takes one press more. Forgetting to mark a roll would otherwise delete all of it.

1. The line reads "Approving this roll" / "Nothing goes to Immich." · "All 48 photos are deleted 14 days after the roll is closed." · "9 of those you haven’t viewed." The second step's button reads "Approve and upload nothing", and its line "This can’t be undone." with the same three items.
2. That press sends the approval. The server refuses it and asks for an explicit confirmation, so the buttons become "Approve and keep nothing" and "Cancel", with focus on Cancel, and the line reads "No photo on this roll is kept." / "Nothing goes to Immich." · "All 48 photos are deleted 14 days after the roll is closed." · "9 of those you haven’t viewed." Then "Press again to approve."
3. The result reads "Approved." / "Nothing goes to Immich." · "All 48 shots are rejected." · "Rejected shots are deleted 14 days after the roll is closed." · "Decisions on this roll can no longer change." Once closed: "Closed." / "Nothing was uploaded." · "All 48 shots are rejected." · "Their 80 files are in `_rejected/2026-12-11_x100vi_01/` on the server." · "They are deleted on 26 Dec." Then "To rescue one, copy it out of that folder before then."

## Why a second step, and why no dialog

Approving cannot be undone. The files are copied to the outbox and the upload starts by itself, and the files of every rejected shot are deleted some days after it. Undo covers every decision, so nothing else in the app asks twice. Approving is the one action it does not cover, and the one place a second step belongs.

The step stays in the header. No dialog opens and no scrim covers the sheet, so the photos and the counts stay in view while the line is read. The line states the consequence and the button repeats the figure, so the second press is the answer. The result offers no Undo because none exists.

## States

- **Off:** while a change that wasn’t saved still has its InlineError on screen, "Approve roll" is disabled and the line under it, in `ink`, says why, as one sentence: "Approve roll is off: 1 change wasn’t saved. Retry it, or dismiss its message, first." The line never fades.
- **The approval failed:** an InlineError under the header says which file stopped it and what to check. The "Approve roll" button comes back.
- **The upload failed:** an InlineError gives the command to run on the server. The roll stays approved.
- **Closed with nothing set aside:** "Closed." / "48 shots are in Immich." · "No shot is rejected." when every shot was kept. Once the set-aside files are deleted: "Closed." / "17 shots are in Immich." · "The 31 rejected shots were deleted."

## You provide

How many kept shots are edited and which can't be finished, how far the finished photos are, and which failed with the server's reasons. The roll's counts, how many shots were not viewed, its state, its number of days, what was set aside and until when, and the reason when a step fails.
