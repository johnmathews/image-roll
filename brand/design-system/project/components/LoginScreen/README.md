The screen before the app: the user name, the password and one button, on a panel in the middle of the window.

## Use

- Shown only by a server that asks for a login, to a browser that has none. A server with no login never shows it.
- The screen is `canvas` and has no AppShell: no roll list, no top bar and no CommandPalette.
- **One column** in the middle of the window, at most 320px wide, with `space-4` between it and the window's edges. Its parts sit `space-3` apart.
- **The panel:** `panel`, a 1px `line` border, `radius-lg` corners and `space-6` of padding. Its parts sit `space-4` apart: the app's name in `title-2`, a TextField "User name", a TextField "Password", and the primary Button "Log in" at the left.
- **A message** is an InlineError above the panel, with two sentences: what happened and what to do. The panel moves down by the message's height.
- ⏎ in either field logs in.
- **Under 640px** the fields and the button are 44px tall, and the button is as wide as the panel.
- After a login the app opens where the reader was going: the address they asked for, or the screen they were on when the session ended.

## States

| State | Message | Fields and button |
| --- | --- | --- |
| Before a login | None | Both fields empty. Focus is in "User name" |
| Sent | None | "Logging in…" with `aria-busy="true"`, at full colour |
| The server holds logins back, after a login that was checked | "The login is paused." "The user name or the password is wrong. After 5 failed logins in a row, the server makes the next one wait. Check both, then log in again when the time is up." Then the count: "4 seconds left" | The button is switched off: 40% opacity. The user name stays. The password field is emptied and has focus |
| The server holds logins back, and did not check this one | "The login is paused." "This login wasn’t checked. After 5 failed logins in a row, the server makes the next one wait. Log in again when the time is up." Then the count | The button is switched off. Both fields keep what was typed. Focus is in the password field when it was in neither |
| The count reaches zero | None: the screen is as it was before a login | The button works again. Focus stays where it was |
| A failed login | "The login didn’t work." "The user name or the password is wrong. Check both, then log in again." | The user name stays. The password field is emptied and has focus |
| An empty field | "The login wasn’t sent." "The user name or the password is empty. Fill in both, then log in." | Focus is in the first empty field |
| Too many logins waiting | "The login wasn’t checked." "Other logins are already waiting their turn on the server. Wait a minute, then log in again." | As a failed login |
| The server did not answer | "The login didn’t reach the server." "The server didn’t answer. Check that image-roll is running on the server, then log in again." | Both fields keep what was typed |

- A failed login never says which of the two was wrong.
- A reader who opens the screen during a wait sees no count until the first press of "Log in": the server refuses it at once and gives the seconds left.

## The count

- **Every figure is the server's.** The seconds come from the server's answer to the login, and so does the "5" in the message. The screen never guesses a wait: with no figure from the server it shows no count.
- **Plain words, one line:** "4 seconds left", then "1 second left". In `label` and `ink`, as the last line of the message, with tabular figures so the line does not shift. It goes down by one each second and is never shown as 0.
- **The button** is switched off while the count runs, and ⏎ in a field sends nothing. Nothing else on the screen is switched off: the reader can correct both fields while they wait.
- **Nothing moves.** The count changes as text, with no animation and no bar, so reduced motion changes nothing.
- **Read out politely, and not every second.** The message is read once, with the seconds the server gave. The count that changes is hidden from assistive tech (`aria-hidden="true"`), and the same first figure is in the message as text only a screen reader gets. A separate `role="status"` line says the seconds left at each multiple of 10 ("20 seconds left", "10 seconds left") and, at zero, "The wait is over. Log in again."
- **Focus** never moves when the count ends. When the wait starts with focus on the button, focus goes to the password field: a button that is switched off cannot hold it.

## Never

A message that names the wrong field. A second button, a "forgot password" link or a "remember me" box: the app has one user, whose password is set on the server. A logo or a picture.

## You provide

What happens after a login: where the app opens.

## In the app

A `<main>` holding a `<form>`. The app's name is the screen's `<h1>`. The button is the form's submit button. The message carries `role="alert"`. The count is the InlineError's last line, and the polite line is a visually hidden `<p role="status">` beside the message. No Reka UI primitive is needed.
