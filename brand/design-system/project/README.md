This is the image-roll design system. A design system is a product's design language (its colours, type, spacing, marks and the way it writes), the components built from that language, and the rules for using them.

This document shows each part of the image-roll web app in dark and light. New screens are built from it, and the app is checked against it. This document does not describe how the pipeline works, the catalogue or the code. It is also not a picture of every screen.

## What image-roll is

image-roll moves photos and video from a camera card into Immich. Each import is a roll. One person reviews the roll on a contact sheet in the browser, keeps the shots worth keeping, and approves it. Only kept shots go on. The app has three screens: the roll list, the contact sheet and the shot detail view. A server that asks for a login shows a login screen before them. Beside them, the Presets screen compares image-roll's colours with Lightroom's, preset by preset. From there, a screen of its own defines how one preset looks, with three sliders, a curve and a black and a white point. The Edit view changes one photo: its preset, its tones and its crop. While a card is copied, a band at the top of every screen shows its progress.

## The feeling

The direction is called Safelight: a darkroom under its amber lamp, with a contact sheet on the bench and a grease pencil in hand.

- **The photos are the main thing on screen.** Surfaces are warm, dark and quiet. Nothing in the interface is brighter or more colourful than a photo.
- **Dense and calm.** A lot of information in little chrome: small type, hairline rules, one accent. This is what Linear lends: its density, its calm and its shortcuts kept in view. Its colours, logo and glow stay with Linear.
- **Keyboard first.** Every action has a key, and the keys for the current screen are in view, but on a phone and on the contact sheet in a low window.
- **Marked by hand.** A kept shot gets a pencil loop and a rejected one a pencil cross. The marks are the one place the interface loosens up.

## The look

- **Warm near-black and paper.** `canvas`, `panel` and `tile` are browns close to black in dark, and warm paper in light. Dark is the first theme. Light is the second.
- **One accent: safelight amber.** `accent` does three jobs: the primary button, the marker on what the keys act on (the current roll, the highlighted command, the chosen slider of the Edit view), and the focus ring. It never marks a state and never decorates.
- **One band for work under way.** While a card is copied, a pale amber `notice` band sits at the top of every screen with the step, one bar and the time left. The Edit view uses the same amber in its panel while a RAW file is prepared. It is the one exception to one accent, and it never fills a button.
- **Two state colours.** `keep` means kept and `reject` means rejected. Each appears only in the pencil mark, the state word and the count. A shot nobody has viewed yet takes no state colour.
- **One colour for the app's suggestion.** `suggested`, a blue, is the border and the tag of the photo that the app suggests in a group, until the reviewer keeps or rejects it. It is no state and no second accent: nothing to press is blue.
- **Two reds, told apart by more than hue.** `reject` is a pinkish red and stands on a shot: a cross through its photo, the ✗ glyph and the word Rejected. `error-ink` is an orange red and stands on a message: the circled exclamation mark and a sentence that says what failed. A tile can hold both, in two lines: "Rejected", and under it "Keep wasn’t saved". Nobody has to know one red from the other to read it.
- **Groups are bands of film.** Each group of shots sits on a `tile` band with a row of sprocket holes along both edges. Each shot carries the number of its place on the roll.
- **Two typefaces.** IBM Plex Mono for what the camera or the pipeline named or counted. IBM Plex Sans for everything else.
- **Square corners.** A photo has 1px corners and a control has 2px. A suggested photo not viewed yet has 8px, as its border does. Only the play disc on a video is round.

## The layers

Every screen uses the same tokens and components. Density is what changes.

| Layer | Where | How it behaves |
| --- | --- | --- |
| 1. The sheet | The contact sheet | Sparse chrome, many photos. A caption says only the number, the file, the score, the state and the reasons. One glance per shot. |
| 2. The detail | The shot detail view, the command palette, messages | Denser words and numbers: every file of the shot, every signal, whole sentences. Read when a shot needs a closer look or something went wrong. |

## How to use this system

1. Read **Foundations** for colour, type, space, shape and the pencil mark, and **Voice** for how the app writes.
2. Build from the components. Each one's guidelines say when to use it, its states, and what the consumer provides. If something is missing, add it to the system first (a preview and a README), then use it.
3. Use tokens by name (`var(--ink)`, `var(--radius-sm)`, the `.caption` class). Never paste a raw colour.
4. Check every screen in dark and light, and at 375px wide.

## Never

- Gradients, glows, textures, film grain on the interface, paper or leather effects, skeuomorphic controls.
- A second accent, or amber on anything but the primary button, the marker and the focus ring. The pale `notice` of work under way is the one exception.
- `keep` on anything but a kept shot, `reject` on anything but a rejected one, or `suggested` on anything but a suggested one. A green success message is wrong, and so is a red delete button. An error takes `error-ink`.
- A faded caption, tag or focus ring. Two things alone dim a photo: a rejected shot on the contact sheet dims its picture and nothing else, and crop mode shades the part of a photo that goes.
- A photo that looks other than it is without a word beside it: "Edited", "Quick version", "Edit not shown", "Showing the original", "Showing what is clipped".
- A state shown by a mark or a colour alone. The caption always says it in words.
- The words strip, frame (for a shot), develop or darkroom in anything the screen says. They are drawn. They are never written.
- A confirm dialog for something Undo can reverse.
- Uppercase letter-spaced labels, pills, emoji, exclamation marks.
