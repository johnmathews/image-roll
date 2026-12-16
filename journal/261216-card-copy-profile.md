# The card copy's profile, and why it stays as it is

> Purpose: record what the copy of a real card costs on the guest, and why #45 closed with no change to the copy code.

## 1. The question

#45 found the single-pass copy ran at about 59 MB/s from a card that reads at 85 MB/s. The plan assumed the copy was slow because it reads, hashes and writes in one loop, and that a reader thread overlapping the card read with the write would fix it.

## 2. The profile

A throwaway script ran on the guest as the service user, with the card mounted read-only, the ingest unit held off by a runtime drop-in, and the page cache dropped before each variant. It read the card only. The copies went to a scratch folder on the dataset, removed afterwards. Two samples: the first 59 RAW and JPG pairs (118 files, 4.1 GB) and two videos (4.9 GB).

| Variant | Photos | Videos |
| --- | --- | --- |
| SHA-256 in memory | 1370 MB/s | |
| Card read and hash only | 84.7 MB/s | 85.1 MB/s |
| Today's verified copy, with the read-back | 49.6 MB/s | 68.0 MB/s |
| Today's copy without the read-back | 54.4 MB/s | 80.8 MB/s |
| Reader thread, 1 MiB chunks, queue of 32 | 55.6 MB/s | 80.7 MB/s |
| Reader thread, 8 MiB chunks, queue of 4 | 49.2 MB/s | 80.4 MB/s |
| One loop, 8 MiB chunks | 54.6 MB/s | 80.8 MB/s |

## 3. What it shows

1. Hashing costs nothing that matters, and a reader thread gains nothing: on videos one loop already copies at 95% of the card's speed.
2. The cost is per file: about 0.23 s each to create, flush and name a file on the NFS dataset. For photos it is a third of the time.
3. The read-back ran at 486 to 638 MB/s. That may be the NAS's cache or the guest's own: `docs/ingest.md` §11 item 12 already lists it as unshown.

## 4. The decision

John (2026-12-16): the speed is fine. The only change that could help, overlapping one file's flush with the next file's read, adds risk to the code that copies originals, for about 11 minutes on a full card. #45 closed on this profile, and `docs/ingest.md` §9 gives the measured rates.
