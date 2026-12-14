The account's own page: who is logged in, where the password came from, and the form that changes it.

## Use

- Opened by the Profile row of the AppShell, by G then P, or by "Open profile" in the CommandPalette. Its address is `/profile`. It fills the main column; the side column stays, with the Profile row marked and no roll current.
- **The head**, drawn as the SheetHeader's: "Profile" in `caption` and `ink-secondary`, then the user name in `title-1`, which takes focus when the page opens. At the right, the quiet Button "Back to contact sheet" with its Esc Keycap. It and Esc go back to the contact sheet of the roll that was open last, or to the opening page when none was. While any password field holds text, Esc and the keys that go elsewhere (G then a place, ⇧J, ⇧K) do nothing, so typed passwords are never thrown away by a key; the rows, the palette and the Button still leave (call 78, for John to confirm).
- **The page** under the head: `space-5` of padding (`space-3` under 640px), its sections `space-6` apart and at most 640px wide. Each section has a heading in `caption` and `ink-secondary`.
- **Login**, a facts list (below): "User name", the name in IBM Plex Mono, "Change it in the settings file: `IMAGE_ROLL_LOGIN_USER`". "Password", where it came from: "The one set in the settings file" with "Change it below. The catalogue then holds it.", or after a change "Changed here on 2026-12-13 at 14:02" with "The catalogue holds it now. The settings file’s password no longer logs in." A password reset on the server reads "Reset on the server on 2026-12-13 at 14:02".
- **Change password:** the message, then the form, a column at most 320px wide with its parts `space-4` apart: the TextFields "Current password", "New password" with the hint "At least 15 characters.", and "New password again", then the primary Button "Change password" at the left. Under 640px the column is as wide as the page and the button is 44px tall and as wide as the column.
- **The facts list:** a `dl` under a 1px `line` rule, each fact a row with a `line` rule below and `space-2` of padding above and below. The name sits in a 168px column in `body` and `ink`; the value beside it, then where it is changed in `caption` and `ink-secondary`, with a setting's name in IBM Plex Mono. Under 640px the name sits above its value. The SettingsScreen uses the same list.
- **The ShortcutBar** along the foot: Esc Back, ? Shortcuts, ⌘K Commands. Under 640px it is absent, as on every screen: a phone has no keys.

## The form

- The browser checks three things before it sends anything, in this order: no field is empty, the new password has at least 15 characters (and at most 1024), the two new passwords are the same. Characters are counted as the server counts them: an emoji counts once. The server checks all of them again, and the current password, which counts toward the login's failures: the form is no way round the login's wait.
- A failure is an InlineError above the form, `role="alert"`, "The password wasn’t changed." and one fact. Focus goes to the field to type again, and the fields that must be typed again are emptied.
- The result is the result note above the form, `role="status"`: "Password changed." then the list "This browser stays logged in." · "Every other browser and device is logged out." · "Each of them logs in again with the new password." Every field is emptied, and the password fact says where the password is now.
- While it is sent the button reads "Changing…" with `aria-busy="true"`, at full colour. The fields stay as they are, readable.

## States

| State | Message above the form | The fields |
| --- | --- | --- |
| Before a change | None | Empty. Focus is on the title |
| Sent | None | As typed. The button reads "Changing…" |
| A field is empty | "The password wasn’t changed." "A field is empty. Fill in all three, then change the password." | As typed. Focus is in the first empty field |
| Too short | "The password wasn’t changed." "The new password has 9 characters. It needs at least 15." | The two new ones are emptied. Focus is in "New password" |
| Too long | "The password wasn’t changed." "The new password has 1030 characters. It can have at most 1024." | As too short |
| Not the same | "The password wasn’t changed." "The two new passwords aren’t the same. Type the new password in both fields again." | As too short |
| The current password is wrong | "The password wasn’t changed." "The current password is wrong. Type it again, then change the password." | The current one is emptied and has focus |
| Held back | "The password change is paused." / "The current password is wrong." (or "This change wasn’t checked.") · "After 5 failed logins in a row, the server makes the next one wait." / "Type it again when the time is up." Then the seconds left, "4 seconds left", as the LoginScreen counts them | The button is switched off until the count ends. A wrong current password is emptied. Focus goes to "Current password", since the button that had it is off |
| No answer | "It isn’t known whether the password changed." / "The server didn’t answer." / "Check that image-roll is running on the server. Then log in elsewhere with the new password to see whether it took." | As typed |
| Changed | The result note | All empty |
| A server with no login | No form. The title reads "No login", and the user name fact "None. This server asks for no login." with "Set one in the settings file: `IMAGE_ROLL_LOGIN_USER`" | None |

## The colour

No new colour and no new pair. The result note takes no glyph and no colour: nothing failed, and green is for a kept shot only. A failure is an InlineError in `error-ink`. The pairs are those of the mockup's table: `ink` and `ink-secondary` on `canvas` and `panel`, `control-border` on `canvas` for the fields, `on-accent` on `accent` for the button.

## Never

A rule for kinds of characters (a digit, a capital): the length is the rule. A strength meter. The maximum on screen before it is passed. The number of sessions ended: the server keeps no record of them. A question before the change.

## You provide

The user name, where the password came from and when it changed, the length the server asks for, and the message.

## In the app

`ProfileView.vue` at `/profile`, a `<form novalidate>` with three TextFields; the hint is tied to its field with `aria-describedby`. `FactRow.vue` draws a fact of the list. The rows of the InlineError and the result note come from `copy.ts`.
