# The read-back reads the NAS, and promote's did not

> Purpose: what the measurement for [#73](https://github.com/johnmathews/image-roll/issues/73) found on the guest on 2026-12-22, and the fix it led to.

## 1. The question

Ingest checks each card copy by reading it back over NFS. In the profile for #45 that read ran at 486 to 638 MB/s, faster than a 1 GbE link, so it could have been reading the guest's own memory. Then "copy verified" would prove nothing about the NAS.

## 2. How it was measured

1. On the guest, as the service user, with the installed release's own functions on random throwaway files. The test folders were removed afterwards. No roll and no card was touched.
2. Two counters, read before and after each step: the NFS client's bytes from the server (`/proc/self/mountstats`) and the network card's received bytes. They agreed on every line.
3. A first probe had no working negative control: every read came from the server, so it could not have shown a cache hit. The second read the same file twice in a row, and the second read counted 0%.

## 3. What came from the NAS

| Read | From the NAS |
| --- | --- |
| The same file read twice in a row, second read (control) | 0% |
| Ingest's read-back, with the file in the guest's memory | 100% |
| Ingest's read-back while the next file is written, six files | 100% |
| Promote's read-back of its outbox copy, three files | **0%** |
| The archive's check of `30_done`, after another read of the file | 0% |
| The close's read-back of `library/`, before it removes the inbox copy | 100% |

1. Ingest's check is real. The speed is the virtual network's, not the cache's.
2. Promote's check proved nothing about the NAS. No photo was at risk: the close reads `library/` before it removes an original, and that read came from the NAS.
3. The close was right by accident. The archive's hard link had just changed the file, and that makes the NFS client drop its cached pages. No code asked for it.

## 4. The fix

`image_roll.readback` holds the cache drop that ingest had, and promote, the archive, the close and the sweep now use it for every checksum. A test of each stage fails when its drop is missing.

The same sequence ran on the guest again with the fixed code, 23:19 CET on 2026-12-22: all five reads of §3's promote, archive and close, on three files, came 100% from the NAS.

## 5. Not covered

1. A file a person copies into `library/` or `30_done/` by hand is flushed when `cp` closes it on NFS. On a local disk it may still be unwritten when the next run reads it, and the drop skips unwritten pages.
2. Whether the NAS answered from its disks or from its own memory. ZFS checksums and scrubs cover its disks (ADR-0015 §3 item 3).
