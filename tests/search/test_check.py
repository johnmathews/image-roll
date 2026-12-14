"""The check of the documentation server at startup (``docs/api.md`` §1.4 item 6)."""

from __future__ import annotations

import asyncio
import logging

import pytest

from image_roll.search.check import DocsCheck, check_docs_server
from image_roll.search.docs import DocsServer
from tests.ingest.support import closed_port_url
from tests.search.fake_docs import LINK_BASE, TOKEN, FakeDocs

WRONG = "a-token-the-server-does-not-know"


def server_for(fake: FakeDocs, token: str = TOKEN) -> DocsServer:
    return DocsServer(address=fake.url, token=token, link_base=LINK_BASE)


def checked(server: DocsServer) -> DocsCheck:
    return asyncio.run(check_docs_server(server))


def warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == "image_roll.search" and record.levelno >= logging.WARNING
    ]


def assert_nothing_leaks(address: str, logs: str, token: str = TOKEN) -> None:
    assert token not in logs
    assert address.split("//", 1)[1] not in logs


def test_the_token_is_asked_its_scope_and_the_public_sources_are_asked_with_no_token(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    result = checked(server_for(fake_docs))

    assert result == DocsCheck(token_known=True, image_roll_public=True)
    (session,) = fake_docs.requests("/api/session")
    (health,) = fake_docs.requests("/health")
    assert session.headers["authorization"] == f"Bearer {TOKEN}"
    assert "authorization" not in health.headers
    assert warnings(caplog) == []
    assert_nothing_leaks(fake_docs.url, caplog.text)


def test_a_token_the_documentation_server_does_not_know_is_a_warning_that_names_the_setting(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    result = checked(server_for(fake_docs, token=WRONG))

    assert result == DocsCheck(token_known=False, image_roll_public=True)
    (warning,) = warnings(caplog)
    assert "IMAGE_ROLL_DOCS_TOKEN" in warning
    assert "DOCSERVER_SERVICE_TOKENS" in warning
    assert "runbook.md" in warning
    assert_nothing_leaks(fake_docs.url, caplog.text, token=WRONG)


def test_image_roll_missing_from_the_public_sources_is_a_warning(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture
) -> None:
    fake_docs.public_sources = {"other-project"}
    caplog.set_level(logging.DEBUG)

    result = checked(server_for(fake_docs))

    assert result == DocsCheck(token_known=True, image_roll_public=False)
    (warning,) = warnings(caplog)
    assert "public: true" in warning
    assert "Ask" in warning


@pytest.mark.parametrize(
    "body",
    [
        b"<html>Sign in</html>",
        b'{"scope": "admin"}',
        b"[" * 100_000 + b"]" * 100_000,
    ],
)
def test_a_check_reply_that_cannot_be_read_is_no_answer(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture, body: bytes
) -> None:
    fake_docs.check_body = body
    caplog.set_level(logging.DEBUG)

    result = checked(server_for(fake_docs))

    assert result == DocsCheck(token_known=None, image_roll_public=None)
    assert any("didn't answer" in warning for warning in warnings(caplog))


def test_a_documentation_server_that_fails_the_check_is_one_warning_and_leaks_nothing(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture
) -> None:
    fake_docs.check_status = 503
    caplog.set_level(logging.DEBUG)

    result = checked(server_for(fake_docs))

    assert result == DocsCheck(token_known=None, image_roll_public=None)
    (warning,) = warnings(caplog)
    assert "didn't answer" in warning
    assert "503" in warning
    assert_nothing_leaks(fake_docs.url, caplog.text)


def test_a_documentation_server_out_of_reach_is_one_warning_and_leaks_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    address = closed_port_url().rsplit("/", 1)[0]
    caplog.set_level(logging.DEBUG)

    result = checked(DocsServer(address=address, token=TOKEN, link_base=LINK_BASE))

    assert result == DocsCheck(token_known=None, image_roll_public=None)
    (warning,) = warnings(caplog)
    assert "didn't answer" in warning
    assert_nothing_leaks(address, caplog.text)


def test_an_unexpected_failure_is_logged_by_its_kind_and_never_raised(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check runs beside the startup: an exception would stop the web app."""
    from image_roll.search import check

    def broken(reply: bytes) -> str:
        raise KeyError(fake_docs.url)

    monkeypatch.setattr(check, "_scope_of", broken)
    caplog.set_level(logging.DEBUG)

    result = checked(server_for(fake_docs))

    assert result == DocsCheck(token_known=None, image_roll_public=None)
    assert "KeyError" in caplog.text
    assert_nothing_leaks(fake_docs.url, caplog.text)
