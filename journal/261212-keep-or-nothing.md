# Keep or nothing: only shots marked keep go on

**Date:** 2026-12-12. **Unit:** W22. **Decision record:** [ADR-0013](../docs/adr/0013-keep-or-nothing.md).

## 1. The decision

John, on 2026-12-12: "lets have everything undecided, we manually approve and only the approvals go the the next stage. this way we dont have a 'rejected' state."

Before this change a shot was undecided, kept or rejected, and Approve kept every shot that was not rejected. Now a shot is undecided or keep. Only a shot marked keep goes to Immich and `library/`. Every other shot is set aside at the close and deleted 14 days later, exactly as ADR-0010 says of a reject.

## 2. The five design answers

1. **Promote and Approve with undecided shots.** Promote keeps the shots marked keep, or every shot with `--keep-all`. An undecided shot is not kept. A roll with no keep is refused until it is confirmed.
2. **Wire names.** The command line's `--reject-all` is `--keep-nothing`. In the API `reject_all` is `keep_nothing`, the refusals `all_rejected` and `not_all_rejected` are `no_shot_kept` and `shots_kept`, the counts are `{shots, kept, not_kept, deleted, videos}`, the approve answer counts `shots_not_kept`, the analysis suggestion `reject` is sent as `skip`, and a file's stage `rejected` is sent as `not_kept`. The API has one client and nothing is deployed, so no old name is kept alive.
3. **The catalogue.** No migration runs and no row or event is rewritten. `Catalogue` refuses to write the decision `reject`, and the decisions API answers it with a `422` that says what replaced it. A `reject` stored by the earlier release reads as undecided (`Decision.shown`), which is not kept either way.
4. **Rolls approved before the change.** Promote now records the rule with the approval: the `promote_approving` event holds `"undecided": "not_kept"`. An approved roll whose event lacks that entry, or that has no such event, finishes under the earlier rule and keeps its undecided shots. Past promote every step reads file stages, never decisions.
5. **Safety.** Forgetting to mark a shot now deletes it after 14 days. The answer is to say the count, not to add presses: the Approve line and the promote command always state how many shots are not kept, and only a roll with nothing kept asks for a second confirmation.

The API gained what the app used to guess: each shot's `outcome` past review (`kept`, `not_kept`, `set_aside`, `deleted`), counts that follow the roll, and `counts.deleted`, which tells a closed roll whose set-aside files are deleted from one that kept everything.

## 3. What changed

1. **Promote** (`src/image_roll/promote/`): the keep rule, the flag, the refusals, the approving event, and a sentence in the message that states the not-kept count.
2. **The review API** (`src/image_roll/web/`): the two decisions, `outcome`, the counts, the renamed fields and codes.
3. **The review app** (`frontend/`): no reject key, button, command, filter, count or label. P keeps and does not toggle, U clears a keep, Z undoes, X does nothing. The phone bar's first button reads "Keep shot" or "Clear keep". The header's third count reads "undecided" in review and "not kept" once approved. The confirm step's filter is "Show not kept". Past review a shot's state line says "Kept" or "Not kept", from `outcome`.
4. **The design system** (`brand/design-system/`): the `reject` colour, the pencil cross, the rejected glyph and the dimmed photo are withdrawn. The tag "Suggested reject" reads "Suggested skip". Calls 49 to 55 in [brand-design.md](../docs/brand-design.md) §10 record each call and its reason.
5. **The words**: messages across ingest, analysis, upload, close and the sweep say "not kept", "set aside" or "deleted".

## 4. What still says reject, and why

The stage `rejected` (`Stage.REJECTED`), the folder `_rejected/`, the stored decision `reject` (read only), the stored suggestion `reject` (`Suggestion.REJECT`), `REJECT_RETENTION`, and names built on them such as `rejects_missing` and `already_rejected`. Renaming them would rewrite catalogue rows, append-only events and a folder on disk, and would need a migration, for no change in behaviour. A file is at `rejected` when promote did not keep its shot. No reader of the app or of an API payload meets the word, except in the path `_rejected/<roll>/`.

## 5. How criterion 4 is proved

"A roll approved before this change keeps the files it kept."

1. `tests/promote/test_keep_or_nothing.py` builds an approval as the earlier release left it (an approving event with no `undecided` entry, or none at all, and the old key `reject_all`) and shows that promote finishes it under the earlier rule.
2. `tests/retention/test_built_before.py` builds rolls in the states the earlier release could leave (`approved`, `uploaded`, `closed`, `nothing_kept`), with undecided shots that were kept, and runs the real upload, archive, close and sweep with the clock past 14 days. The kept files are in `library/` byte for byte and never set aside or deleted. No decision row is rewritten.
3. `tests/retention/test_life.py` runs a roll's whole life under the new rule, and a second roll with exactly three keeps and nothing else touched.

## 6. What a reviewer should look at twice

1. **The upgrade day.** A roll in review across the upgrade changes meaning: its undecided shots were going to be kept and are now going to be deleted. The runbook says so ([runbook.md](../docs/runbook.md) §3), and the Approve line states the count. Nothing is deployed yet, so no such roll exists today.
2. **`Rule.undecided_kept`** in `promote.py`. It is the one place the earlier rule lives, and it turns on the absence of an entry in an event.
3. **P does not toggle.** U is a new key. The other design, one toggle key, was turned down because a second accidental press would un-keep a shot that is then deleted.
4. **The phone bar's label switch**, "Keep shot" or "Clear keep", was built without a mockup: it changes a label and adds no element.
5. **The word "skip"** for the analysis hint.
6. **The design-system artifact** needs republishing, with the three deleted asset paths removed.
