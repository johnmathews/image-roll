The Edit view: one photo with its preset, its tones and its crop, on a screen of its own.

## Use

- **The way in:** ⇧E on the contact sheet, in the ShotDetail or in the LargeView, "Edit shot" in the side panel and in the PhoneActionBar, and "Edit shot" in the CommandPalette. It edits the focused shot.
- **The page** is `canvas` over the whole window, the roll list and the header included. The edits belong to one photo, so nothing of the roll stays in view.
- **From 640px up** (mockup `261216-edit-view`, option 1A): the head, then the stage with the photo at the left and a panel 280px wide on `panel` at the right, then the keys. This is the ShotDetail's layout.
- **Originals stay as they are.** An edit is a list of settings. Nothing in this view writes to a file of the roll.

### The head

- At the left "Cancel" with Esc, a quiet Button. At the right what is not saved, in `caption`, and "Save edits" with ⏎, the one primary Button.
- **What is not saved:** "No changes" in `ink-secondary`, "1 change not saved" or "3 changes not saved" in `ink`. The preset is one change, each slider one, the black point one, the white point one, the whole curve with its points and ends one, the crop with Straighten, Vertical and Horizontal one, and the turn one.
- "Save edits" stays on with nothing changed. Then it goes back, as Cancel does, with no toast. A crop of the whole photo on a shot with one file is no change. When the server had the edits already, the Toast says "DSCF4133 already had these edits." and has no Undo.

### The stage

- The photo is fitted whole with `space-8` round it, and drawn as it will be: with its preset, its tones and its crop. It carries no tag and no mark.
- A line above it, centred in `caption`, says when it is not the edited photo: "Showing the original, the camera’s JPG" or "Showing what is clipped".

### The panel

1. The shot's number and file name in `title-1`, then two facts: "File", the file that the photo is drawn from now ("DSCF4112.RAF"), and "Preset": "None", its name, "Off: no RAW file" or "Off: another camera".
2. PanelTabs: "Preset", "Light" and "Curve" (mockup `261225-tone-curve`, option 1B).
3. The chosen part. It scrolls when it is too tall, and the rest stays.
   - **Preset:** the PresetChoice.
   - **Light:** four WeightSliders, "Exposure", "Contrast", "Shadows" and "Highlights". Their hints are for screen readers. "Auto" with A stands after the name "Exposure", a secondary Button 26px tall, named "Auto exposure" for a screen reader (mockup `261228-turn-and-auto`). It moves that slider to a good exposure, up or down, and no other. It is a change like any other: "Save edits" saves it and Undo takes it back. When the slider stands there already, the Toast says "The exposure of DSCF4135 needed no change."
   - **Curve:** the ToneCurve of one photo, then the ClippingControls of one photo.
4. The foot, under a `line` rule, on every tab: "Crop" with its value and "Crop photo" with R, then "Show original" with `\` and "Reset edits" with ⇧R. The crop reads "Not cropped", or its ratio, its size and what else was set: "4:3 · 5410 × 4057 · +2.6° · vertical +46".

**One slider is chosen,** the one that the arrows move: a `tile` fill and a 2px `accent` line at its left. A press on a slider chooses it.

### Crop mode

R or "Crop photo" opens it (mockup `261216-edit-view`, option 2A). The CropOverlay is on the whole photo. The panel's tabs and foot make room for the RatioChoice, three sliders with a hint and a key each ("Straighten" S, "Vertical" V, "Horizontal" H), "Size", and four Buttons: "Turn photo" with R, "Swap to portrait" with O, "Reset crop" with ⌫ and "Apply crop" with ⏎. Esc, or Cancel, puts the crop and the turn back as they were and stays in the view. Save edits saves the crop too, and shows no Keycap here, because ⏎ applies.

**"Turn photo" turns the photo a quarter clockwise,** and its crop with it, so the same part stays. "Swap to portrait" turns the shape of the crop alone. Four presses give the photo back as it was. "Reset crop" leaves the turn, for a portrait on its side is no better without its crop. "Reset edits" takes both off. A screen reader hears how the photo lies after it, and then the crop's size: "Turned 90° clockwise. Crop, 4000 × 6000", or "Not turned." first.

## Which file the photo is drawn from

ADR-0043 decides it, and the reader never sets it. The panel's "File" says it.

- **No preset and every tone at 0:** the camera's JPG, or its HEIC. A crop alone keeps it.
- **A preset or any tone:** the RAW file. The first change of a tone takes the camera's look away, so a line above the sliders says it before: "The first change switches to the RAW file, and the camera’s look goes." The Toast says it after, with Undo. A preset needs no toast: its picture showed the change.
- **Every tone back at 0:** the JPG again. "DSCF4116 shows the camera’s JPG again."
- **The crop marks one part of the scene, in both files,** so it stays where it was. One crop does not: one that a hand drew past the JPG's edge, on a RAW file that holds more. On the JPG it shrinks to the JPG's edge, and the larger one returns with the RAW file (CropOverlay).
- **The view asks for the RAW file as it opens** (mockup `261226-edit-raw-and-presets`, option 1A), so most of the wait passes while the photo is looked at.

The words follow the files that the shot has:

| The shot has | The line over the original | The first change of a tone | Every tone back at 0 |
| --- | --- | --- | --- |
| A JPG and a RAW file | "Showing the original, the camera’s JPG" | The line above the sliders, then the Toast | "DSCF4116 shows the camera’s JPG again." |
| A HEIC and a RAW file | "Showing the original, the camera’s HEIC" | The same | "IMG_0127 shows the camera’s HEIC again." |
| One file, of any kind | "Showing the original" | Neither: no file takes another's place | No Toast |

## States

| State | The photo | The panel |
| --- | --- | --- |
| Nothing changed | The JPG, or the edits saved earlier | "Reset edits" is off when no edit is set. The line about the first change stands on Light and Curve while the photo is on its JPG |
| Preparing the RAW file | The JPG, with its crop | The PanelNotice of a wait on Preset, Light and Curve. The pictures are empty, and the sliders and "Auto" are off. "Crop photo" works |
| Waiting for an analysis | The JPG, with its crop | The same, with the other roll's progress |
| The RAW file failed | The JPG, with its crop | The PanelNotice of a failure with "Retry RAW file". Presets and tones stay off |
| The server can't say how far the RAW file is | The JPG, with its crop | The wait at first. After three failures in a row or 10 seconds, the notice of the failure with the server's message and hint, or "The server didn’t answer.", and "Retry RAW file". It goes by itself when the server answers |
| A saved preset or tone, and the RAW file is not ready | The JPG with the saved crop. Not the saved look: this view draws a preset and tones from the RAW file alone. The other screens show a quick version of saved tones meanwhile | The same notice with one more fact: "The saved edit is kept. It shows once the RAW file is ready." The controls show the saved values and are off, the chosen preset among them. "File" is the JPG, and "Preset" the saved one |
| A saved preset or tone, and the RAW file failed | The same | The notice of the failure, with "The saved edit is kept. It can’t be shown now." The controls as above |
| The JPG and the RAW file can't be lined up | The RAW file, with its preset and its tones | The PanelNotice "Check the crop", on every tab and in crop mode, while the RAW file is on show. All controls work. |
| Some LUTs of this camera are damaged | The same as without: the presets that are whole can be chosen | The PanelNotice "Check the presets" on the Preset tab, above the pictures. With every one damaged the line "Preset" reads "Off: damaged on the server" |
| No RAW file | The JPG or the HEIC | "Preset" is "Off: no RAW file" and its tab says why. Tones and crop work |
| A RAW file from another camera | The JPG, then the RAW file's plain render | "Preset" is "Off: another camera" and its tab says why, before the RAW file is ready too. The notice on Light and Curve then says "Tones wait. Crop works now.", for no preset waits |
| A RAW file alone | The preview inside the RAW file, with its crop, until the RAW file is prepared | As preparing, then "None". "File" is the RAW file all along |
| Showing the original | The camera's JPG, whole and in its own proportions, with the line above it. Nothing of the RAW file is under it | "Show original" is pressed. The sliders keep the edits' values |
| Showing what is clipped | The grey picture of the ClippingControls | "Show clipping" is pressed |
| Changes not saved | As edited | The head counts them |
| Saving | As edited | "Saving…" with `aria-busy="true"` in the primary's place, at full colour. The controls rest until the server answers. Cancel and Esc leave the view, from crop mode too, and the save goes on |
| A save that failed | As edited | The PanelNotice of a failure at the top of every tab, crop mode included. Every change is still set, and "Save edits" tries again |
| "Auto" or A got no exposure | As it was | The PanelNotice of a failure at the top of every tab: "The exposure of DSCF4133 wasn’t set." It goes at the next change |
| Another tab saved first | As edited | The same notice, with what happened. Nothing is written over in silence: a second "Save edits" puts these changes in the place of the other tab's |
| A photo that the browser can't draw | The camera's JPG, whole, with "Showing the original, the camera’s JPG" above it, in crop mode too. The crop's frame is absent, for it would lie on a photo without the edits | The PanelNotice of a failure at the top of every tab, crop mode included, with "Try again". The controls keep their values and work, and "Save edits" saves them |

- **While a saved edit can't be shown,** a crop can still change, and Save edits saves it with the saved preset and tones as they were. "Reset edits" works, and takes them off.
- **Show original and Show clipping** are never on together: the one takes the other's place. Any change of the edits ends "Show original".
- **Edit is absent** on a video, on a roll past review and between the two presses of ApproveRoll, as Keep shot is. ⇧E on a video says "Videos aren’t edited."

## Leaving

- **Save edits** goes back to where ⇧E was pressed, with the shot focused, and the Toast says "Saved the edits on DSCF4133." with Undo. Saving does not keep the shot.
- **Cancel** goes back at once with nothing saved (mockup `261216-edit-view`, option 4A). The Toast says "Discarded 3 changes on DSCF4133.", and its Undo opens this view again with the changes. No dialog asks first.
- **A save that fails after the reader left** says so in the Toast, on whatever page they are on, with "Open edits". The edits are there again.
- **Reset edits** takes every edit off and stays in the view, with Undo. In crop mode it stays in crop mode, and so does its Undo. It is saved like any other change.

## Keys

| Key | In the view | In crop mode |
| --- | --- | --- |
| ← → (H L) | Move the chosen slider one step, with ⇧ five | ← → move the crop, or the slider in focus |
| ↑ ↓ (K J) | The slider or preset before or after | ↑ ↓ move the crop |
| P, T | The Preset tab, the next tab | |
| S, V, H | | Straighten, Vertical, Horizontal |
| A | Auto exposure, on every tab | The next ratio |
| O | | Swap portrait and landscape |
| ⌫ | The chosen slider back to 0, or to the preset's point | Reset the crop |
| R | Crop | Turn the photo a quarter clockwise |
| C, `\` | Show clipping, show the original | |
| ⌘Z or Z | Undo one change | Undo one move, turn, ratio or straighten |
| ⇧⌘Z or ⇧Z | Redo it | Redo it |
| ⇧R | Reset the edits | |
| ⏎, Esc | Save, cancel | Apply, back |

- The review's keys rest here: no shot is kept, rated or moved to. `?`, `/`, ⌘K and ⇧T work as everywhere.

### Undo and redo

- **One step is one change.** A drag, or a quick run on one slider, is one step.
- **Crop mode has steps of its own,** one move, turn, ratio or straighten at a time. Undo never leaves the mode. Outside it, "Apply crop" is one step: Undo takes back the whole crop.
- **Neither says anything,** because the change shows in place. With nothing left the Toast says "Nothing to undo." or "Nothing to redo.", and in crop mode "Nothing to undo in this crop." or "Nothing to redo in this crop."
- **A new change after an undo** ends what Redo can put back.
- **After "Save edits"** the whole save is one step of the roll (Toast).
- The keys at the foot list "⌘Z Undo", in crop mode too. Redo is in the ShortcutSheet.

### Where the keys go

The parts of this view refer to these rules, and none has its own.

1. **The view has the focus as it opens:** the view itself, and no tab or Button in it. It draws no ring. The chosen slider's mark says what ← → move.
2. **A click or a tap on a tab, a preset, a ratio or a Button gives the focus back to the view.** So ← → move the chosen slider and ⏎ saves, whatever was pressed last.
3. **A control that was reached with Tab keeps the focus,** with its ring. There ← → and ⏎ are its own: ← → go to the next tab, preset or ratio, and ⏎ presses a Button. Tab on a slider also chooses it.
4. **What a hand sets by moving or typing keeps the focus from a press too:** a slider, a point of the curve, a handle of the crop and a NumberField. The arrows go on from where the hand stopped, and ⌫ is for that one. ⏎ still saves, or applies in crop mode. In a NumberField ⏎ ends the typing first.
5. **In crop mode the crop stands in for the view.** It has the focus as the mode opens and gets it back after a press, so the arrows move it and ⏎ applies. S, V and H put the focus on their slider. As the mode ends, the view has the focus again.

## On a phone

- **The head** is 36px Buttons without keys. A row under it, over a `line` rule, has the shot's number, the file on show and what is not saved.
- **The photo** takes the room that is left, 200px at least, with `space-3` round it.
- **Five tabs:** "Preset", "Light", "Curve", "Clipping", "Crop", with only the chosen part under them. The Crop tab is crop mode. Another tab applies the crop, so there is no "Apply crop". The three sliders have no hint in sight. "Turn photo", "Swap to portrait" and "Reset crop" stand under them, two in a row. "Auto" is 36px tall, without a key.
- **Cancel leaves the view from the Crop tab too,** as from any other. The crop goes with the other changes, and Undo in the Toast brings all of them back. "Reset crop" takes off the crop alone. With a keyboard in a narrow window, Esc still goes back to the tab before with the crop as it was.
- **Presses:** each tab, ratio and Button is 36px tall and takes a press over 44px, and so does the Toast's Undo at 26px.
- **The bar** at the foot is "Show original" and "Reset edits", in the PhoneActionBar's look.
- No slider is marked as chosen: a thumb moves the one that it touches.
- The Toast stands above the panel.

## By keyboard and by ear

The view is a page with one heading, the shot's name. The focus starts on the view, whose name is that heading, and comes back to the shot on leaving. What is not saved, the line above the photo and a wait are live and polite. A failure is said at once.

## Never

A question before Cancel. A slider that a press switches off without a reason beside it. A tag, a mark or a size on the photo. A real preset's name in a picture of this system. The words that the voice bans for work on a RAW file: it is "prepared".

## You provide

The photo and its files, the edits as they are saved, the presets for its camera, how far the RAW file is, whether the JPG and the RAW file could be lined up, and the actions to save and to leave.
