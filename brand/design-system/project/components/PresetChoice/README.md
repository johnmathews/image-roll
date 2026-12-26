This photo under every preset, in small pictures, to choose one by looking.

## Use

- On the EditView's Preset tab (mockup `261226-edit-raw-and-presets`, option 2A). A name says little about a photo, and a picture of this photo says it at once.
- **The choices** stand two in a row, `space-1` apart, with `space-1` round them for the focus ring. "No preset" is the first, then the presets in the order of the PresetsScreen.
- **Each choice** is a small picture, 3:2 with `radius-xs` corners, and the name under it in `caption`, cut with an ellipsis when it is too long. It has `space-1` of padding and a 1px border that nobody sees until it is chosen.
- **The chosen one** has a `tile` fill and an `ink` border. It is no main action, so it never takes `accent`.
- **Each picture** shows what a press gives: the preset with its own sliders and points, and this photo's own exposure and contrast. "No preset" shows the camera's JPG or HEIC while no tone is changed, and the RAW file in Lightroom's default look after that, or from the start when the shot has a RAW file alone. The crop is left out.
- A press puts the preset on the large photo at once. It counts as one change.
- **More than six** make the part of the panel scroll. The chosen one is in view when the tab opens.
- **Under 640px** the choices are one row, 106px each, that scrolls sideways. A choice that is cut at the edge says that there are more.

## States

| State | Shows |
| --- | --- |
| Hover | A `tile` fill |
| Focus | A solid 2px `focus` ring at a 2px offset |
| The RAW file is not ready, or it failed | The PanelNotice above. Every picture is an empty place with a 1px `line` edge, and every choice is off, its name at 40%. The saved preset stays the chosen one, with its `tile` fill and `ink` border |
| No RAW file, or a camera that no preset fits | The PanelNotice alone. No choice shows, for none can act |

## By keyboard and by ear

A radio group named "Preset". Tab reaches the chosen one, and the arrows move the choice and choose at once. A screen reader hears the name, never the picture. P goes to its tab from anywhere in the EditView. After a click or a tap the focus goes back to the view, by the EditView's rules (Where the keys go).

## Never

A picture of another photo. A badge, a score or a verdict on a choice: the PresetsScreen has those. A preset that is not made for the photo's camera.

## You provide

The presets with their names, which one is chosen, a small picture for each, and whether the RAW file is ready.
