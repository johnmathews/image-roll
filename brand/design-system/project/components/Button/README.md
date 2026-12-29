The button, in three kinds: primary for the one main action, secondary for the rest, quiet for getting about.

## Use

- All three are 28px tall with `space-3` of padding at the sides, `radius-sm` corners and the `label` type style.
- **Primary:** an `accent` fill with `on-accent` text. One per screen: "Approve roll" on the contact sheet, "Log in" on the LoginScreen.
- **Secondary:** a 1px `control-border`, `ink` text, no fill. "Retry preview", "Undo", "Redo", "Keep shot".
- **Quiet:** no border and no fill, `ink` text. "Back to contact sheet", and "Rolls" and "Commands" in the top bar.
- **With a key:** the Keycap follows the label, `space-2` away. "Undo" with ⌘Z, "Redo" with ⇧⌘Z. On a phone the Toast's two have no Keycap.
- **On the CardProgress band**, a `notice` fill: the text is `on-notice`, and the secondary's border is `on-notice` too. "Open roll" and "Dismiss message", 26px tall.
- The label is a verb and its object, in sentence case. A control that sets how the sheet shows names what it sets instead: "Kept only", "One group per row", "Suggestions". − and + stand alone after the words "Photo size", each 28px square, with a name for a screen reader.
- Three other heights exist: 26px inside a Toast and on a ShotTile, 36px in the PhoneActionBar, and 44px for "Log in" under 640px, where it is as wide as its panel.
- **The touch target under 640px.** A button in the top bar, the SheetHeader or the ShotDetail's head keeps its 28px and takes presses 8px above and below it, 44px in all. A 26px button on the CardProgress band takes them 10px above and below, 44px too. A 36px button takes them over 52px, the height of its bar. In the EditView a 36px button takes them over 44px, and so does the 26px Undo of its Toast. The button looks the same: only the area that takes the press grows. Rows of these buttons sit at least 16px apart, so two targets never overlap.
- **A tool**, one of a set of Buttons in rows (the ComparisonView's, the PresetsScreen's picker): `space-2` of padding at the sides, 28px tall, and under 640px 36px tall with presses 4px above and below, 44px in all. Its rows sit 8px apart. When it turns something on or marks the choice on screen, `aria-pressed="true"` gives it a `tile` fill and a `control-border` border.

## States

- **Hover:** the primary fades to 88%. The secondary and the quiet take a `tile` fill. On the `notice` band they take an `on-notice` fill with `notice` text instead (7.81:1 dark, 12.52:1 light): `tile` sits within 1.04:1 of `notice` in light and would not show.
- **Focus:** a solid 2px `focus` ring at a 2px offset.
- **Busy:** the label says what is happening ("Approving…") with `aria-busy="true"`, at full colour.
- **Acts while held:** "Hold to see without" on the DefineScreen, a secondary Button. While a pointer, a finger or the space bar holds it, `aria-pressed="true"` gives it the `tile` fill and the `ink` border of a toggle, and what it shows is on screen. It ends when the button is let go, and also when the window loses focus or a touch is cancelled. A long touch opens no menu and selects no text. ⏎ does nothing. The label begins with "Hold to", so nobody waits for a press to stay.
- **A toggle on its own:** "Show original" on the EditView, "Show clipping" of the ClippingControls, and "Kept only" and "One group per row" in the SheetHeader, secondary Buttons. While what it names is on screen, `aria-pressed="true"` gives it a `tile` fill and an `ink` border, as a chosen tab has, and the label stays the same. A tool in a row keeps its `control-border`: its neighbours and what it turned on say enough.
- **Disabled:** 40% opacity. Rare: leave a control out when it cannot act. "Log in" is switched off while the server holds logins back, and the message above it says why and counts the seconds left.

## Never

A `keep` fill. A red button for a destructive action. A button that is only a glyph. Two primaries on one screen.

## You provide

The label and the action.
