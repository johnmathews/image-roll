# The review requests of 2026-12-13: questions settled and mockups picked

> Purpose: what John decided about his review requests from the first real roll, for the run that builds them.

## 1. The open questions

1. **Search by tag or person:** left out for now. image-roll has no tags or faces, and Immich has them only for uploaded shots. A model-based analysis can add them later.
2. **Documentation search:** the image-roll server calls the documentation server's REST API (`/api/search`, and its chat endpoint for a written answer), not its MCP endpoint, because the app is not an agent. Over the home LAN, with the address and a service token injected by Ansible as settings. The public name sits behind Cloudflare Access, so an anonymous call from the server gets a login redirect. With no address set, the docs part of search is absent.
3. **Words:** a shot that is not kept is "discarded" during review and "rejected" once its roll is approved. "Not kept" goes.
4. **Password change:** the hash moves to a writable store in the catalogue. The settings file's hash is only the first password. The build needs an ADR.

## 2. The picks

Each mockup's README holds the options, the owner's words and the link to its private page.

| Mockup | Pick |
| --- | --- |
| `261213-keyboard-review-flow` | P or U moves focus to the next shot in order. E fills the app's window with the photo, and deciding there loads the next shot still large. Edit moves to ⇧E. The toast names the shot |
| `261213-shortcut-sheet` | `?` opens a shortcut sheet in columns with a filter. ⌘K stays the command palette and gains a "Keyboard shortcuts" row. New keys: ⇧A, ⇧J, ⇧K, ⇧T and G sequences |
| `261213-search` | One list, Shots then Docs, an Ask row on top for a question. Prefixes `docs:`, and `file:` or `image:` (two names for shots only). No recent searches. ⌘K is named Commands |
| `261213-account-settings-profile` | Three rows at the bottom of the sidebar: Profile, Settings, Log out. Separate Profile (password change, at least 15 characters) and Settings (theme, read-only facts) pages |
| `261213-lists-not-prose` | A heading and plain bullets for every message with several facts. "Rejected shots are deleted 14 days after the upload finishes" |

John added: the app can be driven entirely from the keyboard, and the mouse stays fully usable.

## 3. For the build

1. Each pick adds to the design system first (each README's "What the pick adds"), then the code.
2. The password store and the documentation server settings each need an ADR, and logging other sessions out needs a session counter in the catalogue (sessions today are signed cookies with nothing stored).
3. A forgotten password needs a reset command on the server, with a runbook entry.
