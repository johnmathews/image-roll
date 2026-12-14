"""The check of the documentation server when the web app starts.

The documentation server doesn't refuse a token it doesn't know: it gives it the public
scope, as it gives no token, so a search with a wrong token lists only public docs, or
nothing, and looks like a search that found nothing. The check asks what a search can't
tell: the token's scope (``GET /api/session`` with the token), and whether image-roll is
among the public sources that Ask's chat reads (``GET /health`` with no token). It logs
a warning for each that is wrong, and one when the documentation server doesn't answer.
It never raises: the web app runs it beside its startup. ``docs/api.md`` §1.4 item 6
describes it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import anyio
import httpx

from image_roll.config import ENV_DOCS_TOKEN
from image_roll.search.docs import (
    REQUEST_FAILED,
    SOURCE,
    DocsServer,
    NoAnswer,
    client,
    log_no_answer,
    logger,
    read_capped,
)

#: Seconds the whole check may take.
CHECK_TIMEOUT = 5.0
#: The largest reply read, in bytes. Both are well under 1 KiB.
MAX_CHECK_BYTES = 64 * 1024
_HOW = "docs/runbook.md §4 item 11 says how."


@dataclass(frozen=True, slots=True)
class DocsCheck:
    """What the check found. ``None`` where the documentation server didn't answer."""

    #: The documentation server knows the token, so passages are searched in private scope.
    token_known: bool | None
    #: image-roll is among its public sources, which Ask's chat reads.
    image_roll_public: bool | None


NO_ANSWER = DocsCheck(token_known=None, image_roll_public=None)


async def check_docs_server(server: DocsServer) -> DocsCheck:
    """Ask the documentation server the token's scope and its public sources, and log
    what is wrong. No log line holds the token or the address."""
    asked = "the check at startup"
    try:
        with anyio.fail_after(CHECK_TIMEOUT):
            session = await _get(server, "/api/session", send_token=True)
            health = await _get(server, "/health", send_token=False)
        found = DocsCheck(
            token_known=_scope_of(session) == "private",
            image_roll_public=SOURCE in _sources_of(health),
        )
    except NoAnswer as why:
        log_no_answer(asked, str(why))
    except (httpx.TimeoutException, TimeoutError):
        log_no_answer(asked, f"it took longer than {CHECK_TIMEOUT:g} seconds")
    except REQUEST_FAILED as error:
        log_no_answer(asked, f"the request failed ({type(error).__name__})")
    except RecursionError:
        log_no_answer(asked, "its reply was nested too deeply to read")
    except ValueError:
        log_no_answer(asked, "its reply was not JSON")
    except Exception as error:
        # The check only advises, and runs beside the startup: it must never stop the app.
        logger.error("The check at startup failed unexpectedly (%s).", type(error).__name__)
    else:
        _log(found)
        return found
    return NO_ANSWER


def _log(found: DocsCheck) -> None:
    if not found.token_known:
        logger.warning(
            "The documentation server does not know %s: it gives image-roll the public "
            "scope, as it gives anyone on the network, so docs search lists only the docs it "
            "marks public. Add the token's SHA-256 to its DOCSERVER_SERVICE_TOKENS under the "
            "name image-roll and restart it. %s",
            ENV_DOCS_TOKEN,
            _HOW,
        )
    if not found.image_roll_public:
        logger.warning(
            "image-roll is not among the documentation server's public sources, so Ask's "
            "chat, which runs on the public scope, can't read image-roll's docs. Give the "
            "image-roll source public: true in its sources configuration. %s",
            _HOW,
        )
    if found.token_known and found.image_roll_public:
        logger.info(
            "The documentation server knows image-roll's token, and image-roll is among its "
            "public sources."
        )


async def _get(server: DocsServer, path: str, *, send_token: bool) -> bytes:
    async with (
        client(server, httpx.Timeout(CHECK_TIMEOUT), send_token=send_token) as http,
        http.stream("GET", path) as response,
    ):
        if response.status_code != 200:
            raise NoAnswer(f"it answered {response.status_code} to {path}")
        return await read_capped(response, MAX_CHECK_BYTES)


def _scope_of(reply: bytes) -> str:
    body = json.loads(reply)
    scope = body.get("scope") if isinstance(body, dict) else None
    if scope not in ("private", "public"):
        raise NoAnswer("its /api/session reply named no scope")
    return str(scope)


def _sources_of(reply: bytes) -> set[str]:
    body = json.loads(reply)
    sources = body.get("sources") if isinstance(body, dict) else None
    if not isinstance(sources, list):
        raise NoAnswer("its /health reply listed no sources")
    return {
        each["source"]
        for each in sources
        if isinstance(each, dict) and isinstance(each.get("source"), str)
    }
