"""The search of image-roll's docs against a fake documentation server (``docs/api.md`` §4.13)."""

from __future__ import annotations

import asyncio
import logging
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from image_roll.search import docs
from image_roll.search.docs import DocsResult, DocsServer, DocsState, search_passages
from tests.ingest.support import closed_port_url
from tests.search.fake_docs import LINK_BASE, TOKEN, FakeDocs, row

#: What joins the headings of a section path.
ARROW = " \N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK} "


def server_for(fake: FakeDocs, token: str = TOKEN) -> DocsServer:
    return DocsServer(address=fake.url, token=token, link_base=LINK_BASE)


def search(server: DocsServer, query: str) -> DocsResult:
    return asyncio.run(search_passages(server, query))


def assert_nothing_leaks(fake_url: str, result: DocsResult, logs: str) -> None:
    """Neither the token nor the address is in the answer or in any log line, ``httpx``'s
    own included: at INFO it logs each request's address and query."""
    address = fake_url.split("//", 1)[1]
    body = repr(result.as_json())
    assert TOKEN not in body
    assert address not in body
    assert TOKEN not in logs
    assert address not in logs


def test_the_search_asks_for_image_rolls_docs_with_the_token(fake_docs: FakeDocs) -> None:
    fake_docs.search_rows = [row("docs/analysis.md", 0.77, "[Analysis > 4. Signals]\n\nSharpness.")]

    result = search(server_for(fake_docs), "  how is sharpness computed ")

    (seen,) = fake_docs.requests("/api/search")
    assert seen.method == "GET"
    assert seen.headers["authorization"] == f"Bearer {TOKEN}"
    assert seen.scope == "private"
    assert parse_qs(urlsplit(seen.path).query) == {
        "q": ["how is sharpness computed"],
        "source": ["image-roll"],
        "limit": [str(docs.SEARCH_LIMIT)],
    }
    assert result.state is DocsState.OK
    assert [passage.path for passage in result.passages] == ["docs/analysis.md"]


def test_rows_are_mapped_and_those_under_the_floor_left_out(fake_docs: FakeDocs) -> None:
    fake_docs.search_rows = [
        row("docs/analysis.md", 4.6, "[Analysis > 5. Scoring > 5.1 Blurry and Soft]\n\nBlurry."),
        row("docs/runbook.md", -4.95, "[Runbook > 7. Rescue]\n\nA shot.", title="Runbook"),
        row("docs/shots.md", -6.7, "[Shots > 2. Files]\n\nDSCF.", title="Shots"),
        row("docs/brand.md", -10.64, "[Brand]\n\nNothing.", title="Brand"),
    ]

    result = search(server_for(fake_docs), "blurry")

    assert result.as_json() == {
        "state": "ok",
        "passages": [
            {
                "title": "Analysis",
                "section": f"5. Scoring{ARROW}5.1 Blurry and Soft",
                "path": "docs/analysis.md",
                "snippet": "Blurry.",
                "link": f"{LINK_BASE}/doc/image-roll%3Adocs%2Fanalysis.md#51-blurry-and-soft",
            },
            {
                "title": "Runbook",
                "section": "7. Rescue",
                "path": "docs/runbook.md",
                "snippet": "A shot.",
                "link": f"{LINK_BASE}/doc/image-roll%3Adocs%2Frunbook.md#7-rescue",
            },
        ],
    }


def test_only_the_docs_folder_and_the_readme_are_listed(fake_docs: FakeDocs) -> None:
    """A design-system README uses DSCF41xx names as examples and outscores every doc for
    "DSCF41", so passages outside ``docs/`` and ``README.md`` are left out."""
    fake_docs.search_rows = [
        row(
            "brand/design-system/project/components/ShotTile/README.md", 5.7, "[Tile]\n\nDSCF4127."
        ),
        row("journal/261213-review.md", 3.0, "[Journal]\n\nDSCF4127.", title="Journal"),
        row("README.md", 1.0, "[image-roll]\n\nA roll.", title="image-roll"),
        row("docs/shots.md", 0.5, "[Shots > 2. Files]\n\nA file.", title="Shots"),
    ]

    result = search(server_for(fake_docs), "DSCF41")

    assert [passage["path"] for passage in result.as_json()["passages"]] == [
        "README.md",
        "docs/shots.md",
    ]


def test_a_word_no_doc_holds_lists_nothing(fake_docs: FakeDocs) -> None:
    fake_docs.search_rows = [row("docs/shots.md", -6.7, "[Shots]\n\nIMG.", title="Shots")]

    result = search(server_for(fake_docs), "IMG_0412")

    assert result == DocsResult(DocsState.OK, ())


def test_a_query_under_two_characters_asks_nothing(fake_docs: FakeDocs) -> None:
    result = search(server_for(fake_docs), " a ")

    assert result == DocsResult(DocsState.OK, ())
    assert fake_docs.seen == []


@pytest.mark.parametrize(
    ("status", "why"),
    [
        (302, "the redirect Cloudflare Access gives an unknown caller"),
        (429, "the public search gate is full, which only a wrong token meets"),
        (500, "the documentation server failed"),
    ],
)
def test_any_status_but_200_is_no_answer_and_leaks_nothing(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture, status: int, why: str
) -> None:
    fake_docs.search_status = status
    fake_docs.search_rows = [row("docs/analysis.md", 4.0, "[Analysis]\n\nNot this.")]
    caplog.set_level(logging.DEBUG)

    result = search(server_for(fake_docs), "blurry")

    assert result == DocsResult(DocsState.NO_ANSWER, ()), why
    assert len(fake_docs.seen) == 1  # a redirect is not followed
    assert str(status) in caplog.text
    assert_nothing_leaks(fake_docs.url, result, caplog.text)


def test_a_search_that_is_answered_leaks_nothing_to_the_log(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture
) -> None:
    fake_docs.search_rows = [row("docs/analysis.md", 4.0, "[Analysis]\n\nBlurry.")]
    caplog.set_level(logging.DEBUG)

    result = search(server_for(fake_docs), "blurry")

    assert result.state is DocsState.OK
    assert_nothing_leaks(fake_docs.url, result, caplog.text)


@pytest.mark.parametrize(("public", "listed"), [(set(), []), ({"image-roll"}, ["docs/a.md"])])
def test_pin_a_wrong_token_is_not_refused_it_searches_the_public_scope(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture, public: set[str], listed: list[str]
) -> None:
    """Pin of the documentation server's behaviour (access.py): an unknown token gets what
    no token gets, never a 401. The search can't tell it from one that found nothing, so
    the startup check asks for the token's scope (test_check.py)."""
    fake_docs.public_sources = public
    fake_docs.search_rows = [row("docs/a.md", 4.0, "[A]\n\nBlurry.")]
    caplog.set_level(logging.DEBUG)

    result = search(server_for(fake_docs, token="a-token-the-server-does-not-know"), "blurry")

    assert result.state is DocsState.OK
    assert [passage.path for passage in result.passages] == listed
    assert [seen.scope for seen in fake_docs.seen] == ["public"]
    assert "a-token-the-server-does-not-know" not in caplog.text


def test_a_timeout_is_no_answer_and_leaks_nothing(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(docs, "SEARCH_TIMEOUT", 0.2)
    fake_docs.search_delay = 1.0
    caplog.set_level(logging.DEBUG)

    result = search(server_for(fake_docs), "blurry")

    assert result == DocsResult(DocsState.NO_ANSWER, ())
    assert "longer than" in caplog.text
    assert_nothing_leaks(fake_docs.url, result, caplog.text)


def test_a_refused_connection_is_no_answer_and_leaks_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    address = closed_port_url().rsplit("/", 1)[0]
    caplog.set_level(logging.DEBUG)

    result = search(DocsServer(address=address, token=TOKEN, link_base=LINK_BASE), "blurry")

    assert result == DocsResult(DocsState.NO_ANSWER, ())
    assert_nothing_leaks(address, result, caplog.text)
    assert address.split("//", 1)[1] not in caplog.text


def test_a_search_without_its_reranker_is_no_answer(fake_docs: FakeDocs) -> None:
    """Its scores are not on the scale the floor was chosen from."""
    fake_docs.search_headers = {"X-Search-Degraded": "rerank"}
    fake_docs.search_rows = [row("docs/analysis.md", 0.03, "[Analysis]\n\nRRF.")]

    assert search(server_for(fake_docs), "blurry").state is DocsState.NO_ANSWER


@pytest.mark.parametrize(
    "body",
    [b"<html>Sign in</html>", b'{"rows": []}', b"[" + b'"x", ' * 10 + b'"x"]'],
)
def test_a_reply_that_is_not_a_list_of_passages_is_no_answer(
    fake_docs: FakeDocs, body: bytes
) -> None:
    fake_docs.search_body = body

    assert search(server_for(fake_docs), "blurry").state is DocsState.NO_ANSWER


def test_a_reply_nested_too_deeply_to_read_is_no_answer(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture
) -> None:
    """``json.loads`` raises RecursionError, which is no ValueError."""
    fake_docs.search_body = b"[" * 100_000 + b"]" * 100_000
    caplog.set_level(logging.DEBUG)

    result = search(server_for(fake_docs), "blurry")

    assert result == DocsResult(DocsState.NO_ANSWER, ())
    assert "nested too deeply" in caplog.text


def test_an_address_httpx_cannot_use_is_no_answer_and_leaks_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """``httpx.InvalidURL`` is no ``httpx.HTTPError``, and its message quotes the address."""
    caplog.set_level(logging.DEBUG)

    result = search(DocsServer(address="http://[::1", token=TOKEN, link_base=LINK_BASE), "blurry")

    assert result == DocsResult(DocsState.NO_ANSWER, ())
    assert "InvalidURL" in caplog.text
    assert "::1" not in caplog.text


def test_a_stream_error_is_no_answer(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``httpx.StreamError`` is no ``httpx.HTTPError`` either."""

    async def closed(response: httpx.Response, limit: int) -> bytes:
        raise httpx.StreamClosed()

    monkeypatch.setattr(docs, "read_capped", closed)
    caplog.set_level(logging.DEBUG)

    result = search(server_for(fake_docs), "blurry")

    assert result == DocsResult(DocsState.NO_ANSWER, ())
    assert "StreamClosed" in caplog.text


def test_a_reply_larger_than_the_cap_is_no_answer(
    fake_docs: FakeDocs, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(docs, "MAX_REPLY_BYTES", 1000)
    fake_docs.search_rows = [row("docs/a.md", 1.0, "[A]\n\n" + "x" * 190)] * 10

    assert search(server_for(fake_docs), "blurry").state is DocsState.NO_ANSWER
