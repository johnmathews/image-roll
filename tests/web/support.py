"""Helpers the review API tests share."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

import httpx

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

type Json = dict[str, Any]

#: Where the tests reach the app: a host name the app answers to (``IMAGE_ROLL_ALLOWED_HOSTS``).
BASE_URL = "http://127.0.0.1:8420"


def error_of(response: httpx.Response, status: int, code: str) -> Json:
    """The error body, after checking the status, the code and the one shape every error has."""
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"error"}
    error: Json = body["error"]
    assert set(error) == {"code", "message", "hint"}
    assert error["code"] == code
    assert isinstance(error["message"], str)
    assert len(error["message"]) > 20
    assert error["hint"] is None or len(error["hint"]) > 10
    return error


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
