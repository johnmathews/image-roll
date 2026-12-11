# Runbook

**Status:** draft. **Last updated:** 2026-12-12. **Last verified:** not yet — no step here has been run on the homelab. **Supersedes:** none. **Covers:** `deploy/`.

> Purpose
>
> How to install image-roll on the homelab and how to handle a failed ingest or upload. Written
> for the operator. Every step is a command. §8 lists what has not been tested on real hardware.

## 1. Where it runs

1. Run image-roll in a **VM**, with the card reader passed through. A container (LXC) does not receive udev hotplug events, so inserting a card would start nothing. This is from general knowledge of LXC and is not yet tested here (§8).
2. Run the web app, promote and the upload unit on the **same host**. The upload unit watches the outbox with inotify, which does not see changes another machine makes over NFS.
3. Keep the catalogue database on **local disk** if the dataset reaches the VM over NFS or SMB. SQLite is not safe on a network filesystem. Set `IMAGE_ROLL_CATALOGUE_DB` (§4).
4. Stay on **Immich 3.4.x**. immich-go 0.32.0 predates Immich v4 and has not been tested against it.

## 2. The dataset on TrueNAS

1. Create one dataset for the pipeline, for example `tank/photos`, and share it to the VM.
2. Add a periodic snapshot task on the dataset: hourly kept for a day, daily kept for a month.
3. Add a Cloud Sync task to an offsite bucket (for example Backblaze B2) for `00_inbox` and `30_done`. A NAS on its own is no backup.
4. Mount the dataset in the VM at the path `IMAGE_ROLL_PHOTOS_ROOT` names, for example `/mnt/photos`.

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

# image-roll itself, in its own environment
curl -LsSf https://astral.sh/uv/install.sh | sh
sudo uv venv --python 3.13 /opt/image-roll
sudo uv pip install --python /opt/image-roll/bin/python "git+https://github.com/johnmathews/image-roll"
/opt/image-roll/bin/image-roll --version
```

## 4. Configure

```bash
sudo mkdir -p /etc/image-roll
sudo cp deploy/image-roll.env.example /etc/image-roll/image-roll.env
sudo chmod 600 /etc/image-roll/image-roll.env
sudo chown image-roll: /etc/image-roll/image-roll.env
sudoedit /etc/image-roll/image-roll.env      # set the root, the Immich server and the API key

# Create the dataset folders and the catalogue
sudo -u image-roll sh -c 'set -a; . /etc/image-roll/image-roll.env; /opt/image-roll/bin/image-roll init'
sudo -u image-roll sh -c 'set -a; . /etc/image-roll/image-roll.env; /opt/image-roll/bin/image-roll paths'
```

The Immich API key needs permission to upload assets and create stacks.

## 5. Install the units

```bash
sudo install -m 755 deploy/bin/image-roll-ingest-card /usr/local/sbin/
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

The web app listens on `127.0.0.1:8420` and has no login. Put Traefik or Tailscale in front of it.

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

## 7. When something fails

### 7.1 An ingest failed

```bash
systemctl list-units --all 'image-roll-ingest@*'
journalctl -u 'image-roll-ingest@sdb1' -e
ls <root>/00_inbox/.incoming/                # a partial copy stays here, never in 00_inbox/
```

1. The error names the file and the reason. A checksum mismatch means the copy did not match the card: check the card and the reader.
2. Run the ingest again with the card still inserted: `sudo systemctl start image-roll-ingest@sdb1`. It skips files that are already catalogued.
3. The card is never written to and never wiped. Format it in the camera once the roll is in Immich.

### 7.2 An upload failed

```bash
journalctl -u image-roll-upload -e
cat <root>/20_outbox/<roll>/FAILED            # the reason
```

1. A failed roll stays in the outbox with a `FAILED` marker. It does not retry by itself.
2. Fix the cause (server down, bad key), then run `image-roll upload <roll> --retry`.
3. immich-go skips files Immich already has, so a retry is safe.

### 7.3 Back out a roll

A roll that should never have been ingested (wrong card, test files) can be removed before upload.

1. Remove its outbox copy if it was promoted: `rm -r <root>/20_outbox/<roll>`.
2. Its inbox folder is read-only. Deleting it is the one deliberate exception to "originals are sacred": do it only when the files are still on the card or wanted nowhere. `chmod -R u+w <root>/00_inbox/<roll> && rm -r <root>/00_inbox/<roll>`.
3. There is no command yet to remove a roll's catalogue rows. Until there is, the roll stays in the catalogue, and its files' checksums stay known, so the same files will be skipped as duplicates on a later ingest. Tell the developer before doing this on real photos.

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
