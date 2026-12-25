# Ready for a render stage

> Purpose: what changed on 2026-12-23 around progress, the preview cache and ranking, so that Phase 3's render stage can be added without surprises, and the decisions behind it.

## 1. Why

The debt survey after Phase 2 found four places that assumed only an ingest and an analysis exist. A render run would have shown the ETA of an ingest and told John the card could come out, its files would have stayed on the NAS after the close, and it would have looked for a kept original in the inbox after the close had moved it. No render code was added here.

## 2. What changed

1. **Run kinds.** `KIND_RULES` in `progress/record.py` holds each kind's ETA rule and whether it reads a card. Neither has a default, and a test fails for a kind that is missing.
2. **A stopped run says so** ([#41](https://github.com/johnmathews/image-roll/issues/41)). SIGTERM now records the run as failed with "The run was stopped before it finished." The handler writes the record and lets the process die of the signal. Raising an exception instead would have unwound the ingest and waited for a read-back, which changes what a stop leaves behind.
3. **The cache.** `image_roll.preview_cache` owns the naming rule and the clean-up. The clean-up holds each folder open and follows no link.
4. **Originals.** `image_roll.originals.locate_original` says where a file is now. The previews use it when a file is not in the roll's inbox folder. They still look there first, because `scripts/measure_models.py` links a closed roll's files into a scratch inbox, and `locate_original` takes no link for an original.
5. **Ranking.** `rank_roll` and `rank_stored_roll` in `analysis/run.py` replace three copies.

## 3. When the card can come out

1. The progress record of a failed ingest is written before the card script unmounts the card, and the script writes nothing afterwards. So no record can say it.
2. The mount folder can. The script makes `/run/image-roll/card-<device>`, and removes it after the unmount. `rmdir` fails on a folder something is mounted on, so a folder that is gone means the card is unmounted.
3. The same look closed an older gap. The script carries on to the analysis when the unmount fails, and the app took the analysis as proof of the unmount. It then said the card could be removed while it was still mounted. A mount folder that is still there now means no.
4. Where the app cannot see `/run/image-roll`, as in a container, the analysis is still the proof.
5. An ingest of any other path is never answered with a yes (§4).

## 4. What the review found

1. **A stop is two signals.** `systemctl stop` signals every process of the unit, and `runuser` then signals its child again. The second one ended the process during the write of the first: 39 of 60 stops under a real `runuser` stayed at `copying`. The handler now ignores SIGTERM first. On a Mac, two quick signals to a real ingest lost 9 of 36 records before and 0 of 60 after.
2. **The clean-up could block a close.** One unreadable folder in the cache kept the roll `uploaded`, so its 14 days never started. The clean-up now never raises. It names what it left, in the close's warnings and in the output of `remove-roll`.
3. **A yes about a card the script did not mount.** A finished ingest of `/mnt/card` and a later analysis read as unmounted. Only the script's own mount folder can now lead to a yes.

## 5. What the tests showed

1. The old clean-up by glob went through a cache folder that was a link, and deleted what the link led to. A test with `previews/v1` linked to a writable inbox lost its original. No such link is part of any install step, and a real inbox roll is read-only.
2. Each ranking call site was broken by hand once, by scaling one group instead of the roll. A test failed each time.

## 6. Not covered

1. The stop and the mount folder have not been watched on the guest with a real card. The tests stop real processes, and read the script to check that it mounts where the app looks.
2. `ingest/run.py` keeps its own list of the places a catalogued file can be, and a test holds the two lists together. `scripts/measure_models.py` has a third, `source_of`, with no such test.
