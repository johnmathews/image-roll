One shot, large: its photo, its files, what the analysis measured and saw, and keep and clear.

## Use

- **The head:** a quiet Button "Back to contact sheet" with the Esc Keycap on the left. On the right, where the shot sits, in `caption` and `ink-secondary`: "Group 8 · Similar · shot 1 of 4". A `line` rule underneath.
- **At 800px and wider:** the photo on the left with `space-8` round it, and a side panel 280px wide on the right, on `panel` behind a `line` rule. Below 800px the panel moves under the photo, and the photo has `space-3` round it.
- **The photo** is fitted whole. It carries the formats tag and nothing else: no PencilMark. The reviewer opened it to judge it. From 640px up a click on it opens the LargeView, and the pointer shows a zoom-in cursor over it. Below 640px a tap on it does nothing new: the photo already fills the screen's width.
- **The side panel**, its sections `space-4` apart:
  1. The shot's number and file name in `title-1`. Under it the state word with its glyph, and the Pick or Suggested skip tag.
  2. "Score" and "Rank in its group", each a `caption` label in `ink-secondary` with its figure in `code` on the right.
  3. **Reasons:** one per line in `body`. With none: "No problems found."
  4. **Signals:** each signal's name in `body` and its figure in `code` on the right, as a whole number from 0 to 100. The list holds whatever signals the analysis returns, in its order.
  5. **Files:** each file's name in `code`, and its kind and size in `caption` and `ink-secondary` on the right.
  6. Three secondary Buttons, full width, each with its Keycap: "Keep shot" with P, "Clear keep" with U, "Edit shot" with ⇧E. "Keep shot" and "Clear keep" decide and load the next shot, as P and U do. Edit shot is faded to 40% and marked `aria-disabled="true"` while editing is not built: it stays focusable, and a press shows "Edit is coming. Nothing changed." in the Toast.
- Section headings are `caption` in `ink-secondary`.
- Below 640px the three buttons leave the panel and the PhoneActionBar takes their place.
- **Below 640px, next and previous:** a row under the photo, `space-3` below it and in line with its sides. "Previous shot" on the left and "Next shot" on the right, secondary Buttons of equal width at the PhoneActionBar's 36px, each with a touch target 52px tall. Between them, the shot's place in its group in `caption` and `ink-secondary`: "1 of 4". They do what H and L do, so a whole roll can be reviewed from this view. "Previous shot" is disabled on the first shot the sheet shows and "Next shot" on the last. At 640px and wider the row is absent: L and H are in the ShortcutBar.

## Keys

L and H, or → and ←, move to the next and the previous shot. J and K, like ↓ and ↑, do nothing here: the shot detail has no rows. P keeps and U or X clears the keep, then the next shot in order loads, across groups; on a shot already kept P changes nothing and moves on with no toast, and so do U and X on an undecided shot. On the last shot of the roll the shot stays. Z undoes and shows the shot it undid. E opens the LargeView, and E or Esc there comes back to this view with the shot on screen. ⇧E says "Edit is coming. Nothing changed." until editing is built. Esc goes back to the sheet with the same shot focused, and so does G, which starts the G keys with the same press (call 88).

## States

- **Undecided, kept:** the state word changes. The photo does not.
- **Past review:** the state word is "Kept" for a shot the approval kept and "Rejected" for every other shot. No shot of an approved roll says "Undecided".
- **Deleted:** the photo's place says "Deleted" and, under it, a list in `caption` (Foundations, Lists), its text starting at the left: "This shot was rejected." · "Its files were deleted after the roll was closed."
- **A video:** the poster, and in place of Signals one line: "Videos are not scored."
- **Not scored yet:** Score, Rank and Signals give way to one line: "Not scored yet".
- **No preview:** the photo's place says "No preview" and, under it, the reason the analysis gave. Score, Rank and Signals give way to "Not scored".
- **Set aside:** on a closed roll, the photo of a shot that was not kept is gone from the server's cache with its files. The photo's place says "Set aside" and, under it, a list in `caption`: "The files are in `_rejected/2026-12-11_x100vi_01/` on the server." · "They are deleted on 2026-12-26." The folder is in IBM Plex Mono.
- **The preview failed:** an InlineError takes the photo's place.
- **A decision that wasn't saved:** its InlineError sits above the photo, as on the ContactSheet.
- **Between the two presses of ApproveRoll:** the Keep and Clear buttons are absent, as on an approved roll.
- **On an approved roll:** the three buttons are absent.

## You provide

The shot, its files with their sizes, its signals and its reasons.
