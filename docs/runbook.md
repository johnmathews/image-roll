# Runbook

**Status:** draft. **Last updated:** 2026-12-29. **Last verified:** 2026-12-13, §3 to §5 on a VM guest with an NFS dataset and a real card. §3.1 items 12 to 27 are installed there (2026-12-26), and the render queue and kept photos ahead of time ran. Item 27 has not run with a card yet, and item 28 is installed. Finished photos ran only as a trial against a test Immich. Not run there: the password in the catalogue (§3.1 item 6). `bring-back` (§7.4) ran there on 2026-12-27. §8 gives each check and its date. **Supersedes:** none. **Covers:** `deploy/`, but for the upgrade script and its units ([self-upgrade.md](self-upgrade.md)).

> Purpose
>
> How to install and upgrade image-roll on the homelab, and how to handle a failed ingest, upload
> or sweep, a shot you did not keep and want back, a roll that should not exist, a forgotten password, and an Edit view that keeps waiting. Written for the operator. Every step
> is a command. §8 lists what has not been tested on real hardware.

## 1. Where it runs

1. Run image-roll in a **VM**, with the card reader passed through. A container (LXC) does not receive udev hotplug events, so inserting a card would start nothing. This is from general knowledge of LXC and is not yet tested here (§8).
2. Run the web app, promote and the upload unit on the **same host**. The upload unit watches the outbox with inotify, which does not see changes another machine makes over NFS.
3. Keep the catalogue database on **local disk** if the dataset reaches the VM over NFS or SMB. SQLite is not safe on a network filesystem. Set `IMAGE_ROLL_CATALOGUE_DB` (§4).
4. Run the **latest stable** Immich and immich-go ([ADR-0012](adr/0012-follow-the-latest-stable.md)), but move to a new major version of Immich only after a test upload passes on a test instance (§8). On 2026-12-23 that means:
   - **Immich v3.4.3**, the latest 3.x release (2026-12-16). Do not stay on an older one: its [release notes](https://github.com/immich-app/immich/releases/tag/v3.4.3) say it fixes a critical flaw that lets an uploaded file run code on the server through exiftool, and urge a quick update.
   - **Not yet Immich v4.** v4.0.1 (2026-12-21) is the latest stable release, and the test upload has not run against it.
   - **immich-go v0.32.0** (2026-06-25), the latest release. It predates Immich v4.

## 2. The dataset on TrueNAS

1. Create one dataset for the pipeline, for example `<pool>/photos`, and share it to the VM.
   Set `logbias=throughput` on it (`zfs set logbias=throughput <pool>/photos`). image-roll syncs every copy to disk, and with the default `latency` each synced byte also goes through the pool's log devices. On a pool whose log devices are slow, the first card run wrote at 2 to 8 MB/s; with `throughput` it wrote at 167 MB/s. The data is as safe either way: a sync returns only once the data is on stable storage. §8's write-speed check confirms the result.
2. Add a periodic snapshot task on the dataset: daily, kept for a month, at a time after 09:00. Hourly snapshots are not needed. The pool's disks sleep from midnight to 09:00 to save energy, so nothing scheduled may read or write the dataset then (§5).
3. Add a Cloud Sync task to an offsite bucket (for example Backblaze B2). A NAS on its own is no backup. Sync these paths:

   | Path | Why |
   | --- | --- |
   | `library/` | the kept originals: the only copy outside Immich once a roll is closed |
   | `00_inbox/` | the rolls under review or waiting for upload. Until a roll is closed this is the only copy of its originals once the card is formatted |
   | `10_cull/backup/` | the catalogue backup of item 6 |

   Leave the rest out. `20_outbox/` and `30_done/` hold copies on their way to Immich. `_rejected/` holds files that are deleted after 14 days. `10_cull/previews/` is rebuilt by `image-roll analyse` while a roll is under review. A file that moves from `00_inbox/` to `library/` at the close is uploaded once more under its new path.
4. The snapshots of item 2 keep a deleted file until the last snapshot that holds it expires, a month with the schedule above. The sweep frees the space only then. That month is also the last way back to a deleted file.
5. Mount the dataset in the VM at the path `IMAGE_ROLL_PHOTOS_ROOT` names, for example `/mnt/photos`.
6. Back up the catalogue every day when it is on the VM's local disk (§1). There it is outside the dataset's snapshots and the offsite copy, and it holds every decision and checksum. Copy it onto the dataset, where both cover it:

   ```bash
   sudo apt install sqlite3
   sudo -u image-roll install -d <root>/10_cull/backup
   sudo -u image-roll sqlite3 <catalogue.db> ".backup '<root>/10_cull/backup/catalogue.db'"
   sudo -u image-roll sqlite3 <root>/10_cull/backup/catalogue.db "PRAGMA integrity_check"    # expect: ok
   ```

   `<catalogue.db>` is the value of `IMAGE_ROLL_CATALOGUE_DB` in the settings file (§4). `.backup` is safe while the app runs. Before an upgrade by hand, make a copy under another name (§3.1): the daily one overwrites `catalogue.db`, and a day after an upgrade it holds the new schema, which the previous release refuses. Put the third line in the service user's crontab (`sudo crontab -u image-roll -e`) to run it daily. To restore, first run `sudo systemctl stop image-roll-upgrade.timer image-roll-upgrade.service` on a server that upgrades itself: a run that is stopped goes back, and starts the app again as it does. When that command has ended, stop the units with `sudo systemctl stop image-roll-web.service image-roll-upload.path image-roll-upload.timer image-roll-sweep.timer image-roll-render-queue.path image-roll-render-queue.service`, copy the backup over `<catalogue.db>` and start them again, and `image-roll-upgrade.timer` last. A restored catalogue is older than the dataset: a roll closed or swept since the backup is `uploaded` or `closed` again in it. Run `image-roll sweep --dry-run` before either timer starts again and read what it would do: files the sweep deleted since the backup show as "already gone", and a roll the sweep finished since the backup shows as a roll whose folder does not exist (§7.5 item 8). No test covers a restore, so tell the developer when the dry run lists anything else that was not expected.

image-roll creates the folders inside the dataset (§4). `00_inbox/<roll>/` is read-only once a roll is complete, and is removed when the roll is closed: its kept files are then in `library/`, read-only, and the files it did not keep in `_rejected/<roll>/` for 14 days ([promote-upload.md](promote-upload.md) §14 and §15).

## 3. Install the software

```bash
# Tools
sudo apt install libimage-exiftool-perl      # exiftool 12.88 or later: check with exiftool -ver
# Debian 12 and Ubuntu 24.04 package an older exiftool. There, unpack the release from
# https://exiftool.org into /opt/exiftool and set IMAGE_ROLL_EXIFTOOL=/opt/exiftool/exiftool (§4).
# immich-go v0.32.0: download the release binary to /usr/local/bin/immich-go

# A service user that owns the dataset folders
sudo useradd --system --home /var/lib/image-roll --create-home image-roll

# image-roll itself, in its own environment, from a checkout.
# The review app is built first: its files are not in git, so an install straight
# from the git URL has no pages and `/` answers one line of plain text.
# Node: the version in frontend/.node-version.
git clone https://github.com/johnmathews/image-roll /opt/image-roll-src
(cd /opt/image-roll-src/frontend && npm ci && npm run build-only)
curl -LsSf https://astral.sh/uv/install.sh | sh
sudo uv venv --python 3.13 /opt/image-roll
sudo uv pip install --python /opt/image-roll/bin/python /opt/image-roll-src
/opt/image-roll/bin/image-roll --version
```

The container image (`ghcr.io/johnmathews/image-roll`, [api.md](api.md) §8) holds the same install with the review app already built. It suits the web app alone. The card-ingest units need the install above, because udev and systemd start it on the host.

### 3.1 Upgrade

A server that is set up for it upgrades itself, and sends a message when a release needs a person: [self-upgrade.md](self-upgrade.md). There, `/opt/image-roll` is a link to the version in use: never install into it. Upgrade by hand with `sudo image-roll-upgrade`, and read the numbered items below for what a release brings.

To try something in an environment of its own on a server, install it with `uv pip install --link-mode copy`. Without that, `uv` links its files to root's store, and a `chown` of the trial changes the owner of the same files in every other install.

On any other server:

```bash
sudo systemctl stop image-roll-web.service image-roll-upload.path image-roll-upload.timer image-roll-upload.service image-roll-sweep.timer image-roll-render-queue.path image-roll-render-queue.service
systemctl list-units 'image-roll-ingest@*'           # wait for a running ingest to end
# back up the catalogue under a name of its own: the daily backup overwrites catalogue.db
sudo -u image-roll sqlite3 <catalogue.db> ".backup '<root>/10_cull/backup/catalogue-before-<release>.db'"
sudo -u image-roll sqlite3 <root>/10_cull/backup/catalogue-before-<release>.db "PRAGMA integrity_check"    # expect: ok
(cd /opt/image-roll-src && git pull && cd frontend && npm ci && npm run build-only)
sudo uv pip install --python /opt/image-roll/bin/python /opt/image-roll-src
# install new or changed units (§5), then start what was stopped
```

1. Before the first start of a release that brings catalogue schema 4, stop the web app and the ingest and upload units and back up the catalogue with the `.backup` command in §2 item 6: the migration is one-way, and the previous release refuses to open a catalogue at schema 4, so that backup is the only way back.
2. Schema 4 is the release that keeps only the keepers ([ADR-0010](adr/0010-keep-only-the-keepers.md)). The first `image-roll upload --all-ready` after that upgrade archives and closes every roll an earlier release uploaded: each kept file moves from `30_done/` to `library/`, its inbox copy is removed once the `library/` copy has read back, and the files not kept move to `_rejected/<roll>/`. Their 14 days start then. The upload timer runs that command at its next run (every 15 minutes from 09:00 to 23:45, §5), and the path unit runs it when the next roll is approved. Run it by hand to do it now.
3. The first `image-roll sweep` closes the rolls that need no archive: those with nothing kept. `image-roll sweep --dry-run` lists them ("Would close").
4. To look at the files a roll did not keep before their 14 days start, do it before those first runs, so before the upload timer is started again. Afterwards they are in `_rejected/<roll>/` (§7.4).
5. **The release that keeps only the shots marked keep** ([ADR-0013](adr/0013-keep-or-nothing.md)) brings no migration. What changes on the day of the upgrade:
   1. A roll approved before the upgrade finishes under the rule it was approved with. Its undecided shots were kept and stay kept, through upload, archive, close and sweep.
   2. A roll still in review after the upgrade follows the new rule. Every shot not marked keep is set aside at the close and deleted 14 days later. That includes a shot left undecided, which the earlier release would have kept, and a shot rejected under the earlier release, which now reads as undecided.
   3. Before approving such a roll, mark its keepers. The Approve line and `image-roll promote` state how many shots are not kept before anything is sent, and a roll with no keep is refused until it is confirmed.
   4. `image-roll promote --reject-all` is now `--keep-nothing`. `--keep-all` keeps every shot, as before. A script that passes the old flag fails with a usage error and changes nothing.
6. **The release that brings catalogue schema 6** keeps a password changed in the app in the catalogue ([ADR-0016](adr/0016-the-password-lives-in-the-catalogue-once-changed.md)). Back up the catalogue with the `.backup` command in §2 item 6 before its first start, with the web app and the ingest and upload units stopped. The migration is one-way: the previous release refuses a catalogue at schema 6, so that backup is the only way back. The migration adds an empty table and changes no row, so until someone changes the password the settings file's still logs in.
   1. To back out, stop the units, copy the backup over the catalogue and install the previous release. A password changed in the app since the upgrade goes with it, and the settings file's logs in again. So does any decision made since the backup.
   2. After the upgrade, a new hash in the settings file logs in only while the catalogue holds no password: see §4 item 9.
7. **The release with quiet hours** changes both timers: the upload timer runs every 15 minutes from 09:00 to 23:45 and the sweep at 09:30, so no scheduled run starts from midnight to 09:00. Two things can still start a run then: approving a roll, which the path unit uploads at once, and a boot in those hours after a missed 09:30, which runs the sweep it missed (`Persistent=true`). Neither timer file needs a local edit, so install both again from `deploy/systemd/` (§5), run `sudo systemctl daemon-reload`, then start the units. `systemctl list-timers 'image-roll-*'` shows the next run of each.
8. **The release with star ratings and video posters** brings catalogue schema 7 ([ADR-0022](adr/0022-star-ratings-ride-on-keep.md), [ADR-0021](adr/0021-video-frames-come-from-pyav.md)). Back up the catalogue with the `.backup` command in §2 item 6 before its first start, with the web app and the ingest and upload units stopped. The migration adds an empty `rating` column, changes no row, and is one-way: the previous release refuses schema 7.
   1. The catalogue migrates the first time a command opens it. The web app opens it only for a logged-in request, so run `image-roll init` (safe to run again) as the service user after the install to migrate at once, and read `PRAGMA user_version` back as 7.
   2. PyAV comes as a wheel with its own FFmpeg: the install needs no new system package.
   3. A roll analysed before this release has no video posters. Its videos keep "No preview" until `image-roll analyse` runs on it again, which only a roll still in review allows.
9. **The release with closed eyes, subject sharpness and look-alike groups** (#76) turns on the first model signals and the look-alike pass ([analysis.md](analysis.md) §3.1, §4.2, §4.3). Every `image-roll analyse` then needs the three face models, U²-Net and CLIP, so fetch the model files as the service user after the install and before the next card, with the `models fetch` line of §4. Without them the analysis after each ingest refuses the roll and names the missing files: the roll stays `ingested` and can be approved as it is, and `sudo image-roll-analyse --pending` (item 10) analyses it once the files are there. No migration. U²-Net adds about 0.8 s a photo on the guest and CLIP about 0.07 s. A whole analysis of 150 shots of a real roll (40-megapixel JPGs) took 258 s on the guest with the previews made and 167 s with them reused: about 26 minutes for a roll of 900. The tuning file keeps its weights and takes subject sharpness at its default, 2.4, and `look_alike_similarity` at 0.951: no edit is needed. A roll analysed before the upgrade keeps its groups until `image-roll analyse` runs on it again.
   1. **To back out** to an earlier release, trim the tuning file `<root>/10_cull/weights.json` ([analysis.md](analysis.md) §5) first: this release writes `look_alike_similarity` into it, and `subject_sharpness` and `closed_eyes` under `weights`, and the earlier release refuses a file with a key it does not know, so every `analyse` and re-rank stops. Remove those three keys, or delete the file: the earlier release then writes its defaults, and every weight, blur floor, burst gap and hash distance tuned since is lost.
10. **The release that blocks analysis's network** (#76) adds `deploy/bin/image-roll-analyse`, which the card script now runs for the analysis after each ingest (§5, [ADR-0026](adr/0026-models-run-on-onnx-runtime-from-pinned-files.md)). Install it with the card script, by the two `deploy/bin` lines of §5, before the next card: the new card script fails its analysis without it, and the roll stays `ingested`. No migration and no settings change. To analyse by hand from now on, use `sudo image-roll-analyse` (§6) rather than `image-roll analyse` as the service user, which has the network.
11. **The release with composition scoring** (#81) pins three more model files: D-FINE-S, MiDaS v2.1 small and NIMA, about 325 MB together ([ADR-0027](adr/0027-d-fine-s-finds-the-supporting-subjects.md), [ADR-0028](adr/0028-midas-small-reads-the-depth.md), [ADR-0029](adr/0029-nima-scores-the-aesthetics.md)). Fetch them as the service user after the install and before the next card, with the `models fetch` line of §4: it skips the files already there. Detection reads D-FINE-S, depth MiDaS and the aesthetic score NIMA in every `image-roll analyse`, so until the fetch the analysis after each ingest refuses the roll and names the missing files: the roll stays `ingested`, and `sudo image-roll-analyse --pending` (item 10) analyses it once the files are there. `GET /api/health` lists the missing files in `models_not_ready` and `image-roll models check` exits 1. No migration. The new passes add about 0.75 s a photo on the guest: a whole analysis of 150 shots of a real roll (40-megapixel JPGs, previews made) took 370 s under the analysis's network block, against 258 s for the release before, so about 37 minutes for a roll of 900, at a memory peak of 1.5 GiB. Each photo gets an overlay file of about 4 KB in the preview cache.
    1. **To back out** to an earlier release, trim the tuning file `<root>/10_cull/weights.json` first, as in item 9.1: remove `placement`, `subject_size`, `subject_prominence`, `depth` and `aesthetic` under `weights`, or delete the file.
12. **The release with reviewer preferences and shaded depth bands** brings catalogue schema 8 ([ADR-0030](adr/0030-reviewer-preferences-live-in-the-catalogue.md)): the depth overlay's colours, picked in Settings, are kept in the catalogue and follow the reviewer to every browser. Back up the catalogue with the `.backup` command in §2 item 6 before its first start, with the web app and the ingest and upload units stopped. The migration adds an empty `preferences` table, changes no row, and is one-way: the previous release refuses schema 8.
    1. Run `image-roll init` (safe to run again) as the service user after the install to migrate at once, as in item 8.1, and read `PRAGMA user_version` back as 8.
    2. Every preference reads as its default until it is set: the depth bands are shaded in three hues. No settings change and no new model file.
    3. To back out, stop the units, copy the backup over the catalogue and install the previous release. A preference set since the upgrade goes with it.
13. **The release with the render stage** (#94) adds `image-roll render` and its wrapper `deploy/bin/image-roll-render`. Nothing renders until someone runs it. No migration, and no new unit or timer.
    1. Install darktable (§3.2), the wrapper (its line in §5) and the setting `IMAGE_ROLL_DARKTABLE_CLI` (§4). Without them everything else works as before.
    2. While a render runs, an analysis is refused. A card inserted then is copied, and its roll stays `ingested` until `sudo image-roll-analyse --pending` (§6.1).
    3. The sweep now also removes a roll's cached previews and renders when it retires the roll. The caches of rolls retired before this release stay: remove their folders under `<root>/10_cull/previews/v1/` by hand if the room is wanted.
    4. To back out, install the previous release and delete `<root>/10_cull/previews/renders-v1/`.
14. **The release with the Presets page** (#94) adds `image-roll presets check` and its wrapper `deploy/bin/image-roll-check-presets` (§5). The app gets a Presets page, which says "No results yet" until the first check (§6.2). No migration, and no new unit or timer.
15. **The release with the recipe that keeps exposure compensation** (#94, [ADR-0036](adr/0036-the-recipe-keeps-the-cameras-exposure-compensation.md)) renders every photo anew. No migration, no new package and no new unit.
    1. Renders of the earlier recipe stay and are no longer used. To make room, delete the files in `<root>/10_cull/previews/renders-v1/` whose names hold `darktable-5.8.0-` and another code than the new renders'.
    2. The next preset check renders its photos again, fits again and judges everything again.
16. **The release with one LUT per preset** (#94, [ADR-0037](adr/0037-one-lut-per-preset-judged-by-the-other-photos.md)) changes how presets are fitted and judged, the limits, and the Presets page. No migration, no new package and no new unit.
    1. Results of an earlier check are not read any more: the page says so until the next check (§6.2). That check judges every photo again and uses the renders that are there.
    2. Every preset now needs all photos exported ([presets.md](presets.md) §2).
    3. To back out, install the previous release and run its check again.
17. **The release with each photo's own exposure and contrast** (#94, [ADR-0038](adr/0038-each-photo-gets-its-own-change-before-the-lut.md)) changes how presets are fitted. No migration, no new package and no new unit.
    1. Results of an earlier check are not read any more: the page says so until the next check (§6.2). That check judges every photo again and uses the renders that are there.
    2. To back out, install the previous release and run its check again.
18. **The release with the sliders of a preset** (#94, [ADR-0039](adr/0039-a-presets-sliders-are-a-choice-on-top-of-the-match.md)) brings catalogue schema 9. Back up the catalogue with the `.backup` command in §2 item 6 before its first start, with the web app and the ingest and upload units stopped. The migration adds an empty `preset_sliders` table, changes no row, and is one-way: the previous release refuses schema 9.
    1. Run `image-roll init` (safe to run again) as the service user after the install to migrate at once, as in item 8.1, and read `PRAGMA user_version` back as 9.
    2. No preset is adjusted until somebody saves its sliders. The results of the last check stay: no new check is needed, and there is no new package or unit.
    3. To back out, stop the units, copy the backup over the catalogue and install the previous release. Sliders saved since the upgrade go with it.
19. **The release with the curve of a preset** ([ADR-0041](adr/0041-a-preset-has-a-tone-curve-after-its-sliders.md)) brings catalogue schema 10. Back up the catalogue with the `.backup` command in §2 item 6 before its first start, with the web app and the ingest and upload units stopped. The migration adds an empty `preset_curves` table, changes no row, and is one-way: the previous release refuses schema 10.
    1. Run `image-roll init` (safe to run again) as the service user after the install to migrate at once, as in item 8.1, and read `PRAGMA user_version` back as 10.
    2. Saved sliders stay as they are, and so do the results of the last check. There is no new package or unit.
    3. Save or leave open changes in "Define preset" before the upgrade: the new page does not read a draft that the old one kept in its tab.
    4. To back out, stop the units, copy the backup over the catalogue and install the previous release. Sliders and curves saved since the upgrade go with it.
20. **The release with the black and white points of a preset** ([ADR-0042](adr/0042-a-preset-has-a-black-and-a-white-point.md)) brings catalogue schema 11. Back up the catalogue with the `.backup` command in §2 item 6 before its first start, with the web app and the ingest and upload units stopped. The migration adds an empty `preset_points` table, changes no row, and is one-way: the previous release refuses schema 11.
    1. Run `image-roll init` (safe to run again) as the service user after the install to migrate at once, as in item 8.1, and read `PRAGMA user_version` back as 11.
    2. Saved sliders and curves stay as they are, and so do the results of the last check. There is no new package or unit.
    3. Reload a Presets page that was open during the upgrade. The old page sends a look without the new parts, and the server refuses it.
    4. To back out, stop the units, copy the backup over the catalogue and install the previous release. Looks saved since the upgrade go with it.
21. **The release that keeps the edit of a photo** ([ADR-0046](adr/0046-an-edit-is-one-document-in-the-catalogue.md)) brings catalogue schema 12. Back up the catalogue with the `.backup` command in §2 item 6 before its first start, with the web app and the ingest and upload units stopped. The migration adds an empty `edits` table, changes no row, and is one-way: the previous release refuses schema 12.
    1. Run `image-roll init` (safe to run again) as the service user after the install to migrate at once, as in item 8.1, and read `PRAGMA user_version` back as 12.
    2. Decisions, stars and saved looks stay as they are, and so do the results of the last check.
    3. To back out, stop the units, copy the backup over the catalogue and install the previous release. Edits saved since the upgrade go with it.
22. **The release with the render queue** ([ADR-0044](adr/0044-the-app-asks-for-renders-through-a-queue-of-files.md)) lets the app ask for a RAW file. No migration and no new package. It needs darktable (§3.2) and brings two units, `image-roll-render-queue.path` and `image-roll-render-queue.service`.
    1. Install both as §5 does, point them at the real paths, and enable the path unit. Until then the app says "the server has not started on it" 2 minutes after someone opens Edit.
    2. A card's analysis is no longer refused while the app's photo is prepared: it waits for it ([render.md](render.md) §6). It is still refused beside `image-roll-render`.
    3. The command at the top of this section stops both units too. On this one upgrade it says that they are not loaded, and stops the others all the same. A photo that is stopped half-way is started again afterwards.
    4. To back out, run `sudo systemctl disable --now image-roll-render-queue.path`, stop the service, install the previous release, and delete `render-queue/` beside the catalogue and `<root>/10_cull/previews/reduced-raws-v1/`.
23. **The release that shows a photo with its edit** ([edit.md](edit.md) §2) has no migration, no new package and no new unit.
    1. The preview cache gets a folder `edited-v1/` with 0.3 to 0.4 MB for each edited photo, so up to 40 MB for 100. The close, `remove-roll` and the sweep clean it.
    2. The web app takes 190 to 255 MB more memory (measured on a Mac) while it makes a picture, one at a time.
    3. To back out, install the previous release and delete `<root>/10_cull/previews/edited-v1/`. The saved edits stay.
24. **The release with the finished photos** ([ADR-0048](adr/0048-a-finished-photo-is-frozen-at-approval.md), [promote-upload.md](promote-upload.md) §17) brings catalogue schema 13. The migration is one-way: back up the catalogue first (§2 item 6), and run `image-roll init` as the service user, as in item 8.
    1. **The path unit watches for a second file.** Install `image-roll-render-queue.path` and `.service` again and point both `PathExistsGlob` lines at the folder of the catalogue (§5). Without the second line no finished photo is made until someone opens a RAW file in Edit.
    2. **The Immich key** needs five permissions (§4 item 1).
    3. Rolls approved before this release get no finished photos. Of the later ones, each edited keeper gets one, within a quarter of an hour of the roll's close outside the quiet hours, plus the time to make it.
    4. The cache gets a folder `finished-v1/`, with a photo in it from when it is made until Immich has it. The catalogue grows by about 0.5 MB for each LUT that an approval used.
    5. To back out, stop the units, copy the backup over the catalogue, install the previous release and delete `<root>/10_cull/previews/finished-v1/` and `finished.wake` in `render-queue/`. Photos that are in Immich stay there.
25. **Every later release that changes the recipe** ([render.md](render.md) §3) is installed when no finished photo waits for the old one. Run `image-roll finish` first: its last line says so. A photo that waits all the same fails, and is made only when a person takes the new recipe for it: `image-roll finish <roll> --retry --with-new-recipe`.
26. **The release that prepares kept photos ahead of time** ([render.md](render.md) §10.6) brings no migration, no new unit and no new package. The second `PathExistsGlob` line of item 24 is enough.
    1. The first run of `image-roll-upload.timer` after 09:00 starts on the photos that are kept already. Each takes 40 to 50 s and 17 MB, so 900 keeps take about 12 hours and 15 GB.
    2. To do without it, set `IMAGE_ROLL_PREPARE_AHEAD=0` before the start (§5.2).
    3. To back out, install the previous release and delete `ahead.wake`, `ahead.paused` and the `.ahead` files in `render-queue/`: the previous release does not know them, and the path unit would start its service for the wake without end. Delete `<root>/10_cull/previews/renders-v1/ahead/` too: a killed run can leave a render of 205 MB in it.
27. **The release that quiets the card unit** ([#37](https://github.com/johnmathews/image-roll/issues/37)) changes `image-roll-ingest@.service`. Install it again with its line in §5 while no card is in the reader, then run `sudo systemctl daemon-reload`. Until then a run logs one stray `umount` line, as before. No migration and no new package.
28. **The release in which a retired file keeps whether Immich took it** ([ADR-0049](adr/0049-a-retired-file-keeps-whether-immich-took-it.md)) brings catalogue schema 14. Back up the catalogue before its first start as at the top of this section, under a name of its own, with the web app and the ingest and upload units stopped. The migration adds two empty columns to `retired_files`, changes no row, and is one-way: the previous release refuses schema 14.
    1. Run `image-roll init` (safe to run again) as the service user after the install to migrate at once, as in item 8.1, and read `PRAGMA user_version` back as 14.
    2. Files retired before the upgrade stay as they are: whether Immich held them is not known. There is no new package or unit.
    3. To back out, stop the units, copy `catalogue-before-<release>.db` over the catalogue and install the previous release. The daily backup is no way back: a day later it has schema 14 too. What was recorded since the upgrade goes with it. If the sweep has deleted files since, the restored catalogue still lists them as set aside: [promote-upload.md](promote-upload.md) §15.3 says what the next sweep does then.
29. **The release in which a photo can be turned** ([ADR-0053](adr/0053-a-turn-comes-before-the-rest-of-the-shape.md)) brings catalogue schema 15, and the server upgrades itself to it. The migration changes no table and no row, and is one-way: the previous release refuses schema 15. To back out, do as in item 28.3. The edits made since then are lost with it.
30. **The release that marks which photos were viewed** ([ADR-0056](adr/0056-a-shot-is-viewed-or-not.md)) brings catalogue schema 16, and the server upgrades itself to it. The migration adds one column to `shots`, in which each kept shot counts as viewed. No decision changes. It is one-way: the previous release refuses schema 16. To back out, do as in item 28.3. The marks, decisions and edits made since then are lost with it.

### 3.2 Install darktable

`image-roll render` needs darktable 5.8.0 and refuses any other version ([ADR-0032](adr/0032-darktable-renders-raw-files.md)). Debian's package is older, so the server uses the official AppImage, unpacked. It needs about 1 GB on local disk.

```bash
# In brackets, so that a wrong checksum stops the whole block
( set -e
cd "$(mktemp -d)"
curl -fLO https://github.com/darktable-org/darktable/releases/download/release-5.8.0/Darktable-5.8.0-x86_64.AppImage
echo '62dd003880061ca3840ec5087bfbf0a3873afffde55fedbd992a3a91d9607346  Darktable-5.8.0-x86_64.AppImage' | sha256sum -c     # expect: OK
chmod +x Darktable-5.8.0-x86_64.AppImage
./Darktable-5.8.0-x86_64.AppImage --appimage-extract > /dev/null
sudo install -d -o root -g root -m 755 /opt/darktable-5.8.0
sudo cp -R squashfs-root /opt/darktable-5.8.0/
sudo chown -R root:root /opt/darktable-5.8.0
sudo chmod -R u=rwX,go=rX /opt/darktable-5.8.0
rm -r squashfs-root Darktable-5.8.0-x86_64.AppImage
)

sudo -u image-roll /opt/darktable-5.8.0/squashfs-root/usr/bin/darktable-cli --version     # expect: darktable 5.8.0
ldd /opt/darktable-5.8.0/squashfs-root/usr/bin/darktable-cli | grep 'not found'           # expect: nothing
```

1. **Call `darktable-cli` itself.** The AppImage and its `AppRun` always start the desktop program.
2. **A library that is not found** is one the AppImage expects from the system. In a bare Debian 13 container these packages were enough: `libusb-1.0-0 libgpg-error0 libgcrypt20 libcom-err2 zlib1g fontconfig libfribidi0 libharfbuzz0b libx11-6 libgmp10 libgl1 libegl1 libglib2.0-0t64 libgtk-3-0t64`.
3. **Root owns the folder,** so the service user, which reads camera files nobody has checked, cannot change the program it runs.
4. Set `IMAGE_ROLL_DARKTABLE_CLI=/opt/darktable-5.8.0/squashfs-root/usr/bin/darktable-cli` in the settings file (§4).

## 4. Configure

```bash
sudo install -d -o root -g root -m 755 /etc/image-roll
sudo install -o root -g image-roll -m 640 deploy/image-roll.env.example /etc/image-roll/image-roll.env
sudoedit /etc/image-roll/image-roll.env      # set the root, the Immich server, the API key, the host names and the login (item 6)

# Create the dataset folders and the catalogue
sudo -u image-roll sh -c 'set -a; . /etc/image-roll/image-roll.env; /opt/image-roll/bin/image-roll init'
sudo -u image-roll sh -c 'set -a; . /etc/image-roll/image-roll.env; /opt/image-roll/bin/image-roll paths'

# Fetch the model files analysis runs (about 860 MB), then check them
sudo -u image-roll sh -c 'set -a; . /etc/image-roll/image-roll.env; /opt/image-roll/bin/image-roll models fetch'
sudo -u image-roll sh -c 'set -a; . /etc/image-roll/image-roll.env; /opt/image-roll/bin/image-roll models check'
```

1. The Immich API key belongs to the Immich user whose library receives the photos. It needs the permissions `asset.upload`, `asset.read`, `tag.create`, `tag.asset` and `stack.create` ([ADR-0018](adr/0018-every-upload-is-tagged-with-its-roll.md), [promote-upload.md](promote-upload.md) §17.4). Only a key with all permissions has been tried.
2. **Root owns the settings file and the service user only reads it**, through the group `image-roll` (mode 640). The same holds for the folder `/etc/image-roll`, for `image-roll-ingest-card`, `image-roll-analyse`, `image-roll-render`, `image-roll-check-presets` and `image-roll-upgrade` in `/usr/local/sbin`, and for `/opt/image-roll`, `/opt/image-roll-releases` and `/opt/darktable-5.8.0`. The service user reads card files nobody has checked and serves the web app. The card ingest runs as root, so a file that user could change must never decide what root runs.
3. The card ingest unit loads no environment file. Its script takes the user (`image-roll`), the binary (`/opt/image-roll/bin/image-roll`) and `PATH` from its own first lines, and so do `image-roll-analyse`, `image-roll-render` and `image-roll-check-presets`. For another install path, edit those lines in all four installed scripts. The three wrappers need systemd 254 or later, for `--expand-environment`.
4. systemd and the card script read the settings file as plain `NAME=value` lines and run nothing in it. The two `sh -c` lines above read it with the shell, so they need values with no spaces and no shell characters. For a value that has them, give the variables on the command line instead.
5. Set `IMAGE_ROLL_ALLOWED_HOSTS` to every host name a browser uses to open the app, comma-separated and without ports: the name Traefik serves, the Tailscale name. Keep `localhost` and `127.0.0.1` in the list for use on the host itself. The app answers `400 host_not_allowed` to any other name, and the answer names the host it refused ([api.md](api.md) §1.1).

6. **Set the login before the app answers to any name but this machine's own.** Three values in the settings file turn it on ([api.md](api.md) §1.2):

   ```bash
   /opt/image-roll/bin/image-roll hash-password     # asks for the password twice, prints the hash
   openssl rand -hex 32                             # a session secret
   ```

   | Setting | Value |
   | --- | --- |
   | `IMAGE_ROLL_LOGIN_USER` | the user name to log in with |
   | `IMAGE_ROLL_LOGIN_PASSWORD_HASH` | the line `hash-password` printed. It holds no `$`, space or quote, so it needs no quoting |
   | `IMAGE_ROLL_SESSION_SECRET` | the 64 characters `openssl` printed. 32 or more are required |

   The password itself is never stored and never given as an argument, so it stays out of the shell's history. A script pipes it in instead: `printf '%s\n' "$PASSWORD" | image-roll hash-password`.
7. **The web unit refuses to start without the login** once `IMAGE_ROLL_ALLOWED_HOSTS` holds a name that is not this machine's own, or `*`. `journalctl -u image-roll-web` shows the reason and the settings to add. It refuses too when only one or two of the three are set, when the hash is not one `hash-password` made, when the secret is shorter than 32 characters, and when the password is the demo password (`demo-password`), which is public.
8. **Put HTTPS in front of the app when it is not on loopback.** With such a name in the list the session cookie is marked `Secure`, and a browser sends it over HTTPS only: over plain HTTP the login appears to work and the next request answers `401 login_required`. Let the reverse proxy end TLS and pass the browser's `Host` header on. Plain HTTP on the LAN would also show the password and the cookie to anyone on the path.
9. **To change the password,** use the app's Profile page, or `image-roll reset-password` on the server (§7.7). The catalogue then holds the new hash, the setting's no longer logs in, and every session ends at once, with no restart. A new hash in `IMAGE_ROLL_LOGIN_PASSWORD_HASH` logs in only while the catalogue holds no password: run `image-roll reset-password --forget` first, then replace the setting and restart the web unit. To end every session without changing the password, replace `IMAGE_ROLL_SESSION_SECRET` and restart. Log out clears the cookie in one browser only. The catalogue's password belongs to the user it was set for: a new `IMAGE_ROLL_LOGIN_USER` logs in with the setting's hash again.
10. Leave `IMAGE_ROLL_DEBUG` unset. It serves the API's own docs page, which loads a script from a public CDN.
11. **To search image-roll's docs from the app,** set three values in the settings file. They are optional, and all three or none: with one or two the web unit refuses to start and names the missing ones. With none the search panel finds shots only ([api.md](api.md) §1.4).

   | Setting | Value |
   | --- | --- |
   | `IMAGE_ROLL_DOCS_SERVER` | the documentation server's API address on the LAN, `http://` and the address with its port. The home server's configuration supplies it |
   | `IMAGE_ROLL_DOCS_TOKEN` | a service token for image-roll, which docs search sends: `openssl rand -hex 32`. Never logged and never shown by the app |
   | `IMAGE_ROLL_DOCS_LINK_BASE` | the documentation web app's address, which passages link to: `https://documentation.itsa-pizza.com` |

   Two changes on the home server, both on the documentation server's side:

   - **The token.** Add its SHA-256 under the name `image-roll` to the documentation server's `DOCSERVER_SERVICE_TOKENS` (comma-separated `name:sha256hex` entries) and restart it. Make the hash where the token is, so the token itself never leaves the guest's settings file:

     ```bash
     sudo sh -c '. /etc/image-roll/image-roll.env; printf %s "$IMAGE_ROLL_DOCS_TOKEN" | sha256sum'
     # DOCSERVER_SERVICE_TOKENS=…,image-roll:<the 64 hex characters it printed>
     ```

   - **The public mark.** Ask sends no token, so the documentation server answers it on its public scope, which reads only the sources marked public. In the documentation server's sources configuration, give the `image-roll` source `public: true`. Its docs are already public in the GitHub repository. Without the mark the chat answers without image-roll's docs and cites none.

   Then check both from the guest. A wrong token is not refused: the documentation server answers it as it answers no token, on its public scope, so a search with it lists only public docs, or nothing. Check the scope the token gets instead. The token goes to `curl` on standard input, never as an argument:

   ```bash
   sudo -u image-roll sh -c '. /etc/image-roll/image-roll.env; printf "Authorization: Bearer %s\n" "$IMAGE_ROLL_DOCS_TOKEN" | curl -sS -H @- "$IMAGE_ROLL_DOCS_SERVER/api/session"'
   sudo -u image-roll sh -c '. /etc/image-roll/image-roll.env; curl -sS "$IMAGE_ROLL_DOCS_SERVER/health"'
   ```

   The first prints `{"scope":"private"}` when the documentation server knows the token, and `{"scope":"public"}` when it does not. The second, asked with no token, lists the public sources under `sources`, and `image-roll` must be one. A `302` means the address is the public name, behind Cloudflare Access, and a refused connection or a timeout means the guest cannot reach the documentation server: either way the app says "The documentation server didn't answer". The web unit runs the same two checks each time it starts, and `journalctl -u image-roll-web -e` shows a warning for each that fails. Restart the web unit after changing any of the three settings.

   **Ask shares the public chat's allowance.** Every question comes from the guest's address, so the documentation server counts all of them against one visitor: 10 an hour by default, within the daily total all public visitors share. Past it the panel says the documentation server didn't answer, and the web unit's log says the allowance is used up and when it comes back.

## 5. Install the units

```bash
sudo install -o root -g root -m 755 deploy/bin/image-roll-ingest-card /usr/local/sbin/
sudo install -o root -g root -m 755 deploy/bin/image-roll-analyse /usr/local/sbin/
sudo install -o root -g root -m 755 deploy/bin/image-roll-render /usr/local/sbin/
sudo install -o root -g root -m 755 deploy/bin/image-roll-check-presets /usr/local/sbin/
# image-roll-upgrade and its two units: self-upgrade.md §3
sudo install -m 644 deploy/systemd/image-roll-ingest@.service /etc/systemd/system/
sudo install -m 644 deploy/systemd/image-roll-upload.service /etc/systemd/system/
sudo install -m 644 deploy/systemd/image-roll-upload.path /etc/systemd/system/
sudo install -m 644 deploy/systemd/image-roll-upload.timer /etc/systemd/system/
sudo install -m 644 deploy/systemd/image-roll-web.service /etc/systemd/system/
sudo install -m 644 deploy/systemd/image-roll-sweep.service /etc/systemd/system/
sudo install -m 644 deploy/systemd/image-roll-sweep.timer /etc/systemd/system/
sudo install -m 644 deploy/systemd/image-roll-render-queue.service /etc/systemd/system/
sudo install -m 644 deploy/systemd/image-roll-render-queue.path /etc/systemd/system/
sudo install -m 644 deploy/udev/99-image-roll.rules /etc/udev/rules.d/

# Point the units at the real paths, then check them
sudoedit /etc/systemd/system/image-roll-upload.path       # PathExistsGlob=<root>/20_outbox/*/READY
sudoedit /etc/systemd/system/image-roll-sweep.service     # RequiresMountsFor=<root>
sudoedit /etc/systemd/system/image-roll-upload.service    # RequiresMountsFor=<root>
sudoedit /etc/systemd/system/image-roll-render-queue.service   # WantsMountsFor=<root>
sudoedit /etc/systemd/system/image-roll-render-queue.path      # PathExistsGlob=<folder of the catalogue>/render-queue/*.request and …/*.wake
sudo systemd-analyze verify /etc/systemd/system/image-roll-*.service /etc/systemd/system/image-roll-*.path /etc/systemd/system/image-roll-*.timer

sudo systemctl daemon-reload
sudo udevadm control --reload
sudo systemctl enable --now image-roll-upload.path image-roll-upload.timer image-roll-web.service image-roll-sweep.timer image-roll-render-queue.path
```

The web app listens on `127.0.0.1:8420` and has its own login (§4). Put Traefik or Tailscale in front of it for HTTPS, and name the proxy's host in `IMAGE_ROLL_ALLOWED_HOSTS` (§4). The proxy must pass the browser's `Host` header on. When every change in the app answers `403 cross_site_request`, the proxy replaces that header.

The path unit starts one upload run when any roll in the outbox has a `READY` file. The upload renames `READY` before it starts immich-go, so a failed upload cannot start the unit again in a loop. The path unit sees a `READY` only when an event arrives on `20_outbox/` itself, so after it writes the marker promote makes and removes a short-lived `.nudge-` dot file in that folder ([promote-upload.md](promote-upload.md) §3.1). A `.nudge-` file left by a crash is harmless.

`image-roll-upload.timer` starts the same service every 15 minutes from 09:00 to 23:45, in case the path unit missed a `READY`. It does not run from midnight to 09:00, so the dataset's disks can spin down at night, and a boot starts no run. The times are the host's local time: to move the quiet hours, edit `OnCalendar` in the installed timer, check it with `systemd-analyze calendar '<value>'`, and run `sudo systemctl daemon-reload`. A run with nothing ready uploads nothing, retries no `FAILED` roll, and finishes any record, archive or close an earlier run left. `systemctl list-timers image-roll-upload.timer` shows the next run.

### 5.1 The sweep timer

1. `image-roll-sweep.timer` starts `image-roll sweep` every day at 09:30, after the quiet hours, and soon after boot when the host was off at that time (`Persistent=true`). One run closes every roll that is ready, deletes the files not kept that were set aside 14 days ago or more, and retires finished rolls ([promote-upload.md](promote-upload.md) §15). It is the only part of image-roll that deletes a photo for good.
2. See what the next run would do, and when it runs:

   ```bash
   sudo -u image-roll sh -c 'set -a; . /etc/image-roll/image-roll.env; /opt/image-roll/bin/image-roll sweep --dry-run'
   systemctl list-timers image-roll-sweep.timer
   journalctl -u image-roll-sweep -e
   ```

3. With `IMAGE_ROLL_NTFY_URL` set, a run that deleted something or failed sends one notification. A run with nothing to delete sends none.
4. **Keep the host's clock synchronised.** The 14 days are counted on this clock. The sweep refuses a clock that reads earlier than the catalogue's newest event, and it cannot see a clock that runs ahead: a host ten days fast deletes ten days early.

   ```bash
   timedatectl show -p NTPSynchronized --value            # expect: yes
   sudo timedatectl set-ntp true                          # when it says no
   sudo systemctl enable systemd-time-wait-sync.service   # the sweep unit then waits for the first sync after boot
   ```

   With chrony in place of systemd-timesyncd, enable `chrony-wait.service` instead. A VM restored from a snapshot or resumed from suspend starts with an old clock: check the first line before the next sweep.
5. To pause the deletion, stop the timer: `sudo systemctl disable --now image-roll-sweep.timer`. Nothing else deletes a set-aside file. That pauses deletion only: every run of the upload service still closes the rolls that are ready, `nothing_kept` rolls included, and `image-roll-upload.timer` starts one every 15 minutes from 09:00 to 23:45 (§5). To pause closes as well, also run `sudo systemctl disable --now image-roll-upload.timer`, and approve no roll meanwhile, because the path unit starts the same run.

### 5.2 The render queue

`image-roll-render-queue.path` starts `image-roll render-queue` when the app asks for a RAW file ([render.md](render.md) §10). It needs darktable (§3.2). The folder `render-queue/` is on the server's own disk, beside the catalogue, and the first request makes it. No timer starts the service, and it runs at any hour, because a person waits for it: opening Edit between midnight and 09:00 wakes the dataset's disks. The same service makes the finished photos of closed rolls ([promote-upload.md](promote-upload.md) §17), and those wait for the end of the quiet hours. `IMAGE_ROLL_QUIET_HOURS` in the settings file moves them, and `image-roll-upload.timer` has its own times. To try it, open a photo with a RAW file in Edit and follow `journalctl -fu image-roll-render-queue`. §7.9 is for when it stands still.

**The edited and kept photos.** The service also prepares the RAW file of each photo with an edit of its tones, and of each kept photo, before anyone opens it ([render.md](render.md) §10.6), outside the quiet hours, after everything else, and only while the dataset has 100 GB free. It gives way to an ingest, an analysis, and a render that you start. The journal says "ready ahead of time" for each. To turn that off, set `IMAGE_ROLL_PREPARE_AHEAD=0` in the settings file and restart the app: `sudo systemctl restart image-roll-web.service`. A run that is under way reads the setting when it starts, so restart that too: `sudo systemctl restart image-roll-render-queue.service`.

## 6. Pass the card reader to the VM (Proxmox)

```bash
lsusb                                        # on the Proxmox host: find the reader's vendor:product id
qm set <vmid> -usb0 host=<vendor>:<product>,usb3=yes
```

Then, in the VM, insert a card and watch:

```bash
udevadm monitor --property --subsystem-match=block     # expect an "add" event for the partition
journalctl -fu 'image-roll-ingest@*'
```

A partition that is not a camera card (no `DCIM` folder) is mounted read-only, reported and unmounted. Nothing is copied.

The script unmounts the card as soon as the ingest ends, whether it succeeded or failed, and then runs the analysis. The journal line "is unmounted. The card can be removed." says when the card can come out. The analysis reads the roll in the inbox and never the card.

The analysis runs through `image-roll-analyse`, in a unit of its own with no network: it can open no IP connection, to localhost either, and cannot look up a name, since systemd-resolved and the system bus are hidden from it. That is the second layer behind the code's switch for ONNX Runtime's telemetry ([ADR-0026](adr/0026-models-run-on-onnx-runtime-from-pinned-files.md)). The dataset still reads, because the kernel's NFS client is outside the block. Its output goes to the card's journal. To analyse by hand, for a roll the ingest left `ingested` or a roll in review, run it the same way:

```bash
sudo image-roll-analyse --pending              # every roll waiting for analysis
sudo image-roll-analyse <roll>                 # one roll; --rerank and the other options of image-roll analyse pass through
```

Stopping the card's unit, or Ctrl-C at the terminal, stops the analysis unit too.

### 6.1 Render RAW files

```bash
sudo image-roll-render <roll>                          # every RAW file of a roll whose shot was not set aside
sudo image-roll-render <roll> DSCF0074 DSCF0075        # only these
sudo image-roll-render --from /full/path/to/folder     # RAW files outside the rolls
```

1. **Only a person starts this command.** No timer or unit does. What the app asks for has a service of its own (§5.2). A 40-megapixel photo takes about 30 s, so 100 take about 50 minutes. The dataset's disks sleep from midnight to 09:00: start a long render early enough to end before.
2. **The limits.** The wrapper runs the command in a unit of its own as the service user: 2200 MB of memory and no swap, a low share of the CPU and the disk, and no network. If darktable needs more memory, the kernel ends darktable, that photo is reported as failed, and the next one starts.
3. **The renders** go to `<root>/10_cull/previews/renders-v1/` on the dataset, about 205 MB each. `<root>/10_cull/previews/renders-v1/outside/` holds those of `--from`, and nothing cleans that folder: delete it by hand when it is done with.
4. **To stop it,** press Ctrl-C. **An SSH session that ends stops it too.** Run the same command to go on where it was. For a long render, start it inside `tmux`, which keeps it running when the session ends.
5. **A render and an analysis never run together.** The second one stops with a message. When a card was inserted during a render, its roll is copied and stays `ingested`. Run `sudo image-roll-analyse --pending` after the render. The app's queue is no such render: an analysis waits for the photo it is on, and the queue waits for a render of yours ([render.md](render.md) §6).
   - What runs now: `systemctl list-units 'image-roll-render-*' 'image-roll-analyse-*' 'image-roll-check-presets-*'`. `image-roll-render-queue.service` is the app's.
   - When no unit runs and the message stays, a darktable was left behind: `pgrep -l darktable-cli`, then `sudo kill <its number>`.
6. [render.md](render.md) §7 lists the messages and what to do.

### 6.2 Check the presets

This compares Lightroom's version of a few photos with image-roll's, for the app's Presets page ([presets.md](presets.md) §7). darktable must be installed (§3.2).

1. Export from Lightroom as [presets.md](presets.md) §2 says. That gives two folders, with 3.6 GB of exports per preset.
2. Copy them to the dataset, as a user who may write there. The service user needs to read them only:

   ```bash
   sudo mkdir -p <root>/presets
   sudo cp -R lightroom lightroom-exports <root>/presets/
   sudo chmod -R a+rX <root>/presets
   ```

3. Run the check, in `tmux` because it takes a while: about 30 s a photo for the renders, and then some minutes a preset ([presets.md](presets.md) §7.2).

   ```bash
   sudo image-roll-check-presets
   ```

4. Open the app and choose **Presets**. The page updates by itself while the check runs.

What to know:

1. **Only a person starts a check.** The page has no button for it. Start it early enough to end before midnight, when the dataset's disks go to sleep.
2. **The limits** are those of §6.1 item 2. Ctrl-C or the end of the SSH session stops it. The same command goes on where it was.
3. **It never runs beside an analysis or a render** (§6.1 item 5).
4. **"could not be judged"** at the end: the lines above it name each photo, or preset without photos, and why. Put it right, copy the file again and run the command again: a new export judges its own preset again, and a new RAW copy judges every preset again.
5. **"The editor changed the chart exported with no preset":** [presets.md](presets.md) §4 item 3 has the three ways on. `sudo image-roll-check-presets --correct` is one of them.
6. **"The photos show 3 scenes, and at least 5 are needed":** the photos of a scene are judged by a LUT that saw none of them, so at least five scenes are needed, more than five minutes apart ([matching.md](matching.md) §2). Add photos, and export them with every preset.
7. **After an upgrade that judges more presets,** such as the one with presets that do without their chart ([presets.md](presets.md) §3 item 8), run the check once more. It judges only what has no verdict yet.
8. **An older check left files.** `<root>/10_cull/preset-check/matching/` and `<root>/presets/exposure-test/` are not used any more and may be deleted.
9. **To make room** after the last check, delete `<root>/10_cull/preset-check/` and the renders in `<root>/10_cull/previews/renders-v1/outside/`. image-roll never deletes `<root>/presets/`.

## 7. When something fails

### 7.1 An ingest failed

```bash
systemctl list-units --all 'image-roll-ingest@*'
journalctl -u 'image-roll-ingest@sdb1' -e
ls <root>/00_inbox/.incoming/                # a partial copy stays here, never in 00_inbox/
```

1. The error names the file and the reason. A checksum mismatch means the copy did not match the card: check the card and the reader.
2. Run the ingest again with the card still inserted: `sudo systemctl start image-roll-ingest@sdb1`. The unit mounts the card again, since the failed run unmounted it. It skips files that are already catalogued.
3. The card is never written to and never wiped. Format it in the camera once the roll is in Immich.
4. Exit code 78 with "cannot read the settings file" means the service user cannot read `/etc/image-roll/image-roll.env`, so nothing was ingested. Set its owner and mode as in §4. The analysis gets the file from systemd instead: a missing file shows as "analysis failed" after a systemd error naming it.

### 7.2 An upload failed

```bash
journalctl -u image-roll-upload -e
cat <root>/20_outbox/<roll>/FAILED            # the reason
```

1. A failed roll stays in the outbox with a `FAILED` marker. It does not retry by itself.
2. Fix the cause (server down, bad key), then run `image-roll upload <roll> --retry`.
3. immich-go skips files Immich already has, so a retry is safe.
4. `touch <root>/20_outbox/<roll>/READY`, then `sudo systemctl start image-roll-upload.service`, asks for the same retry through the upload unit. The path unit does not see a `READY` made inside a roll folder ([promote-upload.md](promote-upload.md) §3.1). Without the start the upload timer starts the retry at its next run (§5). Check first that no upload is running: `pgrep immich-go`.
5. Leave the folder in the outbox. A folder moved to `30_done/` by hand is never recorded as uploaded: `image-roll upload <roll>` refuses it and prints the `mv` command that puts it back.
6. A folder that holds `UPLOADED` was uploaded cleanly and the catalogue does not record it yet. `image-roll upload <roll>` finishes the record without running immich-go, and so does the next run of the upload unit ([promote-upload.md](promote-upload.md) §9).

### 7.3 Back out a roll

A roll that should never have been ingested (wrong card, test files) is removed while it is under review, before it is approved.

```bash
image-roll remove-roll <roll>          # says what is lost and asks for yes. --yes skips the question
```

1. The command removes the roll from the catalogue and its cached previews. It touches no file of the roll ([promote-upload.md](promote-upload.md) §16).
2. The roll's folder stays at `<root>/00_inbox/<roll>/`, read-only, and nothing deletes it. The command prints the two ways on. Deleting the folder is the one deliberate exception to "originals are sacred": do it only when the files are still on the card or wanted nowhere.

   ```bash
   image-roll ingest <root>/00_inbox/<roll>                              # import them again, as a new roll
   chmod -R u+w <root>/00_inbox/<roll> && rm -r <root>/00_inbox/<roll>   # or discard them
   ```

3. The card can be ingested again: the files of a removed roll are new to ingest. The new roll gets the next free name of the day.
4. A roll whose inbox folder was already deleted by hand is removed the same way. Until it is, every ingest of a card that holds its files is refused ([ADR-0008](adr/0008-a-duplicate-needs-its-copy-on-disk.md)).
5. A roll that is approved or further is refused. Let it finish: keep only what is wanted in the review before the approval, or remove the photos in Immich afterwards (§7.8).

### 7.4 Rescue a shot you did not keep

A shot is not kept when it was not marked keep at the approval, whether it was passed over on purpose or forgotten. Its files stay in `_rejected/<roll>/`, at the paths they had in the roll, for 14 days after its roll is closed. The review app shows the folder and the date.

**To review all of them again,** bring the roll back. It works until the sweep has deleted a file of the roll:

```bash
sudo systemctl disable --now image-roll-sweep.timer    # only when the 14 days are nearly over
```

```bash
sudo -u image-roll sh -c 'set -a; . /etc/image-roll/image-roll.env; exec /opt/image-roll/bin/image-roll bring-back <roll>'
```

It checks the folder, says what comes back and asks. **Go on only when it printed "Brought back":**

```bash
sudo image-roll-analyse <new roll>                     # the previews; the command printed the name
sudo systemctl enable --now image-roll-sweep.timer     # when it was stopped above
```

The timer runs a missed sweep at once. When the command refused, that sweep deletes the files if their 14 days are over: solve what it named first.

The photos not kept become a new roll with nothing decided. The kept ones stay in Immich and in `library/`. If the command stops half way, run it again: no sweep deletes a file meanwhile ([promote-upload.md](promote-upload.md) §18).

**To rescue single files,** take them out by hand:

```bash
ls -R <root>/_rejected/<roll>/
mv <root>/_rejected/<roll>/<path> <somewhere outside the dataset's pipeline folders>
```

1. Move or copy the file out. Do not edit it in place and do not put anything into `_rejected/`. Leave the folder `_rejected/<roll>/` itself where it is, also when it is empty: the sweep removes it once the roll's files are recorded.
2. Nothing needs doing in the catalogue. On its day the sweep finds a moved file gone, records it as deleted, says so in its summary ("already gone from disk") and retires the roll. A copied file's original is deleted on its day.
3. Send the rescued file to Immich by hand: upload it in the Immich web app, or with `immich-go upload from-folder`. Ingesting it does nothing, because ingest knows its content as not kept and skips it ([ingest.md](ingest.md) §3.2).
4. To keep the original beside the other kept files, copy it into `library/YYYY/MM/DD/` by hand. The catalogue does not list it there, and nothing in image-roll reads or removes a file in `library/` that it does not list.
5. After the 14 days the file is gone from the dataset. A snapshot may still hold it (§2 item 4).

### 7.5 A sweep failed or left files

```bash
journalctl -u image-roll-sweep -e
sudo -u image-roll sh -c 'set -a; . /etc/image-roll/image-roll.env; /opt/image-roll/bin/image-roll sweep --dry-run'
```

1. The sweep's output names each file it left and why. It deleted every other file that was due, and it tries a left file again on every run.
2. **"Its checksum differs" or a different size.** The file under `_rejected/` is not the file that was set aside: it was edited or replaced. Look at it. Move it out of `_rejected/` to keep it or remove it by hand. The next sweep records it as gone.
3. **"A symbolic link stands in place".** The sweep deletes neither a link nor what it leads to. Look where it leads, then remove the link by hand.
4. **"could not be removed".** The service user cannot write to the file's folder. Fix the owner or the mode of `_rejected/<roll>/` and run the sweep again.
5. **"Not deleted: ... holds entries the catalogue does not list".** Something is in `_rejected/` that image-roll did not put there, or that the close reported as unlisted. The sweep never deletes it and names it on every run. Move it away or remove it by hand. The folder goes with the next sweep once it is empty. When the line says **"holds the only copies of roll ..."**, leave it there and run the `bring-back` it names (§7.4).
6. **"the clock reads ... earlier than the newest time".** Nothing was deleted. Fix the clock (§5.1 item 4) and run the sweep again. If the clock was wrong earlier and is right now, the newest event carries a time in the future: wait until that time has passed.
7. **"there is no catalogue at" or "the folder that holds set-aside files ... does not exist".** The dataset is not mounted, or the settings name another place. Nothing was changed. Mount it and run the sweep again. "**... could not be read (Stale file handle)**" is the same cause on an NFS mount whose dataset went away under it: check on the NAS that the dataset is mounted, then remount the share on the guest and run the sweep again.
8. **"Roll ...: N files are due, and the roll's folder ... does not exist".** Nothing was recorded for that roll. First check that the dataset is mounted: `findmnt <root>` and `ls <root>/library`. When it was not, mount it and run the sweep again. When it is mounted, the folder was removed by hand with its files. Put the empty folder back to say so, and the sweep records the files as gone and retires the roll:

   ```bash
   sudo -u image-roll mkdir <root>/_rejected/<roll>
   sudo systemctl start image-roll-sweep.service
   ```
9. **A roll could not be closed.** The message is the close's own ([promote-upload.md](promote-upload.md) §14.5). The sweep went on with the other rolls.

### 7.6 Ingest stops because a `library/` copy is missing

An ingest that stops with "the catalogued copy is missing from the dataset" and names a place under `library/` has found a kept file on the card whose archived copy is gone. The card may hold the only copy outside Immich.

1. Keep the card and do not format it.
2. Check that the dataset is mounted and `library/` is readable. An unmounted dataset gives the same error for every file.
3. Restore the file to the exact place the error names: from a snapshot of the dataset, or by copying the card's file there by hand.

   ```bash
   install -D -m 444 <card>/<path on the card> <root>/library/<YYYY/MM/DD/name>
   sha256sum <root>/library/<YYYY/MM/DD/name>
   ```

4. Run the ingest again. It checks the restored file's size and skips the card file as already kept.
5. Find out why the file went missing before trusting the disk: a pool error, a deletion by hand, a sync job that removes files.

### 7.7 A forgotten password

The review app's password can be set again on the server, by anyone who can run image-roll as the service user ([ADR-0016](adr/0016-the-password-lives-in-the-catalogue-once-changed.md)).

```bash
sudo -u image-roll sh -c 'set -a; . /etc/image-roll/image-roll.env; /opt/image-roll/bin/image-roll reset-password'
```

1. It asks for the new password twice and never echoes it. A new password has 15 characters or more, up to 1024, and nothing else is asked of it: a phrase of plain words is a good one. A script pipes one line in instead: `printf '%s\n' "$PASSWORD" | image-roll reset-password`.
2. The catalogue then holds the new password's hash, for the user `IMAGE_ROLL_LOGIN_USER` names. The settings file's password no longer logs in.
3. Every session ends at once, the running web app included, with no restart: each browser logs in again with the new password.
4. To go back to the settings file's password, remove the catalogue's:

   ```bash
   sudo -u image-roll sh -c 'set -a; . /etc/image-roll/image-roll.env; /opt/image-roll/bin/image-roll reset-password --forget'
   ```

   `IMAGE_ROLL_LOGIN_PASSWORD_HASH` logs in again, and every session made with the catalogue's password ends. A session made with the settings file's password before the first change holds again until it runs out: to end those too, replace `IMAGE_ROLL_SESSION_SECRET` and restart the web unit. When that password is forgotten too, make a new hash with `image-roll hash-password`, put it in the setting (§4 item 6) and restart the web unit.
5. The command changes nothing and says why when the login is not set up (§4 item 6), when there is no catalogue at the settings' path (the dataset is not mounted, or the settings name another place), and when the two passwords typed differ or the password is too short.
6. The catalogue's event log records each change as `password_changed` or `password_forgotten`, with the time and the user name. It never records the password or its hash.

### 7.8 Clear a roll out of Immich

Every upload tags each asset it adds `image-roll/<roll>` ([ADR-0018](adr/0018-every-upload-is-tagged-with-its-roll.md)). To take a roll back out of Immich, for example after a trial upload:

1. In Immich, open the tag `image-roll/<roll>` (under the parent tag `image-roll`) and check that it holds only that roll's photos and videos.
2. Select them all and delete them. Immich moves them to its trash.
3. Empty the trash. Until then the files still take space, and an upload of them again reports "server has duplicate", exits 0 and leaves them in the trash.
4. Delete the tag `image-roll/<roll>` once it is empty.

Only what the upload added carries the tag. An asset Immich held before the upload has no tag and stays. Nothing in image-roll changes: the roll stays closed, its keepers stay in `library/YYYY/MM/DD/`, and the files not kept stay in `_rejected/<roll>/` until the sweep. To send the keepers to Immich again, empty the trash first, then upload them by hand from `library/` with `immich-go upload from-folder` and the flags in [promote-upload.md](promote-upload.md) §6.

### 7.9 The Edit view keeps waiting, or says the server has not started

The app asks for a RAW file with a small file in `render-queue/` beside the catalogue, and `image-roll-render-queue.path` starts the service that prepares it ([render.md](render.md) §10).

```bash
systemctl status image-roll-render-queue.path image-roll-render-queue.service
journalctl -u image-roll-render-queue -e
sudo ls -l /var/lib/image-roll/render-queue/          # beside the catalogue
```

1. **The path unit is not `active`.** Run `sudo systemctl enable --now image-roll-render-queue.path`. It starts on the requests that are there.
2. **The path unit is `failed`, with "Trigger limit hit".** It started the service 200 times in 2 seconds. That happens when each start ends before the command runs, for example with `RequiresMountsFor` in the service in place of `WantsMountsFor`. Another cause is a file ending in `.wake` in `render-queue/` that the installed release does not know, for example after going back to an older one. This release sets such a file aside and says so in the journal, and older ones do not: delete it. Compare the installed service with `deploy/systemd/`, then run `sudo systemctl reset-failed image-roll-render-queue.path` and `sudo systemctl start image-roll-render-queue.path`.
3. **It is active, there are `.request` files, and the service does not run.** Compare `PathExistsGlob` in the installed path unit with the folder of the catalogue (§5).
4. **The service runs and says "Waiting".** The journal names what has the turn. "An ingest" holds up only the kept photos. For an analysis or a render started by hand, §6.1 item 5 shows which. When neither runs, a darktable was left behind: `pgrep -l darktable-cli`, then `sudo kill <its number>`.
5. **The service starts again every 30 seconds.** The journal has the error:
   - "the cache folder … is missing": the photos dataset is not mounted. Each start asks for the mount again, and the queue goes on by itself once `mountpoint <root>` says yes;
   - "looks like a request for a RAW file and is none": delete what it names;
   - anything else: most often the settings file, or a folder the user `image-roll` cannot write to.
6. **One photo hangs.** darktable is stopped after 10 minutes. To end it sooner, run `sudo systemctl restart image-roll-render-queue.service`. It starts on the same photo again, three times at most.
7. **An analysis stopped after a wait of 15 minutes.** Stop the queue as in item 8, run `sudo image-roll-analyse --pending`, and start the path unit again: `sudo systemctl start image-roll-render-queue.path`.
8. **To stop or empty the queue,** stop the path unit first, because it starts the service again while a request is there: `sudo systemctl stop image-roll-render-queue.path image-roll-render-queue.service`. To empty it, then delete the `.request` files. Start the path unit again afterwards. Nothing is lost: each photo is asked for again when someone opens it in Edit. The kept photos have no `.request` files: turn them off as in §5.2.
9. **A kept photo is not ready although the service has been through.** `sudo journalctl -u image-roll-render-queue | grep "ahead of time"` has the reason.
   - "It is not tried again": the photo failed, and a `.ahead` file in `render-queue/` keeps that. Open the photo in Edit to try once more. After a fault of the server, such as a memory limit that was too low, delete the `.ahead` files, and the next run tries those photos again.
   - "This work goes on later": a disk is too full, a program is missing or the dataset failed. The next run of `image-roll-upload.timer` that finds room starts it again. A full disk and a missing program are told once, and `ahead.paused` in `render-queue/` keeps that. Delete it to have it told again.

### 7.10 A finished photo is missing in Immich

An edited keeper gets one more photo in Immich, on top of the stack with its originals ([promote-upload.md](promote-upload.md) §17).

```bash
sudo -u image-roll sh -c 'set -a; . /etc/image-roll/image-roll.env; /opt/image-roll/bin/image-roll finish'
journalctl -u image-roll-render-queue -u image-roll-upload -e
```

1. **It waits.** Nothing is made or sent before the roll is closed, nor from midnight to 09:00. An analysis and the photos opened in Edit go first.
2. **It failed.** The command gives the reason and what to do. Then run `image-roll finish <roll> --retry`, or press "Try again" in the app. Most kinds are tried again by themselves.
3. **It waits, outside those hours, and no service runs.** The command and the app say "The server has not started on the finished photos" after two minutes. Look for `finished.wake` in `render-queue/`. When it is there, the path unit is not installed or lacks its second line (§5). When it is not, the next run of `image-roll-upload.timer` writes it.
4. **A preset's LUT is damaged or gone.** Run the preset check ([presets.md](presets.md) §7): `sudo image-roll-check-presets`. Then `image-roll finish <roll> --retry --with-new-recipe`.
5. **The approval stops with "the server's disk did not give …".** Nothing was approved. Look at the disk or the mount of the dataset, then approve the roll again.
6. **Immich was away, or refused the key.** The first run of the upload that finds it again sends every photo, within 15 minutes. Nothing has to be done.
7. **The originals are not in Immich's timeline either.** The finished photo is in Immich's trash, and the timeline shows only the cover of a stack. Restore it there. To be rid of it, take the stack apart first, then delete it.

## 8. Checks on real hardware

The first run was on 2026-12-13, on a Proxmox VM guest (Debian 13) with the card reader passed through, the dataset on a NAS over NFS 4.2, the catalogue on the guest's disk and a test Immich 3.4.2. A second run the same evening took a full card through review, upload, archive and close. The Result column says what they showed. A check that has not run says why.

| Check | How | Settles | Result |
| --- | --- | --- | --- |
| The udev rule fires for the card reader | insert a card and watch `udevadm monitor --property` | whether the match (`ID_BUS`, `ID_FS_TYPE`) fits the reader | Passed: `add` for the partition with `ID_BUS=usb`, `ID_FS_TYPE=exfat`, and the ingest unit started |
| Hotplug in an LXC | pass the reader to a container and insert a card | whether a VM is required | Not run: a VM was chosen |
| Real camera files | ingest a short X100VI roll (RAF+JPG, a video) and a few iPhone files (HEIC, a Live Photo), then compare the catalogue with the card | the metadata mapping and shot grouping on real files | Passed: pairs, videos, Live Photos, HEIC, capture times and orientation. A full card (1844 files, 117 GB) became one roll of 936 shots in 37 minutes from insert to "the card can be removed". A card's files beside `DCIM` are left out ([ingest.md](ingest.md) §2.1) |
| RAF+HIF pairs in immich-go | `immich-go upload from-folder --dry-run` on a RAF+HIF pair | whether the pair stacks with the rendered file as cover | Not run: no HIF file yet. RAF+JPG pairs stacked with the JPG as cover |
| immich-go against Immich v4 | upload a test roll to a v4 test instance | whether an Immich upgrade is safe | Not run. Immich v4 is stable since v4.0.0 (2026-12-18), so this test now decides the upgrade. Read in the v4.0.1 API spec on 2026-12-23: the upload, stack, tag and checksum-check calls keep their methods and paths. `PUT /assets` and `PUT /assets/{id}`, which immich-go 0.32.0 has code for, became `PATCH`. Its source calls the second after an upload only for metadata from an export or a file name. On 3.4.2 upload, stacks and checksums passed. A file immich-go skips is now recorded as not in Immich ([ADR-0014](adr/0014-a-file-immich-go-leaves-out-is-not-in-immich.md)) |
| The path unit with two rolls, one failing | approve two rolls with the server unreachable for one | that a failure does not loop the unit | Failed on the first run: approving a roll writes `READY` inside a folder already in the outbox, and the unit did not see it, so the upload did not start ([#43](https://github.com/johnmathews/image-roll/issues/43)). The first fix changed the outbox folder's times after `READY`: probe path units on the guest (systemd 257, NFS and local disk) never fired on that, and fired within 1 s on a file made and removed in the folder. Fixed again in code: promote now makes and removes a `.nudge-` dot file in `20_outbox/` after `READY`, and `image-roll-upload.timer` starts the upload every 15 minutes as a fallback. A Linux test reproduces the unit's watch with inotify, using the mask v252 and v257 share. Passed on 2026-12-13, with the fix installed in a separate environment on the guest and copies of the shipped upload units pointed at a scratch root on the same NFS mount: approving started the upload within 0.1 s of promote's last step, twice; with the Immich server unreachable the roll was marked `FAILED` and the unit started once in 60 s; `touch …/READY` then `systemctl start` uploaded it. On 2026-12-14 the installed units saw a real approval: the upload unit started about 1 s after `READY` (`roll_promoted` 22:35:49.1Z, `upload_started` 22:35:50.2Z) |
| The card script under systemd | insert a card and read `journalctl -u 'image-roll-ingest@*'` and `findmnt /run/image-roll/card-<name>` during the analysis | that `runuser` drops to the service user, that the settings reach image-roll, and that the card is unmounted before the analysis starts | Passed: the card mounts read-only, `runuser` runs the ingest as the service user with the settings, the card is unmounted before the analysis starts, and stopping the unit unmounts the card and makes no roll. Each run then logged a stray `umount` line; the unit of §3.1 item 27 leaves it out, and has not run on the guest ([#37](https://github.com/johnmathews/image-roll/issues/37)) |
| Analysis with no network | run `image-roll-analyse`'s block (`IPAddressDeny=any`, resolver hidden) as the service user under `tcpdump`: read a dataset file, connect out, connect to localhost, look up a name; then ingest and analyse a 150-shot copy of a real roll under it | that the block stops every connection and lookup and leaves the dataset readable | Passed on 2026-12-17: the dataset file hashed as root read it, every connection timed out, the lookup failed and the capture saw no DNS query. With the block alone, a lookup still left through systemd-resolved, and with its socket hidden, a lookup over D-Bus still resolved, hence both are hidden. The copy ingested in 29 s and analysed in 258 s. Stopping the helper stopped its unit |
| A render under its limits | install darktable (§3.2), then `sudo image-roll-render <roll> <one shot>`. Look at the TIFF beside the camera's JPG, and at the app meanwhile | that the recipe fits in 2200 MB on this CPU, that darktable reads and writes the dataset with no network, and that the app stays quick | Passed on 2026-12-23 for three X100VI samples in a separate folder on local disk: 30 to 32 s each, 182 health checks with none failed, nothing left after a stop, and a clear message at a limit of 1300 MB. A unit with no network read a RAW file from the dataset and wrote 50 MB to the cache there ([render.md](render.md) §9). Passed the same day, installed, on two photos of a real roll with the cache on the dataset: 31 and 32 s, originals unchanged. Not run: a render beside a card ingest |
| The render queue under systemd | install its units (§5), open a photo with a RAW file in Edit, then insert a card meanwhile | that the path unit starts the service within seconds, that the render and the reduced picture fit in 2200 MB, and that the analysis waits for the photo | 2026-12-26: the service started at once and ended by itself. 40 to 50 s a photo, 96 s for the first; 2.1 GB at the peak, the file cache included. Each RAW file lay on its JPG within 0.1%. No card was inserted meanwhile |
| Kept photos ahead of time | keep a shot with a RAW file, do not open it in Edit, and read `journalctl -u image-roll-render-queue` | that the service prepares it by itself | 2026-12-26: after an install, the RAW of the one kept photo of a real roll was ready in 41 s, peak 1.9 GB. A roll with many keeps has not run |
| Finished photos | approve a roll with edited keepers against a **test** Immich, upload, run the render queue, upload again | that each edited keeper gets one finished photo on top of its stack | 2026-12-26, a trial in a separate folder with a test Immich, not through the installed units: 5 shots, 3 edits, made in 85, 99 and 2 s with a 1.8 GB peak, one stack each with the finished photo on top, and a second run added nothing. A finished photo has not met the real Immich |
| A preset check under its limits | copy a round of exports, then `sudo image-roll-check-presets` (§6.2), and use the app meanwhile | that the fit and the comparison fit in 2200 MB after the renders, how long it takes, and that the app stays quick | Passed on 2026-12-24 with made-up exports of 15 real RAW copies and 3 made-up presets, in a separate folder on local disk: 483 s with 3 of the 15 photos rendered in it and the others done before. The check took 1.66 GB of its own and reached 2306 MB with the file cache, which is the limit, and nothing was killed. 471 health checks, none failed. **Passed on 2026-12-25 with real exports on the dataset:** 15 photos, 5 presets and no preset in 2116 s, a peak of 2.1 GB with the file cache, nothing killed, and 421 health checks, none failed, the slowest in 0.06 s. All 90 pairs of scores equal those of a Mac. **With each photo's own change (§3.1 item 17), the same day:** 1401 s with the renders there, 2.1 GB again, 280 health checks, none failed, and again all 90 pairs equal. **On 2026-12-28 with nine more folders:** 26 minutes with the renders there, and the 15 pairs of the one preset that was compared equal those of a Mac |
| The settings file's owner and mode | `sudo -u image-roll test -w /etc/image-roll/image-roll.env` must fail and `test -r` must pass | that the service user reads the file and cannot change it | Passed |
| Write speed to the dataset | `dd if=/dev/urandom of=<root>/speed bs=1M count=1024 conv=fsync`, then delete the file | that the dataset takes a card in reasonable time: aim for 60 MB/s or more | Passed after a fix on the NAS: 167 MB/s for 4 GiB. The first run measured 2 to 8 MB/s: the NAS's sync-write log devices were slow. The dataset now needs `logbias=throughput`, which the homelab's NAS configuration keeps. Run this check before the first card and after any change to the NAS |
| A real roll to Immich and the library | approve a few shots of a real card's roll, start the upload, then compare each `library/` file with Immich by SHA-1 | that the whole path holds on real files | Passed: 10 kept RAW+JPG shots, all 20 files byte-identical in Immich and each pair stacked with the JPG as cover; the files are in `library/YYYY/MM/DD`, the inbox copies were removed after the read-back, and 1824 files not kept are in `_rejected/<roll>/`. On 2026-12-14 the same card went to the real Immich 3.4.2 with each upload tagged by roll: 10 kept RAW+JPG shots, approve to close in 1 min 39 s, all 20 files matched by SHA-1 and tagged, each pair stacked with the JPG as cover. No video was kept, so video upload is still untried on real files. The approval froze the review app for about 20 s ([#56](https://github.com/johnmathews/image-roll/issues/56)). That run was a test: Immich was cleared by tag, the card checked read-only against the catalogue's SHA-256, the roll removed and its dataset copies deleted, and the card ingested again. On 2026-12-15 the first real cull, 16 kept RAW+JPG shots of 936, went from approval to closed in 2 min 12 s: promote 0.9 s with all 1844 stage changes in 61 ms, the review app answering in under 10 ms during the upload, upload 80 s; all 32 files matched by SHA-1 and tagged, 16 stacks with the JPG as cover, 1812 files set aside |
| A video to the real Immich | keep a video in a real card's roll, approve it, then compare its `library/` file with Immich by SHA-1 and look at it in Immich | that a camera's video reaches Immich whole and plays | Not run: the real roll of 2026-12-15 kept no video. A MOV went to the test instance on 2026-12-13 and matched by SHA-1 |
| The sweep timer | enable the timer, finish a test roll with shots not kept, run `image-roll sweep --dry-run` each day and read the journal on day 14 | that the timer fires, that the service user can delete under `_rejected/`, that the sweep waits for the dataset and the clock after a boot, and that a snapshot still holds a deleted file | Timer enabled; the first real day 14 is 2026-12-29, for the 1812 files the first real cull set aside on 2026-12-15 |
| The host-name list behind the proxy | open the app through the proxy, then approve a test roll | that the name is listed and that the proxy passes the `Host` header on | Passed: the app answers the proxy's name and refuses others, and the card's roll was reviewed and approved through the proxy |
