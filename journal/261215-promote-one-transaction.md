# Promote records a roll's stage moves in one transaction

> Purpose: why promote's stage moves became one catalogue transaction on 2026-12-15 ([#56](https://github.com/johnmathews/image-roll/issues/56)), what changed in the crash points, and the numbers before and after.

## 1. Why

1. Approving roll `2026-05-04_x100vi_01` (936 shots, 1844 files) on 2026-12-14 froze the review app for about 20 s. Previews and pages stopped loading until promote finished.
2. Promote called `Catalogue.move_shot_files` once per shot, and each call was its own `BEGIN IMMEDIATE` transaction: 936 commits. The catalogue uses the rollback journal (`journal_mode=DELETE`, never WAL, because the dataset may sit on NFS), so each commit locks out readers for a moment. The web app's reads kept hitting those locks until the last commit.
3. The close of the same roll moved 1824 files in one transaction, with every event inside one second. The fix copies that pattern.

## 2. What changed

1. `Catalogue.move_roll_files(roll_id, moves, actor=...)` takes `(shot_id, to)` pairs for one roll and makes them all in one transaction ([catalogue.md](../docs/catalogue.md) §3 item 10).
2. `move_shot_files` and `move_roll_files` share one private method, `_move_shot`, so the checks per file, the refusal of the retention stages, the one `stage_changed` event per file and the skip of a shot already at its stage are the same code. Only the end of a refusal's message differs: "No file of the shot was moved." or "No file of the roll was moved."
3. A later pair sees what an earlier pair did. Promote's detour for a kept shot whose files are at `rejected` stays two pairs, `(shot, inbox)` then `(shot, promoted)`, with an event for each step, as before.
4. Promote's `_finish` builds the moves of every kept and not-kept shot and makes one call. The confirmed nothing-kept case (`_nothing_to_upload`) does the same.
5. An illegal move, an unknown shot or a shot of another roll anywhere in the list rolls back the whole call: no file of the roll moves and no event is written.

## 3. Crash points

1. Before, a crash between two shots' moves left some files moved and some not, and the rerun finished the rest. Now either every stage change is made or none is.
2. [promote-upload.md](../docs/promote-upload.md) §2 step 10 and §4 say so. The rows "after the rename, before `READY`" and the nothing-kept row now read "every file at `inbox`, or every file at `rejected`" in place of "some".
3. The crash tests patch `move_roll_files` for a crash before any change, and `_move_shot` on its third or fifth call for a crash inside the transaction. The renamed test `test_a_crash_among_the_stage_changes_leaves_none_made_and_a_rerun_makes_them_all` asserts that every file is still at `inbox` and that no `stage_changed` event was written after such a crash.

## 4. Tests and the red

1. `test_the_stage_changes_of_an_approval_are_one_transaction` traces the store's connection during a promote of the six-shot test roll, one kept shot at `rejected` included, and counts the transactions that run `UPDATE files SET stage`. Before the change it failed with `assert 7 == 1`. A twin test covers the nothing-kept case.
2. The new store tests cover one transaction for several shots with the exact events, a later pair seeing an earlier one, an illegal move, a retention stage, a roll under review, an unknown shot and a shot of another roll each leaving the database as it was, a shot already at its stage, an unknown roll and an empty actor.
3. The existing event tests for promote passed unchanged: one `stage_changed` per file, with the same `old` and `new`.

## 5. Numbers

A script made a catalogue on the local SSD with 936 shots and 1844 files, approved the roll, and moved 10 shots to `promoted` and the rest to `rejected` while a second connection read the shot list in a loop.

| Moves | Time | Reads in that time |
| --- | --- | --- |
| one `move_shot_files` per shot | 1.88 s, 2.00 s | about 1000 |
| one `move_roll_files` | 0.11 s, 0.12 s | about 120 |

The slowest read was 7 to 15 ms in both modes on a local disk, where a commit's lock is short. The 20 s stall was on the homelab's dataset, where each commit costs far more. It is not measured there yet: the next approval of a large roll on the guest settles it.

## 6. Left as it was

`image_roll.upload.immich_go` still moves the kept shots to `uploaded` with one `move_shot_files` per shot, before `record_upload`. A roll keeps few shots (10 of 936 here), so that is a few commits, not hundreds. It can move to `move_roll_files` if a roll with many keepers shows the same stall.
