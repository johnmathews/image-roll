# Lists, not prose, in the app's messages

**Question:** the form of the app's multi-fact messages, now that each becomes a short heading
and one fact per bullet (the owner's decision of 2026-12-13: "prose it not the correct form factor.
bullet points are better - throughout the app"). The options are drawn on the SheetHeader of an
approved, an upload-failed, an uploaded, a closed and a nothing-kept roll, on the Approve roll
confirmation, and on an InlineError, the CardProgress band and the NotInImmich note. Stays as it
is: each component's place, size and colour, the counts, the buttons and the sheet.

**Status:** decided (2026-12-14): A, a heading and plain bullets.

**Link:** https://claude.ai/artifact/FN3QZWrcazQAWyB8ApwXhs (private, published 2026-12-13; slug `74500b15-4f16-471a-b977-95aaf72d8b3a`).

## The rule every option follows

1. **Two or more facts** make a list. The heading says what happened, each item holds one fact,
   and what to do follows the list as one line. A command keeps its own line in `code`, and the
   server's words keep their `caption` line in `ink-secondary`.
2. **One fact**, or one fact and what to do, stays as it is. Every toast stays one sentence ("Kept
   3 shots."), and so does an InlineError with one fact, such as the failed upload ("The 10 shots
   are safe in the outbox." and the command).
3. **The words** follow the owner's decisions of 2026-12-13: "discarded" for a shot not kept while
   the roll is in review, "rejected" once it is approved. Figures stay exact.

## Options

The owner answers by letter.

- **A. A heading and plain bullets.** The heading in `label` (in the header's caption-sized line
  under Approve roll, `caption-strong`), then one sentence per bullet in `body` with a full stop,
  a "•" in `ink-secondary` before each (`on-notice` on the card band). The owner's own example,
  word for word where it applies. Cost: the longest of the three, about 18px a fact; the approved
  roll's header grows from 1 line to 5.
- **B. A heading and the figure first.** Each fact starts with its figure in IBM Plex Mono
  (`title-3`, as the header's counts; `code` in a caption-sized line), right-aligned in a column
  of tabular figures: "10 shots queued for upload to Immich". A fact with no figure takes a "•" in
  that column. Facts are fragments with no full stop. Cost: a fact is bent to start with a number
  ("14 days after the upload finishes, rejected shots are deleted"), and an error, which has no
  figures, is option A without its full stops.
- **C. A heading and a definition list.** Two columns, as the shot view's Score and Rank: a term
  in `caption` and `ink-secondary`, its value in `body` and `ink`: "Rejected · 926 shots". The
  densest, and a pattern the app already has. Cost: a sentence becomes a label and a value, so a
  fact with no figure reads stiffly ("Decisions · Can no longer change", "Server · Didn't answer
  in time"), and the quieter, smaller terms carry half the meaning. Under Approve roll the terms
  wrap.

Recommended: **A.** It is the owner's own example, it reads the same in the header, an error and
the card band, a screen reader says "list, 4 items" and reads each sentence whole, and it needs no
new type or colour: only a bullet and an indent.

Each option is drawn in nine states, desktop and phone: an approved roll, an upload that failed and
the Approve roll confirmation in both themes on both devices, and an uploaded roll, a closed roll
with a file not in Immich, a roll with no shot kept, the line before the press, an InlineError with
three facts and the finished card band as desktop dark and phone light. A tenth stage shows a toast
staying one sentence.

## The colour

None new. Headings and facts in `ink`, bullets and terms in `ink-secondary`, an error's heading in
`error-ink` with its glyph, everything on the card band in `on-notice`. Measured on the page
(dark, light):

| Pair | Minimum | Where | Dark | Light |
| --- | --- | --- | --- | --- |
| `ink` on `canvas` | 4.5 | Headings and facts in the header (A, B), values (C) | 15.8 | 15.3 |
| `ink-secondary` on `canvas` | 3 (A, B: a bullet), 4.5 (C: a term) | Bullets, terms | 7.8 | 6.6 |
| `ink` on `panel` | 4.5 | Facts in an InlineError and the NotInImmich note | 15.0 | 16.6 |
| `ink-secondary` on `panel` | 3 (A), 4.5 (C) | Bullets, terms in a message | 7.4 | 7.2 |
| `error-ink` on `panel` | 4.5 | An error's heading | 9.6 | 6.8 |
| `on-notice` on `notice` | 4.5 | The card band's list | 7.8 | 12.5 |

Every pair is one the gate already measures. The question proposes no colour.

## The words

Every multi-fact message in `frontend/src/lib/copy.ts`, today's text, and the proposal in option
A's words. B and C take the same facts in their own form. `words.js` in this folder holds the same
table, and the page draws it from there. A "/" splits today's lines that the app draws apart.

| Message | Today | As a list (option A) |
| --- | --- | --- |
| The result of an approved roll<br>SheetHeader, ApproveRoll (approve.result, approved) | Approved. 10 shots are queued for upload to Immich. 926 shots not kept are set aside when the upload finishes, and deleted 14 days later. Decisions on this roll can no longer change. | **Approved.**<br>• 10 shots are queued for upload to Immich.<br>• 926 shots are rejected.<br>• Rejected shots are deleted 14 days after the upload finishes.<br>• Decisions on this roll can no longer change. |
| The result of an approved roll whose upload failed<br>SheetHeader, ApproveRoll (approve.result, approved, upload failed) | Approved. 10 shots are in the outbox. 926 shots not kept are set aside when the upload finishes, and deleted 14 days later. Decisions on this roll can no longer change. | **Approved.**<br>• 10 shots are in the outbox.<br>• 926 shots are rejected.<br>• Rejected shots are deleted 14 days after the upload finishes.<br>• Decisions on this roll can no longer change. |
| The result of a roll with no shot kept<br>SheetHeader, ApproveRoll (approve.result, nothing_kept) | Approved. Nothing goes to Immich. No shot is kept: all 48 shots are set aside when the roll is closed, and deleted 14 days later. | **Approved.**<br>• Nothing goes to Immich.<br>• All 48 shots are rejected.<br>• Rejected shots are deleted 14 days after the roll is closed.<br>• Decisions on this roll can no longer change. |
| The result of an uploaded roll<br>SheetHeader, ApproveRoll (approve.result, uploaded) | Uploaded 10 shots to Immich. The roll isn’t closed yet: 926 shots not kept are set aside when it is, and deleted 14 days later. | **Uploaded.**<br>• 10 shots are in Immich.<br>• The roll isn’t closed yet.<br>• 926 shots are rejected.<br>• Rejected shots are deleted 14 days after the roll is closed. |
| The result of a closed roll<br>SheetHeader, ApproveRoll (approve.result, closed, set aside) | Uploaded 10 shots to Immich. 926 shots not kept (1,838 files) are in `_rejected/2026-12-13_x100vi_01/` on the server until 2026-12-27, then deleted. To rescue one, copy it out of that folder before then. | **Closed.**<br>• 10 shots are in Immich.<br>• 926 shots are rejected.<br>• Their 1,838 files are in `_rejected/2026-12-13_x100vi_01/` on the server.<br>• They are deleted on 2026-12-27.<br>To rescue one, copy it out of that folder before then. |
| The result of a closed roll that uploaded nothing<br>SheetHeader, ApproveRoll (approve.result, closed, nothing kept) | Nothing was uploaded. All 48 shots (80 files) are in `_rejected/2026-12-12_iphone_01/` on the server until 2026-12-26, then deleted. To rescue one, copy it out of that folder before then. | **Closed.**<br>• Nothing was uploaded.<br>• All 48 shots are rejected.<br>• Their 80 files are in `_rejected/2026-12-12_iphone_01/` on the server.<br>• They are deleted on 2026-12-26.<br>To rescue one, copy it out of that folder before then. |
| The result of a closed roll with every shot kept<br>SheetHeader, ApproveRoll (approve.result, closed, nothing set aside) | Uploaded 48 shots to Immich. Nothing is set aside. | **Closed.**<br>• 48 shots are in Immich.<br>• No shot is rejected. |
| The result of a closed roll whose rejected files are deleted<br>SheetHeader, ApproveRoll (approve.result, closed, deleted) | Uploaded 10 shots to Immich. The 926 shots not kept were deleted. | **Closed.**<br>• 10 shots are in Immich.<br>• The 926 rejected shots were deleted. |
| The line under Approve roll<br>ApproveRoll (approve.note) | Approving sends 10 kept shots to Immich and the library. 926 shots are not kept: they are set aside and deleted 14 days after the upload finishes. | **Approving this roll**<br>• 10 kept shots go to Immich and the library.<br>• 926 discarded shots are deleted 14 days after the upload finishes. |
| The line under Approve roll, every shot kept<br>ApproveRoll (approve.note) | Approving sends 48 kept shots to Immich and the library. | Stays. One fact. |
| The line under Approve roll, no shot kept<br>ApproveRoll (approve.note) | Approving sends nothing to Immich. No shot is kept: all 48 shots are set aside and deleted 14 days later. | **Approving this roll**<br>• Nothing goes to Immich.<br>• All 48 shots are discarded.<br>• They are deleted 14 days after the roll is closed. |
| The confirmation<br>ApproveRoll (approve.confirmNote) | This can’t be undone. 10 kept shots go to Immich and the library. 926 shots are not kept: they are set aside and deleted 14 days after the upload finishes. | **This can’t be undone.**<br>• 10 kept shots go to Immich and the library.<br>• 926 discarded shots are deleted 14 days after the upload finishes. |
| The confirmation, no shot kept<br>ApproveRoll (approve.confirmNote) | This can’t be undone. Nothing goes to Immich. No shot is kept: all 48 shots are set aside and deleted 14 days later. | **This can’t be undone.**<br>• Nothing goes to Immich.<br>• All 48 shots are discarded.<br>• They are deleted 14 days after the roll is closed. |
| The third press, no shot kept<br>ApproveRoll (approve.confirmNothingNote) | No shot on this roll is kept. Nothing goes to Immich, and all 48 shots are set aside and deleted 14 days later. Press again to approve. | **No shot on this roll is kept.**<br>• Nothing goes to Immich.<br>• All 48 shots are deleted 14 days after the roll is closed.<br>Press again to approve. |
| The line while only the discarded shots show<br>ApproveRoll (approve.showing) | Showing the 926 shots not kept. To change a decision, cancel first. | Stays. One fact and what to do. The word changes: “Showing the 926 discarded shots.” |
| Approve roll is off<br>ApproveRoll (approve.blocked) | Approve roll is off: 1 change wasn’t saved. Retry it, or dismiss its message, first. | Stays. One fact and what to do. |
| The upload failed<br>InlineError under the header (errors.upload) | The upload to Immich failed. / The 10 shots are safe in the outbox. On the server, run `image-roll upload 2026-12-13_x100vi_01 --retry` | **The upload to Immich failed.**<br>The 10 shots are safe in the outbox.<br>On the server, run `image-roll upload 2026-12-13_x100vi_01 --retry` |
| The upload is waiting for a hand<br>InlineError under the header (errors.uploadWaiting) | The upload isn’t finished. / The roll is approved, and every original is safe on the server. / (the server’s reason) | **The upload isn’t finished.**<br>• The roll is approved.<br>• Every original is safe on the server.<br>(the server’s reason) |
| The rolls didn’t load<br>InlineError (errors.rollsUnreachable) | The rolls didn’t load. / The server didn’t answer. Nothing on it has changed. Check that image-roll is running on the server. | **The rolls didn’t load.**<br>• The server didn’t answer.<br>• Nothing on it has changed.<br>Check that image-roll is running on the server. |
| A roll or a shot’s details didn’t load<br>InlineError (errors.rollUnreachable, errors.shotDetails) | The roll 2026-12-13_x100vi_01 didn’t load. / The server didn’t answer. Nothing on it has changed. | **The roll 2026-12-13_x100vi_01 didn’t load.**<br>• The server didn’t answer.<br>• Nothing on it has changed. |
| The dataset isn’t set up<br>InlineError (errors.datasetNotReady) | The photos dataset isn’t set up. / The server is running and has no catalogue yet. Check that the dataset is mounted, then on the server run `image-roll init` | **The photos dataset isn’t set up.**<br>• The server is running.<br>• It has no catalogue yet.<br>Check that the dataset is mounted, then on the server run `image-roll init` |
| A decision the server didn’t answer<br>InlineError, pinned (errors.refusedDecision, no reason) | The keep for DSCF4129 wasn’t saved. / DSCF4129 is still undecided. The server didn’t answer. Check that it is running, then retry. | **The keep for DSCF4129 wasn’t saved.**<br>• DSCF4129 is still undecided.<br>• The server didn’t answer.<br>Check that it is running, then retry. |
| A decision the server answered late<br>InlineError, pinned (errors.refusedUnknown) | It isn’t known whether the keep for DSCF4129 was saved. / The server didn’t answer in time. DSCF4129 shows what the server last confirmed. Check it, then retry or dismiss this message. | **It isn’t known whether the keep for DSCF4129 was saved.**<br>• The server didn’t answer in time.<br>• DSCF4129 shows what the server last confirmed.<br>Check it, then retry or dismiss this message. |
| An undo that failed<br>InlineError, pinned (errors.undo, no reason) | The last decision wasn’t undone. / The server didn’t answer. Every decision is as it was. Check that the server is running, then try again. | **The last decision wasn’t undone.**<br>• The server didn’t answer.<br>• Every decision is as it was.<br>Check that the server is running, then try again. |
| An undo answered late<br>InlineError, pinned (errors.undoUnknown) | It isn’t known whether the last decision was undone. / The server didn’t answer in time. The shots show what the server last confirmed. Check them, then press Z again if the decision is still there. | **It isn’t known whether the last decision was undone.**<br>• The server didn’t answer in time.<br>• The shots show what the server last confirmed.<br>Check them, then press Z again if the decision is still there. |
| An approval on other decisions<br>InlineError under the header (errors.approvalChanged) | The roll wasn’t approved. / The server holds other decisions than the ones on screen when Approve was pressed. The counts now show the server’s. Check them, then approve again. | **The roll wasn’t approved.**<br>• The server holds other decisions than the ones on screen when Approve was pressed.<br>• The counts now show the server’s.<br>Check them, then approve again. |
| An approval of nothing, with a shot kept<br>InlineError under the header (errors.approvalShotsKept) | The roll wasn’t approved. / A shot is kept now: the server holds 1 kept shot. The counts show the server’s. Check them, then approve again. | **The roll wasn’t approved.**<br>• A shot is kept now: the server holds 1 kept shot.<br>• The counts show the server’s.<br>Check them, then approve again. |
| An approval answered late<br>InlineError under the header (errors.approvalUnknown) | It isn’t known whether the roll was approved. / The server didn’t answer in time. It may still be copying the files. Every decision is kept. Wait a minute, then approve again. | **It isn’t known whether the roll was approved.**<br>• The server didn’t answer in time.<br>• It may still be copying the files.<br>• Every decision is kept.<br>Wait a minute, then approve again. |
| An approval the server didn’t answer<br>InlineError under the header (errors.approval, no reason) | The roll wasn’t approved. / The server didn’t answer. Every decision is kept. Check that the server is running, then approve again. | **The roll wasn’t approved.**<br>• The server didn’t answer.<br>• Every decision is kept.<br>Check that the server is running, then approve again. |
| A paused login<br>InlineError above the login (errors.loginPaused) | The login is paused. / The user name or the password is wrong. After 5 failed logins in a row, the server makes the next one wait. Check both, then log in again when the time is up. | **The login is paused.**<br>• The user name or the password is wrong.<br>• After 5 failed logins in a row, the server makes the next one wait.<br>Check both, then log in again when the time is up. |
| A paused login, not checked<br>InlineError above the login (errors.loginPaused) | The login is paused. / This login wasn’t checked. After 5 failed logins in a row, the server makes the next one wait. Log in again when the time is up. | **The login is paused.**<br>• This login wasn’t checked.<br>• After 5 failed logins in a row, the server makes the next one wait.<br>Log in again when the time is up. |
| A logout that failed<br>InlineError (errors.logOut, no reason) | The logout didn’t work. / The server didn’t answer. This browser is still logged in. Check that image-roll is running on the server, then log out again. | **The logout didn’t work.**<br>• The server didn’t answer.<br>• This browser is still logged in.<br>Check that image-roll is running on the server, then log out again. |
| A card copy that failed<br>CardProgress, failed (errors.cardCopy) | The card wasn’t copied. / Nothing on the card changed, and the card can be removed. Put it back in to copy it again. / (the server’s message) / (its hint) | **The card wasn’t copied.**<br>• Nothing on the card changed.<br>• The card can be removed.<br>Put it back in to copy it again.<br>(the server’s message, then its hint) |
| An analysis that failed after a card copy<br>CardProgress, failed (errors.cardAnalysis) | The analysis of 2026-12-13_x100vi_02 didn’t finish. / The roll is saved, and the card can be removed. / (the server’s message) / (its hint) | **The analysis of 2026-12-13_x100vi_02 didn’t finish.**<br>• The roll is saved.<br>• The card can be removed.<br>(the server’s message, then its hint) |
| A card copy that finished<br>CardProgress (card.ready, card.removable, card.noFormat) | 2026-12-13_x100vi_02 is ready for review. 412 shots / The card can be removed. Don’t format it until the roll is in Immich. | **`2026-12-13_x100vi_02` is ready for review.**<br>• It holds 412 shots.<br>• The card can be removed.<br>Don’t format it until the roll is in Immich. |
| A card with no new file<br>CardProgress (card.nothingNew, card.noRoll) | The card holds no new files. / No roll was made. The card can be removed. | **The card holds no new files.**<br>• No roll was made.<br>• The card can be removed. |
| A card copy that stalled<br>CardProgress (card.stalledCopy, card.seeWhy) | No progress for 3 minutes / The card reader may have stopped answering. Nothing on the card changed. To see why, on the server run: `journalctl -u 'image-roll-ingest@*' -n 20` | **No progress for 3 minutes**<br>• The card reader may have stopped answering.<br>• Nothing on the card changed.<br>To see why, on the server run: `journalctl -u 'image-roll-ingest@*' -n 20` |
| An analysis that stalled<br>CardProgress (card.stalledAnalysis) | No progress for 3 minutes / The analysis may have stopped. The roll’s files are safe. | **No progress for 3 minutes**<br>• The analysis may have stopped.<br>• The roll’s files are safe. |
| The card is free while the analysis runs<br>CardProgress (card.removable, card.noFormat) | The card can be removed. Don’t format it until the roll is in Immich. | Stays. One fact and what to do. |
| A roll saved before its analysis<br>CardProgress (card.saved, card.analysisNext) | 2026-12-13_x100vi_02 is saved. The analysis starts next. | Stays. A heading and one fact: the second line takes no bullet. |
| Files not in Immich<br>NotInImmich (notInImmich.detail, in the library) | 1 file isn’t in Immich / immich-go left it out of the upload. It’s in the library with the other kept files. To put it in Immich, upload it from there by hand. | **1 file isn’t in Immich**<br>• immich-go left it out of the upload.<br>• It’s in the library with the other kept files.<br>To put it in Immich, upload it from there by hand. |
| Files not in Immich, several<br>NotInImmich (notInImmich.detail, in the library) | 14 files aren’t in Immich / immich-go left them out of the upload. They’re in the library with the other kept files. To put one in Immich, upload it from there by hand. | **14 files aren’t in Immich**<br>• immich-go left them out of the upload.<br>• They’re in the library with the other kept files.<br>To put one in Immich, upload it from there by hand. |
| Files not in Immich, not in the library yet<br>NotInImmich (notInImmich.detail, uploaded) | 1 file isn’t in Immich / immich-go left it out of the upload. It goes into the library with the other kept files when the roll is closed. Once it’s there, upload it by hand to put it in Immich. The list gives the path in the roll. | **1 file isn’t in Immich**<br>• immich-go left it out of the upload.<br>• It goes into the library with the other kept files when the roll is closed.<br>• The list gives its path in the roll.<br>Once it’s there, upload it by hand to put it in Immich. |
| A deleted shot<br>ShotDetail (detail.deletedWhy) | Deleted / This shot was not kept. Its files were deleted after the roll was closed. | **Deleted**<br>• This shot was rejected.<br>• Its files were deleted after the roll was closed. |
| A set-aside shot<br>ShotDetail (detail.setAsideWhere) | Set aside / The files are in `_rejected/2026-12-13_x100vi_01/` on the server until 2026-12-27, then deleted. | **Set aside**<br>• The files are in `_rejected/2026-12-13_x100vi_01/` on the server.<br>• They are deleted on 2026-12-27. |
| Every toast<br>Toast (toast.*, edit.message) | Kept 3 shots. · Cleared the keep on 3 shots. · Undone. DSCF4129 is undecided again. · Nothing to undo. · Nothing was undone, because the change before it wasn’t saved. · Decisions on this roll can no longer change. · Approve roll is waiting for its second press. Cancel it to change a decision. · Edit is coming. Nothing changed. | Stays. A toast is one fact in the past tense (voice.md). Two sentences there are one fact and what to do. |
| Errors with one fact<br>InlineError (approvalDropped, approvalCancelled, decisionOnApprovedRoll, unknownRoll, unknownShot, unknownPage, preview, loginFailed, loginEmpty, loginBusy, loginUnreachable, loginUnknown, loginRefused, and every error with the server’s reason) | e.g. The preview for DSCF4138 didn’t load. / The original is safe on the server. | Stays. A heading and one line: what failed, then one fact or one fact and what to do. The server’s reason keeps its caption line. |
| Empty states<br>EmptyState (empty.noRolls, empty.notAnalysed) | No rolls yet. Plug a card into the server and the roll appears here once the copy is verified. | Stays. One fact and what to do. |

## Notes

1. **Dropped words.** "Set aside" leaves the approved, uploaded and nothing-kept lists, as it left
   the owner's example: the closed roll names the folder, which is where a rescue happens.
2. **The days.** The owner's example says "Rejected images will be deleted in 14 days". The
   proposal says "14 days after the upload finishes" (approved) and "14 days after the roll is
   closed" (uploaded, nothing kept), because the days count from the end of the upload or from the
   close, as today's copy says (call 35). "In 14 days" would be wrong by the length of the upload.
3. **One fact added.** The nothing-kept roll gains "Decisions on this roll can no longer change.",
   as the approved roll says it.
4. **"Every decision is kept."** (three approval errors) means "every decision is as it was", but
   "kept" is also the decision. The list keeps today's words; the build may want "Every decision
   is as it was.", the undo errors' words.
5. **The counts.** Past review the header's third count reads "rejected" here, following the
   decided words; in review it still reads "undecided", while the confirmation's list says
   "discarded". Whether the count becomes "discarded" in review belongs to the words decision, not
   to this one.
6. **The filter** is drawn as "Show discarded", its decided name.
7. **Accessibility for the build.** The header's result keeps `role="status"` on the whole block
   (heading and list), an InlineError keeps `role="alert"`. The list is a real `ul` (A, B) or `dl`
   (C), so a screen reader announces the count of items. B's "•" for a fact with no figure is
   `aria-hidden`.
8. **Data.** The owner's figures: 936 shots, 10 kept, 926 rejected. The files, the dates and the
   second roll are plausible, not taken from the server.

## What the pick adds to the design system (before any code)

- **Every option:** `voice.md` gains the rule (two or more facts make a heading and a list; one
  fact stays a sentence; a toast stays one sentence) and loses "the app never says rejected" for
  the decided words; its "Instead of, write" rows for the approval change. ApproveRoll's,
  InlineError's, CardProgress's and NotInImmich's READMEs and previews show the list form, and the
  copy in `frontend/src/lib/copy.ts` returns a heading and items in place of one string
  (`ResultCopy`, `ErrorCopy`). `docs/brand-design.md` §10 gains a numbered call for the form, and
  `docs/brand.md` §4 lists this mockup.
- **A:** the bullet and its indent, `space-4` with the "•" at `space-1`, in `foundations.md`.
- **B:** a figure column in `foundations.md`: `title-3` (or `code` in a caption line),
  right-aligned, `space-2` before the text.
- **C:** the facts list of the ShotDetail becomes a shared pattern, with the term column at most
  45% of the width.

## Decision

**A**, a heading in `label` and plain bullets in `body`. Also decided: "Rejected shots are deleted 14 days after the upload finishes" (the exact wording); a nothing-kept roll also says "Decisions on this roll can no longer change."; "Every decision is kept" becomes "Every decision is as it was." Words (2026-12-13): "discarded" during review, "rejected" once a roll is approved.

The owner's words, 2026-12-14: "5. a". Asked about the 14 days, the nothing-kept line and "Every decision is kept": "Yes, all recommended".

## Rounds

- **1, 2026-12-13:** the first options, A, B and C.
- **Decided, 2026-12-14:** see Decision.

## How this mockup is built

`index.html` is the page and `words.js` the table of messages. `screen.css`, `screen.js` and
`photos.js` are links to the files in [`../shared/`](../shared/README.md). The shared files still
draw the withdrawn reject state, so this page draws its own shell, header and tiles. Build and
render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261213-lists-not-prose
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261213-lists-not-prose/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```
