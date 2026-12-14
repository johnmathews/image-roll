The keys for the current screen, always in view along the bottom.

## Use

- A row of hints under a `line` rule, with `space-2` above and below and `space-5` at the sides.
- Each hint is one or two Keycaps and a verb in `caption` and `ink-secondary`, `space-1-5` apart. Hints sit `space-4` apart and wrap onto a second row when they must.
- The verb stands alone, because the key acts on the focused shot: "Keep", "Clear".
- Shown at 640px and wider. Below that the PhoneActionBar takes its place.
- Undo is absent on purpose. The Z key shows on the Toast while there is something to undo.

## States

| Screen | Hints |
| --- | --- |
| Contact sheet | J K Move, P Keep, U Clear, E Full screen, ⏎ Open, ⇧E Edit, ⌘K Commands |
| Shot detail view | J K Next and previous, P Keep, U Clear, E Full screen, Esc Back, ⇧E Edit, ⌘K Commands |
| An approved roll, and between the two presses of ApproveRoll | Keep, Clear and Edit are absent |

A hint is listed only when its key works. Edit is the one exception: its hint shows at 40% opacity and is marked `aria-disabled="true"`, because ⇧E answers with "Edit is coming. Nothing changed." and does nothing else. A faded hint is below 4.5:1, which the contrast rule allows for a control that is switched off.

The LargeView draws its own bar in this style, with the shot's words on the left and its keys as buttons.

## The move after a decision

P keeps the focused shot and moves focus to the next shot in order, across groups, as J does. U clears the keep and moves on. On a shot already kept P changes nothing and moves on with no toast, and so does U on an undecided shot. On the last shot of the roll focus stays. Z puts focus back on the shot it undid. E opens the LargeView of the focused shot.

## You provide

The screen's keys and their verbs.
