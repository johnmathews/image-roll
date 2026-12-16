# Video posters and star ratings reach the guest

> Purpose: what batch C of #64 shipped on 2026-12-16 (#69), what the deploy did to the real catalogue, and what is still unproven.

## 1. What shipped

1. **Video posters** ([ADR-0021](../docs/adr/0021-video-frames-come-from-pyav.md)). Analysis reads one frame of each video through PyAV, about 1 s in, and turns it upright by the stream's rotation. Videos stay unscored.
2. **Star ratings** ([ADR-0022](../docs/adr/0022-star-ratings-ride-on-keep.md)), built to John's mockup picks. A rating rides on keep. Promote writes a `<file>.<ext>.xmp` sidecar with `xmp:Rating` into the staging copy, and the archive removes it from `30_done`. Keeping it in `library/` is #68.

## 2. How it was built

The stars were split into a server half and an app half, built at the same time against one API contract written in the plan. The contract's last item, two kept shots on the demo roll, broke 48 end-to-end specs that expect an untouched roll. It was dropped at the merge; the star specs now rate their own shots. Two star specs had bugs that only showed against the real server. No mismatch between server and app turned up.

The image build failed twice in CI, on GitHub's runner pulling Docker's own BuildKit image ("authentication required"), before the Dockerfile was read. The image was built locally instead: it answered its health check and imported PyAV 19.1.0.

## 3. The deploy

1. The catalogue was checked read-only first: schema 6, integrity ok, 16 kept and 920 undecided shots, one closed roll. It was backed up with `.backup` while the units were stopped.
2. The web app did not migrate on start, because it opens the catalogue only for a logged-in request. `image-roll init` migrated it: schema 7, integrity ok, the same counts, no stars. Runbook §3 item 8 now says so.
3. Four of the real roll's X100VI MOVs (400 MB to 4.3 GB) gave upright posters in about 3 s each over the NFS mount, at 640×338 (DCI 4K's shape). The frames look flat, which fits log or HLG footage with no tone mapping.

## 4. Still unproven

1. No real Immich has read a generated sidecar yet. The next rated roll proves it.
2. HDR and log posters look flat. Tone mapping is not planned.
3. PyAV's bundled FFmpeg links libx264 and libx265 (GPL) into the public image. That question goes to John at wrap-up.
