# A shot is viewed or not

**Status:** accepted (2026-12-29). Amends [ADR-0013](0013-keep-or-nothing.md) §2 item 1 on screen, and §3 items 2 and 3.

This is a point-in-time decision record, not kept in step with the code.

## 1. Context

ADR-0013 left the sheet with one mark, for a kept photo. A photo passed over looked the same as one never seen. The owner wants a green or a red mark on a photo once it was viewed and decided on.

## 2. Decision

1. **The two stored decisions stay.** A shot is `undecided` or `keep`. Nothing stores a reject.
2. **A shot is also viewed or not.** On screen under review, a kept shot is Kept. One viewed and not kept is Rejected, with a red cross and a dimmed photo. Any other is Not viewed, with no mark.
3. **Moving on from the focused shot marks it viewed,** and so does a decision on it. L on the last shot of the roll counts as moving on (2026-12-29). Focus alone does not, nor a jump over it or a held key that flies past.
4. **A decision and its undo carry the mark.** An undo gives a shot back what it had before the action. A mark from only moving on is no action, so an undo passes over it, and a redo stays possible.
5. **What is kept never depends on it.** Approval, upload, close and sweep do not read it. The app says before an approval how many photos were never viewed.
6. **Kept shots of older catalogues count as viewed,** and no other shot does.

## 3. Alternatives

| Alternative | Why not |
| --- | --- |
| Store a reject again | a third decision that every step after the review has to handle |
| Keep the marks in the browser | another browser has none, and the count before an approval is wrong |
| Make moving on an action | ⌘Z would take back each step through the roll |

## 4. Consequences

1. The design system has a reject colour, a cross and a dimmed photo again.
2. Under review a red cross deletes nothing. Approval still sets aside every shot that is not kept, viewed or not.
3. Going through a roll writes to the catalogue, in batches of one event each.
4. Schema 16 is one-way.
