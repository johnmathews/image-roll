"""The documentation server's three settings: all or none (``docs/api.md`` §1.4)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from image_roll.config import Settings
from image_roll.errors import ConfigError
from image_roll.search.docs import DOCS_SETTINGS, DocsServer, docs_server_fact, docs_server_from
from tests.search.fake_docs import LINK_BASE, TOKEN

ADDRESS = "http://docs.invalid:8080"


def settings_with(tmp_path: Path, **values: str | None) -> Settings:
    full: dict[str, Any] = {
        "docs_server": ADDRESS,
        "docs_token": TOKEN,
        "docs_link_base": LINK_BASE,
    }
    return replace(Settings(photos_root=tmp_path), **{**full, **values})


def test_without_the_settings_there_is_no_documentation_server(tmp_path: Path) -> None:
    assert docs_server_from(Settings(photos_root=tmp_path)) is None


def test_with_all_three_the_server_is_set_and_the_addresses_lose_a_trailing_slash(
    tmp_path: Path,
) -> None:
    server = docs_server_from(
        settings_with(tmp_path, docs_server=ADDRESS + "/", docs_link_base=LINK_BASE + "/")
    )

    assert server == DocsServer(address=ADDRESS, token=TOKEN, link_base=LINK_BASE)
    assert TOKEN not in repr(server)


@pytest.mark.parametrize(
    "missing",
    [
        ("docs_server",),
        ("docs_token",),
        ("docs_link_base",),
        ("docs_server", "docs_token"),
        ("docs_token", "docs_link_base"),
    ],
)
def test_a_half_set_trio_refuses_to_start_and_names_what_is_missing(
    tmp_path: Path, missing: tuple[str, ...]
) -> None:
    settings = settings_with(tmp_path, **dict.fromkeys(missing))

    with pytest.raises(ConfigError) as raised:
        docs_server_from(settings)

    message = str(raised.value)
    assert message.startswith("The review app was not started")
    for name in missing:
        assert f"IMAGE_ROLL_{name.upper()}" in message
    assert raised.value.hint is not None
    assert all(name in raised.value.hint for name in DOCS_SETTINGS)
    assert TOKEN not in message + raised.value.hint


@pytest.mark.parametrize(
    "address",
    [
        "docs.invalid:8080",
        "ftp://docs.invalid",
        "http://",
        "http://user:pw@docs.invalid",
        "http://docs.invalid/?q=1",
        "http://docs.invalid:port",
        # urlsplit raises on an unclosed bracket, and passes an empty query, a tab (which it
        # drops) and a space (which it keeps in the host).
        "http://[::1",
        "http://docs.invalid/?",
        "http://docs.invalid/#",
        "http://docs\t.invalid",
        "http://do cs.invalid",
        "http://docs.invalid/\x7f",
    ],
)
def test_an_address_that_is_not_a_plain_http_address_is_refused_with_a_hint(
    tmp_path: Path, address: str
) -> None:
    with pytest.raises(ConfigError) as raised:
        docs_server_from(settings_with(tmp_path, docs_server=address))

    assert "IMAGE_ROLL_DOCS_SERVER" in str(raised.value)
    assert raised.value.hint


@pytest.mark.parametrize(
    "link_base",
    ["documentation.itsa-pizza.com", "https://[documentation", "https://doc\tumentation"],
)
def test_a_link_address_that_is_not_a_web_address_is_refused(
    tmp_path: Path, link_base: str
) -> None:
    with pytest.raises(ConfigError) as raised:
        docs_server_from(settings_with(tmp_path, docs_link_base=link_base))

    assert "IMAGE_ROLL_DOCS_LINK_BASE" in str(raised.value)
    assert raised.value.hint


@pytest.mark.parametrize("token", ["two words", "café-token", "tab\there"])
def test_a_token_no_header_can_carry_is_refused_without_quoting_it(
    tmp_path: Path, token: str
) -> None:
    with pytest.raises(ConfigError) as raised:
        docs_server_from(settings_with(tmp_path, docs_token=token))

    text = str(raised.value) + (raised.value.hint or "")
    assert "IMAGE_ROLL_DOCS_TOKEN" in text
    assert token not in text


def test_the_fact_for_the_settings_screen_holds_neither_the_address_nor_the_token(
    tmp_path: Path,
) -> None:
    fact = docs_server_fact(settings_with(tmp_path))
    unset = docs_server_fact(Settings(photos_root=tmp_path))

    assert fact == {
        "set": True,
        "link_base": LINK_BASE,
        "settings": [
            "IMAGE_ROLL_DOCS_SERVER",
            "IMAGE_ROLL_DOCS_TOKEN",
            "IMAGE_ROLL_DOCS_LINK_BASE",
        ],
    }
    assert unset == {"set": False, "link_base": None, "settings": list(DOCS_SETTINGS)}
    assert ADDRESS not in repr(fact)
    assert TOKEN not in repr(fact)
