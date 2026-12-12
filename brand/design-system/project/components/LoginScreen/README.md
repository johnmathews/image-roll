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
| No answer after 1 second | "The login is waiting for the server." "After 5 failed logins in a row, the server makes each new one wait, for up to 30 seconds. The answer shows here." | The button is switched off: 40% opacity. The fields keep what was typed |
| A failed login | "The login didn’t work." "The user name or the password is wrong. Check both, then log in again." | The user name stays. The password field is emptied and has focus |
| An empty field | "The login wasn’t sent." "The user name or the password is empty. Fill in both, then log in." | Focus is in the first empty field |
| Too many logins waiting | "The login wasn’t checked." "Other logins are already waiting their turn on the server. Wait a minute, then log in again." | As a failed login |
| The server did not answer | "The login didn’t reach the server." "The server didn’t answer. Check that image-roll is running on the server, then log in again." | Both fields keep what was typed |

- A failed login never says which of the two was wrong.
- The server does not say how long a login waits, so the waiting message gives no time left. It goes when the server answers.

## Never

A message that names the wrong field. A second button, a "forgot password" link or a "remember me" box: the app has one user, whose password is set on the server. A logo or a picture.

## You provide

What happens after a login: where the app opens.

## In the app

A `<main>` holding a `<form>`. The app's name is the screen's `<h1>`. The button is the form's submit button. The message carries `role="alert"`. No Reka UI primitive is needed.
