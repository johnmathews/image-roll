The keys for the current screen, always in view along the bottom.

## Use

- A row of hints under a `line` rule, with `space-2` above and below and `space-5` at the sides.
- Each hint is one or two Keycaps and a verb in `caption` and `ink-secondary`, `space-1-5` apart. Hints sit `space-4` apart and wrap onto a second row when they must.
- The verb stands alone, because the key acts on the focused shot: "Keep", "Reject".
- Shown at 640px and wider. Below that the PhoneActionBar takes its place.
- Undo is absent on purpose. The Z key shows on the Toast while there is something to undo.

## States

| Screen | Hints |
| --- | --- |
| Contact sheet | J K Move, P Keep, X Reject, E Edit, ⏎ Open, ⌘K Commands |
| Shot detail view | J K Next and previous, P Keep, X Reject, E Edit, Esc Back, ⌘K Commands |
| An approved roll | Keep, Reject and Edit are absent |

A hint is listed only when its key works. Edit is the one exception: its hint shows at 40% opacity and is marked `aria-disabled="true"`, because E answers with "Edit is coming. Nothing changed." and does nothing else. A faded hint is below 4.5:1, which the contrast rule allows for a control that is switched off.

## You provide

The screen's keys and their verbs.
