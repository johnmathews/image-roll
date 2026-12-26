"""What each run kind decides for itself: its ETA, and whether it is about a card.

A kind nobody decided anything for must never pass for an ingest: the app would then
tell a person the card can come out because of a run that never read one (F4).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from image_roll.progress.reader import read_progress
from image_roll.progress.record import KIND_RULES, KindRules, Phase, RunKind, counted_seconds
from image_roll.progress.writer import save_record
from tests.progress.support import a_record, at


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "progress"
    path.mkdir()
    return path


def a_render(**changes: Any) -> Any:
    fields: dict[str, Any] = {
        "run_id": "render-1",
        "kind": RunKind.RENDER,
        "source_label": None,
        "source_path": None,
        "roll": "2026-12-11_x100vi_01",
        "phase": Phase.RENDERING,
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


def test_every_kind_decides_its_eta_and_whether_it_reads_a_card() -> None:
    assert set(KIND_RULES) == set(RunKind), "a new run kind needs an entry in KIND_RULES"
    assert KIND_RULES[RunKind.INGEST].reads_card is True
    assert KIND_RULES[RunKind.ANALYSIS].reads_card is False
    assert KIND_RULES[RunKind.RENDER].reads_card is False


def test_a_kind_cannot_be_given_half_a_decision() -> None:
    with pytest.raises(TypeError, match="reads_card"):
        KindRules(seconds_left=counted_seconds)  # type: ignore[call-arg]
    with pytest.raises(TypeError, match="seconds_left"):
        KindRules(reads_card=False)  # type: ignore[call-arg]


@pytest.mark.parametrize("phase", [Phase.FINISHED, Phase.FAILED])
def test_a_render_never_says_anything_about_a_card(folder: Path, phase: Phase) -> None:
    # Everything that frees the card of an ingest: it ended, and an analysis started after it.
    save_record(folder, a_render(phase=phase, ended_at=at(100), updated_at=at(100)))
    save_record(folder, an_analysis_after(updated_at=at(200)))

    render, analysis = read_progress(folder, at(201))

    assert render.record.kind == "render"
    assert render.card_removable is None
    assert render.card_unmounts is None
    assert analysis.card_removable is None
    assert analysis.card_unmounts is None


def test_a_render_after_an_ingest_does_not_free_its_card(folder: Path) -> None:
    roll = "2026-12-11_x100vi_01"
    save_record(
        folder,
        a_record(phase=Phase.FINISHED, roll=roll, ended_at=at(100), updated_at=at(100)),
    )
    save_record(folder, a_render(started_at=at(150), updated_at=at(150)))

    ingest, _ = read_progress(folder, at(151))

    assert ingest.card_removable is False


def test_a_renders_eta_is_the_average_of_the_whole_run(folder: Path) -> None:
    """One file takes longer than the rate looks back, so the rate is not used."""
    save_record(folder, a_render(updated_at=at(88), files_per_second=None))

    [render] = read_progress(folder, at(88))

    assert render.eta_seconds == 132  # six files left, at 22 s a file


def test_a_render_has_no_eta_before_its_first_file(folder: Path) -> None:
    for changes in ({"files_done": 0}, {"files_done": None, "files_total": None}):
        save_record(folder, a_render(updated_at=at(20), **changes))
        [render] = read_progress(folder, at(20))
        assert render.eta_seconds is None
