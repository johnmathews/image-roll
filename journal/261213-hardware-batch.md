# Batch 3: the hardware run

> Purpose: what the first run on real hardware showed, what it changed in the code, and what is left before a card goes all the way to Immich.

**Date:** 2026-12-13

## 1. What ran

1. **Install.** Runbook §3 to §5 on a Proxmox VM guest (Debian 13) with the card reader passed through, the dataset on a NAS over NFS 4.2, the catalogue on the guest's disk and a test Immich 3.4.2. The web app runs behind its login and a reverse proxy.
2. **Real files.** 30 RAF+JPG pairs and two videos from an X100VI card, and 16 iPhone 14 originals, through ingest and analysis on a scratch root. Pairs, videos, Live Photos, HEIC, capture times and orientation came out right, including a RAF with no JPG beside it.
3. **Real upload.** immich-go 0.32.0 against Immich 3.4.2: the pairs stacked with the JPG as cover, and nine of ten files are byte-identical in Immich.
4. **Read-only mode on the dataset.** A finished roll's files are `444` and its folders `555` over NFS; an append fails as the service user and as root.
5. **The card.** On reinsert, udev started `image-roll-ingest@sdb1`; the card mounted read-only and `runuser` ran the ingest as the service user. The first pass read 117 GB at 85 MB/s. The copy pass wrote to the NAS at about 7 MB/s, so the run was stopped after 35 GB: no roll was made and the card was untouched.

## 2. What it changed

1. **W24, ADR-0014.** A file immich-go leaves out (the real case was a text file, "discovered unknown file") was recorded as uploaded. It is now recorded as not in Immich, still archived to `library/`, and named by the upload summary and the API.
2. **W25.** A real card keeps logs and databases beside `DCIM` that grow each day the camera is used. A card with a `DCIM` folder is now ingested through that folder alone.
3. **W27 and W29.** John asked to see a card copy in the app with an ETA. Ingest and analysis write their progress beside the catalogue, `GET /api/progress` serves it, and a band at the top of every screen shows the step, a bar and the time until the card can be removed. The band has a colour of its own, `notice`, the one exception to the single accent (brand-design calls 56 to 59).
4. **W30, ADR-0015.** Each new card file is read once: checksummed while it is copied, then the copy is read back from the dataset while the next file copies. John accepted losing the check that the card reads the same twice.

## 3. Calls worth remembering

1. **The read-back already read the NAS.** The plan assumed the copy's read-back came from the guest's page cache. Measured on the NFS mount, it read the whole file from the NAS with and without the new cache drop. The drop still matters on a local disk.
2. **The write speed is the NAS's, not image-roll's.** `dd` to the dataset gave 1.9 MB/s with one fsync and 0.4 MB/s with every MiB forced, against 156 MB/s on the guest's disk. Reading the card once does not help while the dataset writes at this speed. The runbook now has a write-speed check before the first card.
3. **Path and size, not time.** The catalogue does not store a file's modification time, so W30's pre-check for a reinserted card matches path and size. A wrong match costs a read; the checksum still decides what is a duplicate.

## 4. The card run, after the NAS fix

1. **The NAS.** The slow writes came from the pool's sync-write log devices. With `logbias=throughput` on the dataset a synced 4 GiB write from the guest ran at 167 MB/s. The runbook's dataset setup now says so.
2. **Ingest.** Card in at 19:35 CET, "the card can be removed" at 20:12: 1844 files, 117 GB, one roll of 936 shots. The copy took 33 minutes at about 59 MB/s; the three camera folders beside `DCIM` were left out; the partial copy from the stopped afternoon run was removed. The analysis of 908 photos took 11 minutes.
3. **Review and approve** through the proxy and the app's login: 10 shots kept, no videos, because the test Immich lives on the guest's small disk.
4. **Upload, archive, close** in under a minute: all 20 files byte-identical in Immich by SHA-1, each pair stacked with the JPG as cover, the files in `library/2026/05/04` and `library/2026/05/24`, and 1824 files set aside until 2026-12-27.
5. **A defect.** The upload did not start on its own: promote writes `READY` inside a folder already in the outbox, and the path unit's glob does not see it (#43). The upload ran when started by hand.
6. **W30 fell short of half.** A two-pass ingest would have read the card twice, at least 46 minutes at the card's 85 MB/s; one pass took 33. That is at least 28% faster, not 50%: the single pass ran below the card's speed. Why is not yet known.

## 5. Left for the next run

1. #43, then the path-unit check with two rolls.
2. The sweep's first real day 14, on 2026-12-27.
3. RAF+HIF and Immich v4 wait for a file and a release.
4. John's requests from the review: auto-advance after a decision, `E` for full screen, a fully keyboard-driven app, `?` for a shortcut sheet, `/` for search, log out, settings and a password change, and lists instead of prose in the app's messages. Each starts as a mockup.
