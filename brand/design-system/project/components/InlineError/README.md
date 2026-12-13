What failed, what is safe, and the one thing to do about it, shown where the failure is.

## Use

- One panel: `panel`, a 1px `line` border, `radius-lg` corners, `space-3` of padding above and `space-4` at the sides and below, its lines `space-2` apart.
- **First line:** the error glyph and what failed, in `label` and `error-ink`: "The preview for DSCF4138 didn’t load."
- **Second line:** what is safe, or why, in `body` and `ink`: "The original is safe on the server."
- **Then one action:** a secondary Button that says "Retry" and the thing that failed ("Retry preview"). When the fix needs the server, the action is the command to run, in IBM Plex Mono.
- It carries `role="alert"` and stays until the failure is dealt with.
- **A hint** may follow the reason, in `body` and `ink`: what the server says to do. A failed card copy has one.
- It sits in the place of the thing that failed: the photo's place in the ShotDetail, above the grid of the ContactSheet, under the SheetHeader after a failed approval, above the panel of the LoginScreen, and in the CardProgress band's place after a failed card copy.
- **In the CardProgress band** the band is the panel: `panel` edge to edge with a 1px `line` rule below. The lines sit on it with no border, corners or padding of their own.

## States

| Failure | Says | Action |
| --- | --- | --- |
| A preview | "The preview for DSCF4138 didn’t load." "The original is safe on the server." | "Retry preview" |
| A decision the server refused | "The keep for DSCF4129 wasn’t saved." "DSCF4129 is still undecided." Then the server’s reason in `caption` and `ink-secondary` | "Retry keep", "Show shot", "Dismiss message" |
| A decision the server did not answer | "It isn’t known whether the keep for DSCF4129 was saved." Then that the shot shows what the server last confirmed | The same three |
| A confirm step that closed by itself | "Approve roll was cancelled." "The decisions changed while it waited for the second press. Check the counts, then approve again." | The Approve roll button comes back |
| The roll list | "The rolls didn’t load." "The server didn’t answer. Nothing on it has changed." | "Retry rolls" |
| An approval | "The roll wasn’t approved." Then the file that stopped it and what to check | The Approve roll button comes back |
| An upload | "The upload to Immich failed." "The 36 shots are safe in the outbox." | The command: `image-roll upload <roll> --retry` |
| A login | "The login didn’t work." "The user name or the password is wrong. Check both, then log in again." | None in the panel: the form is under it |
| A login the server holds back | "The login is paused." Then why and what to do, and the seconds left as the last line: "4 seconds left" (LoginScreen) | None: it goes when the count ends |
| A card copy | "The card wasn’t copied." "Nothing on the card changed, and the card can be removed. Put it back in to copy it again." (the second part only when the server says the card can be removed). Then the server's message in `caption` and `ink-secondary`, and its hint | "Dismiss message" |
| An analysis after a card copy | "The analysis of 2026-12-13_x100vi_01 didn’t finish." "The roll is saved, and the card can be removed." Then the server's message and hint | "Dismiss message" |
| A logout | "The logout didn’t work." "The server didn’t answer, so this browser is still logged in." Then what to check | "Retry log out" |

## A refused decision

A keep the server refused, or a keep it would not clear, is the one failure that takes three actions, `space-2` apart and wrapping: "Retry keep" sends it again, "Show shot" puts focus on the shot, "Dismiss message" leaves the shot as the server has it.

- It stays until its retry is saved, a later decision on the same shot is saved, or it is dismissed. No key press and no other decision takes it away.
- It is pinned under the SheetHeader: `position: sticky` on a `canvas` ground with a 1px `line` border below, so it stays in view while the sheet scrolls under it.
- Several stack, one panel each, `space-3` apart, the newest first. A second refusal for the same shot replaces the first. Past half the window's height the stack scrolls in itself, so the sheet stays in view.
- The shot's ShotTile says the same in its caption, "Keep wasn’t saved".
- While one shows, ApproveRoll is off. An approval would act on a decision the reviewer did not mean.
- A failed undo sits in the same place with "Retry undo" and "Dismiss message".

## Never

`keep` or `accent` for an error. `error-ink` for a shot that is not kept: that is no error. An error code before the sentence. An error in a Toast.

## You provide

What failed, what is safe, and the action.
