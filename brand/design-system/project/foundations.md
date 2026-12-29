# Foundations

## Colour

Warm browns close to black, cream text, and one accent: the amber of a darkroom safelight. The light theme turns the same roles to warm paper and dark brown ink.

- Set the page on `canvas`. Raise the roll list, the detail view's side panel, the toast, the tooltip, the command palette and messages on `panel`. Use `tile` for a group's band, the current roll, a keycap, the highlighted command, a button's hover and a toggle that is on.
- Set text in `ink`. Supporting text goes in `ink-secondary`. Both read on `canvas`, `panel` and `tile` in both themes.
- **Amber means "this is where you are, and this is the main action".** `accent` fills the primary button (with `on-accent` text), draws the 2px marker on the current roll, on the highlighted command and on the chosen slider of the EditView, and is the focus ring's colour. It appears nowhere else. One primary button per screen.
- **Green means kept.** `keep` colours the pencil loop, the word Kept with its tick, the tick beside the kept count, and the stars of a kept shot: the stars after Kept and the lit stars of a rating control (mockup `261216-star-ratings`). A star above the rating in a rating control is outlined in `ink-secondary`. Nothing else is green.
- **Pale amber means work under way.** `notice` fills the CardProgress band while a card is copied and its roll analysed, with `on-notice` for everything on it. It also fills the PanelNotice of a wait: the EditView's panel while a RAW file is prepared or waits for an analysis. It is the one exception to one accent: a pale fill, never a button, a state of a shot, an error or decoration. A stall keeps it. A failure does not: it is an InlineError on `panel`.
- **Pinkish red means rejected.** `reject` colours the pencil cross, the word Rejected with its cross glyph, and the cross beside the rejected count (mockup `261229-rows-and-picks`). Nothing else takes it: no error, no delete button, no warning. A shot nobody has viewed yet takes no colour: "Not viewed" is `ink-secondary`.
- **Orange red means an error.** `error-ink` is for something that failed, always with the error glyph and a sentence that says what to do. The two reds are 12 to 13 apart (CIEDE2000), too near to carry a meaning by hue, so the glyph and the words tell them apart: ✗ and one word on a shot, a circled exclamation mark and a sentence in a message.
- **Cool hues mean a depth band.** The depth layer of the CompositionOverlay shades each band of the photo in its own hue, and the band's chip on its tag and in the legend takes the same hue in a 1px `ink` ring. Two sets, one per reviewer's choice in Settings, kept for the account (mockup `261218-overlay-depth-fill`, D36 to D39): three hues, the default, `band-hues-far`, `-middle` and `-near` (cyan, violet, magenta, near one lightness, at 40%); and pale to deep, far to near, `band-ramp-far`, `-middle` and `-near` (pale cyan, blue, deep violet, at 35%), easier to tell apart with red-green colour blindness. Each holds one value in both themes, as the photo under it does. They keep out of amber, pale amber, red and green: each set's nearest hue is 28 or more (CIEDE2000) from `accent`, `notice`, `error-ink` and `keep`. Magenta is 19 to 22 from `reject`: the two never share a photo, for the pencil cross is on the sheet alone. A band hue never draws a line, a control, a state or decoration, and never stands alone: the tag's words name the band.
- **Blue means the app suggests this one.** `suggested` is the 5px border inside a suggested photo's edge and the fill of its Suggested tag, with `on-suggested` text (mockup `261229-suggested-border`, 1C). It shows until the shot is kept or rejected: then the border goes and the tag is small, `ink` with `on-ink` text. No link, button or state takes it. A suggestion never takes `keep` or `reject`, because the reviewer decides. The Suggested skip tag has no colour of its own: `canvas` with `ink` text. The blues of the depth bands are near it, 11 to 20 (CIEDE2000), and the two never share a photo: the border is on the sheet alone.
- `histogram` is the area behind a ToneCurve, how many pixels each tone has, and nothing else. It is `control-border` at 45% on `panel`. The curve in `ink` and the thin line in `ink-secondary` hold 3:1 on it.
- **The shade of a crop** is `canvas` at 72%, mixed in place with `color-mix`, over the part of a photo that goes. It is the one place where a surface colour is see-through over a photo, and it shows in the EditView's crop mode alone.
- `line` is for dividers only. Controls, and a group's box where groups share a row, take `control-border`, which holds 3:1 on `canvas`, `panel` and `tile`.
- The focus ring is a solid `focus` outline at a 2px offset, in both themes: 4px on the current shot, the keep ring's weight, and 2px on every control.

Every pairing above is measured in both themes by `scripts/check_design_system.py`. The pairs are in `checks.json`.

## Type

Two typefaces from one family, both under the SIL Open Font License 1.1 (`licenses/ibm-plex-OFL.txt`).

- **IBM Plex Mono** is for what the camera or the pipeline named or counted: roll names, file names, the number under a photo, scores, counts, durations, keycaps, the format tags.
- **IBM Plex Sans** is for what the app says: labels, states, reasons, messages, buttons.

| Style | Family | Use |
| --- | --- | --- |
| `title-1` | Mono | The roll's name on its sheet. The shot's file name on its detail view. Once per screen. |
| `title-2` | Mono | The app's name in the shell. |
| `title-3` | Mono | A group's name. The figures in the header's counts. |
| `code` | Mono | Numbers, file names, roll names in the list, scores, durations. |
| `code-small` | Mono | Keycaps and the tags over a photo. |
| `body` | Sans | Running text: messages, the toast, lists. |
| `label` | Sans | Button labels. The first sentence of an error. The heading of a list of facts. |
| `caption` | Sans | Supporting lines, mostly in `ink-secondary`. Reasons, in `ink`. |
| `caption-strong` | Sans | The words Kept and Rejected. The heading of a list of facts in a caption-sized line, such as the one under Approve roll. |
| `label-small` | Sans | The Suggested tag, at 13px on a shot not viewed yet. |

- The largest type in the app is 15px. Hierarchy comes from the typeface, the weight and `ink` against `ink-secondary`. Size plays almost no part.
- Sentence case everywhere. No uppercase labels and no letter-spacing.
- All figures are tabular (`font-variant-numeric: tabular-nums`), so scores and counts line up.
- Mono ships in two weights, 400 and 500. Never ask for a heavier mono: the browser would fake it.
- The two font files hold the Latin range. On a Mac a keycap falls back to the system font for ⌘, ⏎, ⇧ and ⌫. Elsewhere that font can draw them too pale to read, so the keycap says the key in words: "Ctrl", "Enter", "Shift", "Backspace" (Keycap). ← and → come from the system font everywhere.

## Space and shape

- Spacing uses the scale: `space-0-5` (2px) to `space-12` (48px). The half steps match Tailwind's `0.5` and `1.5`.
- Two shots sit `space-4` (16px) apart at every width, so a pencil mark never touches the photo beside it. Two groups' boxes sit 28px apart, so a gap between groups never reads as a gap between photos.
- A component's drawn sizes are fixed numbers in its README: a button is 28px tall, a keycap 20px, a tag 18px.
- Five corner sizes. A photo takes `radius-xs`, and a suggested photo not viewed yet `radius-lg`, as its border does. Buttons, tags, a group's band and list rows take `radius-sm`. Keycaps, the toast, the tooltip and the focus ring round a shot take `radius-md`. Panels take `radius-lg`. `radius-full` is for the play disc on a video and nothing else.
- One shadow, `shadow-overlay`, under the toast, the tooltip and the command palette. Everything else is flat.
- The photos on the sheet have six sizes, 150 to 420px wide at least, and the reviewer sets one. The type has one size: no photo size changes it.

## Lists

A message with two or more facts is a heading and a list (voice.md). The owner picked the form on 2026-12-14: option A of the mockup `261213-lists-not-prose`, a heading and plain bullets.

- **The heading** takes the message's first-line style: `label` in a message or a result, `caption-strong` in a caption-sized line, `label` and `error-ink` with the error glyph in an InlineError.
- **Each item** is one fact, a whole sentence with a full stop, in the message's own size: `body`, or `caption` in a caption-sized line. It is indented `space-4` from the heading's left edge, and its bullet, a "•", sits at `space-1`. The bullet is `ink-secondary`, and `on-notice` on the CardProgress band and in a PanelNotice that waits.
- **Then what to do**, as one line after the list. A command to run ends it, in IBM Plex Mono.
- The heading, the list and the line after it sit `space-1` apart, with `space-0-5` more before that line. The items sit `space-0-5` apart.
- **One fact** is a line with no bullet, under its heading.
- The list is a real `ul`, so a screen reader says how many items it holds. The text of a list always starts at the left, also where the block sits at the right, as under Approve roll on a desktop.
- No new colour. The bullet pair `ink-secondary` on `canvas` and on `panel` needs 3:1 and holds more than 6.5:1 in both themes.

## The pencil mark

A kept shot gets a loop drawn round its photo and a rejected shot a cross drawn through it (mockup `261229-rows-and-picks`, 2A). A shot not viewed yet gets no mark. The marks are the app's signature, and they follow six rules.

1. **The mark and the word go together.** The caption under a marked photo always says Kept with its tick, or Rejected with its cross, in the same colour. A mark's contrast against a photo depends on the photo, so the word carries the state.
2. **A halo keeps the mark visible.** Under the coloured stroke lies the same path in `canvas`, more than twice as wide, at 55% opacity. On a dark photo in the dark theme the halo vanishes and the bright stroke does the work. On a light photo the halo outlines the stroke.
3. **Every mark is a little different, and always the same.** The path is drawn from a seed, the number under the photo. `components/bundle.js` holds the two functions.
4. **The mark goes under the tags.** The Suggested tag and the format tag stay readable on top of it.
5. **Only the sheet is marked.** On the shot detail view the large photo is clean, so the reviewer can judge it. The state is in the side panel's words.
6. **A rejected photo recedes.** Its picture dims to 36% and loses three quarters of its colour, so the kept ones stand out at a glance. The mark, the tags, the focus ring and the caption keep full colour: nothing that must be read is faded.

## Lines on the large photo

The CompositionOverlay traces what the analysis saw over the large photo of the shot detail view and the large view: boxes, the subject's outline, the depth bands. Its lines follow the pencil mark's halo rule: `ink`, 2px, over a `canvas` halo 5px wide at 70% opacity, so a line holds on a dark photo and a bright one in either theme. They show only when the reviewer asks for a layer, one layer at a time. They are no mark of state: rule 5 above stands, and the sheet alone is marked.

- **Objects and the subject mask** never tint, veil or hatch the photo, and no hue tells two of their lines apart: solid for the subject, dotted for what supports it, dashed for what competes, heavy where the subject meets the edge, and a solid tag's words on each.
- **The depth layer alone shades the photo** (D36, which overturns the two rules above for this layer only): each band's area takes its band hue (Colour, above), with the photo showing through, 60% or more of it. With three hues the change of hue is the edge; with pale to deep a 1px `ink` line on a 3px `canvas` halo marks where two bands meet. Each band's tag carries its words and its chip, so no band depends on hue.

**The crop** is drawn with the same halo, thinner: a 1px `ink` line with 1px of `canvas` on both sides, eight `ink` handles and a grid at 50% (CropOverlay). It shows while the reviewer crops and at no other time.

The sizes and the wax texture are in the PencilMark component. The assets hold one loop and one cross per theme.

## The film band

Each group of shots sits on a band of film: a `tile` fill, `radius-sm` corners, and a row of sprocket holes along the top and bottom edges. The holes are `canvas`, 8px wide and 5px tall, one every 18px, with hard edges. The band is drawn. No screen text names it.

## Glyphs

Seven small glyphs, drawn for this system at a 12px box (14px for the error): a tick for kept, a cross for rejected, a ring for not viewed, a triangle for a video, a circled exclamation mark for an error, an arrow up and to the right, ↗, for a link that opens outside the app in a new tab, and a star for a kept shot's rating, filled, with an outlined form for the empty places of a rating control. A glyph always sits beside its word and takes the word's colour, except the ↗: it follows an underlined path in `ink` and takes `ink-secondary`, which holds 5.8:1 or more on `panel` and on a highlighted row's `tile` in both themes. The stars follow "Kept" and take its `keep`, one per star, so the row's length is the rating; a keeper with no stars shows none. None stands alone as a button, except the stars of a rating control: five buttons in a radio group, each named "1 star" to "5 stars". The set is under Assets, in Icons.

## Themes

Dark is the first theme and the one the app opens in. It suits judging photos: the surfaces stay darker than almost any photo. Light is the second theme, for a bright room. The command palette switches between them, and the browser remembers the choice on that device.

Both themes use the same roles, so no component names a theme. A photo is never tinted by either. A photo with edits is drawn with them, the same in both. The depth layer's band hues are the same in both themes, because the photo under them is.

## Motion

A decision shows at once: the mark, the word and the count change at the same moment. The toast, the tooltip and the command palette appear and leave without a slide. Nothing moves for decoration.
