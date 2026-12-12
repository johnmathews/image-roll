The action that ends a review: two presses, no dialog, and a result that says what happened.

## Use

1. **Before the press:** the primary Button "Approve roll" in the SheetHeader. Under it, one line in `caption` and `ink-secondary` says what approving does, with live figures: "Approving sends 39 shots to Immich, undecided shots included. 9 rejected shots stay in the inbox."
2. **First press:** nothing is sent. The button gives way, in place, to two Buttons `space-2` apart: the primary "Approve 39 shots" and the secondary "Cancel". The line under them turns to `ink` and reads "This can’t be undone. 39 shots go to Immich, undecided shots included. 9 rejected shots stay in the inbox." Focus lands on Cancel. Cancel or Esc brings "Approve roll" back, with focus on it.
3. **Second press:** "Approve 39 shots" gives way to one primary Button that reads "Approving…", carries `aria-busy="true"` and keeps full colour. Cancel is gone. A further press does nothing.
4. **Approved:** the button and its line give way to the result in `body` and `ink`, with `role="status"`: "Approved. 39 shots are queued for upload to Immich. 9 rejected shots stay in the inbox. Decisions on this roll can no longer change."
5. **Uploaded:** the result reads "Uploaded 39 shots to Immich. 9 rejected shots stay in the inbox."

The result is plain `ink`. It is never green: `keep` means a kept shot and nothing else.

The second step's button names what the press sends. When every shot is rejected it reads "Approve and upload nothing".

## Why a second step, and why no dialog

Approving cannot be undone. The files are copied to the outbox and the upload starts by itself. Undo covers every decision, so nothing else in the app asks twice. Approving is the one action it does not cover, and the one place a second step belongs.

The step stays in the header. No dialog opens and no scrim covers the sheet, so the photos and the live counts stay in view while the line is read. The line states the consequence and the button repeats the figure, so the second press is the answer. The result offers no Undo because none exists.

## States

- **Every shot rejected:** "Approved. Nothing was uploaded. All 48 shots are rejected and stay in the inbox."
- **The approval failed:** an InlineError under the header says which file stopped it and what to check. The "Approve roll" button comes back.
- **The upload failed:** an InlineError gives the command to run on the server. The roll stays approved.

## You provide

The live counts, the roll's state, and the reason when a step fails.
