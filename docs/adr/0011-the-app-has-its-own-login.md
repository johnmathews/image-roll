# The app has its own login

**Status:** accepted (2026-12-12).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The review app had no login. It answered only to listed host names and refused cross-site writes, and it relied on a proxy or a private network to keep strangers out. Approve now leads to deleting rejected files ([ADR-0010](0010-keep-only-the-keepers.md)), so anyone who reaches the app can destroy photographs.

Three options were put to John: the private network alone, the proxy's login, or a login in the app. He chose the login in the app. It works the same behind any proxy and on any network, and it does not depend on a second service being configured correctly.

## 2. Decision

1. The app has one user. Every route under `/api` needs a session, except the health check and the log-in route.
2. A session is a signed cookie: HttpOnly, `SameSite=Lax`, and `Secure` whenever the app answers to a host that is not the machine itself.
3. The password is stored as a scrypt hash and compared in constant time. A command prints the hash for a password.
4. The user name, the hash and the session secret come from the environment file. No table holds them.
5. The app refuses to start on a non-loopback host without credentials.
6. A failed log-in does not say whether the user or the password was wrong, and repeated failures are slowed down.

## 3. Consequences

1. No user table, no password reset and no roles. Changing the password means a new hash in the environment file and a restart.
2. Changing the session secret logs everyone out.
3. A phone on plain HTTP gets no cookie, so use from another device needs TLS at the proxy.
4. The host allow-list and the cross-site check stay. The login is added to them and replaces neither.
5. A second user, or single sign-on at the proxy, would need a new decision.
6. A local demo uses the fixed demo credentials, and never on a deployed install.
