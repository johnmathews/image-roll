"""The analysis section of the catalogue store: writing, reading and re-ranking results."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from image_roll.catalogue import db
from image_roll.catalogue.analysis_models import (
    AnalysisGroup,
    AnalysisGroupDraft,
    GroupKind,
    ShotAnalysis,
    ShotAnalysisDraft,
    ShotRanking,
    SignalValue,
    Suggestion,
)
from image_roll.catalogue.models import (
    FileKind,
    Roll,
    RollState,
    ScannedFile,
    ShotDraft,
    ShotShape,
)
from image_roll.catalogue.store import (
    Catalogue,
    InvalidAnalysisError,
    RollNotReviewableError,
    ShotMatch,
    UnknownRollError,
)
from image_roll.config import Settings
from image_roll.errors import ImageRollError

CORE_TABLES = ("rolls", "shots", "files", "events")
ANALYSIS_TABLES = ("analysis_groups", "analysis_shots", "analysis_signals")


def scanned(path: str, kind: FileKind = FileKind.RENDERED, format: str = "jpeg") -> ScannedFile:
    return ScannedFile(
        rel_path=PurePosixPath(path),
        size=1,
        sha256=hashlib.sha256(path.encode()).hexdigest(),
        kind=kind,
        format=format,
    )


def shot(key: str, seconds: int) -> ShotDraft:
    return ShotDraft(
        key=key,
        shape=ShotShape.RENDERED,
        files=(scanned(f"{key}.jpg"),),
        capture_time=datetime(2026, 12, 1, 9, 0, 0) + timedelta(seconds=seconds),
    )


def rows(path: Path, tables: tuple[str, ...]) -> dict[str, list[tuple[Any, ...]]]:
    """Every row of the named tables, read through a separate plain connection."""
    with closing(sqlite3.connect(path, autocommit=True)) as connection:
        return {
            table: connection.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall()
            for table in tables
        }


@pytest.fixture
def db_path(settings: Settings) -> Path:
    return settings.catalogue_db


@pytest.fixture
def catalogue(db_path: Path) -> Iterator[Catalogue]:
    with Catalogue.open(db_path) as opened:
        yield opened


@pytest.fixture
def roll(catalogue: Catalogue) -> Roll:
    """A roll of four one-file shots, ``a`` to ``d``, a second apart."""
    return catalogue.create_roll(
        "2026-12-01_test_01",
        "test",
        [shot("a", 0), shot("b", 1), shot("c", 2), shot("d", 3)],
        actor="ingest",
    )


@pytest.fixture
def ids(catalogue: Catalogue, roll: Roll) -> dict[str, int]:
    return {entry.key: entry.id for entry in catalogue.list_shots(roll.id)}


@pytest.fixture
def file_ids(catalogue: Catalogue, roll: Roll, ids: dict[str, int]) -> dict[str, int]:
    by_shot = {record.shot_id: record.id for record in catalogue.list_files(roll_id=roll.id)}
    return {key: by_shot[shot_id] for key, shot_id in ids.items()}


SHARP = (
    SignalValue("sharpness", value=1234.5, score=0.925, reasons=()),
    SignalValue("exposure", value=0.0625, score=0.875, reasons=("Highlights clipped",)),
)
SOFT = (
    SignalValue("sharpness", value=2.0, score=0.0196, reasons=("Soft",)),
    SignalValue(
        "exposure", value=0.3, score=0.4, reasons=("Highlights clipped", "Shadows crushed")
    ),
)


def seen(
    shot_id: int,
    file_id: int,
    signals: tuple[SignalValue, ...] = SHARP,
    **ranking: Any,
) -> ShotAnalysisDraft:
    return ShotAnalysisDraft(
        shot_id=shot_id,
        source_file_id=file_id,
        dhash=f"{shot_id:016x}",
        proxy_digest=f"digest-{shot_id}",
        signals=signals,
        **ranking,
    )


def unseen(shot_id: int, reason: str = "d.RAF: not a RAW file") -> ShotAnalysisDraft:
    return ShotAnalysisDraft(shot_id=shot_id, no_preview_reason=reason)


@pytest.fixture
def drafts(ids: dict[str, int], file_ids: dict[str, int]) -> list[AnalysisGroupDraft]:
    """A burst of ``a``, ``b``, ``c`` (``b`` is the pick, ``c`` a suggested skip), then ``d``."""
    return [
        AnalysisGroupDraft(
            GroupKind.BURST,
            (
                seen(ids["a"], file_ids["a"], rank=2, score=71.25),
                seen(ids["b"], file_ids["b"], rank=1, score=91.5, suggestion=Suggestion.PICK),
                seen(
                    ids["c"],
                    file_ids["c"],
                    SOFT,
                    rank=3,
                    score=9.57,
                    suggestion=Suggestion.REJECT,
                    suggestion_reason="Blurry",
                ),
            ),
        ),
        AnalysisGroupDraft(GroupKind.SINGLE, (unseen(ids["d"]),)),
    ]


# --- the migration -------------------------------------------------------------------------


def test_the_analysis_migration_adds_three_tables_and_keeps_the_first_four(db_path: Path) -> None:
    Catalogue.open(db_path).close()

    with closing(sqlite3.connect(db_path, autocommit=True)) as connection:
        found = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }

    assert set(CORE_TABLES) | set(ANALYSIS_TABLES) <= found
    names = [migration.name for migration in db.discover_migrations()]
    assert names[:2] == ["0001_initial", "0002_analysis"]


def test_a_catalogue_from_before_analysis_is_upgraded_in_place(db_path: Path) -> None:
    first = db.discover_migrations()[:1]
    connection, applied = db.open_database(db_path, migrations=first)
    connection.execute(
        "INSERT INTO rolls (name, source, state, created_at) VALUES ('old', 't', 'ingested', 'x')"
    )
    connection.close()
    assert applied == (1,)

    with Catalogue.open(db_path) as catalogue:
        assert 2 in catalogue.migrations_applied
        (roll,) = catalogue._select("SELECT name FROM rolls")
        assert roll["name"] == "old"
        assert catalogue._select("SELECT * FROM analysis_shots") == []


@pytest.mark.parametrize(
    ("table", "column", "enum"),
    [
        ("analysis_groups", "kind", GroupKind),
        ("analysis_shots", "suggestion", Suggestion),
    ],
)
def test_the_check_lists_mirror_the_enums(
    db_path: Path, table: str, column: str, enum: type[GroupKind] | type[Suggestion]
) -> None:
    Catalogue.open(db_path).close()
    with closing(sqlite3.connect(db_path, autocommit=True)) as connection:
        (sql,) = connection.execute(
            "SELECT sql FROM sqlite_master WHERE name = ?", (table,)
        ).fetchone()

    match = re.search(rf"CHECK \({column} IN \(([^)]*)\)\)", sql)

    assert match is not None
    assert {value.strip().strip("'") for value in match[1].split(",")} == {m.value for m in enum}


# --- writing and reading -------------------------------------------------------------------


def test_results_are_read_back_as_groups_in_display_order(
    catalogue: Catalogue,
    roll: Roll,
    ids: dict[str, int],
    file_ids: dict[str, int],
    drafts: list[AnalysisGroupDraft],
) -> None:
    before = datetime.now(UTC)

    catalogue.replace_roll_analysis(roll.id, drafts)

    burst, single = catalogue.list_analysis_groups(roll.id)
    assert isinstance(burst, AnalysisGroup)
    assert (burst.roll_id, burst.position, burst.kind) == (roll.id, 0, GroupKind.BURST)
    assert (single.roll_id, single.position, single.kind) == (roll.id, 1, GroupKind.SINGLE)
    assert burst.id != single.id
    assert [entry.shot_id for entry in burst.shots] == [ids["a"], ids["b"], ids["c"]]
    assert [entry.position for entry in burst.shots] == [0, 1, 2]
    assert all(entry.group_id == burst.id and entry.roll_id == roll.id for entry in burst.shots)

    a, b, c = burst.shots
    assert isinstance(b, ShotAnalysis)
    assert (a.rank, a.score, a.suggestion, a.suggestion_reason) == (2, 71.25, Suggestion.NONE, None)
    assert (b.rank, b.score, b.suggestion, b.suggestion_reason) == (1, 91.5, Suggestion.PICK, None)
    assert (c.rank, c.score, c.suggestion, c.suggestion_reason) == (
        3,
        9.57,
        Suggestion.REJECT,
        "Blurry",
    )
    assert (b.dhash, b.proxy_digest) == (f"{ids['b']:016x}", f"digest-{ids['b']}")
    assert b.source_file_id == file_ids["b"]
    assert b.source_sha256 == hashlib.sha256(b"b.jpg").hexdigest()
    assert b.has_preview is True
    assert b.no_preview_reason is None
    assert b.signals == SHARP
    assert c.signals == SOFT
    assert b.reasons == ("Highlights clipped",)
    assert c.reasons == ("Soft", "Highlights clipped", "Shadows crushed")
    assert burst.pick == b
    assert b.analysed_at.utcoffset() == timedelta(0)
    assert before <= b.analysed_at <= datetime.now(UTC)
    assert len({entry.analysed_at for entry in (*burst.shots, *single.shots)}) == 1

    (d,) = single.shots
    assert (d.shot_id, d.position, d.has_preview) == (ids["d"], 0, False)
    assert (d.source_file_id, d.source_sha256, d.dhash, d.proxy_digest) == (None, None, None, None)
    assert (d.rank, d.score, d.suggestion, d.signals, d.reasons) == (
        None,
        None,
        Suggestion.NONE,
        (),
        (),
    )
    assert d.no_preview_reason == "d.RAF: not a RAW file"
    assert single.pick is None


def test_one_shots_result_is_read_by_its_id(
    catalogue: Catalogue, roll: Roll, ids: dict[str, int], drafts: list[AnalysisGroupDraft]
) -> None:
    catalogue.replace_roll_analysis(roll.id, drafts)
    burst, single = catalogue.list_analysis_groups(roll.id)

    assert catalogue.get_shot_analysis(ids["b"]) == burst.shots[1]
    assert catalogue.get_shot_analysis(ids["d"]) == single.shots[0]


def test_a_shot_without_a_result_reads_as_none(
    catalogue: Catalogue, roll: Roll, ids: dict[str, int], file_ids: dict[str, int]
) -> None:
    assert catalogue.get_shot_analysis(ids["a"]) is None
    assert catalogue.list_analysis_groups(roll.id) == []

    catalogue.replace_roll_analysis(
        roll.id, [AnalysisGroupDraft(GroupKind.SINGLE, (seen(ids["a"], file_ids["a"]),))]
    )

    assert catalogue.get_shot_analysis(ids["b"]) is None  # a video, say: no row at all
    assert catalogue.get_shot_analysis(987654) is None
    assert catalogue.list_analysis_groups(987654) == []


def test_writing_results_changes_no_core_row_and_logs_no_event(
    catalogue: Catalogue, db_path: Path, roll: Roll, drafts: list[AnalysisGroupDraft]
) -> None:
    before = rows(db_path, CORE_TABLES)

    catalogue.replace_roll_analysis(roll.id, drafts)
    catalogue.update_rankings(roll.id, [ShotRanking(drafts[0].shots[0].shot_id, rank=1, score=5.0)])

    assert rows(db_path, CORE_TABLES) == before
    assert catalogue.get_roll_by_id(roll.id).state is RollState.INGESTED


def test_a_second_write_replaces_the_first(
    catalogue: Catalogue,
    db_path: Path,
    roll: Roll,
    ids: dict[str, int],
    file_ids: dict[str, int],
    drafts: list[AnalysisGroupDraft],
) -> None:
    catalogue.replace_roll_analysis(roll.id, drafts)

    catalogue.replace_roll_analysis(
        roll.id,
        [
            AnalysisGroupDraft(
                GroupKind.SINGLE, (seen(ids["d"], file_ids["d"], rank=1, score=50.0),)
            ),
            AnalysisGroupDraft(
                GroupKind.SIMILAR,
                (seen(ids["a"], file_ids["a"], SOFT), seen(ids["c"], file_ids["c"])),
            ),
        ],
    )

    groups = catalogue.list_analysis_groups(roll.id)
    assert [(group.kind, [entry.shot_id for entry in group.shots]) for group in groups] == [
        (GroupKind.SINGLE, [ids["d"]]),
        (GroupKind.SIMILAR, [ids["a"], ids["c"]]),
    ]
    assert catalogue.get_shot_analysis(ids["b"]) is None  # b had a row and is no longer analysed
    assert catalogue.get_shot_analysis(ids["a"]).signals == SOFT  # type: ignore[union-attr]
    stored = rows(db_path, ANALYSIS_TABLES)
    assert len(stored["analysis_groups"]) == 2
    assert len(stored["analysis_shots"]) == 3
    assert len(stored["analysis_signals"]) == 6


def test_an_empty_write_clears_a_rolls_results(
    catalogue: Catalogue, db_path: Path, roll: Roll, drafts: list[AnalysisGroupDraft]
) -> None:
    catalogue.replace_roll_analysis(roll.id, drafts)

    catalogue.replace_roll_analysis(roll.id, [])

    assert catalogue.list_analysis_groups(roll.id) == []
    assert rows(db_path, ANALYSIS_TABLES) == {table: [] for table in ANALYSIS_TABLES}


def test_one_rolls_results_are_separate_from_anothers(
    catalogue: Catalogue,
    roll: Roll,
    ids: dict[str, int],
    file_ids: dict[str, int],
    drafts: list[AnalysisGroupDraft],
) -> None:
    other = catalogue.create_roll("other", "test", [shot("z", 0)], actor="ingest")
    (other_shot,) = catalogue.list_shots(other.id)
    (other_file,) = catalogue.list_files(roll_id=other.id)
    catalogue.replace_roll_analysis(roll.id, drafts)
    catalogue.replace_roll_analysis(
        other.id, [AnalysisGroupDraft(GroupKind.SINGLE, (seen(other_shot.id, other_file.id),))]
    )
    first = catalogue.list_analysis_groups(roll.id)

    catalogue.replace_roll_analysis(other.id, [])

    assert catalogue.list_analysis_groups(roll.id) == first
    assert catalogue.list_analysis_groups(other.id) == []


# --- what a write refuses ------------------------------------------------------------------


def refused(
    catalogue: Catalogue, db_path: Path, roll_id: int, groups: list[AnalysisGroupDraft]
) -> InvalidAnalysisError:
    """Write ``groups``, expect a refusal, and check that nothing at all was written."""
    before = rows(db_path, (*CORE_TABLES, *ANALYSIS_TABLES))
    with pytest.raises(InvalidAnalysisError) as caught:
        catalogue.replace_roll_analysis(roll_id, groups)
    assert rows(db_path, (*CORE_TABLES, *ANALYSIS_TABLES)) == before
    assert isinstance(caught.value, db.CatalogueError)
    assert isinstance(caught.value, ImageRollError)
    assert caught.value.hint is not None
    return caught.value


def test_a_refused_write_keeps_the_previous_results(
    catalogue: Catalogue,
    db_path: Path,
    roll: Roll,
    ids: dict[str, int],
    file_ids: dict[str, int],
    drafts: list[AnalysisGroupDraft],
) -> None:
    catalogue.replace_roll_analysis(roll.id, drafts)
    previous = catalogue.list_analysis_groups(roll.id)

    error = refused(
        catalogue,
        db_path,
        roll.id,
        [
            AnalysisGroupDraft(GroupKind.SINGLE, (seen(ids["a"], file_ids["a"]),)),
            AnalysisGroupDraft(GroupKind.SINGLE, (seen(424242, file_ids["b"]),)),
        ],
    )

    assert "424242" in error.message
    assert catalogue.list_analysis_groups(roll.id) == previous


def test_a_failure_part_way_through_a_write_leaves_the_previous_results(
    catalogue: Catalogue,
    db_path: Path,
    roll: Roll,
    drafts: list[AnalysisGroupDraft],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    catalogue.replace_roll_analysis(roll.id, drafts)
    before = rows(db_path, ANALYSIS_TABLES)
    real = catalogue._insert
    calls: list[str] = []

    def failing_insert(sql: str, parameters: Any) -> int:
        calls.append(sql)
        if len(calls) == 4:
            raise RuntimeError("the disk went away")
        return real(sql, parameters)

    monkeypatch.setattr(catalogue, "_insert", failing_insert)

    with pytest.raises(RuntimeError, match="the disk went away"):
        catalogue.replace_roll_analysis(roll.id, list(reversed(drafts)))

    assert rows(db_path, ANALYSIS_TABLES) == before


def test_a_shot_of_another_roll_is_refused(
    catalogue: Catalogue,
    db_path: Path,
    roll: Roll,
    file_ids: dict[str, int],
) -> None:
    other = catalogue.create_roll("other", "test", [shot("z", 0)], actor="ingest")
    (stranger,) = catalogue.list_shots(other.id)

    error = refused(
        catalogue,
        db_path,
        roll.id,
        [AnalysisGroupDraft(GroupKind.SINGLE, (unseen(stranger.id),))],
    )

    assert str(stranger.id) in error.message
    assert roll.name in error.message


def test_a_shot_in_two_groups_is_refused(
    catalogue: Catalogue, db_path: Path, roll: Roll, ids: dict[str, int]
) -> None:
    error = refused(
        catalogue,
        db_path,
        roll.id,
        [
            AnalysisGroupDraft(GroupKind.BURST, (unseen(ids["a"]), unseen(ids["b"]))),
            AnalysisGroupDraft(GroupKind.SINGLE, (unseen(ids["a"]),)),
        ],
    )

    assert "more than once" in error.message


def test_a_group_with_no_shots_is_refused(catalogue: Catalogue, db_path: Path, roll: Roll) -> None:
    error = refused(catalogue, db_path, roll.id, [AnalysisGroupDraft(GroupKind.SINGLE, ())])

    assert "no shots" in error.message


def test_a_source_file_of_another_shot_is_refused(
    catalogue: Catalogue,
    db_path: Path,
    roll: Roll,
    ids: dict[str, int],
    file_ids: dict[str, int],
) -> None:
    error = refused(
        catalogue,
        db_path,
        roll.id,
        [AnalysisGroupDraft(GroupKind.SINGLE, (seen(ids["a"], file_ids["b"]),))],
    )

    assert str(file_ids["b"]) in error.message


@pytest.mark.parametrize(
    ("ranking", "names"),
    [
        ({"score": 100.5}, "score"),
        ({"score": -1.0}, "score"),
        ({"score": float("nan")}, "score"),
        ({"rank": 0}, "rank"),
    ],
)
def test_a_score_or_rank_out_of_range_is_refused(
    catalogue: Catalogue,
    db_path: Path,
    roll: Roll,
    ids: dict[str, int],
    file_ids: dict[str, int],
    ranking: dict[str, Any],
    names: str,
) -> None:
    error = refused(
        catalogue,
        db_path,
        roll.id,
        [AnalysisGroupDraft(GroupKind.SINGLE, (seen(ids["a"], file_ids["a"], **ranking),))],
    )

    assert names in error.message


@pytest.mark.parametrize("score", [1.5, -0.1, float("inf")])
def test_a_signal_score_outside_0_to_1_is_refused(
    catalogue: Catalogue,
    db_path: Path,
    roll: Roll,
    ids: dict[str, int],
    file_ids: dict[str, int],
    score: float,
) -> None:
    bad = (SignalValue("sharpness", value=3.0, score=score),)

    error = refused(
        catalogue,
        db_path,
        roll.id,
        [AnalysisGroupDraft(GroupKind.SINGLE, (seen(ids["a"], file_ids["a"], bad),))],
    )

    assert "sharpness" in error.message


def test_a_signal_named_twice_for_one_shot_is_refused(
    catalogue: Catalogue,
    db_path: Path,
    roll: Roll,
    ids: dict[str, int],
    file_ids: dict[str, int],
) -> None:
    twice = (SignalValue("sharpness", 1.0, 0.5), SignalValue("sharpness", 2.0, 0.6))

    error = refused(
        catalogue,
        db_path,
        roll.id,
        [AnalysisGroupDraft(GroupKind.SINGLE, (seen(ids["a"], file_ids["a"], twice),))],
    )

    assert "sharpness" in error.message


def test_results_for_an_unknown_roll_are_refused(catalogue: Catalogue) -> None:
    with pytest.raises(UnknownRollError):
        catalogue.replace_roll_analysis(4242, [])
    with pytest.raises(UnknownRollError):
        catalogue.update_rankings(4242, [])


@pytest.mark.parametrize("state", [RollState.APPROVED, RollState.UPLOADED])
def test_results_of_a_roll_past_review_are_frozen(
    catalogue: Catalogue,
    db_path: Path,
    roll: Roll,
    ids: dict[str, int],
    drafts: list[AnalysisGroupDraft],
    state: RollState,
) -> None:
    catalogue.replace_roll_analysis(roll.id, drafts)
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="web")
    if state is RollState.UPLOADED:
        catalogue.set_roll_state(roll.id, RollState.UPLOADED, actor="upload")
    before = rows(db_path, (*CORE_TABLES, *ANALYSIS_TABLES))

    with pytest.raises(RollNotReviewableError) as replaced:
        catalogue.replace_roll_analysis(roll.id, [])
    with pytest.raises(RollNotReviewableError) as reranked:
        catalogue.update_rankings(roll.id, [ShotRanking(ids["a"], rank=1, score=1.0)])

    for error in (replaced.value, reranked.value):
        assert roll.name in error.message
        assert f"'{state.value}'" in error.message
        assert error.hint is not None
    assert rows(db_path, (*CORE_TABLES, *ANALYSIS_TABLES)) == before
    assert len(catalogue.list_analysis_groups(roll.id)) == 2  # still readable


# --- re-ranking ----------------------------------------------------------------------------


def test_update_rankings_rewrites_only_rank_score_and_suggestion(
    catalogue: Catalogue,
    roll: Roll,
    ids: dict[str, int],
    drafts: list[AnalysisGroupDraft],
) -> None:
    catalogue.replace_roll_analysis(roll.id, drafts)
    before = {
        entry.shot_id: entry for g in catalogue.list_analysis_groups(roll.id) for entry in g.shots
    }
    groups_before = [(g.id, g.position, g.kind) for g in catalogue.list_analysis_groups(roll.id)]

    catalogue.update_rankings(
        roll.id,
        [
            ShotRanking(ids["a"], rank=1, score=88.0, suggestion=Suggestion.PICK),
            ShotRanking(ids["b"], rank=2, score=60.0),
            ShotRanking(
                ids["c"],
                rank=3,
                score=1.0,
                suggestion=Suggestion.REJECT,
                suggestion_reason="Blurry",
            ),
        ],
    )

    after = {
        entry.shot_id: entry for g in catalogue.list_analysis_groups(roll.id) for entry in g.shots
    }
    assert (after[ids["a"]].rank, after[ids["a"]].score, after[ids["a"]].suggestion) == (
        1,
        88.0,
        Suggestion.PICK,
    )
    assert (after[ids["b"]].rank, after[ids["b"]].score, after[ids["b"]].suggestion) == (
        2,
        60.0,
        Suggestion.NONE,
    )
    assert after[ids["c"]].suggestion_reason == "Blurry"
    assert after[ids["d"]] == before[ids["d"]]  # not named, so untouched
    for shot_id, old in before.items():
        new = after[shot_id]
        assert (new.group_id, new.position, new.signals, new.dhash, new.proxy_digest) == (
            old.group_id,
            old.position,
            old.signals,
            old.dhash,
            old.proxy_digest,
        )
        assert (new.source_file_id, new.no_preview_reason, new.analysed_at) == (
            old.source_file_id,
            old.no_preview_reason,
            old.analysed_at,
        )
    assert [
        (g.id, g.position, g.kind) for g in catalogue.list_analysis_groups(roll.id)
    ] == groups_before
    assert catalogue.list_analysis_groups(roll.id)[0].pick == after[ids["a"]]


def test_update_rankings_can_clear_a_ranking(
    catalogue: Catalogue, roll: Roll, ids: dict[str, int], drafts: list[AnalysisGroupDraft]
) -> None:
    catalogue.replace_roll_analysis(roll.id, drafts)

    catalogue.update_rankings(roll.id, [ShotRanking(ids["c"])])

    cleared = catalogue.get_shot_analysis(ids["c"])
    assert cleared is not None
    assert (cleared.rank, cleared.score, cleared.suggestion, cleared.suggestion_reason) == (
        None,
        None,
        Suggestion.NONE,
        None,
    )


def test_update_rankings_refuses_a_shot_without_a_result_and_changes_nothing(
    catalogue: Catalogue,
    db_path: Path,
    roll: Roll,
    ids: dict[str, int],
    file_ids: dict[str, int],
) -> None:
    catalogue.replace_roll_analysis(
        roll.id, [AnalysisGroupDraft(GroupKind.SINGLE, (seen(ids["a"], file_ids["a"]),))]
    )
    before = rows(db_path, ANALYSIS_TABLES)

    with pytest.raises(InvalidAnalysisError) as caught:
        catalogue.update_rankings(
            roll.id,
            [ShotRanking(ids["a"], rank=1, score=10.0), ShotRanking(ids["b"], rank=2, score=5.0)],
        )

    assert str(ids["b"]) in caught.value.message
    assert caught.value.hint is not None
    assert rows(db_path, ANALYSIS_TABLES) == before


def test_update_rankings_refuses_a_score_out_of_range(
    catalogue: Catalogue,
    db_path: Path,
    roll: Roll,
    ids: dict[str, int],
    drafts: list[AnalysisGroupDraft],
) -> None:
    catalogue.replace_roll_analysis(roll.id, drafts)
    before = rows(db_path, ANALYSIS_TABLES)

    with pytest.raises(InvalidAnalysisError, match="score"):
        catalogue.update_rankings(roll.id, [ShotRanking(ids["a"], rank=1, score=250.0)])

    assert rows(db_path, ANALYSIS_TABLES) == before


# --- searching by reason -------------------------------------------------------------------


def eyes(*reasons: str) -> tuple[SignalValue, ...]:
    return (*SHARP, SignalValue("closed_eyes", value=0.8, score=0.2, reasons=reasons))


def test_a_reason_search_matches_the_reason_exactly_or_with_its_count_when_asked(
    catalogue: Catalogue, roll: Roll, ids: dict[str, int], file_ids: dict[str, int]
) -> None:
    catalogue.replace_roll_analysis(
        roll.id,
        [
            AnalysisGroupDraft(
                GroupKind.BURST,
                (
                    seen(ids["a"], file_ids["a"], eyes("Eyes closed"), rank=1, score=50.0),
                    seen(
                        ids["b"],
                        file_ids["b"],
                        eyes("Eyes closed (2 of 5 faces)"),
                        rank=2,
                        score=40.0,
                    ),
                    seen(ids["c"], file_ids["c"], eyes("Eyes closedish"), rank=3, score=30.0),
                ),
            ),
            AnalysisGroupDraft(
                GroupKind.SINGLE,
                (
                    seen(
                        ids["d"],
                        file_ids["d"],
                        rank=1,
                        score=20.0,
                        suggestion=Suggestion.REJECT,
                        suggestion_reason="Eyes closed (1 of 3 faces)",
                    ),
                ),
            ),
        ],
    )

    def keys(match: ShotMatch) -> set[str]:
        return {found.shot.key for found in catalogue.search_shots(match)}

    assert keys(ShotMatch(reason="Eyes closed", reason_counted=True)) == {"a", "b", "d"}
    assert keys(ShotMatch(reason="Eyes closed")) == {"a"}
    # The reason is a value, never SQL: a quote or a wildcard in it finds nothing.
    assert keys(ShotMatch(reason="Eyes closed' OR '1'='1", reason_counted=True)) == set()
    assert keys(ShotMatch(reason="Eyes%", reason_counted=True)) == set()


# --- the types -----------------------------------------------------------------------------


def test_a_group_reports_its_pick() -> None:
    def entry(shot_id: int, suggestion: Suggestion) -> ShotAnalysis:
        return ShotAnalysis(
            shot_id=shot_id,
            roll_id=1,
            group_id=1,
            position=shot_id,
            analysed_at=datetime.now(UTC),
            suggestion=suggestion,
        )

    picked = entry(2, Suggestion.PICK)
    with_pick = AnalysisGroup(1, 1, 0, GroupKind.BURST, (entry(1, Suggestion.REJECT), picked))
    without = AnalysisGroup(2, 1, 1, GroupKind.SINGLE, (entry(3, Suggestion.NONE),))

    assert with_pick.pick is picked
    assert without.pick is None
    assert {kind.value for kind in GroupKind} == {"burst", "similar", "single"}
    assert {suggestion.value for suggestion in Suggestion} == {"none", "pick", "reject"}
