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
3. **Whoever comes second is refused, and does not wait.** A card inserted during a long render is copied, and its analysis is refused with a message. Whether a render should give way instead is a question for John.
4. **One failure, one file.** `OOMPolicy=continue` keeps an out-of-memory kill of darktable from ending the whole run.

## 4. How the tests were tested

A script broke ten guards, one at a time. A test failed each time: the checksum check, the check before the rename, the rename itself, both sides of the lock, the inherited lock, the copy, the room, the version and the clean-up.

## 5. Not done

- The command has not run on the guest, and `image-roll-render` has only met a stand-in for systemd.
- Nobody has compared the look with Lightroom. That is the matching LUT's work.
