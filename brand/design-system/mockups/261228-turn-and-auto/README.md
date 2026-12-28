# Where do Turn and Auto exposure go?

**Question:** two keys are new on the contact sheet, in the shot view and in full screen: R turns the photo a quarter clockwise, and A sets a good exposure. Where do they show in the full-screen bar, and how does the app say that a quick version is on screen until the exact picture is there? What the keys do is decided and stays as it is.

**Status:** decided 2026-12-28

**Link:** https://claude.ai/artifact/3TU8aKjHiQHY44DpJqf8B5 (private, created 2026-12-28; slug `13e455cd-45a7-41b2-93ca-43c538d44394`)

## Options

### 1. The two keys in the full-screen bar

- **1A.** Both in the bar, before "⇧E Edit". Nothing leaves it.
- **1B.** Both in the bar, and "0 Clear stars" leaves it. The key 0 keeps working. (Recommended: at 1280px it is still one row, where 1A takes two, and the ShortcutBar leaves "0 Clear stars" out already.)
- **1C.** Not in the bar. The keys are in the ? sheet, in Commands and in the shot view's side panel, as they are in 1A and 1B too.

The narrowest window that holds the bar in one row, measured on the page in Chromium:

| Bar | No edits | "Edited" | "Edited, quick version" | The same, kept with 5 stars |
| --- | --- | --- | --- | --- |
| Today, and 1C | 1066px | 1113px | 1190px | 1227px |
| 1A | 1253px | 1299px | 1376px | 1413px |
| 1B | 1153px | 1200px | 1277px | 1313px |

The LargeView card said that the bar fits one row at 1000px. It needed 1066px. The card has the figures of 1B now.

### 2. The words for a quick version

- **2A.** "Edited" reads "Edited, quick version" in full screen and in the shot view. A tile's tag reads "Quick version". (Recommended: nothing moves when the exact picture comes, so the photo keeps its size.)
- **2B.** The words of 2A, and a line with the reason above the full-screen bar and under the list of edits: "This is a quick version, made from the JPG. The exact picture shows once the RAW file is ready."
- **2C.** "Edited" from the first moment, and nothing until the swap.

## Also on the page, no choice needed

- The toasts: "Turned DSCF4133 a quarter clockwise.", "Set the exposure of DSCF4129 to +1.3 EV." and, with no Undo, "The exposure of DSCF4135 needed no change."
- A portrait before and after a turn, on a tile and in full screen.
- "Turn photo" and "Auto exposure" in the shot view, "Turn photo" in crop mode, "Auto" beside Exposure, and the buttons on a phone.
- In the Edit view an exposure set with A is saved by "Save edits", as every change there. In crop mode A stays "Ratio".

## Decision

**1B and 2A** (the owner, 2026-12-28: "1. option 2, 2. 1B, 3. 2A"). "Option 2" is the rule for the exposure, which is not on this page: up to 8% of the photo may turn plain white. Calls 161 to 168 in [brand-design.md](../../../../docs/brand-design.md) §10. Built into the cards named under Rounds, and PhotoTag, ShortcutBar, WeightSlider and ContactSheet.

The bars under the contact sheet and the shot view don't list the two keys. The question had not come up on this page, and call 163 has the widths.

## Rounds

- **1, 2026-12-28:** the first options, drawn from the cards of the LargeView, ShotDetail, ShotTile, Toast, EditView, CropOverlay, PhoneActionBar, ShortcutSheet and CommandPalette.
