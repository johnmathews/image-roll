# Runbook

**Status:** draft. **Last updated:** 2026-12-12. **Last verified:** not yet. No step here has been run on the homelab. **Supersedes:** none. **Covers:** `deploy/`.

> Purpose
>
> How to install image-roll on the homelab and how to handle a failed ingest or upload. Written
> for the operator. Every step is a command. §8 lists what has not been tested on real hardware.

## 1. Where it runs

1. Run image-roll in a **VM**, with the card reader passed through. A container (LXC) does not receive udev hotplug events, so inserting a card would start nothing. This is from general knowledge of LXC and is not yet tested here (§8).
2. Run the web app, promote and the upload unit on the **same host**. The upload unit watches the outbox with inotify, which does not see changes another machine makes over NFS.
3. Keep the catalogue database on **local disk** if the dataset reaches the VM over NFS or SMB. SQLite is not safe on a network filesystem. Set `IMAGE_ROLL_CATALOGUE_DB` (§4).
4. Run the **latest stable** Immich and immich-go ([ADR-0012](adr/0012-follow-the-latest-stable.md)). On 2026-12-12 those are Immich v3.4.2 and immich-go v0.32.0. Move to a new major version of Immich only after a test upload passes on a test instance (§8). immich-go 0.32.0 predates Immich v4 and has not been tested against it.

## 2. The dataset on TrueNAS

1. Create one dataset for the pipeline, for example `<pool>/photos`, and share it to the VM.
2. Add a periodic snapshot task on the dataset: hourly kept for a day, daily kept for a month.
3. Add a Cloud Sync task to an offsite bucket (for example Backblaze B2) for `00_inbox` and `30_done`. A NAS on its own is no backup.
4. Mount the dataset in the VM at the path `IMAGE_ROLL_PHOTOS_ROOT` names, for example `/mnt/photos`.
5. Back up the catalogue every day when it is on the VM's local disk (§1). There it is outside the dataset's snapshots and the offsite copy, and it holds every decision and checksum. Copy it onto the dataset, where both cover it:

   ```bash
   sudo apt install sqlite3
   sudo -u image-roll install -d <root>/10_cull/backup
   sudo -u image-roll sqlite3 <catalogue.db> ".backup '<root>/10_cull/backup/catalogue.db'"
   sudo -u image-roll sqlite3 <root>/10_cull/backup/catalogue.db "PRAGMA integrity_check"    # expect: ok
   ```

   `<catalogue.db>` is the value of `IMAGE_ROLL_CATALOGUE_DB` in the settings file (§4). `.backup` is safe while the app runs. Put the third line in the service user's crontab (`sudo crontab -u image-roll -e`) to run it daily. To restore, stop the web app and the upload unit, copy the backup over `<catalogue.db>` and start them again.

image-roll creates the folders inside the dataset (§4). `00_inbox/<roll>/` is read-only once a roll is complete.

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

## 4. Configure

```bash
sudo install -d -o root -g root -m 755 /etc/image-roll
sudo install -o root -g image-roll -m 640 deploy/image-roll.env.example /etc/image-roll/image-roll.env
sudoedit /etc/image-roll/image-roll.env      # set the root, the Immich server, the API key, the host names and the login (item 6)

# Create the dataset folders and the catalogue
sudo -u image-roll sh -c 'set -a; . /etc/image-roll/image-roll.env; /opt/image-roll/bin/image-roll init'
sudo -u image-roll sh -c 'set -a; . /etc/image-roll/image-roll.env; /opt/image-roll/bin/image-roll paths'
```

1. The Immich API key needs permission to upload assets and create stacks.
2. **Root owns the settings file and the service user only reads it**, through the group `image-roll` (mode 640). The same holds for the folder `/etc/image-roll`, for `/usr/local/sbin/image-roll-ingest-card` and for `/opt/image-roll`. The service user reads card files nobody has checked and serves the web app. The card ingest runs as root, so a file that user could change must never decide what root runs.
3. The card ingest unit loads no environment file. Its script takes the user (`image-roll`), the binary (`/opt/image-roll/bin/image-roll`) and `PATH` from its own first lines. For another install path, edit those lines in the installed script.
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
9. **To change the password,** make a new hash, replace the setting and restart the web unit. Every session ends. To end every session without changing the password, replace `IMAGE_ROLL_SESSION_SECRET` and restart. Log out clears the cookie in one browser only.
10. Leave `IMAGE_ROLL_DEBUG` unset. It serves the API's own docs page, which loads a script from a public CDN.

## 5. Install the units

```bash
sudo install -o root -g root -m 755 deploy/bin/image-roll-ingest-card /usr/local/sbin/
sudo install -m 644 deploy/systemd/image-roll-ingest@.service /etc/systemd/system/
sudo install -m 644 deploy/systemd/image-roll-upload.service /etc/systemd/system/
sudo install -m 644 deploy/systemd/image-roll-upload.path /etc/systemd/system/
sudo install -m 644 deploy/systemd/image-roll-web.service /etc/systemd/system/
sudo install -m 644 deploy/udev/99-image-roll.rules /etc/udev/rules.d/

# Point the path unit at the real outbox, then check the units
sudoedit /etc/systemd/system/image-roll-upload.path       # PathExistsGlob=<root>/20_outbox/*/READY
sudo systemd-analyze verify /etc/systemd/system/image-roll-*.service /etc/systemd/system/image-roll-upload.path

sudo systemctl daemon-reload
sudo udevadm control --reload
sudo systemctl enable --now image-roll-upload.path image-roll-web.service
```

The web app listens on `127.0.0.1:8420` and has its own login (§4). Put Traefik or Tailscale in front of it for HTTPS, and name the proxy's host in `IMAGE_ROLL_ALLOWED_HOSTS` (§4). The proxy must pass the browser's `Host` header on. When every change in the app answers `403 cross_site_request`, the proxy replaces that header.

The path unit starts one upload run when any roll in the outbox has a `READY` file. The upload renames `READY` before it starts immich-go, so a failed upload cannot start the unit again in a loop.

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
4. Exit code 78 with "cannot read the settings file" means the service user cannot read `/etc/image-roll/image-roll.env`. Set its owner and mode as in §4.

### 7.2 An upload failed

```bash
journalctl -u image-roll-upload -e
cat <root>/20_outbox/<roll>/FAILED            # the reason
```

1. A failed roll stays in the outbox with a `FAILED` marker. It does not retry by itself.
2. Fix the cause (server down, bad key), then run `image-roll upload <roll> --retry`.
3. immich-go skips files Immich already has, so a retry is safe.
4. `touch <root>/20_outbox/<roll>/READY` asks for the same retry through the path unit. Check first that no upload is running: `pgrep immich-go`.
5. Leave the folder in the outbox. A folder moved to `30_done/` by hand is never recorded as uploaded: `image-roll upload <roll>` refuses it and prints the `mv` command that puts it back.
6. A folder that holds `UPLOADED` was uploaded cleanly and the catalogue does not record it yet. `image-roll upload <roll>` finishes the record without running immich-go, and so does the next run of the upload unit ([promote-upload.md](promote-upload.md) §9).

### 7.3 Back out a roll

A roll that should never have been ingested (wrong card, test files) can be removed before upload.

1. Remove its outbox copy if it was promoted: `rm -r <root>/20_outbox/<roll>`.
2. Its inbox folder is read-only. Deleting it is the one deliberate exception to "originals are sacred": do it only when the files are still on the card or wanted nowhere. `chmod -R u+w <root>/00_inbox/<roll> && rm -r <root>/00_inbox/<roll>`.
3. There is no command yet to remove a roll's catalogue rows. Until there is, the roll stays in the catalogue with no files on disk. Every ingest then names it in a warning and in its notification. A card that holds any of that roll's files is refused whole, with a non-zero exit, because the catalogue lists copies the dataset no longer has ([ADR-0008](adr/0008-a-duplicate-needs-its-copy-on-disk.md)). Tell the developer before doing this on real photos.

## 8. Not yet tested on real hardware

Nothing in this runbook has been run on the homelab. These checks settle the open points.

| Check | How | Settles |
| --- | --- | --- |
| The udev rule fires for the card reader | insert a card and watch `udevadm monitor --property` | whether the match (`ID_BUS`, `ID_FS_TYPE`) fits the reader |
| Hotplug in an LXC | pass the reader to a container and insert a card | whether a VM is required |
| Real camera files | ingest a short X100VI roll (RAF+JPG, a video) and a few iPhone files (HEIC, a Live Photo), then compare the catalogue with the card | the metadata mapping and shot grouping on real files |
| RAF+HIF pairs in immich-go | `immich-go upload from-folder --dry-run` on a RAF+HIF pair | whether the pair stacks with the rendered file as cover |
| immich-go against Immich v4 | upload a test roll to a v4 test instance | whether an Immich upgrade is safe |
| The path unit with two rolls, one failing | approve two rolls with the server unreachable for one | that a failure does not loop the unit |
| The card script under systemd | insert a card and read `journalctl -u 'image-roll-ingest@*'` and `findmnt /run/image-roll/card-<name>` during the analysis | that `runuser` drops to the service user, that the settings reach image-roll, and that the card is unmounted before the analysis starts. Stub commands stood in for `mount`, `umount`, `mountpoint` and `runuser` in every test so far |
| The settings file's owner and mode | `sudo -u image-roll test -w /etc/image-roll/image-roll.env` must fail and `test -r` must pass | that the service user reads the file and cannot change it |
| The host-name list behind the proxy | open the app through Traefik and through Tailscale, then approve a test roll | that both names are listed and that the proxy passes the `Host` header on |
