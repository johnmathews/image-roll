One shot, large: its photo, its files, what the analysis measured and saw, keep and clear, and its stars.

## Use

- **The head:** a quiet Button "Back to contact sheet" with the Esc Keycap on the left. On the right, where the shot sits, in `caption` and `ink-secondary`: "Group 8 · Similar · shot 1 of 4". A `line` rule underneath.
- **At 800px and wider:** the photo on the left with `space-8` round it, and a side panel 280px wide on the right, on `panel` behind a `line` rule. Below 800px the panel moves under the photo, and the photo has `space-3` round it.
- **The photo** is fitted whole. A shot with edits is drawn with them, its crop too, and has an "Edited" tag `space-1` after the formats tag, or "Edit not shown" when it can't be drawn with them. While a quick version stands in for the exact picture the tag reads "Edited, quick version" (mockup `261228-turn-and-auto`, 2A), and no line gives the reason. The reason stands under the list of edits then. The photo carries these tags and nothing else until the reviewer turns a layer of the CompositionOverlay on: no PencilMark. The reviewer opened it to judge it. From 640px up a click on it opens the LargeView, and the pointer shows a zoom-in cursor over it. Below 640px a tap on it does nothing new: the photo already fills the screen's width.
- **The side panel**, its sections `space-4` apart:
  1. The shot's number and file name in `title-1`. Under it the state word with its glyph, after "Kept" the shot's stars as the ShotTile draws them, and the Suggested or Suggested skip tag. Suggested is the small `ink` tag here, viewed or not, and absent for a shot alone in its group. The large photo has no blue border: it is clean (brand design call 13).
  2. **Stars:** the rating control, then "1 to 5" in Keycaps, `space-2` after it (mockup `261216-star-ratings`). The control is five star buttons, 28px square with `radius-sm` corners and a `tile` fill on hover, each holding a 16px star: filled in `keep` up to the shot's rating, outlined in `ink-secondary` above it. A shot that is not kept and a keeper with no stars show five outlines. A press on a star gives the shot that many stars, keeps it if it was not kept, and loads the next shot, as the keys 1 to 5 do. A press on the star the shot already has changes nothing and moves on, as the key does. Below 640px the section leaves the panel: the PhoneActionBar's star row takes its place.
  3. "Score" and "Rank in its group", each a `caption` label in `ink-secondary` with its figure in `code` on the right.
  4. **Reasons:** one per line in `body`. With none: "No problems found." A reason a layer of the CompositionOverlay explains ("Cluttered", "Subject cut off", "Flat depth", "Subject in a softer layer") is a quiet Button the panel's width, with "Show" or "Hide" and its layer's Keycap, on a shot that has an overlay.
  5. **Signals:** each signal's name in `body` and its figure in `code` on the right, as a whole number from 0 to 100. The list holds whatever signals the analysis returns, in its order.
  6. **Files:** each file's name in `code`, and its kind and size in `caption` and `ink-secondary` on the right.
  7. **Edits:** only on a shot that has any, and only what is set, each name in `body` with its value in `code` on the right, as the EditView writes them: "Turned" "90°", "180°" or "270°", clockwise, "Preset" with its name in `body`, "Exposure" "+0.7 EV", "Curve" "2 points", "Black point" "45", "Crop" "4:3 · 4328 × 3246".
  8. Six secondary Buttons, full width, each with its Keycap: "Keep shot" with P, "Clear keep" with U, "Clear stars" with 0, "Edit shot" with ⇧E, "Turn photo" with R, "Auto exposure" with A. "Keep shot", "Clear keep" and "Clear stars" decide and load the next shot, as P, U and 0 do. "Clear keep" is off on a shot that is not kept, and "Clear stars" on a shot with no stars. "Clear keep" takes the stars with the keep. "Edit shot" opens the EditView. "Turn photo" and "Auto exposure" save at once, and the shot stays. On a video these three are absent.
- Section headings are `caption` in `ink-secondary`.
- Below 640px the six buttons and the Stars section leave the panel and the PhoneActionBar takes their place, its star row above its buttons.
- **The overlay row** (CompositionOverlay): on a photo shot that has an overlay, a row under the photo, `space-3` below it and in line with its sides: "Overlay", then the Objects, Subject mask and Depth Buttons with O, S and D, and the legend of the layer shown under it. Below 640px the row is three 36px Buttons and sits under next and previous, not straight under the photo.
- **Below 640px, next and previous:** a row straight under the photo, `space-3` below it and in line with its sides, above the overlay row: the overlay row arrives later than the shot, and above next and previous it would move "Next shot" under a thumb (mockup `261223-overlay-row-phone`). "Previous shot" on the left and "Next shot" on the right, secondary Buttons of equal width at the PhoneActionBar's 36px, each with a touch target 52px tall. Between them, the shot's place in its group in `caption` and `ink-secondary`: "1 of 4". They do what H and L do, so a whole roll can be reviewed from this view. "Previous shot" is disabled on the first shot the sheet shows and "Next shot" on the last. At 640px and wider the row is absent: L and H are in the ShortcutBar.

## Keys

L and H, or → and ←, move to the next and the previous shot, and with Kept only on to the next and the previous kept one. A shot left without a keep is Rejected from then on, but for those that a held key flies past. On the last shot of the roll L and → stay there and reject it the same way. J and K, like ↓ and ↑, do nothing here: the shot detail has no rows. P keeps and X or U rejects the shot, its keep and its stars gone, then the next shot in order loads, across groups; on a shot already kept P changes nothing and moves on with no toast, and so do X and U on a shot that is not kept. 1 to 5 give the shot that many stars, keep it, and load the next shot; the rating the shot already has changes nothing and moves on. 0 clears the stars, keeps the shot and moves on; on a shot with no stars it changes nothing. On the last shot of the roll the shot stays. ⌘Z or Z takes back the last action and shows its shot. ⇧⌘Z or ⇧Z puts it back: a decision then loads the next shot, and an edit stays. O, S and D show the Objects, the Subject mask or the Depth layer of the CompositionOverlay, one at a time, each at once in place of the layer shown, and the same key again hides it; the layer stays on through L and H and into the LargeView, and Esc back to the sheet turns it off. A shot with no overlay takes none of the three. E opens the LargeView, and E or Esc there comes back to this view with the shot on screen. R turns the photo a quarter clockwise and A sets its exposure: both are saved at once as an edit, and the shot stays. ⇧E opens the EditView, and Save edits or Cancel there comes back to this view. Esc goes back to the sheet with the same shot focused, and so does G, which starts the G keys with the same press (call 88).

## States

- **Not viewed, kept, rejected:** the state word and its glyph change, in the ShotTile's colours. The photo does not: no mark and no dimming, because the reviewer opened it to judge it. A rejected shot keeps its word when it is opened again.
- **Kept, with stars:** "Kept" and its stars in the title's state line, and the control lit to the rating. "Clear stars" is on.
- **Past review:** the state word is "Kept" for a shot the approval kept and "Rejected" for every other shot. No shot of an approved roll says "Not viewed". A kept shot still shows its stars after "Kept"; the Stars section is absent, as the buttons are, because a rating can no longer change.
- **Deleted:** the photo's place says "Deleted" and, under it, a list in `caption` (Foundations, Lists), its text starting at the left: "This shot was rejected." · "Its files were deleted after the roll was closed."
- **A video:** the poster, and in place of Signals one line: "Videos are not scored."
- **Not scored yet:** Score, Rank and Signals give way to one line: "Not scored yet".
- **No preview:** the photo's place says "No preview" and, under it, the reason the analysis gave. Score, Rank and Signals give way to "Not scored".
- **Set aside:** on a closed roll, the photo of a shot that was not kept is gone from the server's cache with its files. The photo's place says "Set aside" and, under it, a list in `caption`: "The files are in `_rejected/2026-12-11_x100vi_01/` on the server." · "They are deleted on 26 Dec." The folder is in IBM Plex Mono.
- **The preview failed:** an InlineError takes the photo's place.
- **A decision that wasn't saved:** its InlineError sits above the photo, as on the ContactSheet.
- **Between the two presses of ApproveRoll:** the Stars section and the buttons are absent, as on an approved roll.
- **On an approved roll:** the Stars section and the six buttons are absent.

## You provide

The shot, its stars, its files with their sizes, its signals and its reasons.

## Accessibility

The rating control is a `radiogroup` named "Stars for DSCF4133", its five buttons `radio`s named "1 star" to "5 stars", the one that matches the rating checked. The stars after "Kept" are one `role="img"` named "3 stars".
