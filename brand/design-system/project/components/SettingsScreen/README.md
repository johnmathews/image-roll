The settings image-roll runs with, each with the setting that changes it, and the one thing this browser changes: the theme.

## Use

- Opened by the Settings row of the AppShell, by G then S, or by "Open settings" in the CommandPalette. Its address is `/settings`. The side column stays, with the Settings row marked.
- **The head**, as the ProfileScreen's: "Settings" in `caption` and `ink-secondary`, then `image-roll 0.1.0` in `title-1`, which takes focus when the page opens. "Back to contact sheet" with its Esc Keycap at the right; it and Esc go back to the roll that was open last.
- **The page:** the ProfileScreen's padding, sections and facts list.
- **This browser:** one fact, "Theme": "Dark" or "Light", then a secondary Button with the palette's words, "Switch to light theme", and "Kept in this browser only. The command palette switches it too."
- **The server:** first a note, drawn as the result note (InlineError's plain sibling) with no `role`: "Set on the server, not here", then the list "image-roll reads them from its settings file, `/etc/image-roll/image-roll.env`." · "To change one, edit that file on the server, then restart image-roll: `sudo systemctl restart image-roll-web.service`". Then the facts:

| Fact | Value | Where it is changed |
| --- | --- | --- |
| Photos | the folder, in IBM Plex Mono: `/mnt/photos` | "Change it in the settings file: `IMAGE_ROLL_PHOTOS_ROOT`" |
| Immich server | the address in IBM Plex Mono, then "Answered at 14:02." in `caption`; or the error glyph and "Didn’t answer at 14:02." in `caption` and `error-ink`, then "An upload started now would fail. Approved shots wait in the outbox."; or "Not set." | "Change it in the settings file: `IMAGE_ROLL_IMMICH_SERVER`" |
| Immich API key | "Set. It is never shown." or "Not set." | "Change it in the settings file: `IMAGE_ROLL_IMMICH_API_KEY`" |
| Documentation server | "Set. Passages link to `https://documentation.itsa-pizza.com`." or "Not set. The search finds shots only." | "Change them in the settings file: `IMAGE_ROLL_DOCS_SERVER`, `IMAGE_ROLL_DOCS_TOKEN`, `IMAGE_ROLL_DOCS_LINK_BASE`" |
| Rejected shots | "Deleted 14 days after the upload finishes" | "Fixed in image-roll. No setting changes it." |
| Sessions | "End after 7 days unused, and 30 days after the login" | "Fixed in image-roll." |

- The server asks Immich when the page opens; the time is the reader's clock. The documentation server's address and token, the API key and every hash are never shown: the server never sends them.
- **The ShortcutBar** along the foot: Esc Back, ? Shortcuts, ⌘K Commands.

## States

| State | Shows |
| --- | --- |
| Loading | The head with "image-roll", and "Loading…" in `caption` and `ink-secondary` |
| Read | The two sections |
| Immich did not answer | The Immich fact's second line in `error-ink` with the error glyph, and what that means |
| The settings did not load | An InlineError: "The settings didn’t load." / "The server didn’t answer." · "Nothing has changed." / "Check that image-roll is running on the server." (or the server's reason), with "Retry settings". The theme still works |

## The colour

No new colour. "Didn’t answer" is `error-ink` with the glyph, because a check failed. "Answered" takes no colour. Every pair is one the gate measures.

## Never

A field that edits a server setting: the server's settings change in its settings file only. A secret, even part of one. `keep` or `accent` for a fact that is fine.

## You provide

The version, each fact with its setting, whether Immich answered and when, and the theme.

## In the app

`SettingsView.vue` at `/settings`, reading `GET /api/settings` once when it opens. `FactRow.vue` draws each fact.
