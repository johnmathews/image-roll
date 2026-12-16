"""The documentation server: its three settings, and the search of image-roll's docs.

The image-roll server calls the documentation server's REST API, so the browser never
sees its address or the token (ADR-0017). A search sends the service token, asks for
image-roll's docs only and keeps the passages under ``docs/`` and ``README.md`` that score
at least :data:`SCORE_FLOOR`.
Any failure is one state, :attr:`DocsState.NO_ANSWER`: the log says what went wrong,
and no answer and no log line holds the token or the address. ``docs/api.md`` §1.4 and
§4.15 describe it.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, TypedDict
from urllib.parse import quote, urlsplit

import anyio
import httpx

from image_roll.config import ENV_DOCS_LINK_BASE, ENV_DOCS_SERVER, ENV_DOCS_TOKEN, Settings
from image_roll.errors import ConfigError

logger = logging.getLogger("image_roll.search")
# At INFO and below httpx and httpcore log each request's address and query: the
# documentation server's LAN address and what was searched (docs/api.md §1.4 item 4).
for _library in ("httpx", "httpcore"):
    logging.getLogger(_library).setLevel(logging.WARNING)

#: The three settings, all or none.
DOCS_SETTINGS = (ENV_DOCS_SERVER, ENV_DOCS_TOKEN, ENV_DOCS_LINK_BASE)
#: The documentation server's name for image-roll's repository.
SOURCE = "image-roll"
#: The lowest rerank score a listed passage has. The documentation server's reranker
#: (``ms-marco-MiniLM-L6-v2``) gives a logit. Measured on image-roll's docs on
#: 2026-12-14, passages that answer a question scored from +6 down to about -5, a file
#: name no doc holds -6.7 and lower, and nonsense -10.6 and lower (``docs/api.md`` §4.15).
SCORE_FLOOR = -5.0
#: The most passages one search asks for. The documentation server sends one per doc,
#: and some fall outside :data:`LISTED_PATHS`, so it asks for more than it lists.
SEARCH_LIMIT = 20
#: The most passages one search lists.
LISTED_MAX = 8
#: Where image-roll's own documentation lives. The design system's READMEs use real-looking
#: file names (DSCF4127) as examples and the journal quotes them, so a file name typed into
#: search would list them first: only ``docs/`` and the README are listed.
LISTED_PATHS = ("docs/", "README.md")
#: Seconds a search may take, from the connection to the last byte.
SEARCH_TIMEOUT = 5.0
#: The largest reply read, in bytes. Eight passages are a few KiB.
MAX_REPLY_BYTES = 1024 * 1024
#: The shortest query searched, in characters.
MIN_QUERY = 2
#: The most docs searches that wait for the slot at once. Each waits for the searches
#: ahead of it, up to :data:`SEARCH_TIMEOUT` each, so the last waits at most 40 s. One
#: person's open tabs stay far below it.
MAX_WAITING = 8
#: What joins the headings of a passage's section path.
SECTION_SEPARATOR = " \N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK} "

#: The documentation server cuts a snippet at this many characters.
_SNIPPET_CUT = 200
#: How much of the chunk before it the documentation server puts before a chunk.
_OVERLAP = 100
#: What JavaScript's ``encodeURIComponent`` leaves as it is, beside letters, digits and ``-_.``.
_URI_COMPONENT_SAFE = "!~*'()"
#: The documentation web app gives headings an id down to this level.
_ANCHOR_DEPTH = 3
_NOT_STARTED = "The review app was not started"
_HOW = (
    f"Set {ENV_DOCS_SERVER}, {ENV_DOCS_TOKEN} and {ENV_DOCS_LINK_BASE} in the settings "
    "file, or none of them to leave docs search off, and start the app again. "
    "docs/runbook.md §4 item 11 says what each one holds."
)
#: What a bearer token and a web address may hold: printable ASCII, no space.
_VISIBLE = re.compile(r"[\x21-\x7e]+")
#: A table's rule row, such as ``| --- | :---: |``.
_RULE = re.compile(r"\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?")
#: The marks that open a markdown line: headings, quotes and bullets.
_LINE_MARK = re.compile(r"^(?:#{1,6}\s+|>\s?|[-*+]\s+)+")
_INLINE = (
    (re.compile(r"!\[([^\]]*)\]\([^)]*\)"), r"\1"),
    (re.compile(r"\[([^\]]+)\]\([^)]*\)"), r"\1"),
    (re.compile(r"`([^`]*)`"), r"\1"),
    (re.compile(r"\*\*([^*]+)\*\*"), r"\1"),
    (re.compile(r"__([^_]+)__"), r"\1"),
    (re.compile(r"(?<!\w)\*([^*\s][^*]*)\*(?!\w)"), r"\1"),
    (re.compile(r"(?<!\w)_([^_\s][^_]*)_(?!\w)"), r"\1"),
    (re.compile(r"<[^>\n]+>"), ""),
)
#: The documentation web app's ``plainText``, which a heading passes before its slug.
_PLAIN_HEADING = (
    (re.compile(r"`([^`]*)`"), r"\1"),
    (re.compile(r"\*\*([^*]+)\*\*"), r"\1"),
    (re.compile(r"\*([^*]+)\*"), r"\1"),
    (re.compile(r"_([^_]+)_"), r"\1"),
    (re.compile(r"\[([^\]]+)\]\([^)]*\)"), r"\1"),
)


class DocsState(StrEnum):
    OK = "ok"
    NOT_SET = "not_set"
    NO_ANSWER = "no_answer"
    #: A newer search took its place, or its browser went, before its turn: never sent.
    SUPERSEDED = "superseded"


class NoAnswer(Exception):
    """The documentation server gave no usable answer. The text says how, for the log.

    It never holds the token or the documentation server's address.
    """


@dataclass(frozen=True, slots=True)
class DocsServer:
    """Where the documentation server is and how image-roll proves who it is."""

    #: The API's address, without a trailing slash.
    address: str
    token: str = field(repr=False)
    #: The documentation web app's address, without a trailing slash.
    link_base: str


class DocsServerFact(TypedDict):
    """What a settings screen may show: neither the API's address nor the token."""

    set: bool
    link_base: str | None
    settings: list[str]


def docs_server_from(settings: Settings) -> DocsServer | None:
    """The documentation server, or ``None`` when none of its settings is set.

    Raises :class:`ConfigError` when one or two are set, or a value is unusable, so the
    app does not start half set up, as ``web.auth.login_from`` does for the login. No
    message quotes the token.
    """
    server, token, link_base = settings.docs_server, settings.docs_token, settings.docs_link_base
    if server is None and token is None and link_base is None:
        return None
    if server is None or token is None or link_base is None:
        values = dict(zip(DOCS_SETTINGS, (server, token, link_base), strict=True))
        missing = [name for name, value in values.items() if value is None]
        verb = "is" if len(missing) == 1 else "are"
        raise ConfigError(
            f"{_NOT_STARTED}: the documentation server is half set up. "
            f"{' and '.join(missing)} {verb} not set, and searching the docs needs all "
            "three settings.",
            hint=_HOW,
        )
    if not _VISIBLE.fullmatch(token):
        raise ConfigError(
            f"{_NOT_STARTED}: {ENV_DOCS_TOKEN} holds a space or a character outside "
            "ASCII, which a request header cannot carry.",
            hint="Make a token of letters and digits, for example with: openssl rand -hex 32, "
            "and give its SHA-256 to the documentation server. docs/runbook.md §4 item 11 "
            "says how.",
        )
    return DocsServer(
        address=_web_address(server, ENV_DOCS_SERVER),
        token=token,
        link_base=_web_address(link_base, ENV_DOCS_LINK_BASE),
    )


def docs_server_fact(settings: Settings) -> DocsServerFact:
    """Whether the documentation server is set, for the settings screen.

    It names the three settings and gives the link address, which every passage
    carries anyway. It holds neither the API's address nor the token.
    """
    values = (settings.docs_server, settings.docs_token, settings.docs_link_base)
    is_set = all(value is not None for value in values)
    link_base = settings.docs_link_base
    return {
        "set": is_set,
        "link_base": link_base.rstrip("/") if is_set and link_base is not None else None,
        "settings": list(DOCS_SETTINGS),
    }


def _web_address(value: str, name: str) -> str:
    # urlsplit drops a tab and keeps a space, and an empty "?" or "#" leaves no query or
    # fragment behind, so the value itself is checked first.
    try:
        parts = urlsplit(value)
        httpx.URL(value)
        usable = (
            _VISIBLE.fullmatch(value) is not None
            and "?" not in value
            and "#" not in value
            and parts.scheme in ("http", "https")
            and bool(parts.hostname)
            and parts.username is None
            and parts.password is None
            and (parts.port is None or parts.port > 0)
        )
    except (ValueError, httpx.InvalidURL):  # an unclosed bracket, a port that is no number
        usable = False
    if not usable:
        raise ConfigError(
            f"{_NOT_STARTED}: {name} is not a web address. It takes http:// or https://, a "
            "host, and an optional port and path, with no user, query (?) or fragment (#), "
            "and no space, tab or character outside printable ASCII.",
            hint=_HOW,
        )
    return value.rstrip("/")


# --- passages -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Passage:
    """A passage of a doc, as the search panel lists it."""

    title: str
    section: str
    path: str
    snippet: str
    link: str

    def as_json(self) -> dict[str, str]:
        return {
            "title": self.title,
            "section": self.section,
            "path": self.path,
            "snippet": self.snippet,
            "link": self.link,
        }


@dataclass(frozen=True, slots=True)
class DocsResult:
    """What a search of the docs gives the panel."""

    state: DocsState
    passages: tuple[Passage, ...] = ()

    def as_json(self) -> dict[str, Any]:
        return {"state": self.state.value, "passages": [each.as_json() for each in self.passages]}


def passages_from(reply: object, link_base: str) -> list[Passage]:
    """The passages of ``/api/search``'s reply that score at least :data:`SCORE_FLOOR`.

    Raises :class:`NoAnswer` when the reply is not a list of passages.
    """
    if not isinstance(reply, list):
        raise NoAnswer("its reply was not a list of passages")
    passages: list[Passage] = []
    for item in reply:
        if not isinstance(item, dict):
            raise NoAnswer("its reply was not a list of passages")
        doc_id, title, snippet, score = (
            item.get(key) for key in ("doc_id", "title", "snippet", "score")
        )
        if not (
            isinstance(doc_id, str)
            and ":" in doc_id
            and isinstance(title, str)
            and isinstance(snippet, str)
            and isinstance(score, int | float)
            and not isinstance(score, bool)
            and math.isfinite(score)
        ):
            raise NoAnswer("a passage in its reply lacked a doc id, a title, a snippet or a score")
        if score < SCORE_FLOOR:
            continue
        path = item.get("file_path")
        if not isinstance(path, str) or not path:
            path = doc_id.split(":", 1)[1]
        if not (path.startswith(LISTED_PATHS[0]) or path == LISTED_PATHS[1]):
            continue
        passages.append(_passage(doc_id, title, path, snippet, link_base))
    return passages[:LISTED_MAX]


def _passage(doc_id: str, title: str, path: str, snippet: str, link_base: str) -> Passage:
    headings, body = _split_heading(snippet.replace("\r\n", "\n"))
    shown_title = _inline(title)
    section = [_inline(heading) for heading in headings]
    if section and section[0] == shown_title:
        section = section[1:]
    anchor = anchor_of(headings[min(len(headings), _ANCHOR_DEPTH) - 1]) if section else None
    return Passage(
        title=shown_title,
        section=SECTION_SEPARATOR.join(section),
        path=path,
        snippet=_snippet(_without_overlap(body), cut=len(snippet) >= _SNIPPET_CUT),
        link=doc_link(link_base, doc_id, anchor),
    )


def _split_heading(text: str) -> tuple[list[str], str]:
    """The heading path the documentation server puts first, ``[H1 > H2]``, and the rest."""
    if text.startswith("["):
        end = text.find("]\n\n")
        if end != -1:
            return text[1:end].split(" > "), text[end + 3 :]
    return [], text


def _without_overlap(body: str) -> str:
    """The passage without the end of the chunk before it, which the server repeats."""
    if not body.startswith("[...]"):
        return body
    rest = body[len("[...]") :]
    if rest[_OVERLAP : _OVERLAP + 2] == "\n\n":
        after = rest[_OVERLAP + 2 :]
    else:
        gap = rest.find("\n\n")
        after = rest[gap + 2 :] if gap != -1 else ""
    # A snippet cut inside the overlap has nothing after it: its text is the doc's too.
    return after if after.strip() else rest


def _snippet(body: str, *, cut: bool) -> str:
    text = flatten(body)
    if not cut or not text:
        return text
    if not body[-1:].isspace() and " " in text:
        text = text.rsplit(" ", 1)[0]  # the server's cut may have split the last word
    return text.rstrip(" \N{MIDDLE DOT}") + "\N{HORIZONTAL ELLIPSIS}"


def flatten(markdown: str) -> str:
    """Markdown as one line of plain text: a table row's cells joined with a middle dot,
    rules and fences dropped, and the marks of headings, quotes, lists and inline
    formatting removed."""
    lines: list[str] = []
    for line in markdown.replace("\r\n", "\n").split("\n"):
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")) or _RULE.fullmatch(stripped):
            continue
        if stripped.startswith("|"):
            cells = (_inline(cell) for cell in _cells(stripped))
            lines.append(" \N{MIDDLE DOT} ".join(cell for cell in cells if cell))
            continue
        lines.append(_inline(_LINE_MARK.sub("", stripped)))
    return " ".join(" ".join(lines).split())


def _cells(row: str) -> list[str]:
    inner = row.replace("\\|", "\0").strip()
    inner = inner.removeprefix("|").removesuffix("|")
    return [cell.replace("\0", "|").strip() for cell in inner.split("|")]


def _inline(text: str) -> str:
    for pattern, replacement in _INLINE:
        text = pattern.sub(replacement, text)
    return " ".join(text.split())


def anchor_of(heading: str) -> str:
    """The id the documentation web app gives a heading (``webapp/src/lib/links.ts``).

    A heading that repeats in its doc gets ``-2`` there, which a passage cannot know.
    """
    text = heading
    for pattern, replacement in _PLAIN_HEADING:
        text = pattern.sub(replacement, text)
    slug = re.sub(r"[^A-Za-z0-9_\s-]", "", text.lower().strip())
    slug = re.sub(r"[\s_]+", "-", slug).strip("-")
    return slug or "section"


def doc_link(link_base: str, doc_id: str, anchor: str | None) -> str:
    """The documentation web app's address of a doc, and of a heading in it."""
    link = f"{link_base}/doc/{quote(doc_id, safe=_URI_COMPONENT_SAFE)}"
    return f"{link}#{anchor}" if anchor else link


# --- the search -----------------------------------------------------------------------


def client(server: DocsServer, timeout: httpx.Timeout, *, send_token: bool) -> httpx.AsyncClient:
    """A client for the documentation server. With ``send_token`` it sends the service
    token, which gets the private scope; without it the documentation server answers on
    its public scope (docs/api.md §1.4 item 3). It follows no redirect, so the one
    Cloudflare Access gives an unknown caller is an answer, and it reads no proxy from the
    environment, so the token goes to the documentation server alone."""
    headers = {"Authorization": f"Bearer {server.token}"} if send_token else {}
    return httpx.AsyncClient(
        base_url=server.address,
        headers=headers,
        timeout=timeout,
        follow_redirects=False,
        trust_env=False,
    )


#: What the documentation server's client may raise for a failed request. httpx's
#: InvalidURL and StreamError are not HTTPError. Only the type's name is logged: the
#: message of an InvalidURL quotes the address.
REQUEST_FAILED = (httpx.HTTPError, httpx.InvalidURL, httpx.StreamError)


def log_no_answer(asked: str, why: str) -> None:
    """One line in the server's log. ``why`` holds neither the token nor the address."""
    logger.warning("The documentation server didn't answer %s: %s.", asked, why)


async def search_passages(server: DocsServer, query: str) -> DocsResult:
    """The passages of image-roll's docs that match ``query``."""
    words = " ".join(query.split())
    if len(words) < MIN_QUERY:
        return DocsResult(DocsState.OK)
    try:
        reply = await _search(server, words)
        passages = passages_from(json.loads(reply), server.link_base)
    except NoAnswer as why:
        log_no_answer("a search", str(why))
    except (httpx.TimeoutException, TimeoutError):
        log_no_answer("a search", f"it took longer than {SEARCH_TIMEOUT:g} seconds")
    except REQUEST_FAILED as error:
        log_no_answer("a search", f"the request failed ({type(error).__name__})")
    except RecursionError:
        log_no_answer("a search", "its reply was nested too deeply to read")
    except ValueError:
        log_no_answer("a search", "its reply was not JSON")
    else:
        return DocsResult(DocsState.OK, tuple(passages))
    return DocsResult(DocsState.NO_ANSWER)


#: A panel's id, as ``X-Search-Tab`` carries it: letters, digits and hyphens.
_TAB = re.compile(r"[A-Za-z0-9-]{1,64}")
#: The id shared by every search that sends none, or one that is not a tab id.
DEFAULT_TAB = ""


def tab_of(header: str | None) -> str:
    """The panel's id from ``X-Search-Tab``, or :data:`DEFAULT_TAB` for any other value."""
    return header if header is not None and _TAB.fullmatch(header) else DEFAULT_TAB


@dataclass(eq=False, slots=True)
class _Waiter:
    """A search waiting for the slot: its panel, its number there, and its wake-up."""

    tab: str
    number: int
    woken: anyio.Event = field(default_factory=anyio.Event)
    #: True once the slot is passed to it: it then holds the slot, run or not.
    handed: bool = False


class DocsSearches:
    """At most one docs search on its way to the documentation server.

    The documentation server runs each search to its end behind one inference slot, so
    a search per typing pause would queue there and hold up Ask's own searches. Searches
    wait in the order they arrived, and the slot passes straight to the first of them.
    Each panel sends an id of its own (``X-Search-Tab``, :func:`tab_of`), and a search
    supersedes only its own panel's: one still waiting when a newer one from its panel
    arrives, one handed the slot after that, and one whose browser has gone by its turn
    are never sent and answer :attr:`DocsState.SUPERSEDED` (``docs/api.md`` §4.15 item 7).
    A panel's id is forgotten once it has no search waiting. At most :data:`MAX_WAITING`
    searches wait: one more, from a panel with none waiting, is never sent and answers
    :attr:`DocsState.NO_ANSWER`, so many tab ids cannot hold the server's memory or the slot.

    The state lives in this process. ``serve`` runs one uvicorn process with one worker,
    so one instance in the app sees every search. Ask is not held by it.
    """

    def __init__(self) -> None:
        self._busy = False
        self._waiting: deque[_Waiter] = deque()
        #: Each panel's newest number, and its searches not yet sent or answered.
        self._newest: dict[str, int] = {}
        self._pending: dict[str, int] = {}

    @property
    def tabs_tracked(self) -> int:
        """How many panels' ids are kept: those with a search waiting."""
        return len(self._newest)

    async def run(
        self,
        search: Callable[[], Awaitable[DocsResult]],
        gone: Callable[[], Awaitable[bool]],
        tab: str = DEFAULT_TAB,
    ) -> DocsResult:
        """``search()`` once this search has the slot, unless a newer search from its
        panel, or ``gone()``, says not."""
        number = self._newest.get(tab, 0) + 1
        self._newest[tab] = number
        self._pending[tab] = self._pending.get(tab, 0) + 1
        try:
            for older in [each for each in self._waiting if each.tab == tab]:
                self._waiting.remove(older)
                older.woken.set()  # superseded: it answers at once
            if self._busy:
                if len(self._waiting) >= MAX_WAITING:
                    logger.warning(
                        "A docs search was not sent: %d searches were already waiting for "
                        "the documentation server.",
                        MAX_WAITING,
                    )
                    return DocsResult(DocsState.NO_ANSWER)
                if not await self._wait(_Waiter(tab, number)):
                    return DocsResult(DocsState.SUPERSEDED)
            else:
                self._busy = True
        finally:
            self._done_waiting(tab)
        # This search holds the slot now, and passes it on however it ends.
        try:
            if await gone():
                return DocsResult(DocsState.SUPERSEDED)
            return await search()
        finally:
            self._hand_off()

    async def _wait(self, me: _Waiter) -> bool:
        """Waits for the slot. True when this search holds it, as the newest of its panel."""
        self._waiting.append(me)
        try:
            await me.woken.wait()
        except BaseException:
            if me.handed:
                self._hand_off()
            elif me in self._waiting:
                self._waiting.remove(me)
            raise
        if not me.handed:
            return False
        if me.number != self._newest[me.tab]:
            # A newer search from its panel came while it was being handed the slot.
            self._hand_off()
            return False
        return True

    def _done_waiting(self, tab: str) -> None:
        """One search of ``tab`` is no longer waiting. Forgets the tab when none is."""
        self._pending[tab] -= 1
        if self._pending[tab] == 0:
            del self._pending[tab], self._newest[tab]

    def _hand_off(self) -> None:
        """Passes the slot to the first search waiting, or frees it."""
        if self._waiting:
            first = self._waiting.popleft()
            first.handed = True
            first.woken.set()
        else:
            self._busy = False


async def _search(server: DocsServer, words: str) -> bytes:
    parameters = {"q": words, "source": SOURCE, "limit": str(SEARCH_LIMIT)}
    with anyio.fail_after(SEARCH_TIMEOUT):
        async with (
            client(server, httpx.Timeout(SEARCH_TIMEOUT), send_token=True) as http,
            http.stream("GET", "/api/search", params=parameters) as response,
        ):
            if response.status_code != 200:
                raise NoAnswer(f"it answered {response.status_code}")
            if "rerank" in response.headers.get("x-search-degraded", "").lower():
                raise NoAnswer("it searched without its reranker, so its scores are off scale")
            return await read_capped(response, MAX_REPLY_BYTES)


async def read_capped(response: httpx.Response, limit: int) -> bytes:
    """The whole body, or :class:`NoAnswer` once it passes ``limit`` bytes."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in response.aiter_bytes():
        size += len(chunk)
        if size > limit:
            raise NoAnswer(f"its reply was larger than {limit} bytes")
        chunks.append(chunk)
    return b"".join(chunks)
