What a panel waits for, what failed in it, why a part of it is off, or what to check, said where the work is.

## Use

- At the top of a panel's part, straight under the tabs, as wide as the panel. The EditView is its place.
- Its form is the message's: a heading in `label`, then one fact per bullet in `body` (foundations, Lists). `radius-md` corners, `space-2` above, `space-3` at the sides and under it. The parts stand `space-1` apart.
- It says in one of its facts what still works: "Crop works now."
- What it is about stays under it and is off: the sliders with the names and values at full colour, the presets with empty pictures.

## The four kinds

| Kind | Looks | When | Says |
| --- | --- | --- | --- |
| A wait | A `notice` fill with `on-notice` for all of it, the bullets too | Work for this panel is under way on the server, or stands in line | "Preparing the RAW file" · "It takes about a minute, once for each photo." · "Presets and tones wait. Crop works now." |
| | | An analysis runs first | "The RAW file waits for an analysis" · "The server is analysing another roll: 64 of 112 shots." · "The RAW file comes next, by itself." · "Presets and tones wait. Crop works now." |
| A failure | `panel` with a 1px `line`, the heading in `error-ink` with the error glyph | A RAW file that could not be prepared | "The RAW file couldn’t be prepared." · "The original is safe on the server." · "Crop still works." Then the server's reason in `caption`, and "Retry RAW file" |
| | | A server that doesn't answer about it | "The RAW file couldn’t be prepared." · "The server didn’t answer." · "The original is safe on the server." · "Crop still works." / "Check that image-roll is running on the server." Then "Retry RAW file" |
| | | A save that failed | "The edits on DSCF4112 weren’t saved." · "The server didn’t answer." · "They are still here, as you set them." / "Check that image-roll is running on the server, then save again." |
| | | "Auto" or A got no exposure, on every tab | "The exposure of DSCF4112 wasn’t set." · "The slider is where it was." Then the server's reason in `caption`, or "The server didn’t answer." as the first fact. It goes at the next change |
| | | Another tab saved first | "The edits on DSCF4112 weren’t saved." · "They were changed in another tab since you opened them." · "They are still here, as you set them." / "Save again to put yours in their place." |
| | | The browser could not draw the photo | "The edits on DSCF4112 can’t be shown." · "The browser couldn’t draw them." · "The original is safe on the server." · "The edits are still here, as you set them." Then "Try again". When the preset went from the server the first fact is "Its preset is not there any more." With damaged LUTs it is "Its preset can’t be used now.", with "Check the presets" under it. |
| Off for a reason | `panel` with a 1px `line`, the heading in `ink` | The photo has no RAW file | "Presets need a RAW file" · "IMG_0127 has only a HEIC file." · "Tones and crop work on it." |
| | | Its RAW file is from a camera that no preset was made for | "No preset fits this camera" · "The presets are made for another camera." · "DSC_0412 is from a NIKON D3500." · "Tones and crop work on it." Before its RAW file is ready the last fact is "Crop works now. Tones need the RAW file first." |
| A thing to check | As off for a reason | The JPG and the RAW file could not be lined up, and the RAW file is on show. | "Check the crop" · "The JPG and the RAW file of DSCF4116 couldn’t be lined up." · "The RAW file may show a little more or less of the scene." · "Presets and tones work." |
| | | Some LUTs of this camera are damaged on the server, on the Preset tab | "Check the presets" · "The server has damaged LUTs for this camera." · "A preset with a damaged LUT isn’t in the list." · "Tones and crop work." Then the server's reason in `caption`, which names the presets. Before the RAW file is ready the last fact is "Crop works now. Tones need the RAW file first.", and the reason is not there yet. It takes the place of "No preset fits this camera" when every LUT is damaged |

## What changes in the words

- **A saved preset or tone that can't be shown yet** adds a fact before the last one. In a wait: "The saved edit is kept. It shows once the RAW file is ready." After a failure: "The saved edit is kept. It can’t be shown now."
- **No preset fits the camera:** a wait says "Tones wait. Crop works now." The Preset tab has its own reason in place of the wait and the failure.
- **"Crop still works."** names no file, for the shot may have a JPG, a HEIC or a RAW file alone.
- **"Has only a HEIC file"** names the kind that the shot has: "only a JPG file".

## States

- **A wait** has no bar and no clock: the server knows no share of a render. It goes when the work is done, and what was off comes on in the same moment.
- **A failure** stays until it is retried or the save works. "Try again" draws the photo once more, and asks the server first which presets it has. "Retry RAW file" turns it into the wait again. When the server could not say how far the RAW file is, the notice also goes by itself at its next answer.
- **Off for a reason** never goes: nothing failed, so there is nothing to retry and no glyph.
- **A thing to check** stays while it is true: while the RAW file is on show, or until the preset check has run again. It has no glyph: nothing failed that the reader can retry.
- A failed save, a drawing that failed and a wait can stand together, in that order.

## By keyboard and by ear

A wait and a thing to check are `role="status"` and a failure is `role="alert"`, so all are said as they come. The focus stays where it was. When a wait ends, a screen reader hears "The RAW file is ready."

## Never

`notice` on a failure or on a part that is off for good. A notice on the photo: the photo stays clear. Text that fades while the reader waits. A spinner.

## You provide

The kind, the heading, the facts, and for a failure the server's reason and what to do.
