# A closed roll comes back

The first deletions of real photos were due on 2026-12-30: 1,812 files that the first real roll did not keep. The owner said that those decisions were made to try out the app, and that the photos have to come back.

1. **The sweep timer was stopped first,** three days before the deletions. A self-upgrade starts only the timers that ran before it, so it stays stopped.
2. **There was no way back.** `remove-roll` refuses a closed roll, and ingest skips a file it knows as not kept, from the card too. That is on purpose, and here it would have made 920 photos unreviewable.
3. **`image-roll bring-back`** makes them a new roll ([ADR-0051](../docs/adr/0051-a-closed-roll-comes-back-as-a-new-roll.md)). Its counterpart is the close: the close renames the folder and then tells the catalogue, and this tells the catalogue and then renames.
4. **The order was chosen for the sweep.** From the commit on, no file is at `set_aside`, so no crash leaves a photo that a sweep may delete.
5. **The old roll has to go in the same transaction.** Its events name the shots that moved, and a foreign key would have blocked every later retirement of the new roll. A test holds that.
6. **The folder never goes through `.incoming/`,** where ingest cleans up folders it does not know.
7. The 16 shots that were kept stay kept, by the owner's choice.
