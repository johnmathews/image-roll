# The server upgrades itself

**Status:** draft. **Last updated:** 2026-12-26. **Last verified:** 2026-12-26, in a Debian 13 container with real systemd, the real units and a registry of its own (§6). It has not run on the homelab guest. **Supersedes:** none. **Covers:** `deploy/bin/image-roll-upgrade`, `deploy/systemd/image-roll-upgrade.*`, `scripts/release_json.py`.

> Purpose
>
> How a merge reaches the server without anyone's hands, when it waits, what to do when it asks for
> a person, and how to pause it. Written for the operator. The reasons are in [ADR-0050](adr/0050-the-server-upgrades-itself.md).

## 1. From a merge to the server

1. A merge to `main` runs CI. When every job has passed, `image.yml` publishes the version (§2).
2. `image-roll-upgrade.timer` looks for one every 15 minutes, from 09:07 to 22:52. Nothing runs in the quiet hours.
3. The script waits while something is running, and for ten minutes after a change in the app.
4. It installs the version in a folder of its own under `/opt/image-roll-releases/`, tries it there, and checks the model files. The app runs all this time.
5. It stops the units, backs up the catalogue to `<root>/10_cull/backup/auto-before-<version>.db`, points `/opt/image-roll` at the new folder, runs `image-roll init` and starts the app. In the rehearsal the app was away for under 5 seconds.
6. When the app has answered three times and lacks nothing, the other units start again and a message lists what changed.

A card that is inserted during step 5 waits, and is then copied by the new version.

## 2. What CI publishes

`ghcr.io/johnmathews/image-roll:install` is an image of about 1 MB that nobody runs. It holds the folder `/release`:

| File | What it is |
| --- | --- |
| `image_roll-*.whl` | the package, with the built review app in it |
| `requirements.txt` | the versions of `uv.lock`, each with its checksums |
| `deploy/` | a copy of this repository's `deploy/` |
| `release.json` | the version's number, its commit and the last merges |

The number counts the merges on `main`. The server only goes up, so an old workflow run that is started again changes nothing. A version whose files are the same as the ones in use, such as a change to the docs, is not installed.

## 3. Set it up

Needs Docker (only to fetch), `uv`, `sqlite3`, systemd 254 or later, and image-roll installed as the [runbook](runbook.md) says.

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
   sudo diff -r /opt/image-roll/release/deploy /var/lib/image-roll-upgrade/newest/deploy
   ```

2. Do the new lines of `by-hand.md`, if any. Then install the files, with no card in the reader:

   ```bash
   sudo sh -c 'cd /var/lib/image-roll-upgrade/newest/deploy &&
     install -o root -g root -m 755 bin/* /usr/local/sbin/ &&
     install -o root -g root -m 644 systemd/* /etc/systemd/system/ &&
     install -o root -g root -m 644 udev/* /etc/udev/rules.d/ &&
     systemctl daemon-reload && udevadm control --reload'
   ```

   On a server with other paths than the files name, make the edits of [runbook](runbook.md) §5 again. Enable a unit that is new.
3. Go on: `sudo image-roll-upgrade --deploy-files-done <the 8 characters>`. If the files changed again in the meantime, it says so and asks for the new ones.

**Model files are missing.** The message has the command that fetches them. The next run goes on by itself.

## 5. When something goes wrong

| Message | What it means | What to do |
| --- | --- | --- |
| "went back to its last version" | the new one did not start, migrate or answer. The one before runs, with everything in it | fix it in a merge: a newer version is tried by itself. To try the same one again: `sudo image-roll-upgrade --retry` |
| "has not been able to upgrade for a day" | the last reason is in the message: a run that does not end, no network, a full disk | clear the reason |
| "is down" (urgent) | the way back failed too. The next run tries it again | `journalctl -u image-roll-upgrade -e`, then the steps below |

To go back by hand:

```bash
sudo systemctl stop image-roll-upgrade.timer image-roll-web.service image-roll-upload.path image-roll-upload.timer image-roll-sweep.timer image-roll-render-queue.path image-roll-render-queue.service
ls /opt/image-roll-releases/                                   # the version in use and the one before
sudo ln -sfn /opt/image-roll-releases/<the one before> /opt/image-roll
# only if the new version changed the catalogue's schema:
sudo -u image-roll sqlite3 <catalogue.db> ".restore '<root>/10_cull/backup/auto-before-<version>.db'"
sudo rm -f /var/lib/image-roll-upgrade/switch.json
sudo systemctl start image-roll-web.service image-roll-upload.path image-roll-upload.timer image-roll-sweep.timer image-roll-render-queue.path
```

Leave the upgrade timer off until a newer version is out, or it installs the same one again. A restored catalogue is older than the dataset: read [runbook](runbook.md) §2 item 6 first.

- **A run that is killed half-way** leaves the app stopped until the next run, which finishes the upgrade or undoes it. After a power cut systemd starts the app at once.
- **To pause:** `sudo systemctl disable --now image-roll-upgrade.timer`. A run by hand still works.
- **To see what it did:** `journalctl -u image-roll-upgrade`.

## 6. What was tried, and what was not

In the container of the stamp, on 2026-12-26, with versions made for it:

1. The first run on an install made by hand, missing model files, and a good version.
2. A version that does not start, and one whose migration stops half-way: both went back, and the catalogue had its old schema and tables.
3. A card script that holds the lock, and one that waits for it.
4. A run killed with `SIGKILL` during the migration, which the next run finished, and one that systemd stopped, which went back.
5. A change in `deploy/`, which waited.

Not tried: the guest itself, a real card during an upgrade, Pushover, and the publishing workflow, which runs only on `main`.
