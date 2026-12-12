The button, in three kinds: primary for the one main action, secondary for the rest, quiet for getting about.

## Use

- All three are 28px tall with `space-3` of padding at the sides, `radius-sm` corners and the `label` type style.
- **Primary:** an `accent` fill with `on-accent` text. One per screen, and today there is one in the app: "Approve roll".
- **Secondary:** a 1px `control-border`, `ink` text, no fill. "Retry preview", "Undo", "Keep shot".
- **Quiet:** no border and no fill, `ink` text. "Back to contact sheet", and "Rolls" and "Commands" in the top bar.
- **With a key:** the Keycap follows the label, `space-2` away. "Undo" with Z.
- The label is a verb and its object, in sentence case.
- Two other heights exist: 26px inside a Toast and on a ShotTile, and 36px in the PhoneActionBar.

## States

- **Hover:** the primary fades to 88%. The secondary and the quiet take a `tile` fill.
- **Focus:** a solid 2px `focus` ring at a 2px offset.
- **Busy:** the label says what is happening ("Approving…") with `aria-busy="true"`, at full colour.
- **Disabled:** 40% opacity. Rare: leave a control out when it cannot act.

## Never

A `keep` or `reject` fill. A red button for a destructive action. A button that is only a glyph. Two primaries on one screen.

## You provide

The label and the action.
