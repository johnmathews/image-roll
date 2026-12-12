The top of a contact sheet: the roll's name, its counts and the Approve roll button.

## Use

- **The title:** "Contact sheet" in `caption` and `ink-secondary`, and under it the roll's name in `title-1`.
- **The counts:** shots, kept, rejected, undecided, videos, in that order. Each is a figure in `title-3` and `ink`, then its word in `caption` and `ink-secondary`. The kept count carries the tick in `keep`. The rejected count carries the cross in `reject`. No other count has a colour.
- "Videos" says how many of the roll's shots are videos. They are already inside the other counts.
- **The action:** the ApproveRoll button and the line under it.
- `space-3` above and below, `space-5` at the sides, a `line` rule underneath.
- At 640px and wider everything sits on one row and wraps when it must: the title on the left, the counts and the button on the right. Below 640px the title and the button share the first row, and the counts and the line follow, each on its own row.
- Below 640px each button of the header takes presses over 44px of height while it stays 28px tall (see Button), and two rows of buttons sit `space-4` apart.
- A count changes the moment a decision is made.

## States

- **In review:** as above.
- **Being analysed:** the same. Approve roll stays available, because a roll can go through whole if the analysis fails.
- **Approved:** the button and its line give way to the result (see ApproveRoll). The roll is read-only.

## You provide

The roll's name, the five counts and the roll's state.
