The frame every screen sits in: the roll list beside the sheet on a wide screen, and a top bar on a narrow one.

## Use

- **At 1000px and wider:** two columns. The side is 208px wide, on `panel`, with a `line` rule on its right. From the top it holds the app's name in `title-2`, the RollList, the account's rows, and at the bottom the two panels' keys, "/ Search" above "⌘K Commands", each in `caption` and `ink-secondary` with its Keycap.
- **The panels' keys** (mockup `261213-search`): "/ Search" opens the SearchPanel and "⌘K Commands" the CommandPalette. Each is a button drawn as a hint, 24px tall, `space-0-5` apart, with `space-2` of padding at the sides and a `tile` fill on hover, so a mouse opens either panel (brand design call 80).
- **The account's rows** (mockup `261213-account-settings-profile`, 1A): "Presets" (mockup `261223-preset-comparison`), "Profile", "Settings" and "Log out", one row each, above the hint, under a 1px `line` rule with `space-3` above the first row. They are drawn as the RollList's rows: `body` in `ink`, 28px tall, `space-1` by `space-2` of padding, `radius-sm` corners, a `tile` fill on hover. The page that is open takes the current roll's look, a `tile` fill and a 2px `accent` marker on its left, and `aria-current="page"`; no roll is current then. Presets, Profile and Settings are links to their screens (PresetsScreen, ProfileScreen, SettingsScreen). Log out is a button: it ends the session at once, with no question, and shows the LoginScreen. On a server with no login Log out is absent.
- **Below 1000px:** the side becomes a top bar on `panel` with a `line` rule under it. The app's name sits on the left. Three quiet Buttons sit on the right: "Rolls" opens the roll list as a screen of its own, "Search" opens the SearchPanel, and "Commands" opens the CommandPalette. The top bar does not change for the account: its rows sit at the foot of the "Rolls" screen, under their `line` rule, and are 44px tall under 640px.
- **Under 640px** each control of the top bar takes presses over the bar's full height, 44px: the app's name, "Rolls", "Search" and "Commands". None of them looks different (see Button).
- **The main column** holds, from the top: the CardProgress band while a card is copied, then the SheetHeader, then the ContactSheet or the ShotDetail, then the ShortcutBar (the PhoneActionBar below 640px). The band sits above every screen's own content, the roll list's screen and the shot detail included.
- In the app the shell fills the window. The `line` border and `radius-lg` corners in the preview only show where it ends.

## States

- **Before the first roll:** the list says "No rolls yet" in `ink-secondary`, and the main column holds the EmptyState.
- **With rolls:** the app opens on the newest roll that is in review.

- **Presets, Profile or Settings open:** its row has the marker and no roll is current.
- **A logout the server did not confirm:** the InlineError "The logout didn’t work." sits above the screen with "Retry log out" (call 33). The rows do not change.

## Never

A question before Log out: nothing is lost and the way back is one form. A glyph for a row. The rows in the top bar below 1000px.

## You provide

The rolls, which one is current, which account page is open, whether the server asks for a login, and the screen for the main column.

## In the app

An `<aside>` holding a `<nav aria-label="Rolls">`, a `<nav aria-label="Account">` with its rows in a `ul`, and a `<main>`. No Reka UI primitive is needed. The breakpoint is 1000px. `AccountRows.vue` draws the rows in the side and at the foot of the Rolls screen.
