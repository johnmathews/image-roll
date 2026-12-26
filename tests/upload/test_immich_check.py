"""The check in Immich by checksum (ADR-0019), against the fake Immich on a local port."""

from __future__ import annotations

import hashlib
import json
import socket
import urllib.error
from collections.abc import Iterator
from pathlib import Path

import pytest

from image_roll.upload import immich_check
from image_roll.upload.immich_check import (
    NOT_FOUND,
    TRASHED,
    ImmichCheckError,
    check_in_immich,
    sha1_of,
)
from tests.upload import fake_immich

KEY = "s3cr3t-Api-Key-0123456789abcdef"


@pytest.fixture
def immich(tmp_path: Path) -> Iterator[Path]:
    """The fake Immich, answering from an empty folder: it holds nothing yet."""
    folder = tmp_path / "immich"
    folder.mkdir()
    fake_immich.serve_from(folder)
    yield folder
    fake_immich.serve_from(None)


def hold(immich: Path, *paths: Path, trashed: bool = False) -> None:
    held = fake_immich.holdings(immich)
    for path in paths:
        held[hashlib.sha1(path.read_bytes()).hexdigest()] = {"trashed": trashed}
    (immich / fake_immich.HOLDINGS).write_text(json.dumps(held))


def answers(immich: Path, answer: str) -> None:
    (immich / fake_immich.BEHAVIOUR).write_text(json.dumps({"answer": answer}))


def files(tmp_path: Path, count: int) -> list[tuple[str, Path]]:
    folder = tmp_path / "roll"
    folder.mkdir(exist_ok=True)
    made: list[tuple[str, Path]] = []
    for number in range(count):
        path = folder / f"IMG_{number:04d}.JPG"
        path.write_bytes(f"photo {number}".encode())
        made.append((str(number + 1), path))
    return made


def closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    return port


def test_sha1_of_is_the_hex_sha1_of_the_bytes(tmp_path: Path) -> None:
    path = tmp_path / "a.jpg"
    path.write_bytes(b"x" * (3 * 1024 * 1024 + 7))
    assert sha1_of(path) == hashlib.sha1(path.read_bytes()).hexdigest()


def test_a_file_immich_holds_is_not_named(tmp_path: Path, immich: Path) -> None:
    (one,) = files(tmp_path, 1)
    hold(immich, one[1])

    assert check_in_immich(fake_immich.url(), KEY, [one]) == {}


def test_a_file_immich_lacks_and_one_only_in_its_trash_are_named_with_why(
    tmp_path: Path, immich: Path
) -> None:
    held, lacked, trashed = files(tmp_path, 3)
    hold(immich, held[1])
    hold(immich, trashed[1], trashed=True)

    found = check_in_immich(fake_immich.url(), KEY, [held, lacked, trashed])

    assert found == {lacked[0]: NOT_FOUND, trashed[0]: TRASHED}
    assert NOT_FOUND == "not found in Immich by checksum"
    assert TRASHED == "in Immich's trash"


def test_a_refusal_for_another_reason_than_a_duplicate_is_not_in_immich(
    tmp_path: Path, immich: Path
) -> None:
    (one,) = files(tmp_path, 1)
    hold(immich, one[1])
    answers(immich, "unsupported")

    assert check_in_immich(fake_immich.url(), KEY, [one]) == {one[0]: NOT_FOUND}


def test_the_request_carries_the_key_in_its_header_and_each_file_by_id_and_hex_sha1(
    tmp_path: Path, immich: Path
) -> None:
    made = files(tmp_path, 2)

    check_in_immich(fake_immich.url() + "/", KEY, made)

    (call,) = fake_immich.calls(immich)
    assert call["path"] == "/api/assets/bulk-upload-check"
    assert call["key"] == KEY
    assert call["body"] == {
        "assets": [
            {"id": file_id, "checksum": hashlib.sha1(path.read_bytes()).hexdigest()}
            for file_id, path in made
        ]
    }


def test_files_are_asked_about_in_batches(
    tmp_path: Path, immich: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(immich_check, "BATCH", 2)
    made = files(tmp_path, 5)
    hold(immich, made[4][1])

    found = check_in_immich(fake_immich.url(), KEY, made)

    sizes = [len(call["body"]["assets"]) for call in fake_immich.calls(immich)]
    assert sizes == [2, 2, 1]
    assert set(found) == {"1", "2", "3", "4"}


def test_no_file_asks_nothing(immich: Path) -> None:
    assert check_in_immich(fake_immich.url(), KEY, []) == {}
    assert fake_immich.calls(immich) == []


def test_the_batch_is_500_files() -> None:
    assert immich_check.BATCH == 500


# --- a check that cannot run ---------------------------------------------------------------


def reason(tmp_path: Path, server: str, key: str = KEY) -> str:
    with pytest.raises(ImmichCheckError) as raised:
        check_in_immich(server, key, files(tmp_path, 1))
    error = raised.value
    assert KEY not in error.reason
    assert KEY not in error.message
    assert error.reason in error.message
    assert error.hint
    return error.reason


def test_a_500_is_a_check_that_failed(tmp_path: Path, immich: Path) -> None:
    answers(immich, "500")
    said = reason(tmp_path, fake_immich.url())
    assert "HTTP 500" in said
    assert "Internal server error" in said


def test_an_answer_that_is_an_error_is_closed(tmp_path: Path, immich: Path) -> None:
    answers(immich, "500")
    with pytest.raises(ImmichCheckError) as caught:
        check_in_immich(fake_immich.url(), KEY, files(tmp_path, 1))
    answer = caught.value.__cause__
    assert isinstance(answer, urllib.error.HTTPError) and answer.closed


def test_a_refused_key_says_so_and_names_the_permission(tmp_path: Path, immich: Path) -> None:
    answers(immich, "401")
    said = reason(tmp_path, fake_immich.url())
    assert "HTTP 401" in said
    assert "Invalid API key" in said
    assert "asset.upload" in said


def test_no_answer_within_the_timeout_is_a_check_that_failed(
    tmp_path: Path, immich: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(immich_check, "TIMEOUT", 0.3)
    answers(immich, "silent")
    said = reason(tmp_path, fake_immich.url())
    assert "did not answer within 0.3 seconds" in said


def test_an_immich_that_cannot_be_reached_is_a_check_that_failed(tmp_path: Path) -> None:
    said = reason(tmp_path, f"http://127.0.0.1:{closed_port()}")
    assert "could not be reached" in said
    assert "127.0.0.1:" in said


def test_an_answer_that_is_not_json_is_a_check_that_failed(tmp_path: Path, immich: Path) -> None:
    answers(immich, "not-json")
    assert "not the answer the check expects" in reason(tmp_path, fake_immich.url())


def test_an_answer_short_of_a_result_is_a_check_that_failed(tmp_path: Path, immich: Path) -> None:
    answers(immich, "short")
    assert "not the answer the check expects" in reason(tmp_path, fake_immich.url())


def test_a_redirect_is_not_followed_and_is_a_check_that_failed(
    tmp_path: Path, immich: Path
) -> None:
    answers(immich, "redirect")
    said = reason(tmp_path, fake_immich.url())
    assert "HTTP 302" in said
    assert [call["path"] for call in fake_immich.calls(immich)] == ["/api/assets/bulk-upload-check"]


def test_a_password_in_the_server_address_is_never_shown(tmp_path: Path) -> None:
    said = reason(tmp_path, f"http://someone:hunter2@127.0.0.1:{closed_port()}")
    assert "hunter2" not in said
    assert "someone" not in said


def test_a_server_address_that_is_not_http_is_a_check_that_failed(tmp_path: Path) -> None:
    assert "not an http or https address" in reason(tmp_path, "immich.local:2283")


@pytest.mark.parametrize(("server", "key"), [(None, KEY), ("", KEY), ("http://x", None)])
def test_a_missing_server_or_key_is_a_check_that_failed(
    tmp_path: Path, server: str | None, key: str | None
) -> None:
    with pytest.raises(ImmichCheckError, match="is not set"):
        check_in_immich(server, key, files(tmp_path, 1))


def test_a_file_that_cannot_be_read_is_a_check_that_failed(tmp_path: Path, immich: Path) -> None:
    gone = tmp_path / "gone.jpg"
    with pytest.raises(ImmichCheckError, match="could not be read") as raised:
        check_in_immich(fake_immich.url(), KEY, [("1", gone)])
    assert str(gone) in raised.value.reason
    assert fake_immich.calls(immich) == []


@pytest.mark.parametrize(
    ("body", "said"),
    [
        ({"results": "none"}, "holds no list of results"),
        (["not", "an", "object"], "holds no list of results"),
        ({"results": ["a string"]}, "a result is not an object"),
        ({"results": [{"id": "99", "action": "accept"}]}, "a result names '99'"),
        (
            {"results": [{"id": "1", "action": "accept"}, {"id": "1", "action": "accept"}]},
            "a result names '1'",
        ),
        ({"results": [{"id": "1", "action": "maybe"}]}, "a result's action is 'maybe'"),
        ({"results": []}, "it answers 0 of the 1 files asked about"),
    ],
)
def test_an_answer_of_the_wrong_shape_is_a_check_that_failed(
    tmp_path: Path, immich: Path, body: object, said: str
) -> None:
    (immich / fake_immich.BEHAVIOUR).write_text(json.dumps({"answer": "given", "body": body}))
    assert said in reason(tmp_path, fake_immich.url())


def test_an_answer_longer_than_the_limit_is_a_check_that_failed(
    tmp_path: Path, immich: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(immich_check, "_ANSWER_LIMIT", 10)
    assert "longer than 10 bytes" in reason(tmp_path, fake_immich.url())


@pytest.mark.parametrize("key", [KEY + "\nx", KEY + "\u2019"])
def test_a_key_that_can_be_no_header_is_told_and_never_shown(
    tmp_path: Path, immich: Path, key: str
) -> None:
    with pytest.raises(ImmichCheckError, match="line break or another character") as caught:
        check_in_immich(fake_immich.url(), key, files(tmp_path, 1))
    assert KEY not in str(caught.value) + caught.value.reason


def test_a_key_immich_echoes_is_never_shown(tmp_path: Path, immich: Path) -> None:
    body = {"results": [{"id": "1", "action": KEY}]}
    (immich / fake_immich.BEHAVIOUR).write_text(json.dumps({"answer": "given", "body": body}))
    assert "***" in reason(tmp_path, fake_immich.url())


def test_a_trashed_flag_on_a_duplicate_is_read_only_when_it_is_true(
    tmp_path: Path, immich: Path
) -> None:
    (one,) = files(tmp_path, 1)
    body = {"results": [{"id": "1", "action": "reject", "reason": "duplicate"}]}
    (immich / fake_immich.BEHAVIOUR).write_text(json.dumps({"answer": "given", "body": body}))
    assert check_in_immich(fake_immich.url(), KEY, [one]) == {}


def test_an_ipv6_server_with_a_password_is_shown_without_it(tmp_path: Path) -> None:
    said = reason(tmp_path, f"http://someone:hunter2@[::1]:{closed_port()}")
    assert "hunter2" not in said
    assert "user name or password" in said


def test_a_server_address_that_cannot_be_read_is_a_check_that_failed(tmp_path: Path) -> None:
    said = reason(tmp_path, "http://[::1")
    assert "not an http or https address" in said


def test_an_answer_that_stops_halfway_is_a_check_that_failed(
    tmp_path: Path, immich: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(immich_check, "TIMEOUT", 0.3)
    answers(immich, "stall")
    assert "did not answer within 0.3 seconds" in reason(tmp_path, fake_immich.url())


def test_a_connection_closed_without_an_answer_is_a_check_that_failed(
    tmp_path: Path, immich: Path
) -> None:
    answers(immich, "hangup")
    assert "broke off" in reason(tmp_path, fake_immich.url())


@pytest.mark.parametrize(
    "server",
    [
        "http://alice:s3cretpw@immich.invalid/",
        "http://alice:s3cretpw@immich.invalid:2283/",
        "http://s3cretpw@immich.invalid/",
    ],
)
def test_a_server_address_with_a_user_name_or_password_is_refused_without_showing_it(
    tmp_path: Path, server: str
) -> None:
    """urllib sends no credentials from an address, and its parse errors quote them."""
    with pytest.raises(ImmichCheckError) as caught:
        check_in_immich(server, KEY, files(tmp_path, 1))

    message = str(caught.value) + (caught.value.hint or "")
    assert "s3cretpw" not in message
    assert "user name or password" in message
