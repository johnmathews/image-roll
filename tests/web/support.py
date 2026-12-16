"""Helpers the review API tests share."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import PurePosixPath
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from image_roll.catalogue.models import (
    Decision,
    FileKind,
    FileMetadata,
    Roll,
    ScannedFile,
    Shot,
    ShotDraft,
    ShotShape,
)
from image_roll.catalogue.store import Catalogue, Event
from image_roll.config import Settings
from image_roll.demo.build import DEMO_DECISIONS
from image_roll.web.passwords import hash_password

type Json = dict[str, Any]

#: Where the tests reach the app: a host name the app answers to (``IMAGE_ROLL_ALLOWED_HOSTS``).
BASE_URL = "http://127.0.0.1:8420"

#: The login of the datasets the tests serve. Made up here: it is no real account.
TEST_USER = "reviewer"
TEST_PASSWORD = "correct horse battery staple"
#: A hash at the lowest cost scrypt takes, so that a login in a test costs nothing.
TEST_HASH = hash_password(TEST_PASSWORD, n=16, r=1, p=1).encode()
TEST_SECRET = "test-session-secret-0123456789abcdef-0123456789abcdef"


def with_login(settings: Settings, **changes: Any) -> Settings:
    """The settings with the test login set, so the API needs a session."""
    login = {
        "login_user": TEST_USER,
        "login_password_hash": TEST_HASH,
        "session_secret": TEST_SECRET,
    }
    return replace(settings, **{**login, **changes})


def log_in(client: TestClient, **headers: str) -> httpx.Response:
    """Log the client in as the test user. Its cookie jar then carries the session."""
    response: httpx.Response = client.post(
        "/api/session", json={"username": TEST_USER, "password": TEST_PASSWORD}, headers=headers
    )
    assert response.status_code == 200, response.text
    return response


@contextmanager
def logged_in(app: FastAPI, *, base_url: str = BASE_URL, **options: Any) -> Iterator[TestClient]:
    """A client on ``app`` that has logged in, when the app has a login."""
    with TestClient(app, base_url=base_url, **options) as client:
        if client.get("/api/session").status_code == 401:
            log_in(client)
        yield client


#: The seconds until the next password is checked, and the failures that start a wait.
_WAIT = frozenset({"retry_after_seconds", "failures_before_wait"})

#: The errors that carry more fields than the three every error has (docs/api.md §3).
MORE_FIELDS: dict[str, frozenset[str]] = {
    "login_failed": _WAIT,
    "login_held": _WAIT,
    "current_password_wrong": _WAIT,
    "password_too_short": frozenset({"characters", "min_characters"}),
    "password_too_long": frozenset({"characters", "max_characters"}),
}


def error_of(response: httpx.Response, status: int, code: str) -> Json:
    """The error body, after checking the status, the code and the one shape every error has."""
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"error"}
    error: Json = body["error"]
    # A refused password carries the wait, a refused new password its length. No other more.
    assert set(error) == {"code", "message", "hint"} | MORE_FIELDS.get(code, frozenset())
    assert error["code"] == code
    assert isinstance(error["message"], str)
    assert len(error["message"]) > 20
    assert error["hint"] is None or len(error["hint"]) > 10
    return error


#: A new password the account tests change to: 15 characters or more, and no other rule.
NEW_PASSWORD = "a new pass phrase of plain words"


def change_password(
    client: TestClient,
    current: str = TEST_PASSWORD,
    new: str = NEW_PASSWORD,
    again: str | None = None,
    **headers: str,
) -> httpx.Response:
    """Send the Profile page's password change. ``again`` is ``new`` when left out."""
    response: httpx.Response = client.post(
        "/api/account/password",
        json={"current": current, "new": new, "again": new if again is None else again},
        headers=headers,
    )
    return response


def roll_of(settings: Settings) -> Roll:
    """The demo roll."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return next(roll for roll in catalogue.list_rolls() if roll.source == "demo")


def shots_of(settings: Settings, roll: Roll | None = None) -> list[Shot]:
    """The roll's shots in capture order."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return catalogue.list_shots((roll or roll_of(settings)).id)


def decisions(settings: Settings) -> dict[int, Decision]:
    return {shot.id: shot.decision for shot in shots_of(settings)}


def as_built(settings: Settings) -> dict[int, Decision]:
    """Each shot's decision as the demo build leaves it: its keepers kept (ADR-0022), the rest
    undecided."""
    (action,) = events(settings, DEMO_DECISIONS)
    kept = {change["shot_id"] for change in action.detail["changes"]}
    return {
        shot.id: Decision.KEEP if shot.id in kept else Decision.UNDECIDED
        for shot in shots_of(settings)
    }


def events(settings: Settings, *actions: str) -> list[Event]:
    """The demo roll's events with one of these actions, oldest first. No action gives all."""
    roll = roll_of(settings)
    with Catalogue.open(settings.catalogue_db) as catalogue:
        found = catalogue.events(roll_id=roll.id)
    return [event for event in found if not actions or event.action in actions]


def stills(settings: Settings, count: int) -> list[int]:
    """The ids of the first ``count`` shots that have a picture."""
    found = [
        shot.id
        for shot in shots_of(settings)
        if shot.shape in (ShotShape.RAW_RENDERED, ShotShape.RENDERED)
    ]
    assert len(found) >= count
    return found[:count]


def add_plain_roll(settings: Settings, name: str = "2026-12-12_other_01", shots: int = 3) -> Roll:
    """A second roll that is ingested and never analysed. Its files exist in the catalogue only."""
    drafts = [
        ShotDraft(
            key=f"DCIM/PLAIN{number:04d}",
            shape=ShotShape.RENDERED,
            files=(
                ScannedFile(
                    rel_path=PurePosixPath(f"DCIM/PLAIN{number:04d}.JPG"),
                    size=10 + number,
                    sha256=f"{number:064x}",
                    kind=FileKind.RENDERED,
                    format="jpeg",
                    metadata=FileMetadata(),
                ),
            ),
        )
        for number in range(1, shots + 1)
    ]
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return catalogue.create_roll(name, "other", drafts, actor="test")


def all_shots(detail: Json) -> list[Json]:
    """Every shot of a roll response, groups first."""
    found: list[Json] = [shot for group in detail["groups"] for shot in group["shots"]]
    found += detail["not_scored"]
    return found


def keep_shots(
    client: TestClient, settings: Settings, shot_ids: list[int] | None = None
) -> list[int]:
    """Mark these shots keep through the API, or every shot of the demo roll. Returns their ids.

    Only a shot marked keep goes on (ADR-0013), so a test that wants a roll to be approved
    with something in it marks its keepers first.
    """
    ids = [shot.id for shot in shots_of(settings)] if shot_ids is None else shot_ids
    response = client.put(
        f"/api/rolls/{roll_of(settings).name}/decisions",
        json={"decision": "keep", "shot_ids": ids},
    )
    assert response.status_code == 200, response.text
    return ids


def kept_at_start(settings: Settings) -> list[int]:
    """The shots the demo build keeps (ADR-0022), in capture order."""
    return [
        shot_id for shot_id, decision in as_built(settings).items() if decision is Decision.KEEP
    ]


def clear_keeps(client: TestClient, settings: Settings) -> None:
    """Clear every keep of the demo roll through the API, the build's own included.

    A test of a roll with nothing kept starts here: the demo roll starts with two keepers.
    """
    response = client.put(
        f"/api/rolls/{roll_of(settings).name}/decisions",
        json={"decision": "undecided", "shot_ids": [shot.id for shot in shots_of(settings)]},
    )
    assert response.status_code == 200, response.text
