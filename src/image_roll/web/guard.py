"""Who may call the review app: the checks that come before the login.

A browser on the same machine or network can be driven by any web page it has
open, and it adds the session cookie to requests that page causes. Three checks
keep such a page out, whether the app has a login or not:

1. **Host.** Every request must name a host from ``IMAGE_ROLL_ALLOWED_HOSTS``.
   A page that points its own host name at this server's address (DNS
   rebinding) sends its own name, and is refused.
2. **Origin.** A request that can change something (any method but ``GET`` and
   ``HEAD``) is refused when the browser says another site sent it.
3. **JSON.** Every endpoint that writes takes ``application/json`` only. An
   HTML form cannot send that, and a script on another origin cannot send it
   without a preflight the API never answers.

Checks 1 and 2 are :class:`RequestGuard`, a middleware around the whole app.
Check 3 is :func:`require_json`, a dependency of each endpoint that writes, so
an unknown path or method still gets its 404 or 405. ``docs/api.md`` §1.
The login itself is :mod:`image_roll.web.auth`, which runs inside the guard.
"""

from __future__ import annotations

from collections.abc import Iterable
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from image_roll.config import ENV_ALLOWED_HOSTS
from image_roll.web.errors import ApiError, error_response

HOST_NOT_ALLOWED = "host_not_allowed"
CROSS_SITE_REQUEST = "cross_site_request"
UNSUPPORTED_MEDIA_TYPE = "unsupported_media_type"

#: In the allow-list, the entry that turns the host check off.
ANY_HOST = "*"
#: Methods that change nothing, so a page on another site may cause them.
SAFE_METHODS: frozenset[str] = frozenset({"GET", "HEAD"})
#: What ``Sec-Fetch-Site`` says when the page that sent the request is not this app's own.
_OTHER_SITES: frozenset[str] = frozenset({"cross-site", "same-site"})
_DEFAULT_PORTS = {"http": "80", "https": "443"}
#: The longest value quoted back from a request header, in characters.
_QUOTED = 80


#: Sent on every response. A page on another site that showed the app in a frame could
#: have its visitor click Keep, Reject or Approve without seeing them, and those clicks
#: are same-origin requests. No page of the app is ever meant to be framed.
NO_FRAMING = {"Content-Security-Policy": "frame-ancestors 'none'", "X-Frame-Options": "DENY"}
#: Sent on every response. ``nosniff``: a browser uses the type the server names and never
#: guesses a script out of other bytes. ``same-origin``: a link out of the app tells the
#: other site nothing, a roll's name included. (``no-referrer`` would also make a browser
#: send ``Origin: null`` with some of the app's own writes, which check 2 refuses.)
SECURITY_HEADERS = {
    **NO_FRAMING,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}


class RequestGuard:
    """ASGI middleware: refuse a request for a host not served, or a write from another site.

    Every response it passes on or writes itself carries ``SECURITY_HEADERS``.
    """

    def __init__(self, app: ASGIApp, *, allowed_hosts: Iterable[str]) -> None:
        self._app = app
        self._hosts = frozenset(host_name(entry) for entry in allowed_hosts)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        async def unframed(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(SECURITY_HEADERS)
            await send(message)

        refusal = self._refusal(scope["method"], Headers(scope=scope))
        if refusal is not None:
            await refusal(scope, receive, unframed)
            return
        await self._app(scope, receive, unframed)

    def _refusal(self, method: str, headers: Headers) -> JSONResponse | None:
        host = headers.get("host", "")
        if ANY_HOST not in self._hosts and host_name(host) not in self._hosts:
            return _host_not_allowed(host, sorted(self._hosts))
        if method in SAFE_METHODS:
            return None
        site = headers.get("sec-fetch-site", "").strip().lower()
        origin = headers.get("origin")
        if site in _OTHER_SITES or (origin is not None and not same_origin(origin, host)):
            return _cross_site(method, origin if origin is not None else site)
        return None


async def require_json(request: Request) -> None:
    """Refuse a write whose ``Content-Type`` is not ``application/json``."""
    sent = request.headers.get("content-type", "")
    if sent.partition(";")[0].strip().lower() == "application/json":
        return
    what = f"{request.method} {request.url.path}"
    raise ApiError(
        415,
        UNSUPPORTED_MEDIA_TYPE,
        f"Couldn't use the request {what}: its Content-Type is {_quote(sent) or 'missing'}, and "
        "this endpoint takes application/json only. Nothing was changed.",
        hint="Send the header Content-Type: application/json and a JSON object as the body. "
        "An endpoint with nothing to say takes {}.",
    )


def host_name(value: str) -> str:
    """The host of a ``Host`` header or an allow-list entry: lower case, no port, no brackets."""
    return _split(value)[0]


def same_origin(origin: str, host: str) -> bool:
    """Whether an ``Origin`` header names the host and port the request itself was sent to.

    The scheme is left out of the comparison: behind a proxy that ends TLS the
    app sees ``http`` whatever the browser used. A missing port on either side
    is the default port of the origin's scheme.
    """
    parts = urlsplit(origin.strip())
    default = _DEFAULT_PORTS.get(parts.scheme.lower())
    if default is None or not parts.hostname:
        return False  # "null", or not a web origin
    try:
        origin_port = str(parts.port) if parts.port is not None else default
    except ValueError:
        return False
    name, port = _split(host)
    return parts.hostname.lower().rstrip(".") == name and origin_port == (port or default)


def _split(value: str) -> tuple[str, str | None]:
    """A ``host``, ``host:port``, ``[v6]`` or ``[v6]:port`` value as its name and its port."""
    value = value.strip().lower()
    port: str | None = None
    if value.startswith("["):
        value, _, rest = value[1:].partition("]")
        port = rest[1:] if rest.startswith(":") else None
    elif value.count(":") == 1:
        value, _, port = value.partition(":")
    return value.rstrip("."), port or None


def _host_not_allowed(host: str, allowed: list[str]) -> JSONResponse:
    named = _quote(host) or "no host at all"
    return error_response(
        400,
        HOST_NOT_ALLOWED,
        f"This server does not answer requests sent to the host {named}: that name is not in "
        "its list of host names. Nothing was done.",
        f"The names it answers to are: {', '.join(allowed)}. To serve the app under another "
        f"name, add the name (no port) to {ENV_ALLOWED_HOSTS}, a comma-separated list, and "
        "start the server again.",
    )


def _cross_site(method: str, sender: str) -> JSONResponse:
    return error_response(
        403,
        CROSS_SITE_REQUEST,
        f"Refused a {method} request that another site sent ({_quote(sender)}): only the "
        "review app's own pages may change anything. Nothing was changed.",
        "Open the review app at this server's own address and act from there. A proxy or a "
        "front-end dev server in front of it has to send Host and Origin headers that name "
        "the same host and port.",
    )


def _quote(value: str) -> str:
    """A header value for an error message: one line, cut short, in quotes. Empty stays empty."""
    value = value.strip()
    if not value:
        return ""
    return repr(value[:_QUOTED] + "…" if len(value) > _QUOTED else value)
