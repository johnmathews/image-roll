# A card file is read once

**Status:** accepted (2026-12-13). Amends [ADR-0008](0008-a-duplicate-needs-its-copy-on-disk.md), section 2.2.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

Ingest read each new card file twice, for its checksum and then to copy it, and the two reads had to agree. It then read the copy back, which after the `fsync` came from the guest's page cache, not the NAS. At the reader's 85 MB/s a 109 GB card took about 45 minutes. John chose on 2026-12-13 to read the card once, knowing it drops the check that two reads agree.

## 2. Decision

1. Ingest copies a new card file in one read: it computes the SHA-256 of the bytes as it writes them under `.incoming`, flushes the copy and reads it back. The copy counts only when the read-back has that SHA-256.
2. The read-back first drops the copy's cached pages (`posix_fadvise(POSIX_FADV_DONTNEED)` on Linux, `F_NOCACHE` on macOS), so on NFS the bytes come from the NAS. It runs while the next file is copied.
3. Before the copy, a card file whose path and size match a catalogued file, live or retired (not removed), is read and checksummed, and nothing is written for it. The catalogue stores no modification time. The checksum alone decides what is a duplicate.
4. A copied file that turns out to be a duplicate is removed from `.incoming` and counted as one. The outcomes of `docs/ingest.md` §3 are unchanged.
5. A copied file whose catalogued copy is missing stops the run with no roll (ADR-0008 2.2) after the copy. The run removes its copies.

## 3. Consequences

1. A new file costs one card read, one write and one NAS read. A card inserted again costs one card read per file and no write.
2. A copy is still proven against the bytes the card gave. A flaky reader that returns wrong bytes once now goes unseen: they are copied, verified against themselves and catalogued. Two reads caught that only when they disagreed.
3. The NAS may answer the read-back from its own cache. ZFS checksums and scrubs cover its disks.
4. A known file under a new path is written, then removed. Files of a fixed size from a camera whose counter restarted are read twice.
5. Where neither call exists, the read-back may come from the cache.
