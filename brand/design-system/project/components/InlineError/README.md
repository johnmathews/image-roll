What failed, what is safe, and the one thing to do about it, shown where the failure is.

## Use

- One panel: `panel`, a 1px `line` border, `radius-lg` corners, `space-3` of padding above and `space-4` at the sides and below, its lines `space-2` apart.
- **First line:** the error glyph and what failed, in `label` and `error-ink`: "The preview for DSCF4138 didn’t load."
- **Second line:** what is safe, or why, in `body` and `ink`: "The original is safe in the inbox."
- **Then one action:** a secondary Button that says "Retry" and the thing that failed ("Retry preview"). When the fix needs the server, the action is the command to run, in IBM Plex Mono.
- It carries `role="alert"` and stays until the failure is dealt with.
- It sits in the place of the thing that failed: the photo's place in the ShotDetail, above the grid of the ContactSheet, under the SheetHeader after a failed approval, above the panel of the LoginScreen.

## States

| Failure | Says | Action |
| --- | --- | --- |
| A preview | "The preview for DSCF4138 didn’t load." "The original is safe in the inbox." | "Retry preview" |
| The roll list | "The rolls didn’t load." "The server didn’t answer. Nothing on it has changed." | "Retry rolls" |
| An approval | "The roll wasn’t approved." Then the file that stopped it and what to check | The Approve roll button comes back |
| An upload | "The upload to Immich failed." "The 36 shots are safe in the outbox." | The command: `image-roll upload <roll> --retry` |
| A login | "The login didn’t work." "The user name or the password is wrong. Check both, then log in again." | None in the panel: the form is under it |
| A login the server holds back | "The login is paused." Then why and what to do, and the seconds left as the last line: "4 seconds left" (LoginScreen) | None: it goes when the count ends |
| A logout | "The logout didn’t work." "The server didn’t answer, so this browser is still logged in." Then what to check | "Retry log out" |

## Never

`reject` for an error, or `error-ink` for a rejected shot. An error code before the sentence. An error in a Toast.

## You provide

What failed, what is safe, and the action.
