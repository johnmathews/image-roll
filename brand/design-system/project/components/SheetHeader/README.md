The top of a contact sheet: the roll's name, its counts, how the sheet shows, and the Approve roll button.

## Use

- **The title:** "Contact sheet" in `caption` and `ink-secondary`, and under it the roll's name in `title-1`.
- **The counts:** shots, kept, rejected, not viewed, videos, in that order. Each is a figure in `title-3` and `ink`, with a comma in thousands, then its word in `caption` and `ink-secondary`. The kept count carries the tick in `keep` and the rejected count the cross in `reject`. No other count has a glyph or a colour. "0 not viewed" stays in the row, so the reviewer sees that nothing was missed. On a roll past review "not viewed" is absent, and "rejected" counts every shot the approval did not keep.
- "Videos" says how many of the roll's shots are videos. They are already inside the other counts.
- **Ready to edit:** straight after "kept", how many of the kept photos with a RAW file Edit opens at once: "12 of 17 ready to edit". The figure is in `title-3` and its words as the other counts. Below 640px it has a line of its own under the other counts. The section "Ready to edit" says when it shows and what else it says.
- **The action:** the ApproveRoll button and the line under it. With two or more facts the line is a heading in `caption-strong` and a list (Foundations, Lists), which sits at the right on a desktop with its text starting at the left.
- **The controls:** how the sheet shows. The section below lists them.
- `space-3` above and below, `space-5` at the sides, a `line` rule underneath.
- Below 640px each button of the header takes presses over 44px of height while it stays 28px tall (see Button), and two rows of buttons sit `space-4` apart.
- A count changes the moment a decision is made, or a shot is viewed.

## The controls

All are secondary Buttons, 28px tall and `space-2` apart (mockup `261229-rows-and-picks`).

| Control | Does | Off for use |
| --- | --- | --- |
| "Photo size" in `caption`, then − and +, each 28px square | One step smaller or larger. Each is off at its last step. Named "Smaller photos" and "Larger photos" for a screen reader | Never. Absent on a phone, which keeps two columns |
| "Kept only" with F | A toggle: the kept photos alone. The first press of ApproveRoll turns it off, so the whole roll shows before the second | Between the two presses of ApproveRoll |
| "One group per row" with V | A toggle, on at the start: each group on a row of its own, or groups that share a row | While Kept only is on. Absent on a phone, where every group has a row of its own anyway |
| "Suggestions" | Shows and hides the panel of sliders (WeightSlider), with `aria-expanded`. A Tooltip says what the sliders do and don't do | Absent on a roll that isn't analysed or is past review |

- **A toggle that is on** has the `tile` fill and the `ink` border of a Button that is a toggle on its own, and `aria-pressed="true"`. Its label never changes.
- "Photo size" has no Keycap beside it: − and + are the keys, and the ShortcutBar shows them.

## How it wraps

The header goes by the room it has, not by the window: with the roll list beside it a 1280px window leaves it 1072px, and a 1024px window 816px.

| The header has | Rows |
| --- | --- |
| 960px or more | Title and counts, with the controls under them. Approve roll and its line at the right, beside both. The line takes 400px at most |
| 640px to 959px | Title and counts. Then the controls, with Approve roll at the right end. Then the line, at the right |
| Below 640px | Title and Approve roll. The counts, then the ready count's line. "Kept only" and "Suggestions", without Keycaps. The line |

- Four-digit counts fit: "1,844 shots", "1,012 kept", "522 rejected", "310 not viewed" and "112 videos" take one row at 816px, and at 1072px two rows with no gap, as tall as the title beside them.
- The three Buttons of the second step take the place of Approve roll. Where they leave the controls too little room the controls wrap, and below 640px the three have a row of their own above the line.
- The order on the page is title, counts, controls, Approve roll, line at every width, and so is the order of focus.

## In a low window

In a window lower than 560px the header scrolls away with the photos, as it does on a phone, and the ShortcutBar is absent (mockup `261229-low-window`, B). At 200% zoom a window of 1280 by 800px is 400px high. The header and the bar left 53px for the photos there, and one photo takes 236px. The first press of ApproveRoll by its key brings its buttons back into view, and Esc goes back to the focused photo. A press on Cancel scrolls nothing.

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
- It wraps between words when the row is too narrow. The other counts stay whole. The counts take the room beside the title and wrap inside it, so Approve roll keeps its place whatever the count says.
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

The roll's name, the counts, the photo size, which toggles are on, how many kept photos are ready to edit and what holds up the rest, and the roll's state.
