What failed, what is safe, and the one thing to do about it, shown where the failure is.

## Use

- One panel: `panel`, a 1px `line` border, `radius-lg` corners, `space-3` of padding above and `space-4` at the sides and below, its lines `space-2` apart.
- **First line:** the error glyph and what failed, in `label` and `error-ink`: "The preview for DSCF4138 didn’t load."
- **Second line:** what is safe, or why, in `body` and `ink`: "The original is safe on the server."
- **Two or more facts make a list** under the first line (Foundations, Lists): one fact per item in `body` and `ink`, a "•" in `ink-secondary` before each, then what to do as one line after the list. The first line, the list and that line sit `space-1` apart: "The rolls didn’t load." / "The server didn’t answer." · "Nothing on it has changed." / "Check that image-roll is running on the server." One fact, or one fact and what to do, stays a line with no bullet.
- **Then one action:** a secondary Button that says "Retry" and the thing that failed ("Retry preview"). When the fix needs the server, the action is the command to run, in IBM Plex Mono.
- It carries `role="alert"` and stays until the failure is dealt with.
- **The server's reason** keeps its own line in `caption` and `ink-secondary`, after the facts, in the server's words. It is never cut into items.
- **A hint** may follow the reason, in `body` and `ink`: what the server says to do. A failed card copy has one.
- It sits in the place of the thing that failed: the photo's place in the ShotDetail, above the grid of the ContactSheet, under the SheetHeader after a failed approval, above the panel of the LoginScreen, and in the CardProgress band's place after a failed card copy.
- **In the CardProgress band** the band is the panel: `panel` edge to edge with a 1px `line` rule below. The lines sit on it with no border, corners or padding of their own.

## States

| Failure | Says | Action |
| --- | --- | --- |
| A preview | "The preview for DSCF4138 didn’t load." "The original is safe on the server." | "Retry preview" |
| A decision the server refused | "The keep for DSCF4129 wasn’t saved." "DSCF4129 isn’t kept." Then the server’s reason in `caption` and `ink-secondary`. With no answer from the server: "DSCF4129 isn’t kept." · "The server didn’t answer." / "Check that it is running, then retry." | "Retry keep", "Show shot", "Dismiss message" |
| A decision the server did not answer in time | "It isn’t known whether the keep for DSCF4129 was saved." / "The server didn’t answer in time." · "DSCF4129 shows what the server last confirmed." / "Check it, then retry or dismiss this message." | The same three |
| A turn or an exposure the server refused (R and A) | "The turn of DSCF4133 wasn’t saved." or "The exposure of DSCF4133 wasn’t set." "DSCF4133 shows only the changes that were saved.": other turns of it can be. Then the server’s reason, as for a decision. Turns that failed one after another share one panel: "2 turns of DSCF4133 weren’t saved." | "Retry turn" or "Retry auto exposure", "Show shot", "Dismiss message" |
| A turn the server did not answer in time | "It isn’t known whether the turn of DSCF4133 was saved." / "The server didn’t answer in time." · "DSCF4133 shows what the server last confirmed." / "Check it, then turn it again or dismiss this message." | "Show shot", "Dismiss message". No retry: it could turn the photo twice |
| An exposure the server did not answer in time | "It isn’t known whether the exposure of DSCF4133 was set." Then as for a decision | "Retry auto exposure", "Show shot", "Dismiss message" |
| An edit on a roll that was approved elsewhere | "The edit wasn’t saved." "This roll has been approved, and its photos can no longer be edited." | None |
| A confirm step that closed by itself | "Approve roll was cancelled." "The decisions changed while it waited for the second press. Check the counts, then approve again." | The Approve roll button comes back |
| The roll list | "The rolls didn’t load." / "The server didn’t answer." · "Nothing on it has changed." / "Check that image-roll is running on the server." | "Retry rolls" |
| An approval | "The roll wasn’t approved." Then the file that stopped it and what to check. With no answer from the server: "The server didn’t answer." · "Every decision is as it was." / "Check that the server is running, then approve again." | The Approve roll button comes back |
| An approval answered late | "It isn’t known whether the roll was approved." / "The server didn’t answer in time." · "It may still be copying the files." · "Every decision is as it was." / "Wait a minute, then approve again." | The Approve roll button comes back |
| An upload | "The upload to Immich failed." "The 36 shots are safe in the outbox." One fact, so no bullet. | The line "On the server, run `image-roll upload <roll> --retry`" |
| An upload that waits for a hand | "The upload isn’t finished." / "The roll is approved." · "Every original is safe on the server." Then the server’s reason | None |
| A login | "The login didn’t work." "The user name or the password is wrong. Check both, then log in again." | None in the panel: the form is under it |
| A login the server holds back | "The login is paused." / "The user name or the password is wrong." · "After 5 failed logins in a row, the server makes the next one wait." / "Check both, then log in again when the time is up." Then the seconds left as the last line: "4 seconds left" (LoginScreen) | None: it goes when the count ends |
| A card copy | "The card wasn’t copied." / "Nothing on the card changed." · "The card can be removed." / "Put it back in to copy it again." (the second item and the line only when the server says the card can be removed). Then the server's message in `caption` and `ink-secondary`, and its hint | "Dismiss message" |
| An analysis after a card copy | "The analysis of 2026-12-13_x100vi_01 didn’t finish." / "The roll is saved." · "The card can be removed." Then the server's message and hint | "Dismiss message" |
| A logout | "The logout didn’t work." / "The server didn’t answer." · "This browser is still logged in." / "Check that image-roll is running on the server, then log out again." | "Retry log out" |
| A password change | "The password wasn’t changed." then one of: "The current password is wrong. Type it again, then change the password." · "The new password has 9 characters. It needs at least 15." · "The two new passwords aren’t the same. Type the new password in both fields again." · "A field is empty. Fill in all three, then change the password." One fact, so no bullet | None in the panel: the form is under it (ProfileScreen) |
| A password change the server holds back | "The password change is paused." / the reason · "After 5 failed logins in a row, the server makes the next one wait." / what to do, then the seconds left, as the LoginScreen says them | None: it goes when the count ends |
| A password change the server did not answer | "It isn’t known whether the password changed." / "The server didn’t answer." / "Check that image-roll is running on the server. Then log in elsewhere with the new password to see whether it took." | None |

## The result note, its plain sibling

What just worked, where a failure would have shown: the same panel and lines with no glyph and no colour. Only the ProfileScreen uses it, for a changed password.

- The panel of an InlineError: `panel`, a 1px `line` border, `radius-lg` corners, the same padding.
- **First line:** what happened, in `label` and `ink`: "Password changed."
- **Then the facts as a list** in `body` and `ink`, a "•" in `ink-secondary` before each (Foundations, Lists): "This browser stays logged in." · "Every other browser and device is logged out." · "Each of them logs in again with the new password."
- It carries `role="status"`, so a screen reader reads it once, politely. It goes when the form is sent again or the screen closes.
- **No colour.** Nothing failed, so `error-ink` is wrong; `keep` means a kept shot only; `accent` is the main action. The words say it worked.

## A refused decision

A keep the server refused, or a keep it would not clear, is the one failure that takes three actions, `space-2` apart and wrapping: "Retry keep" sends it again, "Show shot" puts focus on the shot, "Dismiss message" leaves the shot as the server has it.

- It stays until its retry is saved, a later decision on the same shot is saved, or it is dismissed. No key press and no other decision takes it away.
- It is pinned under the SheetHeader: `position: sticky` on a `canvas` ground with a 1px `line` border below, so it stays in view while the sheet scrolls under it.
- Several stack, one panel each, `space-3` apart, the newest first. A second refusal for the same shot replaces the first. Past half the window's height the stack scrolls in itself, so the sheet stays in view.
- The shot's ShotTile says the same in its caption, "Keep wasn’t saved".
- **A refused turn or exposure** sits in the same place under the same rules. The photo goes back to what is saved. Only a later turn settles a turn, and only a later exposure an exposure.
- **A shot whose "viewed" mark did not reach the server** has no message: the app sends it again with the next ones, and nothing about the approval depends on it.
- While one shows, ApproveRoll is off. An approval would act on a decision the reviewer did not mean.
- A failed undo or redo sits in the same place with "Retry undo" or "Retry redo", and "Dismiss message".

## Never

`keep` or `accent` for an error, or for the result note. `error-ink` for a rejected shot: that is no error, and it has `reject`. `reject` for an error. A paragraph of several facts: they are a list. An error code before the sentence. An error in a Toast.

## You provide

What failed, what is safe, and the action.
