# No login on a reachable address is refused

**Status:** accepted (2026-12-16).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

[ADR-0011](0011-the-app-has-its-own-login.md) refuses a server with no login whose allowed host names reach past this machine. It says nothing of the address the server listens on. `image-roll serve --host 0.0.0.0` with no login warned and started, and the container image starts that way. Anyone who reached the port could send `Host: localhost`, read the photos and approve a roll, which deletes every shot not marked keep (#22).

A container needs to listen on every address inside it, and its published port decides who reaches it. The server cannot see how the port is published, so the person who runs it has to say. John chose an environment variable, left unset in the image (2026-12-16).

## 2. Decision

1. With no login, `serve` refuses to start on an address that is not loopback. The message says why. The hint names the three login settings, and the setting below with the port published on this machine only.
2. `IMAGE_ROLL_LOCAL_PORT_ONLY=1` is the one way through. It says the port is reachable from this machine only. The server then starts with no login and says so. Any value but `1`, or empty, is refused.
3. The container image does not set it. Whoever runs the image sets it beside `-p 127.0.0.1:8420:8420`, or sets the login.
4. The demo password is public, so a login that uses it, from `--demo-login` or set by hand, is refused on such an address too, under the same rule. A loopback address with no login starts as before.

## 3. Consequences

1. `docker run` of the image with no login and no setting exits at once with the reason. The image workflow's health check passes the setting.
2. The setting is a promise the server cannot check. Set with a port published on every address, the app is as open as before.
3. The setting changes nothing for a server with a login, or one on a loopback address.
4. The guest's unit listens on `127.0.0.1` with a login and is unaffected.
