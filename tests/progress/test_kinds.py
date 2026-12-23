"""What each run kind decides for itself: its ETA, and whether it is about a card.

A kind nobody decided anything for must never pass for an ingest: the app would then
tell a person the card can come out because of a run that never read one (F4).
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Any

import pytest

from image_roll.progress import reader as reader_module
from image_roll.progress import record as record_module
from image_roll.progress.reader import read_progress
from image_roll.progress.record import KIND_RULES, KindRules, Phase, RunKind, counted_seconds
from image_roll.progress.writer import save_record
from tests.progress.support import START, a_record, at


class WithRender(StrEnum):
    """``RunKind`` with a third kind, standing in for a render stage."""

    INGEST = "ingest"
    ANALYSIS = "analysis"
    RENDER = "render"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "progress"
    path.mkdir()
    return path


def a_render(**changes: Any) -> Any:
    fields: dict[str, Any] = {
        "run_id": "render-1",
        "kind": WithRender.RENDER,
        "source_label": None,
        "source_path": None,
        "roll": "2026-12-11_x100vi_01",
        "phase": Phase.ANALYSING,
        "later_files": 0,
        "later_bytes": 0,
        "bytes_done": None,
        "bytes_total": None,
        "files_done": 4,
        "files_total": 10,
        "files_per_second": 0.5,
    }
    fields.update(changes)
    return a_record(**fields)


def an_analysis_after(**changes: Any) -> Any:
    return a_render(run_id="analysis-1", kind=RunKind.ANALYSIS, started_at=at(200), **changes)


@pytest.fixture
def third_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    """The enum grows a third kind, and whoever added it decided both questions."""
    monkeypatch.setattr(record_module, "RunKind", WithRender)
    monkeypatch.setattr(reader_module, "RunKind", WithRender)
    rules: dict[Any, KindRules] = {
        **KIND_RULES,
        WithRender.RENDER: KindRules(seconds_left=counted_seconds, reads_card=False),
    }
    monkeypatch.setattr(record_module, "KIND_RULES", rules)
    monkeypatch.setattr(reader_module, "KIND_RULES", rules)


def test_every_kind_decides_its_eta_and_whether_it_reads_a_card() -> None:
    assert set(KIND_RULES) == set(RunKind), "a new run kind needs an entry in KIND_RULES"
    assert KIND_RULES[RunKind.INGEST].reads_card is True
    assert KIND_RULES[RunKind.ANALYSIS].reads_card is False


def test_a_kind_cannot_be_given_half_a_decision() -> None:
    with pytest.raises(TypeError, match="reads_card"):
        KindRules(seconds_left=counted_seconds)  # type: ignore[call-arg]
    with pytest.raises(TypeError, match="seconds_left"):
        KindRules(reads_card=False)  # type: ignore[call-arg]


@pytest.mark.parametrize("phase", [Phase.FINISHED, Phase.FAILED])
def test_a_third_kind_never_says_anything_about_a_card(
    folder: Path, third_kind: None, phase: Phase
) -> None:
    # Everything that frees the card of an ingest: it ended, and an analysis started after it.
    save_record(folder, a_render(phase=phase, ended_at=at(100), updated_at=at(100)))
    save_record(folder, an_analysis_after(updated_at=at(200)))

    render, analysis = read_progress(folder, at(201))

    assert render.record.kind == "render"
    assert render.card_removable is None
    assert analysis.card_removable is None


def test_a_third_kind_after_an_ingest_does_not_free_its_card(
    folder: Path, third_kind: None
) -> None:
    roll = "2026-12-11_x100vi_01"
    save_record(
        folder,
        a_record(phase=Phase.FINISHED, roll=roll, ended_at=at(100), updated_at=at(100)),
    )
    save_record(folder, a_render(started_at=at(150), updated_at=at(150)))

    ingest, _ = read_progress(folder, at(151))

    assert ingest.card_removable is False


def test_a_third_kind_has_the_eta_it_chose_and_not_an_ingests(
    folder: Path, third_kind: None
) -> None:
    save_record(folder, a_render())

    [render] = read_progress(folder, START)

    assert render.eta_seconds == 12  # six files left at half a file a second
