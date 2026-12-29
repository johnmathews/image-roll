# Keep or nothing

**Status:** accepted (2026-12-12). Amends [ADR-0010](0010-keep-only-the-keepers.md): a "reject" there is now every shot not marked keep. Amended by [ADR-0056](0056-a-shot-is-viewed-or-not.md) (2026-12-29): on screen, a viewed shot that is not kept is Rejected, and the colour, the cross and the dimmed photo of §3 item 3 are back.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

A shot was undecided, kept or rejected, and Approve kept every shot that was not rejected. John decided on 2026-12-12: every shot starts undecided, the reviewer marks the keepers, and only those go on. There is no rejected state.

## 2. Decision

1. **Two states.** A shot is undecided or keep. Promote and Approve keep only shots marked keep. Every other shot is set aside at close and deleted 14 days later, as ADR-0010 says of rejects.
2. **Nothing kept needs a second confirmation.** Promote refuses a roll with no keep until the caller confirms: `--keep-nothing` in the command line, `keep_nothing` in the API. `--keep-all` stays. No other share of a roll asks twice.
3. **The wire names change.** `reject_all` becomes `keep_nothing`, the refusals `all_rejected` and `not_all_rejected` become `no_shot_kept` and `shots_kept`, the count `rejected` becomes `not_kept`, and analysis's suggestion `reject` is sent as `skip`. The API has one client and nothing is deployed.
4. **The decisions API takes `keep` and `undecided`.** It refuses `reject`, and so does `Catalogue`.
5. **Internal names stay.** The stages `rejected` and `set_aside`, the folder `_rejected/` and the stored value `reject` keep their names: a file is at `rejected` when promote did not keep its shot. No migration runs and no row or event is rewritten.
6. **An old `reject` decision reads as undecided.** It is not kept either way.
7. **A roll approved before this change keeps what it kept.** Promote records the rule with the approval (`undecided: not_kept`). An approved roll without that record finishes under the old rule. Past promote, every step reads file stages, never decisions.
8. **Counts follow the roll.** `kept` and `not_kept` count decisions under review and file stages past it.
9. **Analysis hints stay hints.** Pick, Blurry, Soft and "Suggested skip" never set a state.

## 3. Consequences

1. Forgetting to mark a shot now deletes it after 14 days. The Approve line and the command line always state how many shots are not kept.
2. The review app has no reject key, button, filter or count. `P` keeps, `U` clears a keep, `Z` undoes.
3. The design system loses the `reject` colour, the pencil cross and the dimmed photo.
