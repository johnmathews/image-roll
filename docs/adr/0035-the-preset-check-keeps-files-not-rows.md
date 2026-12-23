# The preset check keeps files, not rows

**Status:** accepted (2026-12-24).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The app shows how well image-roll copies each Lightroom preset. The work behind it takes minutes and most of the server's memory. Its input is a folder of exports and RAW copies that a person made by hand and may have nowhere else. Its output is figures and pictures that can be made again.

The catalogue is the record of rolls, shots and decisions, and changing its schema is one-way.

## 2. Decision

1. A person puts the exports and the RAW copies in `presets/`, under the photos root. No command makes, changes or deletes anything there.
2. One command, `image-roll presets check`, does all of the work and writes to `10_cull/preset-check/`. The web app reads that folder and starts nothing.
3. A result is named by a hash of what it was made from: the checksums, the recipe, the exports, the matching LUT and the pass mark. Its files are never changed, only added and removed.
4. One small file names the results of the last check. It is replaced in one step.
5. The catalogue holds nothing of this.

## 3. Alternatives

| Alternative | Against it |
| --- | --- |
| tables in the catalogue | a one-way migration for data that can be made again, and a link between photos that belong to no roll and the record of rolls |
| start the check from the app | a web request could then take most of the server's memory, and the app would need a queue and a way to stop it |
| overwrite each result in place | a page that is open could show the figures of one check with the pictures of another |

## 4. Consequences

1. Deleting `10_cull/preset-check/` costs minutes of work and nothing else.
2. A page that is open during a run always sees whole results.
3. A change in how photos are compared needs a new number in the key (`_JUDGED_BY`), or old results are taken for new ones.
4. There is no history: only the last check is shown.
