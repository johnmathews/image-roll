# Log out, Settings and Profile at the foot of the side column

**Question:** what sits at the foot of the side column for Profile, Settings and Log out, and where
they go below 1000px and on a phone (question 1); and what the Profile and Settings screens hold,
as two pages or one (question 2). The owner's words, 2026-12-13: "also we need a `log out` and
`settings` and `profile` section in the bottom of the sidebar. the `profile` section should let me
change my password." Decided already: the new password is stored in the catalogue (the build gets
an ADR), and changing it logs out every other session. Stays as it is: the roll list, the "Search
and commands" hint, the contact sheet, the LoginScreen, and "Log out" in the command palette
(call 33).

**Status:** decided (2026-12-14): A for the sidebar (three rows), A for the screens (separate Profile and Settings pages).

**Link:** https://claude.ai/artifact/K2jd5nvT6pZpR6GJyUZiAz (private, published 2026-12-13; slug `920281a7-6b9d-4dd2-87cc-b32e6abaa677`).

## Options

The owner answers with two letters, one per question.

### 1. The foot of the side column

- **A. Three rows above the hint.** Profile, Settings and Log out, one row each, drawn as the
  RollList's rows (`body`, `ink`, a `tile` hover, and the current roll's `tile` fill and `accent`
  marker on the page that is open), under a `line` rule. Below 1000px the top bar does not change:
  the rows sit at the foot of the "Rolls" screen, 44px tall on a phone. Cost: Log out is one stray
  click away; on a phone it is two presses deep behind "Rolls"; the side column loses about 100px
  of rolls.
- **B. One account row that opens a menu.** The user name in `code`, and under it "Profile,
  settings, log out" in `caption` and `ink-secondary`. A press, ⏎ or Space opens a menu above the
  row, drawn as the CommandPalette is (`panel`, `control-border`, `radius-lg`, `shadow-overlay`,
  the highlighted item a `tile` fill with the `accent` marker): "Logged in as demo", Profile,
  Settings, a `line` rule, Log out. ↑ and ↓ move, ⏎ runs, Esc closes and gives focus back to the
  row. Below 1000px the top bar gains a third quiet Button, "Account", with the same menu under it,
  its rows 44px tall on a phone. Cost: Profile and Settings are two presses away, and the menu is
  a new pattern for the system.
- **C. Three glyph buttons in a row.** A person, a gear and a door with an arrow, 28px quiet
  buttons with accessible names, the name shown in a small label on hover and focus. Below 1000px
  the same three sit in the top bar. Cost: it breaks "a button that is only a glyph" (Button,
  Never) and "a glyph always sits beside its word" (Foundations, Glyphs), needs three new glyphs,
  and the gear and the door are a guess until the label shows.

Recommended: **B.** One quiet row keeps the roll list as the side column's content, says who is
logged in, and puts Log out behind a deliberate second press. It is the only option that puts the
account in the same place on a phone as on a desktop, one press from any screen. Every item is
also a palette command, so the keyboard needs no menu.

### 2. The Profile and Settings screens

- **A. Two pages.** **Profile:** the user name (from the settings file), where the password came
  from ("The one set in the settings file", then "Changed here on 2026-12-13 at 14:02"), and the
  form "Change password". **Settings:** the theme for this browser (the one thing changed here,
  with the palette's words, "Switch to light theme"), then the server's facts with a note, as a
  list, on where they come from and how to change one: the photos folder, the Immich server and
  whether it answered when the page opened, the Immich API key (set or not, never shown), the
  documentation server (not set until its search is built), the 14 days before rejected shots are
  deleted, and how long a session lasts. Each fact names the setting that changes it. Cost: two
  menu items where one would do; Settings is a page the owner can only read.
- **B. One Account page.** The same parts on one page, in that order, with "Log out" and a line on
  what it does at the foot. The menu holds Account and Log out. Cost: a long page, the server's
  facts three phone screens below the form, and the one thing the owner does mixed with facts they
  only read.

Recommended: **A.** Each page does one job and stays short; the password form is the first thing
on Profile on every width.

**Log out** in every option: no question asked. It ends the session in this browser and shows the
LoginScreen as it is today, focus in "User name"; logging in again opens where the reader was.
Nothing is lost and the way back is one form, so a confirmation would only add a press. A logout
the server did not confirm keeps today's InlineError, "The logout didn't work.", with "Retry log
out".

## The colour

No new colour and no new pairing: the rows, the menu, the pages and the form use pairs the gate
already measures. The result of a password change is a plain note on `panel`, with no glyph: green
is for a kept shot only, and nothing failed. A failure is an InlineError. "Didn't answer" beside
the Immich server is `error-ink` with the error glyph, because a check failed.

Measured on the page (dark, light):

| Pair | Minimum | Dark | Light | Where |
| --- | --- | --- | --- | --- |
| `ink` on `panel` | 4.5 | 15.0 | 16.6 | 1A rows, 1B row and menu, notes |
| `ink` on `tile` | 4.5 | 13.8 | 13.5 | hover, the open page, the highlighted item |
| `ink-secondary` on `panel` | 4.5 | 7.4 | 7.2 | 1B's second line |
| `ink-secondary` on `tile` | 4.5 | 6.8 | 5.8 | 1B's second line on the open row |
| `accent` on `tile` | 3 | 8.1 | 4.9 | the marker on the open page and the highlighted item |
| `control-border` on `panel` | 3 | 3.9 | 4.0 | the menu's edge |
| `ink` on `panel`, as a graphic | 3 | 15.0 | 16.6 | 1C's glyphs |
| `ink` on `canvas` | 4.5 | 15.8 | 15.3 | the pages' facts |
| `ink-secondary` on `canvas` | 4.5 | 7.8 | 6.6 | field labels, the hint, where a fact is changed |
| `control-border` on `canvas` | 3 | 4.1 | 3.6 | the fields' edges |
| `on-accent` on `accent` | 4.5 | 9.1 | 6.1 | "Change password" |
| `error-ink` on `panel`, on `canvas` | 4.5 | 9.6, 10.1 | 6.8, 6.3 | an error's first line; "Didn't answer" |
| `focus` on `panel`, on `canvas` | 3 | 8.8, 9.3 | 6.1, 5.5 | the focus ring |

## The words

| Where | Says |
| --- | --- |
| 1B's row | `demo`, then "Profile, settings, log out" ("Account, log out" with 2B) |
| The menu | "Logged in as `demo`", "Profile", "Settings", "Log out" |
| The top bar below 1000px (1B) | "Account" |
| The palette | "Open profile" and "Open settings" under Go to; "Log out" under Login, as today |
| Profile's head | "Profile", then the user name in `title-1`; "Back to contact sheet" with Esc |
| Settings' head | "Settings", then `image-roll 0.1.0` in `title-1` |
| The form | "Current password", "New password" with "At least 15 characters." under it, "New password again", "Change password"; "Changing…" while sent |
| A failure | "The password wasn't changed." then one of: "The current password is wrong. Type it again, then change the password." · "The new password has 9 characters. It needs at least 15." · "The two new passwords aren't the same. Type the new password in both fields again." · "A field is empty. Fill in all three, then change the password." |
| Held back | "The password change is paused." then why and the seconds left, as the LoginScreen says them |
| No answer | "It isn't known whether the password changed." "The server didn't answer. Check that image-roll is running on the server. Then log in elsewhere with the new password to see whether it took." |
| The result | "Password changed." then a list: "This browser stays logged in." · "Every other browser and device is logged out." · "Each of them logs in again with the new password." |
| The password fact | "The one set in the settings file" / "Change it below. The catalogue then holds it."; after a change "Changed here on 2026-12-13 at 14:02" / "The catalogue holds it now. The settings file's password no longer logs in." |
| Settings' note | "Set on the server, not here", then: "image-roll reads them from its settings file, `/etc/image-roll/image-roll.env`." · "To change one, edit that file on the server, then restart image-roll: `sudo systemctl restart image-roll-web.service`" |
| A fact's source | "Change it in the settings file: `IMAGE_ROLL_PHOTOS_ROOT`" (and `IMAGE_ROLL_IMMICH_SERVER`, `IMAGE_ROLL_IMMICH_API_KEY`, `IMAGE_ROLL_LOGIN_USER`); "Fixed in image-roll." for the 14 days and the sessions |
| Immich | "Answered at 14:02." or "Didn't answer at 14:02." with "An upload started now would fail. Approved shots wait in the outbox." |
| 2B's foot | "Log out", "Ends the session in this browser. Other browsers stay logged in." |

## Notes on the drawing

1. **The data.** The user name is the local stack's `demo`. The Immich server is
   `https://photos.example.org`, a reserved example name. The photos folder is the config's own
   example, `/mnt/photos`. The settings file path and the unit name are the runbook's (§4).
2. **The length rule.** At least 15 characters and nothing else asked: NIST SP 800-63B (revision
   4) asks for 15 where a password is the only factor, and no rules on kinds of characters. The
   server sets a generous maximum of its own; the screen does not show it.
3. **What the browser checks.** Empty fields, the length and the match, before sending. The
   server checks all three again and the current password, which counts toward the login's
   failures (`LoginThrottle`), so the form is no way round the wait.
4. **Logging out the other sessions.** The session is a signed cookie with no server record, so
   the build needs a session generation in the catalogue that the cookie carries and a password
   change raises, and a new cookie for this browser. The screen therefore names no count of
   sessions. This belongs in the build's ADR.
5. **The password's source.** Once changed in the app, the catalogue's hash logs in and the
   settings file's no longer does. The build's ADR says how the owner resets a forgotten
   password on the server (a CLI command), and the runbook gains it.
6. **The documentation server.** No setting exists yet; the Settings page says "Not set" until
   the documentation search is built, and names its setting then.
7. **Accessibility for the build.** 1B: Reka UI's `DropdownMenu`; the row is its trigger with
   `aria-haspopup="menu"` and `aria-expanded`; the highlighted item takes focus and is drawn as
   the palette's highlighted row, with no separate ring, as the palette does. The open page's row
   carries `aria-current="page"` (1A) or the same marker (1B). The form: each field's hint is tied
   with `aria-describedby`; the failure is a `role="alert"` InlineError above the form; the result
   is a `role="status"` note. A page's title takes focus when it opens. 1C would need a name on
   each glyph (`aria-label`) and a label shown on focus.
8. **Keys.** No single key is proposed: P, S and the like already mean other things on the
   sheet. The palette reaches each item. On a page Esc goes back to the roll that was open.

## What the pick adds to the design system (before any code)

- **1A:** AppShell's README and preview gain the three rows and their place in the Rolls screen.
- **1B:** AppShell gains the account row and the top bar's "Account"; a new component,
  AccountMenu (README and preview, both themes, the 44px phone rows).
- **1C:** three glyphs in the assets, and the Button and Foundations rules on glyph-only buttons
  changed, with a numbered call.
- **2A:** two new screens, ProfileScreen and SettingsScreen, each with a README and preview; a
  facts list (name, value, where it is changed); TextField gains a hint line under the field; the
  result note joins InlineError's README as its plain sibling (or reuses NotInImmich's note).
- **2B:** one screen, AccountScreen, with the same parts.
- **Every option:** the copy joins `frontend/src/lib/copy.ts`; the palette's Go to gains "Open
  profile" and "Open settings"; `docs/brand-design.md` §10 gains numbered calls for where the
  account sits, the length rule, and why the result takes no colour; `docs/brand.md` §4 lists this
  mockup; the password change gets its ADR and a line in `docs/adr/in-force.md`.

## Decision

**Question 1: A, three rows** (Profile, Settings, Log out) above the search hint, not the recommended B. Below 1000px they sit at the bottom of the Rolls screen. **Question 2: A**, a Profile page with the password change and a Settings page with the theme and the read-only facts. New passwords need at least 15 characters. Log out does not ask to confirm.

The owner's words, 2026-12-14: "4. a. then, next section (profile and settings screen) a. also". Asked which A meant for the sidebar: "A: three rows". Asked about the 15-character minimum: "Yes, all recommended".

## Rounds

- **1, 2026-12-13:** the first options, 1A, 1B and 1C, and 2A and 2B.
- **Decided, 2026-12-14:** see Decision.

## How this mockup is built

`index.html` is the page. `proto.js` (window.ACC) draws every screen from a small state, and
`proto.css` holds the account's parts; `try.html` is the same code, live, with switches for the
options, Immich's answer and the theme (log in again with `demo` and `demo-password`; a changed
password holds until the page reloads). `screen.css`, `screen.js` and `photos.js` are links to the
files in [`../shared/`](../shared/README.md); the shared files still draw the withdrawn reject
state, so `proto.js` draws its own tiles with every shot that is not kept undecided.

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261213-account-settings-profile
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261213-account-settings-profile/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```

Open `dist/preview.html` or `dist/try.html` in a browser.
