# The server upgrades itself

**Status:** draft. **Last updated:** 2026-12-26. **Last verified:** 2026-12-26, in a Debian 13 container with real systemd, the real units and a registry of its own (§6). The first upgrade on the homelab guest was the same day. **Supersedes:** none. **Covers:** `deploy/bin/image-roll-upgrade`, `deploy/systemd/image-roll-upgrade.*`, `scripts/release_json.py`.

> Purpose
>
> How a merge reaches the server without anyone's hands, when it waits, what to do when it asks for
> a person, and how to pause it. Written for the operator. The reasons are in [ADR-0050](adr/0050-the-server-upgrades-itself.md).

## 1. From a merge to the server

1. A merge to `main` runs CI. When every job has passed, `image.yml` publishes the version (§2).
2. `image-roll-upgrade.timer` looks for one every 15 minutes, from 09:07 to 22:52. Nothing runs in the quiet hours.
3. The script waits while something of image-roll is running, a command that a person started by hand too. It also waits for a change that the app is still making, and for ten minutes after the last one. It leaves an app alone that someone has stopped, and upgrades one that has crashed. It also waits while the photos dataset is away.
4. It installs the version in a folder of its own under `/opt/image-roll-releases/`, sharing no file with any other install, tries it there, and checks the model files. The app runs all this time.
5. It stops the units, backs up the catalogue to `<root>/10_cull/backup/auto-before-<version>.db`, points `/opt/image-roll` at the new folder, runs `image-roll init` and starts the app. In the rehearsal the app was away for under 5 seconds.
6. When the app has answered three times and lacks nothing, the other units start again and a message lists what changed.

A card that is inserted during step 5 waits, and is then copied by the new version. A command started by hand during those seconds does not: only `image-roll-analyse`, `image-roll-render` and `image-roll-check-presets` wait.

## 2. What CI publishes

`ghcr.io/johnmathews/image-roll:install` is an image of about 1 MB that nobody runs. It holds the folder `/release`:

| File | What it is |
| --- | --- |
| `image_roll-*.whl` | the package, with the built review app in it |
| `requirements.txt` | the versions of `uv.lock`, each with its checksums. A file with any other line in it is refused |
| `deploy/` | a copy of this repository's `deploy/` |
| `release.json` | the version's number, its commit and the last merges |

The number counts the merges on `main`. The workflow never moves the tag to a lower one, and the server never installs a lower one. A version whose files are the same as the ones in use, such as a change to the docs, is not installed.

## 3. Set it up

Needs Docker (only to fetch), a package on ghcr.io that is public or a `docker login` for root, `uv`, `sqlite3`, systemd 254 or later, and image-roll installed as the [runbook](runbook.md) says.

1. Fetch the files. The first run always asks for a person, and names the files with 8 characters:

   ```bash
   sudo install -o root -g root -m 755 deploy/bin/image-roll-upgrade /usr/local/sbin/
   sudo image-roll-upgrade
   ```

2. Install every file it fetched, as §4 item 2 does.
3. For messages, put a Pushover application's token and the user key in `/etc/image-roll/upgrade.env`, owned by root with mode 600. Without the file they go to the journal alone.

   ```bash
   PUSHOVER_TOKEN=…
   PUSHOVER_USER=…
   ```

4. Do the first upgrade, and then start the timer:

   ```bash
   sudo image-roll-upgrade --deploy-files-done <the 8 characters>
   sudo systemctl enable --now image-roll-upgrade.timer
   ```

The install made by hand moves to `/opt/image-roll-releases/by-hand`, and is the way back until the next upgrade.

## 4. When it asks for a person

"Image roll needs you for its next version" means that nothing was changed and the app runs. There are two reasons.

**It changes files that only a person installs.** Everything root runs is in `deploy/`.

1. See what changed since the version in use:

   ```bash
   sudo diff -r /opt/image-roll/release/deploy /var/lib/image-roll-upgrade/deploy-<the 8 characters>
   ```

2. Do the new lines of `by-hand.md`, if any. Then install the files, with no card in the reader:

   ```bash
   sudo sh -c 'cd /var/lib/image-roll-upgrade/deploy-<the 8 characters> &&
     install -o root -g root -m 755 bin/* /usr/local/sbin/ &&
     install -o root -g root -m 644 systemd/* /etc/systemd/system/ &&
     install -o root -g root -m 644 udev/* /etc/udev/rules.d/ &&
     systemctl daemon-reload && udevadm control --reload'
   ```

   On a server with other paths than the files name, make the edits of [runbook](runbook.md) §5 again. Enable a unit that is new.
3. Go on: `sudo image-roll-upgrade --deploy-files-done <the 8 characters>`. If the files changed again in the meantime, it says so and asks for the new ones. The folder that a message named keeps its files until an upgrade has ended.

**Model files are missing.** The message has the command that fetches them. The next run goes on by itself.

## 5. When something goes wrong

| Message | What it means | What to do |
| --- | --- | --- |
| "went back to its last version" | the new one did not start, migrate or answer. The one before runs and has opened the catalogue. If the catalogue had changed, its backup is back, and the message names a copy of what it replaced | fix it in a merge: a newer version is tried by itself. To try the same one again: `sudo image-roll-upgrade --retry` |
| "has not been able to upgrade for a day" | the last reason is in the message: a run that does not end, no network, a full disk | clear the reason |
| "is down" (urgent) | the way back failed too. The next run tries it again | `journalctl -u image-roll-upgrade -e`, then the steps below |
| "is down for now" (urgent) | an upgrade was cut off, and a card or a run is in the way of ending it | wait for that run, or do the steps below |
| "an upgrade cannot end" (urgent) | an upgrade was cut off after it changed the catalogue, and the new version does not work. Nothing was put back, because people may have worked in it since | the journal, then a merge that fixes it: a newer version is installed over it. Or the steps below |
| "upgrades do not run" (urgent) | the script cannot write its notes, mostly because the disk is full. The app is not touched | clear the reason |

To go back by hand, with no card in the reader:

```bash
# on its own, and first: a run that is stopped goes back, and starts the other units as it does
sudo systemctl stop image-roll-upgrade.timer image-roll-upgrade.service
sudo systemctl stop image-roll-upload.path image-roll-upload.timer image-roll-sweep.timer image-roll-render-queue.path image-roll-web.service image-roll-render-queue.service 'image-roll-upgrade-do-*'
# wait until this lists nothing but the firewall, if there is one: an upload, a sweep or a card may be at work
systemctl list-units --type=service --state=active,activating 'image-roll-*'
pgrep -u image-roll -a                                         # and this lists nothing
ls /opt/image-roll-releases/                                   # the version in use and the one before
sudo ln -sfn /opt/image-roll-releases/<the one before> /opt/image-roll
# only if the new version changed the catalogue's schema. First a copy of what is there now:
sudo -u image-roll sqlite3 <catalogue.db> ".backup '<root>/10_cull/backup/before-going-back.db'"
sudo -u image-roll sqlite3 <catalogue.db> ".restore '<root>/10_cull/backup/auto-before-<version>.db'"
sudo rm -f /var/lib/image-roll-upgrade/switch.json
sudo systemctl start image-roll-web.service image-roll-upload.path image-roll-upload.timer image-roll-sweep.timer image-roll-render-queue.path
```

Leave the upgrade timer off until a newer version is out, or it installs the same one again. A restored catalogue is older than the dataset: read [runbook](runbook.md) §2 item 6 first.

- **A run that is killed half-way** leaves the uploads and the sweep stopped until the next run. systemd starts the app at once, on the version that `/opt/image-roll` leads to. The next run finishes the upgrade, or goes back when the catalogue has not changed. People may have worked in the app by then, so a catalogue that did change is never put back.
- **A message that cannot be sent** is sent by a later run. The journal has every message.
- **To pause:** `sudo systemctl disable --now image-roll-upgrade.timer`. A run by hand still works.
- **To see what it did:** `journalctl -u image-roll-upgrade`.

## 6. What was tried, and what was not

In the container of the stamp, on 2026-12-26, with versions made for it:

1. The first run on an install made by hand, missing model files, and a good version. A start-up file in the package ran as the service user only.
2. A version that migrates and does not start, and one whose migration stops half-way: both went back, with the catalogue's old schema and tables. With the backup folder away the way back failed, `--retry` failed too, and the first run with the folder there put all of it right.
3. Waiting for a card that holds the lock, a command started by hand, and a request that the app had not answered.
4. A run that systemd stopped during the migration, and a run by hand whose terminal was closed then: both went back, and the migration did not go on.
5. A run killed with `SIGKILL` during the migration: systemd started the app again. Then work was done in it, and the version stopped working. The next run kept that work, and finished the upgrade once the version worked. In a second trial a newer version repaired it.
6. An image whose folder is a link, one that is a file and one with a link in it: nothing was written outside.
7. A full disk under the script's notes: one message, and the app ran on.
8. A change in `deploy/`, which waited, and an app that a person had stopped, which stayed stopped.
9. The photos dataset away, which waited, and the two stop commands of §5 in the middle of an upgrade: everything stayed stopped.
10. A list of packages with an option in it that makes `uv` build one from its source: refused.
11. A package in root's own `uv` store that belongs to the service user: every file of the new version still belonged to root.

On the homelab guest, on 2026-12-26, the first upgrade (version 72) took 19 seconds, and the app did not answer for 3 of them. The catalogue and the photos were the same before and after, the message for a person came, and the timer runs.

Not tried: a real card during an upgrade, and going back on the guest.
