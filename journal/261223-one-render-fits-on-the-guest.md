# One render fits on the guest (W5)

2026-12-23. Phase 3 (#94) needed proof that darktable can render a RAW on the homelab guest without disturbing the review app.

## 1. What was measured

darktable 5.8.0, from its official AppImage with the checksum checked, on the guest's local disk. The guest has 2 cores and 4 GB. Each render ran under a systemd limit of 2200 MB, without swap or network, at low priority. A card ingest ran the whole time.

| X100VI sample, 40 MP | Time | Peak memory | App health checks |
| --- | --- | --- | --- |
| lossy, 30 MB | 22.5 s | 1803 MiB | 43, none failed, slowest 17 ms |
| lossless, 49 MB | 21.8 s | 1807 MiB | 42, none failed, slowest 13 ms |
| uncompressed, 88 MB | 22.4 s | 1845 MiB | 43, none failed, slowest 11 ms |

The limit for a pass was 2 minutes a photo, no kill and no missed health check. All three pictures were looked at beside the camera's own: whole and upright.

## 2. What the render stage must know

1. **The same photo rendered twice has the same pixels and a different file.** Two bytes of the TIFF differ. A check that compares renders compares pixels.
2. **The AppImage's `AppRun` always starts the desktop program.** The command-line renderer is `squashfs-root/usr/bin/darktable-cli` in the extracted AppImage, called directly.
3. **A lossy RAF logs "corrupt: rawspeed" and still renders,** because darktable falls back to its second reader. The log line is not a failure. The picture is 3 pixels narrower: 7728 × 5149 against 7728 × 5152.
4. **Input paths must be absolute.** A systemd unit starts in `/`.
5. **A 16-bit TIFF of 40 MP is about 205 MB.** The guest has 15 GB free, so the cache's place matters.

## 3. Decision

The engine of [ADR-0032](../docs/adr/0032-darktable-renders-raw-files.md) stays. No lighter engine and no more memory are needed for one render at a time. A render beside an analysis was not measured, and the render stage does not allow it.
