"""``ingest/notify.py``: one plain-text POST to an ntfy URL, against a local fake server."""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import pytest

from image_roll.catalogue.models import Roll, RollState, ShotShape
from image_roll.ingest import notify
from image_roll.ingest.notify import NotificationError, failure_message, roll_message, send
from image_roll.ingest.run import FinishedRoll, IngestResult, NotCopied, Repair
from tests.ingest.support import ROLL, FakeNtfy, closed_port_url

NEW_ROLL = Roll(
    id=1, name=ROLL, source="ec-1", state=RollState.INGESTED, created_at=datetime.now(UTC)
)


def result_with(**fields: object) -> IngestResult:
    return IngestResult(source=Path("/media/card"), files_found=0, **fields)  # type: ignore[arg-type]


def test_send_posts_the_message_as_plain_text(ntfy: FakeNtfy) -> None:
    send(ntfy.url, "Roll 2026-12-11_ec-1_01: 17 shots, 2 of them videos (übergeben)")

    [request] = ntfy.requests
    assert request.method == "POST"
    assert request.path == "/secret-topic"
    assert request.body.decode("utf-8") == (
        "Roll 2026-12-11_ec-1_01: 17 shots, 2 of them videos (übergeben)"
    )
    assert request.content_type == "text/plain; charset=utf-8"


def test_a_server_error_is_a_notification_error_that_hides_the_topic(ntfy: FakeNtfy) -> None:
    ntfy.status = 500

    with pytest.raises(NotificationError) as caught:
        send(ntfy.url, "hello")

    assert len(ntfy.requests) == 1
    assert "127.0.0.1" in caught.value.message
    assert "500" in caught.value.message
    assert "secret-topic" not in str(caught.value)
    assert caught.value.hint
    answer = caught.value.__cause__
    assert isinstance(answer, urllib.error.HTTPError) and answer.closed


def test_a_server_that_is_not_there_is_a_notification_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(urllib.request, "getproxies", dict)

    with pytest.raises(NotificationError) as caught:
        send(closed_port_url(), "hello")

    assert "127.0.0.1" in caught.value.message
    assert "secret-topic" not in str(caught.value)
    assert caught.value.hint


def test_a_slow_server_times_out(ntfy: FakeNtfy) -> None:
    ntfy.delay = 1.0
    started = time.monotonic()

    with pytest.raises(NotificationError) as caught:
        send(ntfy.url, "hello", timeout=0.2)

    assert time.monotonic() - started < 0.9
    assert "timed out" in caught.value.message
    assert "secret-topic" not in str(caught.value)


def test_the_default_timeout_is_short() -> None:
    assert notify.DEFAULT_TIMEOUT <= 5.0


@pytest.mark.parametrize(
    "url",
    ["file:///etc/hosts", "ftp://127.0.0.1/topic", "127.0.0.1/topic", "http://", "http://[::1", ""],
)
def test_a_url_that_is_not_http_is_refused_without_a_request(url: str, ntfy: FakeNtfy) -> None:
    with pytest.raises(NotificationError) as caught:
        send(url, "hello")

    assert ntfy.requests == []
    assert "http" in caught.value.message
    assert caught.value.hint


def test_roll_message_carries_the_roll_name_and_the_shot_and_video_counts() -> None:
    result = result_with(
        roll=NEW_ROLL,
        shots_by_shape={ShotShape.RAW_RENDERED: 7, ShotShape.VIDEO: 2, ShotShape.OTHER: 1},
    )

    assert roll_message(result) == f"New roll {ROLL}: 10 shots, 2 of them videos."


def test_roll_message_uses_the_singular() -> None:
    result = result_with(roll=NEW_ROLL, shots_by_shape={ShotShape.VIDEO: 1})

    assert roll_message(result) == f"New roll {ROLL}: 1 shot, 1 of them a video."


def test_roll_message_says_when_entries_were_not_copied() -> None:
    result = result_with(
        roll=NEW_ROLL,
        shots_by_shape={ShotShape.RENDERED: 3},
        not_copied=(NotCopied(PurePosixPath("DCIM/link"), "a symbolic link"),),
    )

    assert roll_message(result) == (
        f"New roll {ROLL}: 3 shots, 0 of them videos.\n"
        "1 entry on the source was not copied. The command's output names it."
    )


def test_roll_message_counts_several_entries_not_copied() -> None:
    result = result_with(
        roll=NEW_ROLL,
        shots_by_shape={ShotShape.RENDERED: 3},
        not_copied=(
            NotCopied(PurePosixPath("DCIM/link"), "a symbolic link"),
            NotCopied(PurePosixPath("DCIM/pipe"), "a special file"),
        ),
    )

    assert roll_message(result) == (
        f"New roll {ROLL}: 3 shots, 0 of them videos.\n"
        "2 entries on the source were not copied. The command's output names them."
    )


def test_roll_message_names_a_roll_an_earlier_run_left_unfinished() -> None:
    result = result_with(
        finished=(
            FinishedRoll(
                name=ROLL,
                path=Path("/photos/00_inbox") / ROLL,
                repair=Repair.MOVED,
                shots=17,
                videos=2,
            ),
        )
    )

    assert roll_message(result) == (
        f"Roll {ROLL}, left unfinished by an earlier run, is now complete: "
        "17 shots, 2 of them videos."
    )


def test_roll_message_names_a_catalogued_roll_that_is_missing_even_when_nothing_is_new() -> None:
    missing = (
        f"Roll {ROLL} is in the catalogue and its folder is missing from the dataset. "
        "The command's output has the details."
    )

    assert roll_message(result_with(rolls_missing=(ROLL,))) == missing
    assert roll_message(
        result_with(
            roll=NEW_ROLL,
            shots_by_shape={ShotShape.RENDERED: 3},
            rolls_missing=("2026-11-30_ec-1_01",),
        )
    ) == (
        f"New roll {ROLL}: 3 shots, 0 of them videos.\n"
        + missing.replace(ROLL, "2026-11-30_ec-1_01")
    )


def test_roll_message_is_empty_when_nothing_is_new() -> None:
    assert roll_message(result_with()) is None


def test_failure_message_names_the_source_and_the_reason() -> None:
    message = failure_message(Path("/media/card"), "Couldn't read /media/card/DCIM/a.raf: gone.")

    assert message == ("Ingest of /media/card failed. Couldn't read /media/card/DCIM/a.raf: gone.")
