The frame every screen sits in: the roll list beside the sheet on a wide screen, and a top bar on a narrow one.

## Use

- **At 1000px and wider:** two columns. The side is 208px wide, on `panel`, with a `line` rule on its right. From the top it holds the app's name in `title-2`, the RollList, and at the bottom the hint "Search and commands" in `caption` and `ink-secondary` with its Keycap.
- **Below 1000px:** the side becomes a top bar on `panel` with a `line` rule under it. The app's name sits on the left. Two quiet Buttons sit on the right: "Rolls" opens the roll list as a screen of its own, and "Commands" opens the CommandPalette.
- **Under 640px** each control of the top bar takes presses over the bar's full height, 44px: the app's name, "Rolls" and "Commands". None of them looks different (see Button).
- **The main column** holds, from the top: the CardProgress band while a card is copied, then the SheetHeader, then the ContactSheet or the ShotDetail, then the ShortcutBar (the PhoneActionBar below 640px). The band sits above every screen's own content, the roll list's screen and the shot detail included.
- In the app the shell fills the window. The `line` border and `radius-lg` corners in the preview only show where it ends.

## States

- **Before the first roll:** the list says "No rolls yet" in `ink-secondary`, and the main column holds the EmptyState.
- **With rolls:** the app opens on the newest roll that is in review.

## You provide

The rolls, which one is current, and the screen for the main column.

## In the app

An `<aside>` holding a `<nav aria-label="Rolls">`, and a `<main>`. No Reka UI primitive is needed. The breakpoint is 1000px.
