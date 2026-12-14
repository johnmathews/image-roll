# The password lives in the catalogue once changed

**Status:** accepted (2026-12-14). Amends [ADR-0011](0011-the-app-has-its-own-login.md), decision item 4 and consequence 1.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

Under ADR-0011 a new password meant editing the settings file and a restart. John asked for a Profile page that changes it (mockup `261213-account-settings-profile`, 2A). He chose the catalogue as its store (2026-12-13), and the cookie's stamp, an HMAC of the password hash, over a session counter to end the other sessions (2026-12-14).

## 2. Decision

1. Migration 0006 adds the table `account`: at most one row, with a user name, a scrypt hash, when it was set and by what.
2. While that row's user name is `IMAGE_ROLL_LOGIN_USER`, its hash logs in and the settings file's does not. The user name and the session secret stay in the settings file.
3. The login reads the catalogue at every check, so a change applies at once.
4. `POST /api/account/password` takes the current password and the new one twice. A new password has 15 to 1024 characters and no other rule (NIST SP 800-63B, revision 4). A wrong current password counts toward the login's failures.
5. A new hash gives a new stamp, which ends every session. The changing browser gets a new cookie in the same answer.
6. `image-roll reset-password` on the server stores a new hash the same way. `--forget` removes the row, so the settings file's hash logs in again.
7. No answer and no log line holds a hash, the session secret or the Immich API key.

## 3. Consequences

1. The migration is one-way: an earlier release refuses schema 6. Back up the catalogue before the first start. To back out, restore that backup and install the earlier release, losing a password changed since.
2. A forgotten password needs a shell on the server.
3. A new hash in the settings file does nothing while the catalogue holds one.
4. With no catalogue file (the dataset not mounted) the settings file's password logs in, and everything that needs the dataset answers 503. A catalogue that is there and cannot be read refuses every login.
5. Every request with a session opens the catalogue once more, about 0.4 ms on local disk.
6. Logging out everywhere without a new password would need a counter: a new decision.
