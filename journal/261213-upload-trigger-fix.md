# The upload trigger: why approving a roll did not start the upload

> Purpose: the root cause of #43, the fix chosen and what is still to check on the guest.

**Date:** 2026-12-13

**Corrected:** the nudge in §3 did not work under systemd 257. §6 says why and what replaced it.

## 1. The defect

On the guest, approving a real roll made `20_outbox/<roll>/` and its `READY` within 4 ms, and `image-roll-upload.path` stayed `active (waiting)` until the service was started by hand (#43). The unit holds `PathExistsGlob=<root>/20_outbox/*/READY`.

## 2. Root cause

Read in systemd v252's `src/core/path.c`:

1. `path_spec_watch` adds an inotify watch on each prefix of the path that exists. `20_outbox/*` is a literal name that does not exist, so the deepest watch is on `20_outbox/` itself, with `IN_MOVE_SELF | IN_DELETE_SELF | IN_ATTRIB | IN_CREATE | IN_MOVED_TO`.
2. `path_dispatch_io` handles any event on that watch by calling `path_enter_waiting`, which checks the glob again (`path_check_good`). The glob is also checked when the path unit starts, and when the service it starts goes inactive (`path_trigger_notify`, then `path_enter_waiting`). A `READY` made inside a roll folder triggers none of these.
3. Promote renames the roll folder into the outbox (`IN_MOVED_TO`), makes the stage changes, then writes `READY` inside the roll folder. The rename's check finds no `READY` yet, and creating `READY` raises no event on `20_outbox/`. The unit therefore never sees the marker.

The documented manual retry, `touch <root>/20_outbox/<roll>/READY`, misses for the same reason.

## 3. The fix

1. **A nudge after `READY`.** Promote calls `os.utime` on `20_outbox/` right after it writes `READY`, which raises `IN_ATTRIB` on the watched folder. The promote order is unchanged and nothing but the nudge follows `READY`. A rerun of promote on a roll that holds `READY` nudges again, which covers a crash between the two. A nudge that fails is logged as a warning and does not fail the promote, because `READY` is written.
2. **A fallback timer.** `image-roll-upload.timer` starts the upload service 5 minutes after boot and 15 minutes after each run ends. Before adding it, `upload --all-ready` was read for a run with nothing ready: it skips a folder with no marker (a promote between the rename and `READY`), skips `FAILED` and `UPLOADING` folders without retrying them, starts no immich-go, and exits 0 with "No roll is ready for upload". It also finishes any record, archive or close an earlier run left, which the path unit alone never started.
   Because the timer starts the service at boot, the service now carries `RequiresMountsFor=<root>`, as the sweep's does, and the runbook says to pause both timers to pause closes.
3. **Docs.** The manual retry is now `touch …/READY && touch <root>/20_outbox`. The runbook installs and enables the timer and stops it on upgrade.

Writing `READY` before the rename, or a top-level marker, would also have worked, but each changes the promote order and its crash table. The nudge keeps both.

## 4. Tests

1. Unit tests: the nudge runs once, after `READY` exists, on the outbox; a refused nudge leaves the promote `PROMOTED` and logs a warning; a rerun on a roll that holds `READY` nudges, and one that holds `FAILED` or `UPLOADING` does not.
2. `tests/promote/test_upload_trigger.py` puts systemd's mask on the outbox with real inotify (Linux only, CI runs it) and checks the glob after each batch of events, the first right after the rename as systemd did on the guest. With the nudge the second batch (`IN_ATTRIB`) finds the glob matching. With the nudge patched out the only batch is the rename's, and the glob never matches.

## 5. Still to do

1. On the guest: approve a roll and see `image-roll-upload.service` start within seconds, then the runbook §8 check with two rolls, one failing. Until then the §8 row says fixed in code, not passed.

## 6. Correction (2026-12-13)

The first fix (merged as #47) assumed systemd v252's mask. The guest runs systemd 257, and its `path_spec_watch` puts `IN_MOVE_SELF | IN_DELETE_SELF | IN_CREATE | IN_MOVED_TO` on the parent components, without the `IN_ATTRIB` v252 had (v252 `src/core/path.c` line 83, v257 line 84). Probe path units on the guest, on NFS and on a local disk, never fired on `os.utime` of the watched folder, and fired within 1 s on a file made and then removed in it. #43 was reopened.

1. **The nudge now creates a file.** `_nudge_outbox` makes `20_outbox/.nudge-<random>` with `tempfile.mkstemp`, closes it and removes it, which raises `IN_CREATE`. Failure handling is unchanged: a failed create is logged and the promote succeeds. A failed remove is logged too and leaves a dot file that nothing reads: the upload's scan skips dot entries, and every other reader opens `20_outbox/<roll>/` by name.
2. **The manual retry starts the service.** `touch …/READY && touch <root>/20_outbox` relied on `IN_ATTRIB` too. It is now `touch <root>/20_outbox/<roll>/READY`, then `sudo systemctl start image-roll-upload.service`, which works for any sudoer.
3. **The test uses the shared mask.** `tests/promote/test_upload_trigger.py` now watches with the four flags both versions use. A test there runs promote with the first fix's `os.utime` nudge and shows the unit never starts. Sections 1 to 4 above stay as they were written, so the history is kept.
