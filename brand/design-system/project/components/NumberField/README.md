One whole number in a small field, with its name before it.

## Use

- For an exact value beside a control that sets the same value by hand: the tone in and the tone out of a point on the ToneCurve. It never stands alone: a value with nothing else to set it takes a TextField or a WeightSlider.
- **The name** stands before the field, `space-1` away, in `body` and `ink-secondary`: "In", "Out". One word.
- **The field** is 40px wide, as tall as the buttons beside it (28px), with a 1px `control-border` and `radius-sm` corners. The number is `code` in `ink`, at the right, so that two fields line up.
- No unit, no arrows in the field and no placeholder.
- **Under 640px** it is 52px by 44px and its text is 16px, so a phone does not zoom the page. The phone's number keys open.

## What is typed

- A number counts at once, so the photos follow while it is typed.
- A number with no room, such as one past the next point, counts as the nearest one that has. The field keeps what was typed until the reader leaves it or presses Enter. Then it shows the number that counts.
- When the number changes in another way, such as by Undo or Redo, the field shows the new one at once.
- An empty field changes nothing.

## States

- **Focus:** a solid 2px `focus` ring at a 2px offset.
- **Off:** 40% opacity, when the thing beside it has no such value to choose.

## By keyboard and by ear

- The up and down arrows change the number by 1.
- The field's name says the whole thing, because a listener doesn't see what it stands beside: "Point 1 of 2, in".
- A letter goes to the screen, for no number has one: ⌘Z or Z still takes back the last change, and ⇧⌘Z or ⇧Z puts it back.

## Never

A field for a share or a decimal. A message about the number: there is always a nearest one that counts.

## You provide

The short name and the whole name, the value, and the least and the greatest number.

## In the app

`NumberField.vue`, an `<input type="number">` in its `<label>`.
