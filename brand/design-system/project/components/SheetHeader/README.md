The top of a contact sheet: the roll's name, its counts and the Approve roll button.

## Use

- **The title:** "Contact sheet" in `caption` and `ink-secondary`, and under it the roll's name in `title-1`.
- **The counts:** shots, kept, undecided, videos, in that order. On a roll past review the third reads "rejected": the shots the approval did not keep. Each is a figure in `title-3` and `ink`, then its word in `caption` and `ink-secondary`. The kept count carries the tick in `keep`. No other count has a colour.
- "Videos" says how many of the roll's shots are videos. They are already inside the other counts.
- **Ready to edit:** straight after "kept", how many of the kept photos with a RAW file Edit opens at once: "12 of 17 ready to edit". The figure is in `title-3` and its words as the other counts. Below 640px it has a line of its own under the other counts. The section "Ready to edit" says when it shows and what else it says.
- **The action:** the ApproveRoll button and the line under it. With two or more facts the line is a heading in `caption-strong` and a list (Foundations, Lists), which sits at the right on a desktop with its text starting at the left.
- `space-3` above and below, `space-5` at the sides, a `line` rule underneath.
- At 640px and wider everything sits on one row and wraps when it must: the title on the left, the counts and the button on the right. Below 640px the title and the button share the first row, and the counts and the line follow, each on its own row.
- Below 640px each button of the header takes presses over 44px of height while it stays 28px tall (see Button), and two rows of buttons sit `space-4` apart.
- A count changes the moment a decision is made.

## Ready to edit

The server prepares the RAW files of kept photos ahead of time, one a minute. The count says how far it is, and says nothing once there is nothing to wait for.

| When | It reads |
| --- | --- |
| Photos are being prepared, or wait for their turn | "12 of 17 ready to edit" |
| The quiet hours | "12 of 17 ready to edit, more from 09:00" |
| The disk has too little room | "12 of 17 ready to edit, no room on the server for more" |
| darktable or exiftool is missing, doesn't run or is another version | "12 of 17 ready to edit, a program on the server is missing or wrong" |
| Nobody comes to do the work | "12 of 17 ready to edit, the server hasn’t started on the rest" |
| A photo failed | "16 of 17 ready to edit, 1 couldn’t be prepared" |
| All are ready, no kept photo has a RAW file, the roll is past review, or the server doesn't say | Nothing |

- **One reason at most, then the photos that failed:** "12 of 17 ready to edit, no room on the server for more, 1 couldn’t be prepared". Something that a person has to put right goes before the quiet hours, because "more from 09:00" would then be false.
- It wraps between words when the row is too narrow. The other counts stay whole. The counts take the room between the title and the buttons and wrap inside it, so Approve roll keeps its place whatever the count says.
- **Below 640px its line is always there while the roll is in review,** empty when there is nothing to say, so the photos keep still as the count comes and goes. The empty line is one unseen line of `title-3`, `space-0-5` under the other counts: as tall as the count, whatever the browser's font size. A roll past review keeps no line: no count can come. The words of a reason can take a second or a third line, which is not kept free. The photos move then.
- **At 640px and wider** two rows of counts have no gap between them, so they are as tall as the title beside them and the header keeps its height. The photos move only where the count brings a third row, or where the counts have a row of the header to themselves.
- The line stands last on a phone, and the count still comes straight after "kept" for a screen reader. The empty line stands outside the list and is hidden from a screen reader, so nobody hears it.
- **After a keep or an undo by day** the old count stands until the new one comes: a few seconds after the last keep, and at least about every 10 seconds during a long run. **In the quiet hours** the count goes with the first keep and comes back 30 seconds after the last one: until then nobody has asked the server, and an old count beside the new number of kept shots would be false.
- It changes in silence, and it is no `status`: a screen reader finds it in the list of counts.

## States

- **In review:** as above.
- **Being analysed:** the same. Approve roll stays available, because a roll can go through whole if the analysis fails.
- **Approved:** the button and its line give way to the result, a heading in `label` and a list in `body` across the header's full width, with `role="status"` on the whole block (see ApproveRoll). The approved roll's header grows from one line of result to five. The roll is read-only.

## You provide

The roll's name, the counts, how many kept photos are ready to edit and what holds up the rest, and the roll's state.
