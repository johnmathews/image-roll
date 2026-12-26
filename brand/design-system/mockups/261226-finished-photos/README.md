# Finished photos on the roll

**Question:** a kept shot with edits gets one more photo in Immich, with the edits, on top of its originals ([ADR-0023](../../../../docs/adr/0023-an-edit-stacks-on-its-original.md)). How does the roll say so: before the approval, while the photos are made, and when one can't be made? These stay as they are: the two presses of Approve roll, the counts, and the originals that go to Immich first.

**Status:** decided 2026-12-26

**Link:** https://claude.ai/artifact/DYGxLFwskSon26Eb99evzB (private, created 2026-12-26; slug `658b8d83-c6fe-45e8-8f8b-da56d2f252b0`).

## The same in every option

The line under Approve roll gets one item: "4 of them are edited. Each gets a finished photo on top of its originals." A roll without edits looks as it does today.

## Options

1. **The preset of an edited photo is gone.** Its edits can't be made into a photo, and after the approval nobody can choose another preset.
   - **A. Approve says it, and stays on.** (Recommended: the second step is there to say what can't be undone.) The step names the photo, and says how to give it another preset.
   - **B. Approve is off until it is solved.** Nothing can be missed, but one photo holds up the roll.
2. **While the finished photos are made.**
   - **A. One line in the result.** (Recommended: nothing needs the reader.) "3 of 4 finished photos are in Immich. The last one is being made."
   - **B. A list of the photos** in a panel, each with how far it is. It pushes the sheet down.
3. **A finished photo couldn't be made.**
   - **A. A message with Try again.** (Recommended.) The photo, the reason and a button.
   - **B. A message with a command** to run on the server, as a failed upload has.

## Decision

**A for all three** (the owner, 2026-12-26): Approve says it and stays on, one line while the photos are made, and a message with Try again when one could not be made.

## Rounds

- **1, 2026-12-26:** the first options, drawn from the ApproveRoll card.
