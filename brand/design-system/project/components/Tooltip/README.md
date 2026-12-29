One or two sentences about a control, shown on hover and on keyboard focus.

## Use

- For what a control does and doesn't do, when its label can't say it and a line on the screen would be in the way (mockup `261229-rows-and-picks`). The one in use is on "Suggestions" in the SheetHeader: "These sliders set which photo the app suggests in each group. They hide no photo and change nothing you kept."
- **The box:** `panel` with a 1px `control-border`, `radius-md` corners and `shadow-overlay`. `space-2` above and below, `space-3` at the sides, 280px wide at most. No arrow.
- **The words:** `caption` in `ink`, whole sentences, in full colour. No title, no link, no button and no Keycap: a pointer can't be asked to travel into it.
- **Its place:** `space-2` under the control, from the control's left edge. It never leaves the window: where the right edge is too near it moves left until it is `space-2` clear, and where there is no room below it sits `space-2` above. In a window under 296px it is as wide as the window less `space-2` at each side, and its words wrap.
- It covers what is under it and moves nothing.

## States

| State | When |
| --- | --- |
| Closed | At the start |
| Open | The pointer has rested on the control for half a second, or the control has keyboard focus, at once |
| Closed again | The pointer leaves both the control and the tooltip, focus leaves, Esc is pressed, or the control is pressed |

- **Esc closes the tooltip and nothing else.** A second Esc does what Esc does on the screen.
- The pointer can move onto the tooltip without closing it, so a person who enlarges the page can read it.

## On a touch screen

A touch screen has no hover, so the tooltip does not show: a tap does what the control does. **So a tooltip never holds something a person must know before the press.** On a phone "Suggestions" opens a panel whose sliders each say what they measure, and once one moves, the panel's message says "Your keeps stay as they are." A screen reader on a phone still reads the words, as the control's description.

## Never

A tooltip on something that takes no focus. A tooltip that repeats the label. The one place for a consequence, an error or a reason why a control is off: those stand on the screen.

## You provide

The control and the words.

## In the app

Reka UI's `TooltipRoot`, `TooltipTrigger` and `TooltipContent`, with `collisionPadding` 8. The content has `role="tooltip"`, and the control names it with `aria-describedby` also while it is closed, so the words must be on the page: a hidden copy where the primitive renders them only when open.
