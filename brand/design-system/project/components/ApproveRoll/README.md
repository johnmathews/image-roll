The action that ends a review: one press, no dialog, and a result that says what happened.

## Use

1. **Before the press:** the primary Button "Approve roll" in the SheetHeader. Under it, one line in `caption` and `ink-secondary` says what the press does, with live figures: "Approving sends 39 shots to Immich, undecided shots included. 9 rejected shots stay in the inbox."
2. **Pressed:** the label reads "Approving…", the button carries `aria-busy="true"` and keeps full colour. A second press does nothing.
3. **Approved:** the button and its line give way to the result in `body` and `ink`, with `role="status"`: "Approved. 39 shots are queued for upload to Immich. 9 rejected shots stay in the inbox. Decisions on this roll can no longer change."
4. **Uploaded:** the result reads "Uploaded 39 shots to Immich. 9 rejected shots stay in the inbox."

The result is plain `ink`. It is never green: `keep` means a kept shot and nothing else.

## Why no dialog and no Undo

Approving cannot be undone. The files are copied to the outbox and the upload starts by itself. A dialog would ask a question the line under the button has already answered, so the line does that work before the press. The result offers no Undo because none exists.

## States

- **Every shot rejected:** "Approved. Nothing was uploaded. All 48 shots are rejected and stay in the inbox."
- **The approval failed:** an InlineError under the header says which file stopped it and what to check. The button comes back.
- **The upload failed:** an InlineError gives the command to run on the server. The roll stays approved.

## You provide

The live counts, the roll's state, and the reason when a step fails.
