# Front end

**Status:** active. **Last updated:** 2026-12-14. **Last verified:** 2026-12-14 ([end-to-end tests](../frontend/e2e/), against a demo roll). **Supersedes:** none. **Covers:** `frontend/`.

> Purpose
>
> How the review app in `frontend/` is built, run, tested and extended, for an engineer or agent
> changing a screen. The look, the components and the words come from the design system
> ([brand.md](brand.md)). The endpoints are in [api.md](api.md). The decision to build it this way
> is [ADR-0007](adr/0007-the-review-front-end-is-vue-3.md).

## 1. Run it locally

Four commands show the app on a demo roll of generated pictures. Node 26 (the version in `frontend/.node-version`; the `engines` range allows 22.18 and later) and uv must be installed.

```bash
uv sync            # from the repository root: makes .venv
cd frontend
npm ci
npm run demo
```

1. `npm run demo` builds the app, makes a fresh dataset in a temporary folder, loads the demo roll, starts `image-roll serve --demo-login` on a free port and prints the address. The app asks for the standard demo login: user name `demo`, password `demo-password`. It is for a server on this machine only ([api.md](api.md) §1.2). Ctrl+C stops the server and deletes the dataset. `PORT=8420 npm run demo` asks for a fixed port.
2. To work on the app with hot reload, run the API and the dev server side by side.

```bash
export IMAGE_ROLL_PHOTOS_ROOT="$PWD/.local/photos"
uv run image-roll init && uv run image-roll demo-roll
uv run image-roll serve --port 8420        # terminal 1, from the repository root
npm run dev                                # terminal 2, from frontend/, on port 5173
```

3. The dev server sends `/api` to `http://127.0.0.1:8420`. `IMAGE_ROLL_API` names another address. The API refuses a write whose `Origin` is another site ([api.md](api.md) §1), so the proxy in `vite.config.ts` sends the API's own host and origin with each request. The built app is served by the API itself and needs no proxy.
4. `image-roll serve` started by hand, as in step 2, runs with no login, and the app then shows no login screen and no "Log out" command. Add `--demo-login` to get the demo login there too. `npm run demo` and the end-to-end servers always start with it.
5. `npm run demo` and the end-to-end servers start `image-roll` from `.venv/bin`, the environment `uv sync` makes. They do not go through `uv run`, which checks the environment again before every command. After a change to `uv.lock`, run `uv sync` again. A missing `.venv` stops them with a message that says so.
6. `CARD=live npm run demo` also plays a card copy in the band at the top of every screen (§11): a made-up card of 1,844 files goes through the copy, the grouping and the analysis in about two minutes, then the roll reads as ready. `CARD=copying`, `removable`, `ready`, `stalled` or `failed` shows one state instead, held until Ctrl+C. The demo writes the progress records itself with `image-roll demo-card` ([api.md](api.md) §2.1), because only a real ingest or analysis writes them otherwise.
7. `UPLOAD=one npm run demo` shows the demo roll closed with one file not in Immich, in the note under the header (§12). `UPLOAD=many` leaves out 14 files, so the note shows the first 10 and "Show all 14 files", and `UPLOAD=none` leaves out nothing. The demo keeps the best shot of each burst and every single, approves the roll, and runs the real upload, archive and close with `image-roll demo-upload` ([api.md](api.md) §2.2), whose stand-in for immich-go contacts no server. The roll is then past review, so no shot can be decided on it.
8. `npm run demo` and the end-to-end servers hand `image-roll` no `IMAGE_ROLL_*` variable from the shell. They set `IMAGE_ROLL_PHOTOS_ROOT` to the temporary dataset and `IMAGE_ROLL_DEBUG=1`, and nothing else, so every other setting falls back to its default under that folder. The debug setting is there because a server with a login serves `/api/openapi.json` only with it ([api.md](api.md) §1.3), and the contract test reads that document. A dataset, a catalogue (`IMAGE_ROLL_CATALOGUE_DB`) or an Immich key that the shell names is never read or written. `demoEnv` in `e2e/support/demo.ts` builds that environment.

## 2. Commands

Run these from `frontend/`. CI runs the checks among them (`.github/workflows/ci.yml`, jobs `frontend`, `e2e-shard` and `e2e`). `package.json` also has `preview`, `lint:fix`, `test:watch` and `test:coverage`.

| Command | What it does |
| --- | --- |
| `npm run dev` | the dev server with hot reload |
| `npm run build` | the type check, then the build into `src/image_roll/web/static/` |
| `npm run build-only` | the build alone. The container image uses this one |
| `npm run type-check` | `vue-tsc` over the app, the unit tests and the end-to-end tests |
| `npm run lint` | ESLint, with the Vue accessibility rules |
| `npm run format:check` | Prettier. `npm run format` rewrites the files |
| `npm test` | the unit tests (Vitest) |
| `npm run test:e2e` | the build, then the end-to-end tests (Playwright, Chromium) |
| `npm run test:e2e -- --shard=1/3` | the build, then the first third of them, as one CI shard runs it |
| `npm run tokens:check` | fails when `tokens.css` or a font differs from the design system |
| `npm run tokens` | writes `tokens.css` and the fonts again from the design system |
| `npm run colours:check` | fails on a raw colour in `src/` |
| `npm run demo` | the built app on a real API with a fresh demo roll |

`npx playwright install chromium` fetches the browser once per machine.

## 3. Folder layout

| Path | Holds |
| --- | --- |
| `index.html`, `public/theme.js` | the page, and the script that sets the remembered theme before the first paint |
| `public/favicon.svg` | the tab icon: a copy of the design system's `assets/Icons/tab-icon.svg`. `opening.spec.ts` fails when the two differ |
| `public/fonts/` | the design system's fonts, copied by `npm run tokens` |
| `src/styles/tokens.css` | generated from `tokens.json`. Never edited by hand |
| `src/styles/main.css` | the roles mapped onto Tailwind utilities, and the few drawn pieces: the sheet's grid, the film band, the pencil strokes, the keycap |
| `src/api/` | `client.ts` is the one module that calls the API. `types.ts` holds the response shapes |
| `src/stores/` | `sheet.ts` holds the roll on screen: its shots, the focus, decisions, undo and approval. `rolls.ts` holds the roll list. `session.ts` holds who is logged in. `progress.ts` asks the server about card copies and counts the time left down |
| `src/lib/` | pure logic: reading order and row movement, the pencil paths, the command list, the keyboard map (`keymap.ts`), formatting, `card.ts`, which turns the server's progress records into the band's state, and `copy.ts` with every sentence the app says |
| `src/composables/` | the theme and the keyboard |
| `src/components/` | one file per design-system component, with the same name where Vue allows it. `ShortcutKeys.vue` draws a shortcut's keys with "or" and "then" for KeyCap |
| `src/views/` | one file per address: the contact sheet, the shot detail, the roll list, the opening page, the login screen, the unknown page |
| `src/router/` | the addresses, in history mode, and the rule that sends a reader with no session to the login screen |
| `src/__tests__/` | the unit tests |
| `e2e/` | the end-to-end tests. `e2e/support/demo.ts` starts the real server they run against, `e2e/support/global-setup.ts` builds the dataset each server copies, and `e2e/support/pipeline.ts` takes a roll through approve, upload and close with the real commands |
| `scripts/` | the token generator's wrapper and the raw-colour check |

The addresses are `/` (opens the newest roll in review), `/login`, `/rolls`, `/rolls/<name>` and `/rolls/<name>/shots/<id>`. `image-roll serve` answers each with `index.html`, so a reload works anywhere.

## 4. How the tokens get in

1. `brand/design-system/project/tokens.json` is the source. `npm run tokens` runs `scripts/design_preview.py` over it and writes `src/styles/tokens.css`: the colour roles in both themes, the spacing and radius scales, one class per type style and the font faces. It also copies the fonts to `public/fonts/`.
2. `src/styles/main.css` imports Tailwind, then `tokens.css`, then names each role as a Tailwind colour. `bg-canvas`, `text-ink-secondary` and `border-line` are the utilities a component uses. Tailwind's own palette is switched off, so `bg-red-500` does not exist.
3. Type comes from the generated classes: `title-1`, `body`, `caption`, `code`. Spacing uses Tailwind's scale, which is the tokens' scale: `p-3` is `space-3`.
4. Dark is the first theme. `data-theme` on `<html>` is always set, to `dark` unless the reviewer switched. The command palette switches it and `localStorage` remembers it under `image-roll-theme`.
5. Two checks hold this in place. `npm run tokens:check` fails when `tokens.css` or a font is stale. `npm run colours:check` fails on a hex colour, a colour function, a Tailwind palette class or a colour keyword anywhere in `src/`. `src/__tests__/checks.spec.ts` runs both on seeded input, so neither can stop failing unnoticed.

## 5. Keyboard map

The app is keyboard first, and every key has a pointer path too. `src/lib/keymap.ts` is the one keyboard map: every key's group, name, note and keycaps. The shortcut sheet lists it, and the shortcut bar and the command palette take their keycaps from it, so a new key is one entry there and its handler. `src/composables/shortcuts.ts` handles the keys: the screen's own keys once per screen, and the app's keys (`?`, G, ⇧A, ⇧J, ⇧K, ⇧T) once in `App.vue`, ahead of the screen's. No key runs while the reviewer types in a field, while the command palette or the shortcut sheet is open, or with ⌘, Ctrl or Alt held. A letter pressed with Shift is a key of its own (`shift+e`), so ⇧E is not E.

| Group | Key | On the contact sheet | In the shot detail | In the large view |
| --- | --- | --- | --- | --- |
| Moving | J or → | the next shot, across groups | the next shot | the next shot, large |
| Moving | K or ← | the previous shot | the previous shot | the previous shot, large |
| Moving | ↓ or ↑ | the shot below or above, by where the tiles sit | | |
| Deciding | P | keep the focused shot, then focus the next shot | keep the shot, then load the next | keep the shot, then show the next, large |
| Deciding | U | clear the keep, then focus the next shot | clear the keep, then load the next | clear the keep, then show the next, large |
| Deciding | Z | undo the last decision action, and focus the shot it undid | the same | the same |
| Deciding | ⇧A | Approve roll's first press, with focus on "Approve 17 shots": ⏎ approves, Esc cancels. "Approve and keep nothing" takes focus on Cancel | the same, on the contact sheet | the same: the view closes first |
| Deciding | ⇧E | "Edit is coming. Nothing changed." | the same | the same |
| Viewing | ⏎ | open the focused shot | | |
| Viewing | E | the large view of the focused shot | the large view of the shot | back to where E was pressed |
| Viewing | Esc | cancel the second step of Approve roll, or its second confirmation | back to the sheet, with the same shot focused | back to where E was pressed |
| Going to | G then R | the roll list | the same | the same |
| Going to | G then C | the contact sheet of the last roll open | the same | the same |
| Going to | ⇧J, ⇧K | the contact sheet of the next or previous roll, in the roll list's order | the same | the same |
| App | ? | the shortcut sheet | the same | the same |
| App | ⌘K, Ctrl+K | Commands, the command palette | the same | the same, over the large view |
| App | ⇧T | switch the theme | the same | the same |

On the roll list G, ⇧J, ⇧K, ⇧T, `?` and ⌘K work as well; with no roll on screen ⇧J opens the first roll and ⇧K the last. Log out has no key: ⌘K, then Log out. G then S, G then P and `/` join the map with their screens.

1. The sheet is one tab stop. The focused shot is the only one that takes Tab, and the 2px focus ring stays on it while a button elsewhere has the browser's focus.
2. A click or a tap moves focus to a shot. A click or a tap on the shot that has focus opens it, however long after the first: a double click has no meaning of its own. The shot that has focus when the sheet opens therefore opens at one click. On a phone the bar's "Open shot" does the same, and so does the palette's.
3. On a roll past review (approved, uploaded, nothing kept or closed) P, U and Z do nothing. The first press says why in a toast.
4. Between the two presses of Approve roll P, U and Z do nothing either, and every press says why in a toast: "Approve roll is waiting for its second press. Cancel it to change a decision." The same holds for the palette's decision commands, the phone's buttons and the shot detail. J, K, the arrows, ⏎ and Esc work as usual. The shortcut bar drops Keep and Clear while the step shows.
5. **The move after a decision** ([brand-design.md](brand-design.md) §10, call 64). P and U decide the focused shot and then move focus to the next shot in order, across groups, as J does: `decideAndMove` in `stores/sheet.ts`. P on a kept shot and U on an undecided one change nothing, show no toast, and move on. On the last shot of the roll focus stays. On a roll past review and between the two presses of Approve roll nothing is decided and focus stays. Z puts focus on the shot it undid. The palette's "Keep shot" and "Clear keep", the side panel's buttons and the phone's buttons call the same action. The toast names the shot: "Kept DSCF4135.", "Cleared the keep on DSCF4135." ("Kept 3 shots." for Keep picks). On the sheet the focused tile scrolls clear of the toast.
6. **The large view** (`LargeView.vue`, calls 65 and 68). E on the sheet or in the shot detail, a click on the shot detail's photo from 640px up, or the palette's "View full screen" shows the focused shot fitted whole over the whole window, with a bar of the shot's words and its keys. The view sits over the screen it was opened from, which stays mounted, so E, Esc or a click on the photo goes back there with the shot on screen focused. When the view closes and a command has already put focus somewhere (Approve roll from the palette focuses Cancel), focus stays there. `sheet.large` in the store says whether it is open. It is a Reka UI dialog: Esc is taken by the dialog, which closes it and marks the event handled so the screen's own Esc does not also run. The bar's keys are buttons; J and K are named "J Next shot" and "K Previous shot". The palette lists "Leave full screen" (Esc) in place of "View full screen" while it is open. No browser Fullscreen API.
   1. **The toast is the screen's.** `UndoToast.vue` wraps itself in a Vue `Teleport` whose target is `toastHome`, a box above the view's bar that the view sets while it is open. Opening or leaving the view moves the one toast there and back, so it is neither read again nor given a fresh 8 seconds.
   2. **A refused decision shows in the view.** The modal covers the screen's pinned message, so the view shows the refused decisions and a failed undo itself, at its top, with the same `RefusedDecisions` and `InlineError` (`role="alert"`). The screen under it leaves its own copy out while the view is open, so the page holds one of each, and shows it again on leaving. "Show shot" there shows the refused shot, still large.
7. The palette holds "Keep shot" (P), "Clear keep" (U, only when the focused shot is kept) and "Keep picks", which keeps every suggested pick as one action on the batch route, so one Undo reverses all of it. A suggested skip needs no command: a shot that is not marked keep is discarded.
   1. **No reject.** A shot is undecided or kept ([ADR-0013](adr/0013-keep-or-nothing.md)). X does nothing, and no key, button, command, filter or count rejects a shot. P does not toggle: a second, accidental press would un-keep a shot that is then deleted ([brand-design.md](brand-design.md) §10, call 51).
8. ⇧E for Edit says "Edit is coming. Nothing changed." in a toast and does nothing else, until editing is built (issue #14, call 66). Edit is drawn at 40% opacity with `aria-disabled="true"`, never `disabled`, so it stays focusable: `ComingButton.vue` in the side panel and the phone bar, a faded hint in `ShortcutBar.vue`, a faded row in the palette. `composables/editComing.ts` holds the sentence's shortcut and its toast. Edit is absent where Keep shot is.
9. A held key repeats for movement only: J, K and the arrows. P, U, Z, E, ⇧E, ⏎, Esc, `?`, G, ⇧A, ⇧J, ⇧K, ⇧T and the palette shortcut act once per press, however long the key stays down. A held Z would otherwise undo every action, and nothing brings an undone action back. `resolve` and `onPaletteKey` in `shortcuts.ts` drop the repeats.
10. A held ⏎ on a button presses it once, for the same reason. A browser clicks a focused button again on every repeat, so `AppButton.vue` stops the repeats, and so does the large view's bar for its own buttons (`dropHeldEnter` in `shortcuts.ts`).
11. **A phone has no keys**, so below 640px the screens hold the same actions as buttons (§5.1).
12. **The shortcut sheet** (`ShortcutSheet.vue`, calls 69 to 72). `?` opens it over any screen of the shell: the keyboard map in five groups, in columns at least 200px wide (five at 1440px, four at 1000px, one under 640px), a group never split. The filter "Find a shortcut" has focus. Words narrow the rows to those holding every word in the name, the note, the group or a key's name ("escape", "shift", "slash"); the words show in weight 600, underlined, drawn as text nodes. One character finds its key instead (`g` lists the G sequences) and the keycap found takes an `ink` border. The count found is announced politely. It is a list, not a menu: ⏎ runs nothing. Esc or Close closes it and gives focus back to what had it, inside the large view when that is open behind it. A held `?` opens it once and types nothing into the filter. ⌘K there closes it and opens the palette; the palette's "Keyboard shortcuts" (Help, `?`) does the reverse. A phone has no keys, so no bar or palette row offers it there (`(max-width: 639px) and (pointer: coarse)`); a narrow window with a keyboard still opens it on `?`, one column over the screen with the field at 44px and 16px text.
13. **G sequences** (call 70). G waits 1.5 seconds for a place: R the roll list, C the contact sheet of the last roll open in this tab (the start page when none was). Esc cancels, and any other key ends the wait and does nothing else, so G then P never keeps. A held G waits on. The palette or the sheet opening ends the wait, and a key typed in a field is typing, never a place. Meanwhile the shortcut bar shows "G then · R Roll list · C Contact sheet · Esc Cancel" in a polite live region (`goPending` in `shortcuts.ts`). The app's keys listen in the capture phase and mark the event handled, so the key after G never reaches the screen.
14. **⇧A** (call 71) begins Approve roll as the palette's row does (from the shot view or the large view it goes to the contact sheet first), and `approveByKey` in `shortcuts.ts` tells `ApproveRoll.vue` to focus the confirm button instead of Cancel. ⏎ on it approves; Esc cancels and focus goes back to Approve roll. The keep-nothing step focuses Cancel whatever began it, so ⇧A ⏎ ⏎ never approves a roll with nothing kept. A press of the button resets `approveByKey`. On a roll past review ⇧A shows P's read-only toast; with a change not saved it shows "Approve roll is off" and stays on the screen it was pressed on.

### 5.1 On a phone

Below 640px the shortcut bar gives way to buttons. Every one goes through the same store action as its key.

| Where | Buttons | The key they stand for |
| --- | --- | --- |
| Under the contact sheet (`PhoneActionBar`) | Keep shot or Clear keep, Open shot, Edit shot (coming) | P or U, ⏎, ⇧E |
| Under the shot detail view (`PhoneActionBar`) | Keep shot or Clear keep, Edit shot (coming) | P or U, ⇧E |
| Under the photo in the shot detail view (`[data-part="shot-nav"]`) | Previous shot, the shot's place in its group ("1 of 4"), Next shot | K, J |

1. A whole roll can be reviewed from the shot detail view: Keep shot loads the next shot, as P does, and Next shot passes over a shot and leaves it undecided, with no trip back to the sheet. Under the contact sheet Keep shot and Clear keep move focus to the next tile, which scrolls clear of the toast.
2. "Previous shot" is switched off on the first shot the sheet shows and "Next shot" on the last. The palette lists "Next shot" and "Previous shot" on the shot detail view and in the large view only, and leaves each out where it would do nothing.
3. After a move the shot's title takes focus, so a screen reader says which shot is on screen. The page does not scroll for it, so the buttons stay under the thumb.
4. On a roll past review, and between the two presses of Approve roll, Keep shot and Edit shot are absent. The sheet's bar keeps "Open shot" alone, and the shot detail view has no bar.
5. **Press targets.** A control of the top bar, the sheet's header or the shot detail's head takes presses over 44px of height below 640px while it looks 28px tall: `AppButton`'s `reach` adds an unseen `::after` 8px above and below. The 26px buttons of the card copy's band (`size="small"`) take presses 10px above and below, 44px too, and the 36px buttons (`size="phone"`) take presses over 52px in the same way. `a11y.spec.ts` measures the targets with `document.elementFromPoint`, so it measures what a press lands on and not a style.
6. The bar's first button says what its press does: "Keep shot" on an undecided shot and "Clear keep" on a kept one (`kept` in `PhoneActionBar.vue`). The shot detail's side panel has both buttons, with "Clear keep" switched off on a shot that is not marked keep, and the palette has the command `id: 'clear'`.
7. A phone has no full screen of its own: "Open shot" already shows the photo the full width of the screen, so below 640px a tap on the shot detail's photo does nothing. The palette's "View full screen" is a phone's one way into the large view. There each key of the bar takes presses over 44px of height while it looks as it does above 640px: an unseen `::after` 12px above and below, with the rows of keys 24px apart and 12px below the last, so no two targets meet.

## 6. How a change reaches the server

`stores/sheet.ts` holds the roll on screen and sends every change to it. A decision, an undo and an approval are writes. `api/client.ts` sends them.

1. **One queue.** The store sends writes one at a time, in the order the reviewer made them. Each write knows whether the writes that were waiting ahead of it worked.
2. **What a shot shows.** The store keeps, for every shot, the decision the server last confirmed: in a read of the roll or in a write's answer. A shot shows the newest decision still waiting for it, or else the confirmed one. The header counts the shots on screen. A decision therefore shows at once, with its toast and its count.
3. **A refused decision.** When the server refuses a decision or does not answer, the write leaves the queue. Its shots then show the next decision still waiting for them, or else what the server last confirmed. They never go back to an earlier decision that the server did not accept. The toast goes, and a message pinned above the sheet names the decision and the shot ("The keep for DEMO0001 wasn't saved."), says what the shot still is, gives the server's reason and offers Retry keep, Show shot and Dismiss message. The shot's caption says "Keep wasn't saved". §6.1 has the rules.
4. **Reading the roll again.** The store reads the roll again after a failed decision or undo, and when the reviewer goes back from a shot to the sheet. It sends a read only while no write is waiting, and it shows the answer only if the reviewer made no write between the asking and the answer. Any other answer may be older than the screen. The store drops it and reads the roll once when the server has answered the last write. With the queue empty and that read shown, the screen is what the server holds.
5. **Undo.** The screen never shows an undo before the server answers. The server says which shots it restored, and the screen follows that answer. The store does not send an undo that waited behind a failed write, because it would take back an older action. A toast says that nothing was undone.
6. **Approve.** Approving takes two presses and cannot be undone. §6.2 has the confirm step. At the second press the store notes the figures on the confirm line. In its turn the approval makes three checks before it sends anything.
   1. A write ahead of it failed: the store drops the approval.
   2. The store reads the roll. If that read fails, the store drops the approval.
   3. The server's counts differ from the noted ones, or a shot's decision on the server differs from the one on screen: the store drops the approval and shows the server's roll.
7. Only an approval that passes all three sends `POST /api/rolls/<name>/approve`. A dropped approval closes the confirm step and leaves an error that says the roll was not approved, why, and to check the counts and approve again. The message of the refused decision stays above the sheet. While an approval waits or runs, P, X and Z do nothing. After it, the roll is read-only on screen.
8. **Time limits.** The client gives every request a time limit through an `AbortSignal`: 15 seconds for a read, 30 for a decision or an undo, and 120 for an approval, which copies the roll's files before it answers. `TIMEOUTS_MS` in `api/client.ts` holds the numbers. A request past its limit fails with the code `timeout`, and the app treats it as a server that did not answer. No request can hold the queue for longer than its limit.
9. **A write that timed out.** The server may have saved it all the same. Its message says that the outcome is not known, and the read in step 4 shows what the server holds. A timed-out decision offers its retry, which is safe to send twice. When the read shows that the server had saved it, the retry sends nothing and the message goes. A timed-out undo offers no retry, because a second undo would take back one more action. After an approval that got no answer, or that the server refused with a `409` other than the two in §6.2, the store reads the roll in the approval's own turn and shows it as approved when the server says so.
10. The client sends every write as JSON with `Content-Type: application/json`, and `{}` when there is nothing to say.

### 6.1 A refused decision stays

1. The message stays until one of three things happens: its retry is saved, a later decision on the same shot is saved, or the reviewer dismisses it. No key press, no other decision and no read of the roll takes it away. Opening another roll does.
2. Several stack, one message each, the newest first. A second refusal for the same shot replaces the first, and a refusal of several shots loses only the shots a later decision settled.
3. **Approve roll is off** while a refused decision or a failed undo has its message on screen (`blocked` in the store). The button is disabled and the line under it says why. Of the two safe designs, this one leaves no way to approve past a warning: Dismiss message is the explicit choice to leave the shot as the server has it.
4. A refusal never arrives in a confirm step and stays there: it closes the step (§6.2, 4).
5. The store keeps the refusals in `refused`, and `refusals`, `retryRefusal`, `showRefusal` and `dismissRefusal` are the screen's view of them. `notes` gives each tile its extra line.

### 6.2 The confirm step

1. **The line.** `approveFigures` in `lib/copy.ts` turns the API's `counts` and `retention_days` into the figures, and `approve` beside it turns them into every sentence: how many shots are marked keep and go to Immich and the library, how many are discarded and so deleted, and after how many days. The line always gives the second figure. Those two are the only places that know what Approve does with each decision. The line is a heading ("Approving this roll", then "This can't be undone.") and a list, at the right of the header on a desktop with its text at the left (§6.3). With every shot kept it holds one fact and is one sentence. While the roll loads, an unseen copy drawn from the roll list's figures keeps the line's room, so the header does not jump.
2. **The figures are the API's.** They come from `roll.counts`, which every read and every write's answer refreshes. Only while a write waits for its answer, when the API has no count to give, does the line count the shots on screen. The number of days is `retention_days`. The line never shows a date before the approval, because the days count from the end of the upload. A closed roll shows the day of `set_aside.delete_after`.
3. **Nothing changes a decision while it shows.** `decide` and `undo` return at once and a toast says why (§5, 4). That covers the keys, a tile, the palette, the phone's buttons and the shot detail, which all go through the store.
4. **A change that arrives all the same cancels it.** A decision made just before the first press can still be refused, and a read can show another window's change. The store compares the figures with the ones noted at the first press. When they differ, or a refusal arrives, the step closes and an error says "Approve roll was cancelled." and to check the counts.
5. **Show discarded** is the sheet's one filter (`approval.showing`, `toggleNotKept`), and exists only in the confirm step. It is absent when every shot is kept or none is. The sheet shows only the shots not marked keep, in their groups, and a line above the grid says so. J and K walk the shots that show. The counts, the figures and the approval's checks still use every shot. Cancel, the approval and "Show all shots" bring every shot back.
6. **No shot kept.** The confirm button reads "Approve and upload nothing". Its press sends the approval with `{}`. The server answers `409 no_shot_kept` and approves nothing, so the step becomes the second confirmation, "Approve and keep nothing". That press sends `{"keep_nothing": true}` after the same three checks. No other share of a roll asks twice. A `409 shots_kept` means a shot is marked keep now: the store has read the roll again, and the error gives the server's counts.
7. **After the approval** `approve.result` in `lib/copy.ts` has a heading ("Approved.", "Uploaded.", "Closed.") and a list of facts for each roll state, in a `switch` that does not compile when a state has none. An uploaded roll says it is not closed yet. A closed roll names the folder (`set_aside.path`, on the server, in mono), the number of files, the day they are deleted, and after the list how to rescue one by hand. The app has no Restore. The whole block is `role="status"` when the roll was approved on this screen, so a screen reader reads a list of whole sentences.
8. **What became of a shot.** Past review each shot carries `outcome` ([api.md](api.md) §4.3), and the app infers nothing. A tile says "Set aside" for `set_aside` and "Deleted" for `deleted` where its photo was, and the shot detail says where the files are or that they are gone. The state line follows the outcome too: "Kept" with the loop for a shot the approval kept, "Rejected" for every other shot. In review the two states are Kept and Undecided. "Discarded" in review and "Rejected" past review are words for what Approve does or did, never a decision ([brand-design.md](brand-design.md) §10, call 63).
9. **The counts.** The header shows shots, kept, a third count and videos. The third is `counts.not_kept`: it reads "undecided" while the roll is in review and "rejected" once it is approved. Past review the store shows the API's counts and does not count decisions, because a roll approved with keep everything, or under the earlier rule, kept shots that are still undecided.

### 6.3 Lists, not prose

A message with two or more facts is a heading and a list ([brand-design.md](brand-design.md) §10, call 62; the design system's foundations.md "Lists").

1. **The copy.** `lib/copy.ts` returns structure, never one long string: `ListCopy` (`heading`, `items`, optional `closing` and `command`), `ResultCopy` for the header's result, `Facts` for a block whose heading is drawn elsewhere, and `ErrorCopy` (`failed`, `items`, optional `closing`, `command`, `reason`, `hint`). A fact with a folder in it is `{ before, code, after }`.
2. **The markup.** `components/FactList.vue` draws two or more facts as a real `ul` (`data-part="facts"`), each item indented `space-4` with a "•" in `ink-secondary` (`on-notice` on the card band), and one fact as a line with no bullet (`data-part="fact"`). What to do follows as one line (`data-part="closing"`), with a command at its end in mono. The bullet is not positioned, so no item covers the press area a button reaches past its edges on a phone.
3. **Where.** The line under Approve roll, the header's result, every `InlineError` with two or more facts, the card band once a copy is ready, finds nothing new or stalls, the note of files not in Immich, and the shot detail's set-aside and deleted facts. A toast stays one sentence. The server's reason and hint keep their own lines, as the server wrote them.
4. **The words.** A shot not marked keep is "discarded" while its roll is in review and "rejected" once the roll is approved. "Not kept" is said nowhere: `copy.spec.ts` holds every sentence to it.

## 7. How to add a component

The design system comes first ([CLAUDE.md](../CLAUDE.md) §5).

1. A change to how something looks starts as a mockup in `brand/design-system/mockups/` and waits for the owner's pick.
2. Add or change the component in `brand/design-system/project/components/<Name>/`: its `preview.html` and its `README.md`. Run `python3 scripts/check_design_system.py brand/design-system --complete`.
3. A new token goes into `tokens.json` first. Then run `npm run tokens`.
4. Write the Vue file in `src/components/` from the preview's markup, with role utilities and the type classes only. A sentence goes into `src/lib/copy.ts`, where `copy.spec.ts` holds it to the voice.
5. Reka UI supplies behaviour where the component's notes name a primitive: the dialog and listbox of the command palette, and the toast. Every other component is plain markup. No styled kit is installed.
6. Add the screen or state to `SCREENS` in `e2e/a11y.spec.ts`, so axe and the 375px check cover it in both themes. A state that needs a roll past review goes in a block of its own with one server, like "a closed roll".
7. Give the screen's main parts a stable `id` (`login-screen`, `login-form`, `login-message`, `approve-confirm`, `approve-show-discarded`, `refused-decisions`) or the `data-part` the tests already use. An error panel is found by `[data-part="error"]`. A message with several facts has the parts `heading`, `facts`, `fact` and `closing`, an error panel also `reason` and `hint`. The parts of this screen: `approve-note`, `approve-result`, `set-aside-path`, `showing`, `unsaved`, `phone-bar`, and on a tile `refused`, `set-aside`, `deleted`, `tag`, `play`, `no-photo` and `no-preview-words`. The shot detail view adds `shot-nav` and `shot-place`. The card copy's band is `card-progress`, with `data-state` naming its state, and its parts `card-step`, `card-left`, `card-figures`, `card-stalled` and `card-status`. The note of files not in Immich is `not-in-immich`, with `not-in-immich-file` on each file and `not-in-immich-more` on the line under the first 10.

## 8. Tests

1. **Unit tests** (`src/__tests__/`, Vitest with jsdom) cover the logic with no browser: focus movement across groups and rows, the sheet store, the session store and its count of a held login with a fake clock (a sleep, and a wall clock set back), the router's login rule and where a login leads back to, the card copy's states and words (`card.spec.ts`), the band's markup in each state and the progress store's polling, its countdown with a fake clock, a failed poll and a dismissed copy (`cardProgress.spec.ts`), the API client's requests, failures, time limits, the wait it reads from a refused login and its word to the router when a login is required, the command list, the theme, the keyboard guard and its repeat rule, the button's held ⏎, a click on a shot with and without focus, the phone bar's buttons, the tab icon against the design system's file, the copy against the design system's banned words, every message with several facts as a heading and a list and the markup that draws it (`lists.spec.ts`), and the pencil paths against the design system's own generator for 602 shot numbers.
2. The sheet store's tests (`sheet.spec.ts`) cover optimistic decisions, undo, approval and read-only rolls with canned answers. Its write-queue tests run against a fake server that holds the roll and answers each write when the test says so: accept it, refuse it, or do it and lose the answer. Each of those tests ends by comparing the screen and the counts with what that server holds.
3. **End-to-end tests** (`e2e/`, Playwright) run the built app against a real `image-roll serve`. `e2e/support/demo.ts` makes a dataset with the demo roll and starts the server on a free port. A test that decides, undoes or approves gets a dataset and a server of its own (`freshDemo`). Tests that only look share one per worker (`demo`).
4. **Every end-to-end server asks for the demo login.** `startDemo` logs in once through the API when the server is up and keeps the session cookie's value. Both fixtures put that cookie into the test's browser (`signIn`), so a test opens the app logged in and never types into the form. `demo.fetch` sends the same cookie from Node, whose `fetch` keeps none. A test that starts a server of its own calls `signIn` before it opens a page. A test of the login screen calls `signOut` first. `startDemo({ login: false })` starts a server with no login.
5. `login.spec.ts` covers the login screen against that real server: logged out to the login screen, in as `demo` to the roll list, and Log out back to the login screen. It also covers a wrong password, an empty field, the way back to the address asked for, a session that ends during a review with the unsaved decision said afterwards, a login the server holds back after six failures (the count shown each second from the server's 4 seconds to 1, the button working again at zero, what a screen reader is given), a page opened during a hold, the count at 390px and with reduced motion, a logout the server did not confirm, the sizes on a phone, and a server with no login.
6. `sheet.spec.ts` checks every group and shot against the API's answer. `keyboard.spec.ts` uses no mouse, and holds Z, ⏎, J, P, U and the palette shortcut down. `decisions.spec.ts` reads the catalogue's event log through `Catalogue` after a decision and after an undo. It also delays one decision's answer, goes back to the sheet, decides on the next shot, and compares every shot and count on screen with `GET /api/rolls/<name>`. `approve.spec.ts` approves the roll and checks that the screen is read-only. It also presses U, P and Z during the confirm step, checks the confirm line against the API's counts and days, filters to the discarded shots, takes a roll with no shot kept through the second confirmation, and reads an uploaded roll and a closed roll. `decisions.spec.ts` also refuses a keep, presses three more keys and checks that the message, the line on the shot and the switched-off Approve roll all stay. `a11y.spec.ts` runs axe on each screen in dark and light, the login screen in its three states included (the held one with the server's refusal replaced in the browser, so that it lasts), and checks that nothing scrolls sideways at 375px. It also checks that a screen reader finds the header's result of an approved roll as a list of four facts. `a11y.spec.ts` also runs axe at 390px on the sheet with the phone's bar and on the shot detail view with its next and previous row, and measures the press target of every header control at 390px: under 44px fails, and one test shrinks a control to see the check fail. `opening.spec.ts` opens a shot with two slow clicks and with two taps on a touch screen, reviews from the shot detail view at 390px (Keep shot, Next shot and Clear keep, checked against the API), walks Next shot to the roll's last shot, and measures that a video's play disc and "No preview" do not overlap. `states.spec.ts` covers the empty, failed and unknown states, and that a page load logs no console error and no failed request. `api-contract.spec.ts` checks the client's endpoints against `/api/openapi.json` and the response fields the app reads, the session's answers and the wait of a refused login included. `demo-env.spec.ts` checks that a demo command gets no `IMAGE_ROLL_*` variable from the shell. `card-progress.spec.ts` writes progress records into a fresh demo with `image-roll demo-card --once` and checks the band on the sheet, the roll list and the shot detail at desktop and phone width: copying, the card removable while the analysis runs (and the roll list's figures), ready with Open roll, stalled, failed with Dismiss message, and no band without a run. `a11y.spec.ts` runs axe on the band in five states (copying, removable, ready, stalled, failed) in both themes, checks that it fits 375px, and measures its buttons' press targets at 390px. `api-contract.spec.ts` checks the fields of `GET /api/progress` that the band reads. `not-in-immich.spec.ts` runs `image-roll demo-upload` on a fresh demo and checks the note against the API at desktop and phone width: one file, 14 files with "Show all 14 files", none, and a roll still in review. The roll uploaded and not yet in the library has its answer replaced in the browser, because a real server leaves that state only when the archive stops. `a11y.spec.ts` runs axe on the note with one file and with 14, in both themes, checks that it fits 375px, and measures "Show all 14 files" at 390px. `notInImmich.spec.ts` covers the note's words and states with no browser. `shortcut-sheet.spec.ts` opens the shortcut sheet with `?`, narrows it by words and by one character, gives focus back on Esc and Close, measures its columns at 1440, 1000 and 600px and runs axe on it in both themes, and drives ⇧A (with ⏎ and Esc, from the sheet, the shot view and the large view, on a roll with nothing kept, on an approved roll and with a change not saved), a pointer press after ⇧A, `?` and Esc over the large view, a held G, G before the palette opens, ⇧J and ⇧K (a second roll added to the list in the browser), ⇧T, G then R and C, a stray G, the bar after G and the palette's Help row. `keymap.spec.ts`, `shortcuts.spec.ts` and `shortcutSheet.spec.ts` cover the map, its filter, the app's keys with the G wait, the sheet, the bar after G and ⇧A's focus with no browser.
   1. **No screen says reject.** `copy.spec.ts` walks every sentence of `lib/copy.ts` and every key in it, and fails on the word in any case outside the path `_rejected/<roll>/`, which is the API's `set_aside.path`. `e2e/keep-or-nothing.spec.ts` does the same to the page of every screen and state it can reach, attributes included, and takes the three acceptance cases of ADR-0013 through the app: three keeps and nothing else touched, a roll with nothing kept, and X doing nothing.
7. **One build, many copies.** Building the demo roll takes about three seconds, so a run builds it once. `e2e/support/global-setup.ts` builds the dataset before the first test and deletes it after the last. Every demo with a roll starts as a copy of it, file modes included, so the inbox roll of a copy is read-only like any other. `npm run demo` runs outside Playwright and builds its own.
8. A copy works because nothing in a dataset names the folder it was built in: the catalogue holds paths relative to the roll, and `Settings` derives every folder from the root. The build checks this. A catalogue that holds its own folder's path stops the run before any test starts.
9. **Rolls past review are real.** `e2e/support/pipeline.ts` approves a roll through the API and runs `image-roll upload` and `image-roll close` on the test's own dataset. The one stand-in is `immich-go`: the script the Python upload tests use (`tests/upload/fake_immich_go.py`), which contacts no server. A close refuses a roll whose `_rejected/<roll>/` folder exists already, and `uploadedNotClosed` uses that to stop a roll at `uploaded`. Only the refusals a real server cannot be made to give (a busy catalogue, a lost answer) are answers replaced in the browser.
10. `e2e/support/template.spec.ts` checks the copies: each is the roll the run built, a decision in one reaches no other copy and not the built dataset, and a copy's inbox roll is read-only.
11. The end-to-end tests need `.venv` (`uv sync`), Chromium and no exiftool. They leave nothing behind: each server stops and each dataset is deleted when its test ends.
12. **In CI** the suite runs as three shards with four workers each (`e2e-shard`), and the job `e2e` passes only when every shard passed. Its name, `End-to-end`, is the required check. The shards run in Playwright's container image, which holds Chromium.
13. **The image and the package move together.** The image tag in `.github/workflows/ci.yml` (`mcr.microsoft.com/playwright:v<version>-noble`, with its digest) must be the `@playwright/test` version in `package-lock.json`. An update changes both in one commit. Each shard checks this first and fails with a message that names the version to set.

## 9. What is unverified

1. **A real roll.** Every test and screenshot used the demo roll: 43 shots of generated pictures. A roll of several hundred real photos has not been opened in the app, so scrolling speed and thumbnail loading at that size are unmeasured.
2. **Other browsers.** The end-to-end tests run in Chromium only. Safari and Firefox have not been opened.
3. **A real phone.** The 375px and 390px checks run in a desktop browser at that width, and the tap tests use Chromium's emulated touch. A real phone has not been tried: the press targets, the bar above a phone's own toolbar and its safe areas are unmeasured there.
4. **A screen reader.** axe passes and the roles, names and focus order are tested. Nobody has listened to the app with VoiceOver or NVDA.
5. **A real card copy.** The band (§11) was tested with progress records the demo writes (`image-roll demo-card`). No real ingest or analysis has fed it, so the time left and the speed on a 109 GB card are unseen in the app. The roll list's "Analysing 412 of 936 shots" comes from the same records.
6. **Videos.** The API gives a video no poster and no resolution, so a video shows "No preview" and its tag reads "MOV" where the design system draws a poster and "MOV 4K".
7. **A failed upload.** That state is tested with the API's answer replaced in the browser. No upload ran.
8. **The sharded CI jobs.** The three shards ran on a development machine, in the same container image and as the same user. The `e2e-shard` and `e2e` jobs themselves have not run on GitHub yet.
9. **The scoring weights.** The app has no sliders for them. The API's three tuning routes ([api.md](api.md)) have no client yet.
10. **A slow or broken network.** The time limits are tested with a fake clock and a request that never ends. The lost answer is tested with a fake server. No test waited out a real limit or dropped a real connection.
11. **Two windows on one roll.** The approval's check against the server is tested with a fake server that another window changed. Two real browsers on one roll have not been tried.
12. **The login over HTTPS.** Every login test ran against `127.0.0.1` over plain HTTP, where the cookie is not marked `Secure`. The login behind a proxy with HTTPS, a password manager filling the form, and a session that reaches its 7 days have not been tried.
13. **A hold of more than 4 seconds.** The end-to-end tests count a real hold of 4 seconds down against the real server. The 30-second hold is tested in the server's own tests with a clock moved by hand, and the count from 30 in the unit tests with a fake clock. The `429 login_busy` message was not seen on screen against a real server. A real laptop sleep during a count has not been tried.
14. **An approved roll with no kept shot.** The API can hold one: the last keep cleared while a promote from the command line copied, and the roll `approved` rather than `nothing_kept` ([api.md](api.md) §4.9). The app shows it as any approved roll, "0 shots are queued for upload". No test makes that roll.
15. **A closed roll after its set-aside files are deleted.** The API tells it apart from a roll that kept everything (`counts.deleted`), and the result says "The 40 rejected shots were deleted." The tests reach that state by marking the files deleted through the catalogue. No test waited 14 days or ran the sweep's timer.
16. **A real upload.** The uploaded and closed rolls of the end-to-end tests ran the real `image-roll upload` and `close` with a stand-in for `immich-go`. No test contacted an Immich server.

## 10. Login

The server decides whether there is a login ([api.md](api.md) §1.2). The session is an HttpOnly cookie that the app cannot read, so `stores/session.ts` holds what the server last said: `in`, `out` or `unknown`.

1. **At the start.** Before the first screen, the router asks `GET /api/session`. Until the answer the page says "Loading…".
   1. `401 login_required`: the reader is out. The router goes to `/login?next=<the address asked for>`.
   2. A user name: the reader is in, and the palette lists "Log out".
   3. `login_required: false`: the server has no login. The app runs as it did before the login existed: no login screen, no "Log out", and `/login` leads to the opening page.
   4. No answer: the app goes on, and its screens say that the server did not answer. The router asks again at the next address.
2. **The login screen** (`views/LoginView.vue`, the design system's LoginScreen) stands alone, with no shell and no palette. ⏎ in either field logs in. After a login the app opens the address in `next`. `safeNext` in `router/index.ts` takes only an address of the app itself.
3. **A failed login** shows "The login didn't work." and that the user name or the password is wrong, never which. The user name stays, and the password field is emptied and takes focus.
4. **A login the server holds back.** After five failed logins in a row the server takes no login for a while: 1 second, then 2, doubling to 30. It answers at once, and every refused login carries the whole seconds left and the count of failures that starts a wait ([api.md](api.md) §4.10). The screen shows no figure that did not come from there.
   1. `api/client.ts` reads the two fields into `ApiError.loginWait`. An answer without both as whole numbers gives no wait, and the screen counts nothing.
   2. `stores/session.ts` holds the wait as `loginHold` and counts it down. It works the seconds left out four times a second from two clocks, the browser's steady clock (`performance.now()`) and the wall clock, and takes the lesser. The steady clock does not jump when the wall clock is set. The wall clock runs on while a laptop sleeps. The count is never below 1 on screen and never more than is really left, and it is worked out again the moment the page is shown again.
   3. The screen says "The login is paused.", why, and what to do, with the count under it in words: "4 seconds left". "Log in" is switched off and ⏎ sends nothing. A login that was checked and wrong empties the password field. A login refused unchecked (`login_held`) keeps both fields. Focus goes to the password field when it was in neither field, because a button that is switched off cannot hold it.
   4. At zero the message goes, the button works again and focus stays where it was.
   5. **A reader who opens or reloads the page during a hold** sees no count at first: the page does not ask the server about the hold. The first press of Log in is refused at once with the seconds left, and the count starts from there with both fields kept.
   6. **What a screen reader hears.** The message is a `role="alert"` and is read once, with the seconds the server gave. The count that changes each second is `aria-hidden`. A separate `role="status"` line, which is polite, says the seconds left at each multiple of 10 and "The wait is over. Log in again." at zero.
   7. Nothing animates the count, so reduced motion changes nothing.
   8. If the count ends early, because the wall clock was set forward, the server refuses the login with the true figure and the count starts again from it.
5. **A session that ends while the app is open.** `api/client.ts` tells its listeners when any answer is `401 login_required`. The router then marks the reader out and goes to `/login?next=<the address on screen>`. After the login the reader is back on that address.
6. **A decision made after the session ended is not saved, and the screen says so.** The decision fails like any other refused decision (§6, step 3): its shots go back to what the server last confirmed. The sheet keeps that error while the reader logs in. Back on the sheet they see "The decision wasn't saved.", the shots as the server holds them, and Retry decision.
7. **Log out** is in the command palette under Login, on a server that asks for a login. It sends `DELETE /api/session` and shows the login screen. If the server does not confirm it, the reader stays where they are and an error above the screen says that this browser is still logged in, with Retry log out.
8. **The roll list** is read when the shell shows: at the start, and again after each login. A card copy reads it again when its roll is saved and when its analysis ends (§11).

## 11. A card copy in progress

While a card is copied, a band sits at the top of the main column on every screen: the design system's CardProgress ([brand-design.md](brand-design.md) §10, calls 56 to 59), `components/CardProgress.vue`. Its words are in `copy.card`.

1. **Where it comes from.** `stores/progress.ts` asks `GET /api/progress` ([api.md](api.md) §4.11) while the shell is on screen, and stops on the login screen. `lib/card.ts` turns the runs into one state: the newest ingest, joined to the analysis of its roll, or to an analysis that started after it ended, as the server joins them for `card_removable`. An analysis with no ingest makes no band. With no run, there is no band and every screen is as before.
2. **How often.** Every 3 seconds while a run has not ended, or an ingest has finished and waits for its analysis (`POLL_MS.active`), and every 15 seconds otherwise (`POLL_MS.idle`), so a new card shows within 15 seconds. A poll that fails changes nothing on screen: the band keeps its last state and the next poll goes at the same pace. A `401` sends the app to the login screen as any call does. The page asks again at once when it is shown again.
3. **The time left** counts down each second between polls, and each poll replaces it with the server's `eta_seconds`. It is counted from the moment the answer arrived, on the browser's steady clock. In words: "about 22 minutes" down to "about 2 minutes", "about 1 minute", "under a minute", and over an hour "about 1 hour 5 minutes", to the nearest 5 minutes. Null reads "Measuring the speed". During the copy it is the time until the card can be removed. During the analysis it is the analysis's own.
4. **The steps.** `scanning`, `checking` (and `checksumming`, its name before the card is read once), `copying`, `reading_metadata` and `saving` each have their words. One bar shows the bytes copied: empty while the card is listed and checked, full from the grouping on, then the shots analysed. A phase the app does not know makes no band.
5. **The card can be removed** only when the server says `card_removable`. The roll list shows the new roll once it is saved, with "Analysing 412 of 936 shots" from the analysis's record while it runs (`rollStatus` in `copy.ts`).
6. **A stall** (`stalled`) keeps the band, says "No progress for 3 minutes" in place of the time left, and gives the command that shows why. The minutes count from the record's `updated_at` on the browser's clock, never below 1.
7. **A failure** is the usual error panel in the band's place, `InlineError` with `flush`: the server's message and hint, and "Dismiss message".
8. **Ready.** "Open roll" opens the roll's contact sheet and dismisses the band. "Dismiss message" dismisses it alone. A dismissed copy is remembered for the browser tab's session (`sessionStorage`, `image-roll-dismissed-runs`), so a reload does not bring it back. The server forgets an ended run after 10 minutes, and the band goes then too.
9. **A screen reader** hears the step and the removal line once, through one polite status line (`card-status`) that changes only when the step does. The time left and the figures are not announced. The bar is a `role="progressbar"` with a whole `aria-valuenow`.

## 12. Files not in Immich

An uploaded or closed roll names the files immich-go left out of the upload, so Immich does not hold them ([ADR-0014](adr/0014-a-file-immich-go-leaves-out-is-not-in-immich.md)). It is a note under the header, the design system's NotInImmich ([brand-design.md](brand-design.md) §10, calls 60 and 61), `components/NotInImmich.vue`. Its words are in `copy.notInImmich`.

1. **Where it comes from.** The roll's `not_in_immich` ([api.md](api.md) §4.2.2): `null` until the upload is recorded, then `count` and `files`, each with `path`, `library_path` and `reason`. The sheet shows the note when `files` holds at least one file. With none, or `null`, there is no note and the sheet is as before.
2. **Where it sits.** Between the header and the grid, where a refused decision's message sits, `space-3` above it. It scrolls with the sheet and has no Dismiss: the fact does not change. Opening the roll scrolls nothing: the sheet's first shot has focus, and `ContactSheet.vue` focuses its first shot without scrolling, so a note taller than the window still shows its first line. Coming back from any other shot's detail view centres that shot, as before.
3. **What it says.** "1 file isn't in Immich" or "14 files aren't in Immich" as its heading, then a list: what happened and that the file is in the library. To upload it from there by hand follows the list. Each file shows its `library_path` in mono and the log's `reason` beside it, under it below 640px.
4. **Not in the library yet.** When a file's `library_path` is null (a roll uploaded and not yet archived), the list says the file goes into the library when the roll is closed and that the list of files gives its `path` in the roll.
5. **More than 10.** The first 10 show, then "and 4 more" with "Show all 14 files". Its press shows every file and puts focus on the first file it brought into view. Opening another roll starts again with 10.
6. **A screen reader** finds a `section` named "Files not in Immich". Nothing is announced: the note is no `status` and no `alert`.
