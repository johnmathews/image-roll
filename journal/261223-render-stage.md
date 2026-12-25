# The render stage (W6)

2026-12-23. `image-roll render` turns RAW files into 16-bit TIFFs with darktable 5.8.0 (#94). [docs/render.md](../docs/render.md) describes it. This entry records what was found on the way.

## 1. What darktable does that shaped the design

1. **An empty `params` in the XMP means "work it out from this file".** Read in darktable's source and tried on three makes of camera. That made one recipe for every camera possible ([ADR-0033](../docs/adr/0033-one-recipe-that-reads-each-file.md)).
2. **The resource level changes pixels.** `default` and `mini` differ in about 0.002% of them, because the tiles differ. `mini` does not follow the machine's memory, and with lens correction it peaks at 1.86 GB against 2.08 GB.
3. **An output file that exists is not overwritten.** darktable picks another name. The temporary file is removed first.
4. **ProRAW from an iPhone 12 Pro does not render.** Exit 1, no file. A plain iPhone DNG does.

## 2. What the code base did not have

1. **Analysis had no lock.** The plan said "including its lock". Now every analysis holds one shared, and a render holds it alone.
2. **A retired roll's cache was never removed.** The close removed the previews of shots not kept, and the keepers' stayed for ever. At 205 MB a render that matters, so the sweep now clears a roll's cache when it retires the roll. The small previews go too: the app cannot show a retired roll.
3. **tifffile skips the checksum at the end of each packed strip.** A test with damaged bytes in the middle of a picture passed the first version of the check. The check now unpacks the strips itself.

## 3. Choices

1. **darktable gets a copy, never the original.** The copy is checksummed as it is made. That closes two gaps at once: no sidecar beside an original, and no change between the check and the render. It costs one read, and up to 90 MB on local disk for the length of a render.
2. **The renders are on the dataset,** not on the guest's 15 GB of free local disk.
3. **Whoever comes second is refused, and does not wait.** A card inserted during a long render is copied, and its analysis is refused with a message. Decided for this phase, while only people start renders. It is to be looked at again before anything starts them by itself.
4. **One failure, one file.** `OOMPolicy=continue` keeps an out-of-memory kill of darktable from ending the whole run.

## 4. How the tests were tested

A script broke ten guards, one at a time. A test failed each time: the checksum check, the check before the rename, the rename itself, both sides of the lock, the inherited lock, the copy, the room, the version and the clean-up.

## 5. On the guest

The branch's wheel and the x86_64 AppImage ran there from a separate folder: 30 to 32 s a photo under 2200 MB, and none of 182 health checks of the app failed. [docs/render.md](../docs/render.md) §9 has every check. The first test took 22 s a photo, with darktable's default steps and no lens correction.

## 6. What the review found

An independent review ran before the merge. The findings that changed the code:

1. **`--from` on the scratch folder deleted a person's photos.** The folder was emptied whole. It is refused now, and the clean-up removes only the work folders a render made.
2. **SIGTERM left darktable running with the lock.** `recorded_stop` lets the signal end Python, so no `finally` ran. The signals now end darktable first, and `setpriv` covers a command that is killed outright.
3. **systemd filled in `$NAME` in arguments,** so the Immich key could end up in an argument. Seen in a container with systemd 257 and gone with `--expand-environment=no`.
4. **A lock file made by root** would have kept the service user out of every later analysis.
5. **A dropped SSH session** ended a render with a traceback. It now stops the render as Ctrl-C does.
6. **A RAW file under about 2 megapixels** was rendered again on every run.

## 7. Not done

- A real roll whose cache is on the dataset, and a render beside a card ingest, have not been tried on the guest.
- Nobody has compared the look with Lightroom. That is the matching LUT's work.
