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

## 4. Left for the next run

1. The NAS's write path, on the homelab side. Then the card again: a full ingest, a review, an upload to the test Immich and an archive to `library/YYYY/MM/DD`, which is the run's last open item.
2. The §8 checks that need a finished roll: the path unit with a failing roll, the sweep on day 14, approving through the proxy. RAF+HIF and Immich v4 wait for a file and a release.
3. W26's mockup, for showing the files that are not in Immich, waits for John's pick.
