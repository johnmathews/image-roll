"""Analysing a roll end to end: the acceptance criteria of the analysis unit."""

from __future__ import annotations

import json
import re
import threading
import weakref
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

import image_roll.analysis
from image_roll.analysis.errors import (
    AnalysisError,
    ModelFileError,
    RollFolderMissingError,
    RollNotAnalysableError,
    RollNotAnalysedError,
    TuningFileError,
)
from image_roll.analysis.grouping import hamming, hash_from_hex
from image_roll.analysis.model_passes import Shared
from image_roll.analysis.models import CLIP_VISION, ModelFile, OnnxSession
from image_roll.analysis.preview import (
    CACHE_VERSION,
    ProxySize,
    RawpyDecoder,
    RawReadError,
    proxy_path,
)
from image_roll.analysis.run import (
    ACTOR,
    ROLL_ANALYSED,
    ROLL_RERANKED,
    RollSummary,
    analyse_roll,
    pending_rolls,
    rerank_roll,
)
from image_roll.analysis.scoring import (
    REASON_BLURRY,
    REASON_DUPLICATE,
    Candidate,
    default_tuning,
    load_tuning,
    rank_group,
    roll_scales,
    save_tuning,
)
from image_roll.analysis.signals import (
    DEFAULT_SIGNALS,
    REASON_HIGHLIGHTS,
    Frame,
    Reading,
    Weighted,
)
from image_roll.catalogue.analysis_models import (
    AnalysisGroup,
    GroupKind,
    ShotAnalysis,
    ShotRanking,
    SignalValue,
    Suggestion,
)
from image_roll.catalogue.models import Decision, FileKind, RollState, Shot, ShotShape, Stage
from image_roll.catalogue.store import Catalogue, UnknownRollError
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.heavy_work import queue_turn
from image_roll.progress.writer import Progress
from tests.analysis.conftest import (
    FakeRawDecoder,
    ImageOpens,
    MakeRoll,
    NewFile,
    NewShot,
    at,
    blurred,
    clip_bytes,
    heic_bytes,
    jpeg_bytes,
    jpeg_shot,
    raw_shot,
    retaken,
    scene,
    synthetic_dng,
    tree,
    video_shot,
    with_white_block,
)
from tests.analysis.model_fakes import (
    TINY,
    FakeLookAlikes,
    FakeModelSignal,
    FakeOpener,
    FakeSignalPass,
    Scorer,
    Weight,
    fake_file,
    in_turn,
    pinned,
    place,
)
from tests.support.decisions import store_old_reject

ROLL = "2026-12-01_test_01"


def burst_of_five() -> list[NewShot]:
    """Five frames of one scene inside two seconds. The third is the sharp one."""
    picture = scene(1)
    frames = [
        blurred(picture, 2.5),
        blurred(picture, 1.2),
        picture,
        blurred(picture, 4.0),
        blurred(picture, 1.8),
    ]
    return [jpeg_shot(f"burst{i}", frame, at(0.4 * i)) for i, frame in enumerate(frames, start=1)]


def shots_by_key(catalogue: Catalogue, roll_id: int) -> dict[str, Shot]:
    return {shot.key: shot for shot in catalogue.list_shots(roll_id)}


def keys(catalogue: Catalogue, group: AnalysisGroup) -> list[str]:
    return [catalogue.get_shot(result.shot_id).key for result in group.shots]


def result_for(catalogue: Catalogue, roll_id: int, key: str) -> ShotAnalysis:
    result = catalogue.get_shot_analysis(shots_by_key(catalogue, roll_id)[key].id)
    assert result is not None, f"shot {key} has no analysis row"
    return result


def comparable(groups: list[AnalysisGroup]) -> list[object]:
    """Groups without the two things a second run is allowed to change: row ids and the time."""
    return [
        (
            group.position,
            group.kind,
            [replace(shot, group_id=0, analysed_at=shot.analysed_at.min) for shot in group.shots],
        )
        for group in groups
    ]


# --- criterion 1: the sharp frame of a burst is ranked first and pre-selected --------------


def test_the_sharp_frame_of_a_burst_ranks_first_and_is_the_pick(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, burst_of_five())

    summary = analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    (group,) = catalogue.list_analysis_groups(roll.id)
    assert group.kind is GroupKind.BURST
    assert keys(catalogue, group) == ["burst1", "burst2", "burst3", "burst4", "burst5"]
    assert [shot.position for shot in group.shots] == [0, 1, 2, 3, 4]
    ranks = {
        key: result.rank for key, result in zip(keys(catalogue, group), group.shots, strict=True)
    }
    assert ranks == {"burst3": 1, "burst2": 2, "burst5": 3, "burst1": 4, "burst4": 5}
    sharp = result_for(catalogue, roll.id, "burst3")
    assert sharp.suggestion is Suggestion.PICK
    assert group.pick == sharp
    assert [shot.suggestion for shot in group.shots].count(Suggestion.PICK) == 1
    scores = [shot.score for shot in sorted(group.shots, key=lambda shot: shot.rank or 0)]
    assert all(score is not None and 0 <= score <= 100 for score in scores)
    assert scores == sorted(scores, key=lambda score: score or 0.0, reverse=True)
    assert sharp.score is not None and sharp.score > 90
    assert (summary.shots, summary.groups, summary.picks) == (5, 1, 1)


def test_a_frame_blurred_past_the_floor_is_a_suggested_skip_with_a_reason(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, burst_of_five())

    summary = analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    worst = result_for(catalogue, roll.id, "burst4")
    assert (worst.suggestion, worst.suggestion_reason) == (Suggestion.REJECT, REASON_BLURRY)
    assert worst.reasons == ("Soft",)  # stored as measured; shown as "Blurry" only
    # A suggested skip (stored as ``reject``) is still scored and ranked.
    assert worst.score is not None
    mild = result_for(catalogue, roll.id, "burst2")
    assert (mild.suggestion, mild.suggestion_reason) == (Suggestion.NONE, None)
    assert summary.suggested_rejects >= 1


# --- criterion 2: grouping across the roll -------------------------------------------------


def test_different_frames_far_apart_are_separate_and_near_identical_ones_share_a_group(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(
        ROLL,
        [
            jpeg_shot("harbour", scene(1), at(0)),
            jpeg_shot("street", scene(2), at(10)),
            jpeg_shot("market", scene(3), at(900)),
            jpeg_shot("harbour-again", retaken(scene(1)), at(3600)),
        ],
    )

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    first, again = (result_for(catalogue, roll.id, key) for key in ("harbour", "harbour-again"))
    assert first.dhash is not None and again.dhash is not None
    assert 0 < hamming(hash_from_hex(first.dhash), hash_from_hex(again.dhash)) <= 8
    groups = catalogue.list_analysis_groups(roll.id)
    assert [(group.kind, keys(catalogue, group)) for group in groups] == [
        (GroupKind.SIMILAR, ["harbour", "harbour-again"]),
        (GroupKind.SINGLE, ["street"]),
        (GroupKind.SINGLE, ["market"]),
    ]
    assert [group.position for group in groups] == [0, 1, 2]
    assert all(group.pick is not None for group in groups)  # a lone frame is its group's pick


def test_the_gap_and_the_hash_distance_come_from_the_tuning_file(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(
        ROLL,
        [
            jpeg_shot("a", scene(1), at(0)),
            jpeg_shot("b", scene(2), at(10)),
            jpeg_shot("a-again", retaken(scene(1)), at(3600)),
        ],
    )
    save_tuning(
        settings.weights_file,
        replace(default_tuning(), burst_gap_seconds=30.0, similar_distance=0),
    )

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    assert [(g.kind, keys(catalogue, g)) for g in catalogue.list_analysis_groups(roll.id)] == [
        (GroupKind.BURST, ["a", "b"]),
        (GroupKind.SINGLE, ["a-again"]),
    ]


def test_a_shot_without_a_capture_time_is_its_own_group(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(
        ROLL,
        [
            jpeg_shot("timed", scene(1), at(0)),
            jpeg_shot("untimed-1", scene(2), None),
            jpeg_shot("untimed-2", scene(3), None),
        ],
    )

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    assert [(g.kind, keys(catalogue, g)) for g in catalogue.list_analysis_groups(roll.id)] == [
        (GroupKind.SINGLE, ["timed"]),
        (GroupKind.SINGLE, ["untimed-1"]),
        (GroupKind.SINGLE, ["untimed-2"]),
    ]


# --- criterion 3: a shot with no readable preview ------------------------------------------


def test_a_raw_only_shot_with_no_readable_preview_is_kept_and_the_roll_still_finishes(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(
        ROLL,
        [
            jpeg_shot("good-1", scene(1), at(0)),
            raw_shot("unreadable", b"not a RAW file at all" * 50, at(60)),
            jpeg_shot("good-2", scene(2), at(120)),
        ],
    )

    summary = analyse_roll(
        settings, catalogue, ROLL, model_signals=(), look_alikes=None
    )  # the real rawpy decoder

    groups = catalogue.list_analysis_groups(roll.id)
    assert [keys(catalogue, group) for group in groups] == [["good-1"], ["unreadable"], ["good-2"]]
    missing = result_for(catalogue, roll.id, "unreadable")
    assert missing.has_preview is False
    assert missing.no_preview_reason is not None
    assert "unreadable.RAF" in missing.no_preview_reason
    assert "not RAW file" in missing.no_preview_reason
    assert (missing.score, missing.rank, missing.suggestion) == (None, None, Suggestion.NONE)
    assert (missing.source_file_id, missing.source_sha256, missing.signals) == (None, None, ())
    assert groups[1].kind is GroupKind.SINGLE
    assert groups[1].pick is None
    assert result_for(catalogue, roll.id, "good-1").has_preview is True
    assert result_for(catalogue, roll.id, "good-2").score is not None
    assert (summary.shots, summary.no_preview, summary.groups) == (3, 1, 3)
    assert catalogue.get_roll(ROLL).state is RollState.ANALYSED
    assert proxy_path(settings, catalogue, missing.shot_id, ProxySize.THUMBNAIL) is None


def test_a_corrupt_image_in_a_burst_does_not_stop_the_rest(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    whole = jpeg_bytes(scene(1))
    roll = make_roll(
        ROLL,
        [
            jpeg_shot("first", blurred(scene(1), 1.5), at(0)),
            NewShot(
                "cut-short",
                (NewFile("cut-short.JPG", whole[: len(whole) // 3]),),
                capture_time=at(1),
            ),
            jpeg_shot("last", scene(1), at(2)),
        ],
    )

    summary = analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    (group,) = catalogue.list_analysis_groups(roll.id)
    assert group.kind is GroupKind.BURST
    assert [(shot.rank, shot.has_preview) for shot in group.shots] == [
        (2, True),
        (None, False),
        (1, True),
    ]
    assert group.pick == result_for(catalogue, roll.id, "last")
    assert summary.no_preview == 1


# --- criterion 4: analysis never sets a decision -------------------------------------------


def test_every_decision_is_still_undecided_after_analyse(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, [*burst_of_five(), video_shot("clip", at(30))])

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    results = [catalogue.get_shot_analysis(shot.id) for shot in catalogue.list_shots(roll.id)]
    assert Suggestion.PICK in {r.suggestion for r in results if r is not None}
    assert Suggestion.REJECT in {r.suggestion for r in results if r is not None}
    assert [shot.decision for shot in catalogue.list_shots(roll.id)] == [Decision.UNDECIDED] * 6
    assert [event.action for event in catalogue.events(roll_id=roll.id)].count(
        "decision_changed"
    ) == 0


def test_the_reviewers_decisions_survive_a_second_analysis_and_a_rerank(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, burst_of_five())
    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)
    shots = shots_by_key(catalogue, roll.id)
    # The reviewer keeps a shot analysis suggests skipping, and the pick holds a ``reject``
    # an earlier release stored: analysis touches neither.
    store_old_reject(settings, shots["burst3"].id)
    catalogue.set_decision(shots["burst4"].id, Decision.KEEP, actor="web")
    before = [(shot.key, shot.decision) for shot in catalogue.list_shots(roll.id)]

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)
    rerank_roll(settings, catalogue, ROLL)

    assert [(shot.key, shot.decision) for shot in catalogue.list_shots(roll.id)] == before
    decisions = [e for e in catalogue.events(roll_id=roll.id) if e.action == "decision_changed"]
    assert [event.actor for event in decisions] == ["web"]
    assert result_for(catalogue, roll.id, "burst3").suggestion is Suggestion.PICK


# --- criterion 5: re-ranking opens no image ------------------------------------------------


def clipped_versus_soft() -> list[NewShot]:
    """Two frames of a burst: one sharp with blown highlights, one a little soft and clean."""
    picture = scene(4)
    return [
        jpeg_shot("sharp-clipped", with_white_block(picture, 0.45), at(0)),
        jpeg_shot("soft-clean", blurred(picture, 1.0), at(1)),
    ]


def test_changing_a_weight_and_reranking_changes_the_order_without_opening_an_image(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, opens: ImageOpens
) -> None:
    roll = make_roll(ROLL, clipped_versus_soft())
    decoder = FakeRawDecoder()
    analyse_roll(settings, catalogue, ROLL, raw_decoder=decoder, model_signals=(), look_alikes=None)
    before = catalogue.list_analysis_groups(roll.id)
    assert [(shot.rank, shot.suggestion) for shot in before[0].shots] == [
        (1, Suggestion.PICK),
        (2, Suggestion.NONE),
    ]
    assert before[0].shots[0].reasons == (REASON_HIGHLIGHTS,)
    assert len(opens) > 0
    opens.clear()
    cache = tree(settings.previews)
    save_tuning(
        settings.weights_file,
        replace(default_tuning(), weights={"sharpness": 0.1, "exposure": 0.9}),
    )

    summary = rerank_roll(settings, catalogue, ROLL)

    assert len(opens) == 0
    assert decoder.calls == []
    assert tree(settings.previews) == cache
    after = catalogue.list_analysis_groups(roll.id)
    assert [(shot.rank, shot.suggestion) for shot in after[0].shots] == [
        (2, Suggestion.NONE),
        (1, Suggestion.PICK),
    ]
    assert after[0].shots[1].score is not None and after[0].shots[1].score > 80
    assert [shot.score for shot in after[0].shots] != [shot.score for shot in before[0].shots]
    # Only the ranking moved: groups, positions, readings and the analysis time are as they were.
    assert [(g.id, g.kind, g.position) for g in after] == [
        (g.id, g.kind, g.position) for g in before
    ]
    for old, new in zip(before[0].shots, after[0].shots, strict=True):
        assert (new.shot_id, new.position, new.signals, new.dhash, new.proxy_digest) == (
            old.shot_id,
            old.position,
            old.signals,
            old.dhash,
            old.proxy_digest,
        )
        assert new.analysed_at == old.analysed_at
    assert (summary.roll, summary.shots, summary.groups, summary.picks) == (ROLL, 2, 1, 1)


def test_reranking_applies_a_changed_blur_floor(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, burst_of_five())
    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)
    assert result_for(catalogue, roll.id, "burst4").suggestion is Suggestion.REJECT
    save_tuning(settings.weights_file, replace(default_tuning(), blur_floor=0.0))

    summary = rerank_roll(settings, catalogue, ROLL)

    assert result_for(catalogue, roll.id, "burst4").suggestion is Suggestion.NONE
    assert result_for(catalogue, roll.id, "burst4").suggestion_reason is None
    assert summary.suggested_rejects == 0


def test_sharpness_ranks_on_the_roll_scale_and_a_rerank_rebuilds_it_from_stored_values(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, opens: ImageOpens
) -> None:
    roll = make_roll(ROLL, [*burst_of_five(), jpeg_shot("lone", scene(2), at(60))])
    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)
    shots = shots_by_key(catalogue, roll.id)
    catalogue.set_decision(shots["burst2"].id, Decision.KEEP, actor="web")
    decisions = {shot.id: shot.decision for shot in catalogue.list_shots(roll.id)}
    groups = catalogue.list_analysis_groups(roll.id)
    assert len(groups) == 2
    analysed = {
        shot.shot_id: ShotRanking(shot.shot_id, shot.rank, shot.score, shot.suggestion)
        for group in groups
        for shot in group.shots
    }
    stored = [
        [Candidate(shot.shot_id, shot.signals, shot.proxy_digest) for shot in group.shots]
        for group in groups
    ]
    scales = roll_scales(candidate for members in stored for candidate in members)
    # Analysis ranked every group on one scale, built from the whole roll's raw values.
    assert {
        ranking.shot_id: replace(ranking, suggestion_reason=None)
        for members in stored
        for ranking in rank_group(members, default_tuning(), scales)
    } == analysed
    (burst,) = [members for members in stored if len(members) == 5]
    alone = rank_group(burst, default_tuning(), roll_scales(burst))
    assert [ranking.score for ranking in alone] != [analysed[c.shot_id].score for c in burst]
    # Scores as an older version of image-roll left them: the re-rank must replace them all.
    catalogue.update_rankings(
        roll.id, [replace(ranking, score=50.0) for ranking in analysed.values()]
    )
    opens.clear()

    rerank_roll(settings, catalogue, ROLL)

    assert len(opens) == 0
    after = {
        shot.shot_id: ShotRanking(shot.shot_id, shot.rank, shot.score, shot.suggestion)
        for group in catalogue.list_analysis_groups(roll.id)
        for shot in group.shots
    }
    assert after == analysed
    assert {shot.id: shot.decision for shot in catalogue.list_shots(roll.id)} == decisions
    assert decisions[shots["burst2"].id] is Decision.KEEP


def test_a_rerank_is_logged_once_and_changes_no_state(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, [*burst_of_five(), video_shot("clip", at(30))])
    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)
    before = len(catalogue.events(roll_id=roll.id))

    rerank_roll(settings, catalogue, ROLL)

    (event,) = catalogue.events(roll_id=roll.id)[before:]
    assert (event.action, event.actor) == (ROLL_RERANKED, ACTOR)
    assert event.detail["shots"] == 5
    assert event.detail["groups"] == 1
    assert catalogue.get_roll(ROLL).state is RollState.ANALYSED


def test_a_roll_that_was_never_analysed_cannot_be_reranked(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    make_roll(ROLL, burst_of_five())

    with pytest.raises(RollNotAnalysedError) as caught:
        rerank_roll(settings, catalogue, ROLL)

    assert ROLL in caught.value.message
    assert caught.value.hint is not None
    assert f"image-roll analyse {ROLL}" in caught.value.hint


# --- criterion 6: a second run gives the same results and reuses the cache -----------------


def test_analysing_twice_gives_the_same_results_and_reuses_every_preview(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, opens: ImageOpens
) -> None:
    roll = make_roll(
        ROLL,
        [
            *burst_of_five(),
            jpeg_shot("other", scene(2), at(600)),
            raw_shot("plain-raw", synthetic_dng(), at(1200)),
            raw_shot("unreadable", b"junk" * 100, at(1800)),
            video_shot("clip", at(2400)),
        ],
    )
    first_summary = analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)
    first = catalogue.list_analysis_groups(roll.id)
    cache = tree(settings.previews)
    assert (first_summary.previews_made, first_summary.previews_reused) == (7, 0)
    assert len(opens.under(settings.inbox)) == 6  # each JPEG once; rawpy reads the RAW files
    opens.clear()

    second_summary = analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    second = catalogue.list_analysis_groups(roll.id)
    assert comparable(second) == comparable(first)
    assert (second_summary.previews_made, second_summary.previews_reused) == (0, 7)
    assert replace(second_summary, previews_made=7, previews_reused=0) == first_summary
    assert tree(settings.previews) == cache  # nothing rewritten: same bytes and times
    assert opens.under(settings.inbox) == []  # no original was opened
    assert len(opens.under(settings.previews)) == 7  # one cached preview per shot


def test_a_second_run_replaces_the_first_runs_rows(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, [jpeg_shot(f"frame{i}", scene(i), at(i)) for i in (1, 2, 3)])
    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)
    assert [group.kind for group in catalogue.list_analysis_groups(roll.id)] == [GroupKind.BURST]
    save_tuning(settings.weights_file, replace(default_tuning(), burst_gap_seconds=0.0))

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    groups = catalogue.list_analysis_groups(roll.id)
    assert [group.kind for group in groups] == [GroupKind.SINGLE] * 3
    assert [keys(catalogue, group) for group in groups] == [["frame1"], ["frame2"], ["frame3"]]


def test_a_cached_preview_that_no_longer_decodes_is_rebuilt(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, [jpeg_shot("a", scene(1), at(0))])
    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)
    first = result_for(catalogue, roll.id, "a")
    preview = proxy_path(settings, catalogue, first.shot_id, ProxySize.PREVIEW)
    assert preview is not None
    preview.write_bytes(b"bit rot")

    summary = analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    second = result_for(catalogue, roll.id, "a")
    assert (second.score, second.dhash, second.proxy_digest) == (
        first.score,
        first.dhash,
        first.proxy_digest,
    )
    assert (summary.previews_made, summary.previews_reused, summary.no_preview) == (1, 0, 0)
    with Image.open(preview) as rebuilt:
        assert rebuilt.size == (320, 240)


def test_a_cached_preview_that_no_longer_decodes_and_cannot_be_rebuilt_is_no_preview(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, [raw_shot("r", b"opaque", at(0)), jpeg_shot("fine", scene(2), at(60))])
    analyse_roll(
        settings,
        catalogue,
        ROLL,
        raw_decoder=FakeRawDecoder(embedded=scene(1, (800, 600))),
        model_signals=(),
        look_alikes=None,
    )
    first = result_for(catalogue, roll.id, "r")
    preview = proxy_path(settings, catalogue, first.shot_id, ProxySize.PREVIEW)
    assert preview is not None
    preview.write_bytes(b"bit rot")
    broken = FakeRawDecoder(
        embedded=RawReadError("data corrupted"), rendered=RawReadError("data corrupted")
    )

    summary = analyse_roll(
        settings, catalogue, ROLL, raw_decoder=broken, model_signals=(), look_alikes=None
    )

    second = result_for(catalogue, roll.id, "r")
    assert second.has_preview is False
    assert second.no_preview_reason == "r.RAF could not be read: data corrupted."
    assert result_for(catalogue, roll.id, "fine").score is not None
    assert (summary.no_preview, summary.previews_reused) == (1, 1)


def test_a_signal_that_fails_is_a_fault_and_stops_the_run_with_nothing_stored(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    class Broken:
        name = "broken"
        default_weight = 1.0

        def measure(self, frame: Frame) -> Reading:
            raise ZeroDivisionError("a fault in the signal")

    roll = make_roll(ROLL, [jpeg_shot("a", scene(1), at(0))])

    for _ in range(2):  # the second time the previews are already cached
        with pytest.raises(ZeroDivisionError):
            analyse_roll(
                settings, catalogue, ROLL, signals=(Broken(),), model_signals=(), look_alikes=None
            )

    assert catalogue.list_analysis_groups(roll.id) == []
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED


# --- criterion 7: videos -------------------------------------------------------------------


def test_videos_are_kept_apart_from_the_photos_and_a_bad_one_stops_nothing(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(
        ROLL,
        [
            jpeg_shot("photo", scene(1), at(0)),
            video_shot("clip-1", at(1)),
            video_shot("clip-2", at(500)),
        ],
    )

    summary = analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    shots = shots_by_key(catalogue, roll.id)
    groups = catalogue.list_analysis_groups(roll.id)
    assert [keys(catalogue, group) for group in groups] == [["photo"], ["clip-1"], ["clip-2"]]
    assert groups[0].kind is GroupKind.SINGLE  # the clip one second later is no burst partner
    for key in ("clip-1", "clip-2"):
        result = result_for(catalogue, roll.id, key)
        assert not result.has_preview
        assert result.no_preview_reason is not None
        assert result.no_preview_reason.startswith(f"{key}.MOV could not be read: ")
    assert (summary.shots, summary.groups, summary.videos, summary.videos_no_poster) == (
        1,
        1,
        2,
        2,
    )
    assert proxy_path(settings, catalogue, shots["clip-1"].id, ProxySize.THUMBNAIL) is None
    assert not list(settings.previews.rglob("*clip*"))


# --- originals are sacred ------------------------------------------------------------------


def every_shape() -> list[NewShot]:
    still = scene(5)
    return [
        NewShot(
            "pair",
            (
                NewFile("DCIM/100/pair.JPG", jpeg_bytes(scene(1))),
                NewFile("DCIM/100/pair.RAF", synthetic_dng(), FileKind.RAW, "raf"),
                NewFile("DCIM/100/pair.xmp", b"<xmp/>", FileKind.SIDECAR, "xmp"),
            ),
            shape=ShotShape.RAW_RENDERED,
            capture_time=at(0),
        ),
        NewShot(
            "raw-only",
            (
                NewFile(
                    "DCIM/100/raw-only.DNG",
                    synthetic_dng(preview=scene(2, (640, 428))),
                    FileKind.RAW,
                    "dng",
                ),
            ),
            shape=ShotShape.RAW,
            capture_time=at(100),
        ),
        jpeg_shot("jpeg-only", scene(3), at(200)),
        NewShot(
            "heic-only",
            (NewFile("heic-only.HEIC", heic_bytes(scene(4)), format="heic"),),
            capture_time=at(300),
        ),
        NewShot(
            "live",
            (
                NewFile("live.HEIC", heic_bytes(still), format="heic"),
                NewFile("live.MOV", b"the moving half", FileKind.VIDEO, "mov"),
            ),
            shape=ShotShape.LIVE_PHOTO,
            capture_time=at(400),
        ),
        video_shot("clip", at(500), clip_bytes()),
        NewShot(
            "stray",
            (NewFile("stray.txt", b"a note", FileKind.OTHER, "txt"),),
            shape=ShotShape.OTHER,
            capture_time=None,
        ),
    ]


def test_the_inbox_is_identical_after_analyse_and_rerank(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    make_roll(ROLL, every_shape())
    before = tree(settings.inbox)
    assert len(before) > 10

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)
    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)
    rerank_roll(settings, catalogue, ROLL)

    assert tree(settings.inbox) == before


def test_analysis_writes_only_to_the_cache_the_tuning_file_and_the_catalogue(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    make_roll(ROLL, every_shape())
    outside = {
        name: tree(folder)
        for name, folder in (
            ("outbox", settings.outbox),
            ("done", settings.done),
            ("rejected", settings.rejected),
        )
    }

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    assert {entry.name for entry in settings.cull.iterdir()} == {
        settings.heavy_work_lock.name,
        settings.analysis_waiting_lock.name,
        "catalogue.db",
        "previews",
        "weights.json",
    }
    assert outside == {
        "outbox": tree(settings.outbox),
        "done": tree(settings.done),
        "rejected": tree(settings.rejected),
    }
    assert {entry.name for entry in settings.previews.iterdir()} == {CACHE_VERSION}
    assert {entry.name for entry in (settings.previews / CACHE_VERSION).iterdir()} == {ROLL}


# --- shots, not files ----------------------------------------------------------------------


def test_every_shot_shape_is_handled_as_one_shot(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, every_shape())

    summary = analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    shots = shots_by_key(catalogue, roll.id)
    files = {record.id: record for record in catalogue.list_files(roll_id=roll.id)}

    def seen_through(key: str) -> str | None:
        result = catalogue.get_shot_analysis(shots[key].id)
        assert result is not None
        return None if result.source_file_id is None else files[result.source_file_id].rel_path.name

    assert seen_through("pair") == "pair.JPG"
    assert seen_through("raw-only") == "raw-only.DNG"
    assert seen_through("jpeg-only") == "jpeg-only.JPG"
    assert seen_through("heic-only") == "heic-only.HEIC"
    assert seen_through("live") == "live.HEIC"
    assert seen_through("stray") is None
    assert seen_through("clip") == "clip.MOV"
    stray = result_for(catalogue, roll.id, "stray")
    assert stray.no_preview_reason == "This shot has no photo file to preview."
    assert (summary.shots, summary.no_preview, summary.videos) == (6, 1, 1)
    assert summary.videos_no_poster == 0
    assert sum(len(group.shots) for group in catalogue.list_analysis_groups(roll.id)) == 7
    for key in ("pair", "raw-only", "jpeg-only", "heic-only", "live"):
        result = result_for(catalogue, roll.id, key)
        assert result.score is not None
        assert [signal.name for signal in result.signals] == ["sharpness", "exposure"]
        for size in ProxySize:
            path = proxy_path(settings, catalogue, result.shot_id, size)
            assert path is not None and path.is_file()
            assert path.is_relative_to(settings.previews)
            assert path.name == f"{result.source_sha256}.{size.value}.jpg"


def test_the_proxy_path_is_none_until_a_shot_is_analysed_and_when_the_file_is_gone(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, [jpeg_shot("a", scene(1), at(0))])
    (shot,) = catalogue.list_shots(roll.id)
    assert proxy_path(settings, catalogue, shot.id, ProxySize.PREVIEW) is None
    assert proxy_path(settings, catalogue, 9999, ProxySize.PREVIEW) is None

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)
    path = proxy_path(settings, catalogue, shot.id, ProxySize.PREVIEW)
    assert path is not None
    path.unlink()

    assert proxy_path(settings, catalogue, shot.id, ProxySize.PREVIEW) is None
    assert proxy_path(settings, catalogue, shot.id, ProxySize.THUMBNAIL) is not None


# --- exact duplicates ----------------------------------------------------------------------


def test_a_frame_with_the_same_pixels_as_a_better_ranked_one_is_a_suggested_skip(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    picture = scene(1)
    data = jpeg_bytes(picture)
    roll = make_roll(
        ROLL,
        [
            jpeg_shot("original", picture, at(0)),
            # The same picture in a file with different bytes: a comment the pixels never see.
            NewShot(
                "copy",
                (NewFile("copy.JPG", jpeg_bytes(picture, comment=b"copied")),),
                capture_time=at(1),
            ),
            jpeg_shot("different", blurred(picture, 0.6), at(2)),
        ],
    )
    assert jpeg_bytes(picture, comment=b"copied") != data

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    original = result_for(catalogue, roll.id, "original")
    copy = result_for(catalogue, roll.id, "copy")
    different = result_for(catalogue, roll.id, "different")
    assert original.proxy_digest == copy.proxy_digest != different.proxy_digest
    assert (original.rank, original.suggestion) == (1, Suggestion.PICK)
    assert (copy.rank, copy.suggestion, copy.suggestion_reason) == (
        2,
        Suggestion.REJECT,
        REASON_DUPLICATE,
    )
    assert different.suggestion is Suggestion.NONE


# --- roll state and the event log ----------------------------------------------------------


def test_a_first_analysis_moves_the_roll_to_analysed_and_logs_one_event_with_the_counts(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(
        ROLL, [*burst_of_five(), raw_shot("bad", b"junk" * 80, at(60)), video_shot("clip", at(90))]
    )
    assert roll.state is RollState.INGESTED

    summary = analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    assert catalogue.get_roll(ROLL).state is RollState.ANALYSED
    events = catalogue.events(roll_id=roll.id)
    assert [(event.action, event.actor) for event in events] == [
        ("roll_created", "ingest"),
        ("roll_state_changed", ACTOR),
        (ROLL_ANALYSED, ACTOR),
    ]
    assert (events[1].old, events[1].new) == ("ingested", "analysed")
    detail = dict(events[2].detail)
    # How long the run took: with no model signal, the cheap pass and the whole run.
    seconds = detail.pop("seconds")
    assert seconds == summary.seconds
    assert list(seconds) == ["cheap_pass", "total"]
    assert 0 <= seconds["cheap_pass"] <= seconds["total"]
    assert detail == {
        "shots": 6,
        "groups": 2,
        "no_preview": 1,
        "videos": 1,
        "videos_no_poster": 1,
        "previews_made": 5,
        "previews_reused": 0,
        "picks": 1,
        "suggested_rejects": summary.suggested_rejects,
    }
    assert (ROLL_ANALYSED, ACTOR) == ("roll_analysed", "analysis")
    assert summary == RollSummary(
        roll=ROLL,
        shots=6,
        groups=2,
        no_preview=1,
        videos=1,
        videos_no_poster=1,
        previews_made=5,
        previews_reused=0,
        picks=1,
        suggested_rejects=summary.suggested_rejects,
    )


def test_analysing_an_analysed_roll_again_logs_the_run_and_no_state_change(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, burst_of_five())
    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    actions = [event.action for event in catalogue.events(roll_id=roll.id)]
    assert actions == ["roll_created", "roll_state_changed", ROLL_ANALYSED, ROLL_ANALYSED]


@pytest.mark.parametrize("state", [RollState.APPROVED, RollState.UPLOADED])
def test_an_approved_or_uploaded_roll_is_refused_and_nothing_changes(
    settings: Settings,
    catalogue: Catalogue,
    make_roll: MakeRoll,
    opens: ImageOpens,
    state: RollState,
) -> None:
    roll = make_roll(ROLL, burst_of_five())
    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="web")
    if state is RollState.UPLOADED:
        catalogue.set_roll_state(roll.id, RollState.UPLOADED, actor="upload")
    groups = catalogue.list_analysis_groups(roll.id)
    events = catalogue.events()
    cache = tree(settings.previews)
    opens.clear()

    for refused in (analyse_roll, rerank_roll):
        with pytest.raises(RollNotAnalysableError) as caught:
            refused(settings, catalogue, ROLL)

        assert isinstance(caught.value, AnalysisError)
        assert isinstance(caught.value, ImageRollError)
        assert ROLL in caught.value.message
        assert f"'{state.value}'" in caught.value.message
        assert caught.value.hint is not None

    assert len(opens) == 0
    assert catalogue.list_analysis_groups(roll.id) == groups
    assert catalogue.events() == events
    assert tree(settings.previews) == cache
    assert catalogue.get_roll(ROLL).state is state


@pytest.mark.parametrize("state", [RollState.NOTHING_KEPT, RollState.CLOSED])
def test_a_roll_that_is_finished_is_refused_and_told_where_its_files_went(
    settings: Settings,
    catalogue: Catalogue,
    make_roll: MakeRoll,
    opens: ImageOpens,
    state: RollState,
) -> None:
    """A closed roll has no folder in the inbox: the refusal must not send anyone to look."""
    roll = make_roll(ROLL, burst_of_five())
    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="web")
    for shot in catalogue.list_shots(roll.id):
        catalogue.move_shot_files(shot.id, Stage.REJECTED, actor="promote")
    catalogue.set_roll_state(roll.id, RollState.NOTHING_KEPT, actor="web")
    if state is RollState.CLOSED:
        catalogue.close_roll(roll.id, actor="upload")
    assert catalogue.get_roll(ROLL).state is state
    events = catalogue.events()
    cache = tree(settings.previews)
    opens.clear()

    for refused in (analyse_roll, rerank_roll):
        with pytest.raises(RollNotAnalysableError) as caught:
            refused(settings, catalogue, ROLL)

        assert f"'{state.value}'" in caught.value.message
        assert "Nothing was changed" in caught.value.message
        assert caught.value.hint is not None
        assert "library/" in caught.value.hint and f"_rejected/{ROLL}" in caught.value.hint
        assert "00_inbox" not in caught.value.message + caught.value.hint

    assert len(opens) == 0
    assert catalogue.events() == events
    assert tree(settings.previews) == cache


def test_an_unknown_roll_is_refused(settings: Settings, catalogue: Catalogue) -> None:
    for refused in (analyse_roll, rerank_roll):
        with pytest.raises(UnknownRollError) as caught:
            refused(settings, catalogue, "no-such-roll")
        assert "no-such-roll" in caught.value.message


def test_a_roll_whose_folder_is_missing_is_refused_and_stays_ingested(
    settings: Settings, catalogue: Catalogue
) -> None:
    roll = catalogue.create_roll(ROLL, "test", [], actor="ingest")

    with pytest.raises(RollFolderMissingError) as caught:
        analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    assert str(settings.inbox / ROLL) in caught.value.message
    assert caught.value.hint is not None
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert [event.action for event in catalogue.events(roll_id=roll.id)] == ["roll_created"]


def test_a_malformed_tuning_file_stops_the_run_before_any_image_is_opened(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, opens: ImageOpens
) -> None:
    roll = make_roll(ROLL, burst_of_five())
    settings.weights_file.write_text('{"weights": {"sharpness": "lots"}}', encoding="utf-8")

    with pytest.raises(TuningFileError) as caught:
        analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    assert str(settings.weights_file) in caught.value.message
    assert len(opens) == 0
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert catalogue.list_analysis_groups(roll.id) == []


def test_a_first_run_writes_the_tuning_file_with_the_defaults(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    make_roll(ROLL, [jpeg_shot("a", scene(1), at(0))])
    assert not settings.weights_file.exists()

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    assert load_tuning(settings.weights_file) == default_tuning()
    assert json.loads(settings.weights_file.read_text(encoding="utf-8"))["weights"] == {
        "sharpness": 0.8,
        "exposure": 0.2,
        "subject_sharpness": 2.4,
        "closed_eyes": 0.1,
        "placement": 0.2,
        "subject_size": 0.0,
        "subject_prominence": 0.2,
        "depth": 0.1,
        "aesthetic": 0.1,
    }


def test_a_run_with_no_model_signal_reads_a_tuning_file_that_weighs_one(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    # The demo roll's case: the app saved every weight, and the demo measures no model signal.
    make_roll(ROLL, [jpeg_shot("a", scene(1), at(0))])
    weighted = replace(
        default_tuning(),
        weights={
            "sharpness": 1,
            "exposure": 0,
            "subject_sharpness": 3,
            "closed_eyes": 2,
            "placement": 0.5,
            "subject_size": 0.25,
            "subject_prominence": 0.75,
            "depth": 0.5,
            "aesthetic": 0.75,
        },
    )
    save_tuning(settings.weights_file, weighted)

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)
    rerank_roll(settings, catalogue, ROLL, signals=DEFAULT_SIGNALS)

    assert load_tuning(settings.weights_file) == weighted


def test_pending_rolls_are_the_ingested_ones_oldest_first(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    make_roll("roll-a", [jpeg_shot("a", scene(1), at(0))])
    make_roll("roll-b", [jpeg_shot("b", scene(2), at(0))])
    make_roll("roll-c", [jpeg_shot("c", scene(3), at(0))])
    analyse_roll(settings, catalogue, "roll-b", model_signals=(), look_alikes=None)

    assert [roll.name for roll in pending_rolls(catalogue)] == ["roll-a", "roll-c"]


# --- signals plug in -----------------------------------------------------------------------


class Brightness:
    """A third signal, to show that a new one needs no change outside the list of signals."""

    name = "brightness"
    default_weight = 0.0

    def measure(self, frame: Frame) -> Reading:
        level = float(frame.grey.mean()) / 255.0
        return Reading(value=level * 255.0, score=level, reasons=("Dark",) if level < 0.2 else ())


def test_an_extra_signal_is_measured_stored_and_weighted(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    dark = Image.fromarray((np.asarray(scene(1)) * 0.15).astype(np.uint8))
    roll = make_roll(ROLL, [jpeg_shot("dark", dark, at(0)), jpeg_shot("bright", scene(1), at(1))])
    signals = (*DEFAULT_SIGNALS, Brightness())
    save_tuning(
        settings.weights_file,
        replace(
            default_tuning(signals), weights={"sharpness": 0.0, "exposure": 0.0, "brightness": 1.0}
        ),
        signals,
    )

    analyse_roll(settings, catalogue, ROLL, signals=signals, model_signals=(), look_alikes=None)

    dark_result = result_for(catalogue, roll.id, "dark")
    bright_result = result_for(catalogue, roll.id, "bright")
    assert [signal.name for signal in dark_result.signals] == [
        "sharpness",
        "exposure",
        "brightness",
    ]
    stored = dark_result.signals[2]
    assert stored == SignalValue("brightness", stored.value, stored.score, ("Dark",))
    assert stored.score == pytest.approx(stored.value / 255.0)
    assert dark_result.reasons[-1] == "Dark"
    assert (bright_result.rank, dark_result.rank) == (1, 2)
    assert rerank_roll(settings, catalogue, ROLL, signals=signals).picks == 1


def test_a_raw_decoder_can_be_passed_in(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, [raw_shot("r", b"opaque", at(0))])
    decoder = FakeRawDecoder(embedded=scene(1, (800, 600)))

    analyse_roll(settings, catalogue, ROLL, raw_decoder=decoder, model_signals=(), look_alikes=None)

    assert result_for(catalogue, roll.id, "r").has_preview is True
    assert isinstance(RawpyDecoder(), object)
    assert [name for name, _ in decoder.calls] == ["embedded_preview"]


# --- model signals -------------------------------------------------------------------------

DETECTOR, LANDMARKS = fake_file("detector.onnx"), fake_file("landmarks.onnx", 80)
MASK = fake_file("mask.onnx", 96)
EMBEDDER = fake_file("embedder.onnx", 112)


def with_a_large_frame() -> list[NewShot]:
    """The burst of five, a RAW nothing reads, a video, and a frame larger than a preview."""
    return [
        *burst_of_five(),
        raw_shot("unreadable", b"junk" * 100, at(60)),
        video_shot("clip", at(90)),
        jpeg_shot("large", scene(7, (2400, 1600)), at(120)),
    ]


def signal_names(catalogue: Catalogue, roll_id: int, key: str) -> list[str]:
    return [signal.name for signal in result_for(catalogue, roll_id, key).signals]


def test_with_no_model_signal_configured_no_model_file_is_needed(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, burst_of_five())
    assert not settings.models_dir.exists()

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    assert not settings.models_dir.exists()
    assert signal_names(catalogue, roll.id, "burst3") == ["sharpness", "exposure"]


def test_model_signals_load_one_at_a_time_and_each_lets_go_before_the_next_loads(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, with_a_large_frame())
    opener = FakeOpener()
    faces = FakeModelSignal("faces", (DETECTOR, LANDMARKS), opener=opener)
    subject = FakeModelSignal("subject", (MASK,), opener=opener)
    place(settings.models_dir, DETECTOR, LANDMARKS, MASK)
    threaded = replace(settings, analysis_threads=3)

    analyse_roll(
        threaded,
        catalogue,
        ROLL,
        model_signals=(faces, subject),
        look_alikes=None,
        open_model=opener,
    )

    # The face signal's two models load together and go together, then the subject's loads.
    assert opener.events[:2] == [("load", "detector.onnx"), ("load", "landmarks.onnx")]
    assert set(opener.events[2:4]) == {("release", "detector.onnx"), ("release", "landmarks.onnx")}
    assert opener.events[4:] == [("load", "mask.onnx"), ("release", "mask.onnx")]
    assert set(faces.live) == {frozenset({"detector.onnx", "landmarks.onnx"})}
    assert set(subject.live) == {frozenset({"mask.onnx"})}
    assert opener.live == set()
    assert faces.loads == [["detector.onnx", "landmarks.onnx"]]
    assert opener.calls == [
        ("detector.onnx", settings.models_dir, 3),
        ("landmarks.onnx", settings.models_dir, 3),
        ("mask.onnx", settings.models_dir, 3),
    ]
    # Each looks at every photo shot with a preview, once, through its 2048 px preview.
    assert len(faces.sizes) == len(subject.sizes) == 6
    assert max(max(size) for size in faces.sizes) == 2048
    for key in ("burst1", "burst3", "large"):
        assert signal_names(catalogue, roll.id, key) == [
            "sharpness",
            "exposure",
            "faces",
            "subject",
        ]
    assert result_for(catalogue, roll.id, "unreadable").signals == ()
    assert result_for(catalogue, roll.id, "clip").signals == ()


def test_a_model_signals_reading_is_stored_weighted_and_kept_by_a_rerank(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, opens: ImageOpens
) -> None:
    roll = make_roll(ROLL, burst_of_five())
    opener = FakeOpener()
    # The sharp third frame is the one the model dislikes.
    faces = FakeModelSignal("faces", (DETECTOR,), opener=opener, score=in_turn(1, 1, 0, 1, 1))
    place(settings.models_dir, DETECTOR)
    signals: tuple[Weighted, ...] = (*DEFAULT_SIGNALS, faces)
    weighted = {"sharpness": 0.8, "exposure": 0.2, "faces": 5.0}
    save_tuning(settings.weights_file, replace(default_tuning(signals), weights=weighted), signals)

    analyse_roll(
        settings, catalogue, ROLL, model_signals=(faces,), look_alikes=None, open_model=opener
    )

    disliked = result_for(catalogue, roll.id, "burst3")
    assert disliked.signals[-1] == SignalValue("faces", 0.0, 0.0, ("faces low",))
    assert disliked.reasons[-1] == "faces low"
    assert result_for(catalogue, roll.id, "burst2").suggestion is Suggestion.PICK
    assert disliked.suggestion is Suggestion.NONE
    loads = list(opener.events)
    opens.clear()
    save_tuning(
        settings.weights_file,
        replace(default_tuning(signals), weights={**weighted, "faces": 0.0}),
        signals,
    )

    rerank_roll(settings, catalogue, ROLL, signals=signals)

    assert result_for(catalogue, roll.id, "burst3").suggestion is Suggestion.PICK
    assert result_for(catalogue, roll.id, "burst3").signals == disliked.signals
    assert opener.events == loads  # a re-rank loads no model
    assert len(opens) == 0


def test_a_model_signal_with_nothing_to_say_about_a_shot_stores_no_reading_for_it(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(
        ROLL, [jpeg_shot("small", scene(1), at(0)), jpeg_shot("other", scene(2), at(60))]
    )
    opener = FakeOpener()
    faces = FakeModelSignal("faces", (DETECTOR,), opener=opener, score=in_turn(0.9, None))
    place(settings.models_dir, DETECTOR)

    analyse_roll(
        settings, catalogue, ROLL, model_signals=(faces,), look_alikes=None, open_model=opener
    )

    assert signal_names(catalogue, roll.id, "small") == ["sharpness", "exposure", "faces"]
    assert signal_names(catalogue, roll.id, "other") == ["sharpness", "exposure"]
    assert result_for(catalogue, roll.id, "other").score is not None


def test_a_missing_or_wrong_model_file_refuses_the_roll_before_any_preview_is_made(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, opens: ImageOpens
) -> None:
    roll = make_roll(ROLL, burst_of_five())
    opener = FakeOpener()
    faces = FakeModelSignal("faces", (DETECTOR, LANDMARKS), opener=opener)
    subject = FakeModelSignal("subject", (MASK,), opener=opener)
    place(settings.models_dir, DETECTOR)
    MASK.path(settings.models_dir).write_bytes(b"cut short")

    with pytest.raises(ModelFileError) as caught:
        analyse_roll(
            settings,
            catalogue,
            ROLL,
            model_signals=(faces, subject),
            look_alikes=None,
            open_model=opener,
        )

    error = caught.value
    assert isinstance(error, ImageRollError)
    assert ROLL in error.message
    assert "landmarks.onnx is missing" in error.message
    assert f"mask.onnx is wrong: 9 bytes, expected {MASK.size}" in error.message
    assert "detector.onnx" not in error.message
    assert str(settings.models_dir) in error.message
    assert error.hint is not None
    assert "image-roll models fetch" in error.hint
    # Refused before anything was read or written.
    assert len(opens) == 0
    assert tree(settings.previews) == {}
    assert opener.events == []
    assert not settings.weights_file.exists()
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert catalogue.list_analysis_groups(roll.id) == []
    assert [event.action for event in catalogue.events(roll_id=roll.id)] == ["roll_created"]


def test_a_roll_with_no_photo_preview_checks_the_model_files_and_loads_no_model(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    make_roll(ROLL, [raw_shot("unreadable", b"junk" * 100, at(0)), video_shot("clip", at(60))])
    opener = FakeOpener()
    faces = FakeModelSignal("faces", (DETECTOR,), opener=opener)

    with pytest.raises(ModelFileError):
        analyse_roll(
            settings, catalogue, ROLL, model_signals=(faces,), look_alikes=None, open_model=opener
        )
    place(settings.models_dir, DETECTOR)
    summary = analyse_roll(
        settings, catalogue, ROLL, model_signals=(faces,), look_alikes=None, open_model=opener
    )

    assert opener.events == []
    assert (summary.shots, summary.no_preview, summary.videos) == (1, 1, 1)
    assert set(summary.seconds) == {"cheap_pass", "faces", "total"}


def test_a_roll_of_videos_alone_needs_no_model_file(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, [video_shot("clip", at(0)), video_shot("other", at(60))])
    opener = FakeOpener()
    faces = FakeModelSignal("faces", (DETECTOR,), opener=opener)
    embedder = FakeLookAlikes((EMBEDDER,), opener=opener, angles=())
    assert not settings.models_dir.exists()

    summary = analyse_roll(
        settings,
        catalogue,
        ROLL,
        model_signals=(faces,),
        look_alikes=embedder,
        open_model=opener,
    )

    # No pass would open a model, so the missing files refuse nothing.
    assert not settings.models_dir.exists()
    assert opener.events == []
    assert (summary.shots, summary.videos) == (0, 2)
    assert catalogue.get_roll(ROLL).state is RollState.ANALYSED
    assert result_for(catalogue, roll.id, "clip").signals == ()


# --- look-alikes -----------------------------------------------------------------------------


def three_apart() -> list[NewShot]:
    """Three different pictures an hour apart: time and the hash keep each alone."""
    return [
        jpeg_shot("a", scene(1), at(0)),
        jpeg_shot("b", scene(2), at(3600)),
        jpeg_shot("c", scene(3, (2400, 1600)), at(7200)),
    ]


def groups_of(catalogue: Catalogue, roll_id: int) -> list[tuple[GroupKind, list[str]]]:
    return [(g.kind, keys(catalogue, g)) for g in catalogue.list_analysis_groups(roll_id)]


def test_look_alikes_run_after_the_model_signals_and_merge_the_groups_they_join(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, [*three_apart(), raw_shot("unreadable", b"junk" * 100, at(9000))])
    opener = FakeOpener()
    faces = FakeModelSignal("faces", (DETECTOR,), opener=opener)
    # "a" and "c" look alike: their vectors are 1 degree apart, a cosine of 0.9998.
    alike = FakeLookAlikes((EMBEDDER,), opener=opener, angles=(0, 90, 1))
    place(settings.models_dir, DETECTOR, EMBEDDER)

    summary = analyse_roll(
        replace(settings, analysis_threads=3),
        catalogue,
        ROLL,
        model_signals=(faces,),
        look_alikes=alike,
        open_model=opener,
    )

    assert groups_of(catalogue, roll.id) == [
        (GroupKind.SIMILAR, ["a", "c"]),
        (GroupKind.SINGLE, ["b"]),
        (GroupKind.SINGLE, ["unreadable"]),
    ]
    # The face signal's model goes before the embedder's loads, and the embedder goes too.
    assert opener.events == [
        ("load", "detector.onnx"),
        ("release", "detector.onnx"),
        ("load", "embedder.onnx"),
        ("release", "embedder.onnx"),
    ]
    assert opener.calls[-1] == ("embedder.onnx", settings.models_dir, 3)
    # Each photo shot with a preview, once, through its 2048 px preview, with its model alone.
    assert len(alike.sizes) == 3
    assert max(max(size) for size in alike.sizes) == 2048
    assert set(alike.live) == {frozenset({"embedder.onnx"})}
    # Its seconds come after the model signals', and it stores nothing of its own.
    assert list(summary.seconds) == ["cheap_pass", "faces", "look_alikes", "total"]
    assert signal_names(catalogue, roll.id, "a") == ["sharpness", "exposure", "faces"]
    assert summary.groups == 3


def test_the_look_alike_threshold_comes_from_the_tuning_file_and_a_rerank_does_not_regroup(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, opens: ImageOpens
) -> None:
    roll = make_roll(ROLL, three_apart())
    opener = FakeOpener()
    place(settings.models_dir, EMBEDDER)

    def analyse(similarity: float) -> list[tuple[GroupKind, list[str]]]:
        save_tuning(
            settings.weights_file, replace(default_tuning(), look_alike_similarity=similarity)
        )
        # "a" and "b" are 20 degrees apart, a cosine of 0.9397: under the default 0.951.
        alike = FakeLookAlikes((EMBEDDER,), opener=opener, angles=(0, 20, 90))
        analyse_roll(
            settings, catalogue, ROLL, model_signals=(), look_alikes=alike, open_model=opener
        )
        return groups_of(catalogue, roll.id)

    apart = [
        (GroupKind.SINGLE, ["a"]),
        (GroupKind.SINGLE, ["b"]),
        (GroupKind.SINGLE, ["c"]),
    ]
    assert analyse(0.951) == apart
    merged = analyse(0.93)
    assert merged == [(GroupKind.SIMILAR, ["a", "b"]), (GroupKind.SINGLE, ["c"])]
    loads = list(opener.events)
    opens.clear()
    save_tuning(settings.weights_file, replace(default_tuning(), look_alike_similarity=1.0))

    rerank_roll(settings, catalogue, ROLL)

    assert groups_of(catalogue, roll.id) == merged
    assert opener.events == loads  # a re-rank loads no model
    assert len(opens) == 0
    assert analyse(1.0) == apart


def test_a_missing_look_alike_model_refuses_the_roll_before_any_preview_is_made(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, opens: ImageOpens
) -> None:
    roll = make_roll(ROLL, three_apart())
    opener = FakeOpener()
    faces = FakeModelSignal("faces", (DETECTOR,), opener=opener)
    alike = FakeLookAlikes((EMBEDDER,), opener=opener, angles=())
    place(settings.models_dir, DETECTOR)

    with pytest.raises(ModelFileError) as caught:
        analyse_roll(
            settings,
            catalogue,
            ROLL,
            model_signals=(faces,),
            look_alikes=alike,
            open_model=opener,
        )

    assert "embedder.onnx is missing" in caught.value.message
    assert "detector.onnx" not in caught.value.message
    assert len(opens) == 0
    assert opener.events == []
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert catalogue.list_analysis_groups(roll.id) == []


def test_the_production_run_needs_the_look_alike_model_too(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    make_roll(ROLL, three_apart())

    with pytest.raises(ModelFileError) as caught:
        analyse_roll(settings, catalogue, ROLL, model_signals=())

    assert f"{CLIP_VISION.name} is missing" in caught.value.message


def test_a_look_alike_pass_may_not_take_a_signals_name_or_one_the_seconds_use(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, opens: ImageOpens
) -> None:
    make_roll(ROLL, burst_of_five())
    opener = FakeOpener()
    faces = FakeModelSignal("faces", (DETECTOR,), opener=opener)
    place(settings.models_dir, DETECTOR, EMBEDDER)

    for clash in ("exposure", "faces", "cheap_pass", "total"):
        alike = FakeLookAlikes((EMBEDDER,), opener=opener, angles=(), name=clash)
        with pytest.raises(ValueError, match=repr(clash)):
            analyse_roll(
                settings,
                catalogue,
                ROLL,
                model_signals=(faces,),
                look_alikes=alike,
                open_model=opener,
            )

    assert len(opens) == 0
    assert opener.events == []


class Stopwatch:
    """A clock that moves only when a test moves it."""

    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now

    def spend(self, seconds: float) -> None:
        self.now += seconds


class Ticking:
    """A cheap signal that takes one second of the stopwatch per frame."""

    name = "ticking"
    default_weight = 0.0

    def __init__(self, clock: Stopwatch) -> None:
        self.clock = clock

    def measure(self, frame: Frame) -> Reading:
        self.clock.spend(1.0)
        return Reading(0.0, 0.5)


def test_the_run_records_the_seconds_of_the_cheap_pass_of_each_model_pass_and_of_the_whole(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, monkeypatch: pytest.MonkeyPatch
) -> None:
    roll = make_roll(
        ROLL,
        [
            jpeg_shot("a", scene(1), at(0)),
            jpeg_shot("b", scene(2), at(60)),
            raw_shot("unreadable", b"junk" * 100, at(120)),
            jpeg_shot("c", scene(3), at(180)),
            video_shot("clip", at(240)),
        ],
    )
    clock = Stopwatch()
    monkeypatch.setattr("image_roll.analysis.run.perf_counter", clock)

    def costing(seconds: float) -> Scorer:
        def score(_preview: Image.Image) -> float:
            clock.spend(seconds)
            return 0.5

        return score

    opener = FakeOpener()
    faces = FakeModelSignal("faces", (DETECTOR,), opener=opener, score=costing(2.0))
    subject = FakeModelSignal("subject", (MASK,), opener=opener, score=costing(0.25))
    place(settings.models_dir, DETECTOR, MASK)

    summary = analyse_roll(
        settings,
        catalogue,
        ROLL,
        signals=(*DEFAULT_SIGNALS, Ticking(clock)),
        model_signals=(faces, subject),
        look_alikes=None,
        open_model=opener,
    )

    # Three photo shots have a preview: each pass spends its cost on each of them.
    expected = {"cheap_pass": 3.0, "faces": 6.0, "subject": 0.75, "total": 9.75}
    assert summary.seconds == expected
    assert list(summary.seconds) == list(expected)
    (event,) = [e for e in catalogue.events(roll_id=roll.id) if e.action == ROLL_ANALYSED]
    assert event.detail["seconds"] == expected
    tuned: tuple[Weighted, ...] = (*DEFAULT_SIGNALS, Ticking(clock), faces, subject)
    assert rerank_roll(settings, catalogue, ROLL, signals=tuned).seconds == {}


class MeanGrey:
    """A model signal on the tiny identity model, which hands back the preview's mean grey."""

    name = "mean_grey"
    default_weight = 0.0

    def __init__(self, file: ModelFile) -> None:
        self.files = (file,)
        #: The intra-op thread count of each session it was given.
        self.threads: list[int] = []
        #: A weak reference to each session it was given, to see that it was freed.
        self.sessions: list[weakref.ref[Any]] = []

    def load(self, sessions: Sequence[OnnxSession]) -> Callable[[Image.Image], Reading | None]:
        (session,) = sessions
        raw: Any = session
        self.threads.append(raw.get_session_options().intra_op_num_threads)
        self.sessions.append(weakref.ref(raw))

        def measure(preview: Image.Image) -> Reading:
            level = float(np.asarray(preview.convert("L"), dtype=np.float64).mean()) / 255.0
            (out,) = session.run(None, {"x": np.asarray([level], dtype=np.float32)})
            value = float(out[0])
            return Reading(value=value, score=value)

        return measure


def test_a_model_signal_runs_a_real_onnx_runtime_session_through_the_opener(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    dark = Image.fromarray((np.asarray(scene(1)) * 0.3).astype(np.uint8))
    roll = make_roll(ROLL, [jpeg_shot("dark", dark, at(0)), jpeg_shot("light", scene(2), at(60))])
    identity = pinned("identity.onnx", TINY)
    settings.models_dir.mkdir()
    identity.path(settings.models_dir).write_bytes(TINY)
    signal = MeanGrey(identity)

    # No opener passed: the run opens the model through models.open_session.
    analyse_roll(
        replace(settings, analysis_threads=1),
        catalogue,
        ROLL,
        model_signals=(signal,),
        look_alikes=None,
    )

    for key in ("dark", "light"):
        result = result_for(catalogue, roll.id, key)
        preview = proxy_path(settings, catalogue, result.shot_id, ProxySize.PREVIEW)
        assert preview is not None
        with Image.open(preview) as image:
            level = float(np.asarray(image.convert("L"), dtype=np.float64).mean()) / 255.0
        (reading,) = [signal for signal in result.signals if signal.name == "mean_grey"]
        assert reading.value == pytest.approx(level, abs=1e-6)
    assert result_for(catalogue, roll.id, "dark").signals[-1].value < 0.3
    assert signal.threads == [1]
    assert [session() for session in signal.sessions] == [None]  # freed once the pass ended


def test_two_signals_of_one_name_are_refused_before_anything_is_opened(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, opens: ImageOpens
) -> None:
    make_roll(ROLL, burst_of_five())
    opener = FakeOpener()
    place(settings.models_dir, DETECTOR)

    for clash in ("exposure", "cheap_pass", "total"):
        model = FakeModelSignal(clash, (DETECTOR,), opener=opener)
        with pytest.raises(ValueError, match=repr(clash)):
            analyse_roll(
                settings,
                catalogue,
                ROLL,
                model_signals=(model,),
                look_alikes=None,
                open_model=opener,
            )

    assert len(opens) == 0
    assert opener.events == []
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED


# --- signal passes: several readings, and results handed to later passes --------------------


def test_a_pass_giving_two_readings_stores_both_and_the_tuning_file_weighs_both(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, burst_of_five())
    opener = FakeOpener()
    frames = iter(range(5))

    def look(_preview: Image.Image, _shared: Shared) -> dict[str, Reading]:
        # The readings come back in the other order from the one the pass declares, and the
        # third frame has nothing to say about framing. The names are the fake's own, not the
        # real composition pass's, whose defaults the tuning file would keep.
        n = next(frames)
        size = Reading(value=float(n), score=n / 4)
        if n == 2:
            return {"size": size}
        return {"framing": Reading(10.0 + n, 0.5, ("Off centre",)), "size": size}

    composition = FakeSignalPass(
        "composition",
        (MASK,),
        opener=opener,
        readings=(Weight("size", 0.5), Weight("framing", 1.5)),
        look=look,
    )
    place(settings.models_dir, MASK)

    summary = analyse_roll(
        settings, catalogue, ROLL, model_signals=(composition,), look_alikes=None, open_model=opener
    )

    first = result_for(catalogue, roll.id, "burst1")
    assert first.signals[2:] == (
        SignalValue("size", 0.0, 0.0),
        SignalValue("framing", 10.0, 0.5, ("Off centre",)),
    )
    assert signal_names(catalogue, roll.id, "burst1") == [
        "sharpness",
        "exposure",
        "size",
        "framing",
    ]
    assert "Off centre" in first.reasons
    assert signal_names(catalogue, roll.id, "burst3") == ["sharpness", "exposure", "size"]
    # One pass, one record of seconds, under the pass's name.
    assert list(summary.seconds) == ["cheap_pass", "composition", "total"]
    # The tuning file the run wrote weighs both readings at their defaults, and not the pass.
    written = json.loads(settings.weights_file.read_text(encoding="utf-8"))["weights"]
    assert (written["size"], written["framing"]) == (0.5, 1.5)
    assert "composition" not in written
    tuned: tuple[Weighted, ...] = (*DEFAULT_SIGNALS, *composition.readings)
    only_size = {"sharpness": 0.0, "exposure": 0.0, "size": 1.0, "framing": 0.0}
    save_tuning(settings.weights_file, replace(default_tuning(tuned), weights=only_size), tuned)

    rerank_roll(settings, catalogue, ROLL, signals=tuned)

    # Weighed on size alone, the frames rank by it, from the fifth frame's largest down.
    ranks = {f"burst{i}": result_for(catalogue, roll.id, f"burst{i}").rank for i in range(1, 6)}
    assert ranks == {"burst5": 1, "burst4": 2, "burst3": 3, "burst2": 4, "burst1": 5}
    assert result_for(catalogue, roll.id, "burst1").signals == first.signals


def test_a_later_pass_reads_the_mask_an_earlier_pass_hands_on_for_the_same_shot(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, with_a_large_frame())
    opener = FakeOpener()

    def grey(image: Image.Image) -> int:
        return round(float(np.asarray(image.convert("L"), dtype=np.float64).mean()))

    def hand_on(preview: Image.Image, shared: Shared) -> dict[str, Reading]:
        # Each shot's mask is its own: every cell holds its preview's mean grey.
        shared["mask"] = np.full((43, 64), grey(preview), np.uint8)
        return {}

    def read(_preview: Image.Image, shared: Shared) -> dict[str, Reading]:
        mask = shared.get("mask")
        assert mask is not None
        return {"covered": Reading(float(mask.mean()), float(mask.mean()) / 255)}

    subject = FakeSignalPass("subject", (MASK,), opener=opener, gives=("mask",), look=hand_on)
    placement = FakeSignalPass(
        "placement",
        (DETECTOR,),
        opener=opener,
        readings=(Weight("covered"),),
        reads=("mask",),
        look=read,
    )
    place(settings.models_dir, MASK, DETECTOR)

    summary = analyse_roll(
        settings,
        catalogue,
        ROLL,
        model_signals=(subject, placement),
        look_alikes=None,
        open_model=opener,
    )

    for key in ("burst1", "burst3", "large"):
        result = result_for(catalogue, roll.id, key)
        preview = proxy_path(settings, catalogue, result.shot_id, ProxySize.PREVIEW)
        assert preview is not None
        with Image.open(preview) as image:
            own = grey(image)
        assert result.signals[2:] == (SignalValue("covered", own, own / 255),)
    # The mask's model is gone before the reader's loads, and each looks at each photo once.
    assert opener.events == [
        ("load", "mask.onnx"),
        ("release", "mask.onnx"),
        ("load", "detector.onnx"),
        ("release", "detector.onnx"),
    ]
    assert set(placement.live) == {frozenset({"detector.onnx"})}
    assert len(subject.sizes) == len(placement.sizes) == 6
    assert list(summary.seconds) == ["cheap_pass", "subject", "placement", "total"]
    # The mask is no reading: nothing of it is stored.
    assert result_for(catalogue, roll.id, "unreadable").signals == ()


def test_a_pass_that_reads_a_result_no_earlier_pass_gives_refuses_the_run_before_any_image_opens(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, opens: ImageOpens
) -> None:
    roll = make_roll(ROLL, burst_of_five())
    opener = FakeOpener()
    place(settings.models_dir, MASK, DETECTOR)
    subject = FakeSignalPass("subject", (MASK,), opener=opener, gives=("mask",))
    placement = FakeSignalPass(
        "placement", (DETECTOR,), opener=opener, readings=(Weight("covered"),), reads=("mask",)
    )
    itself = FakeSignalPass("loop", (DETECTOR,), opener=opener, reads=("mask",), gives=("mask",))

    for passes, reader in (
        ((placement,), "placement"),  # no pass gives it
        ((placement, subject), "placement"),  # the pass that gives it runs after
        ((itself,), "loop"),  # only the pass itself gives it
    ):
        with pytest.raises(ValueError) as caught:
            analyse_roll(
                settings,
                catalogue,
                ROLL,
                model_signals=passes,
                look_alikes=None,
                open_model=opener,
            )
        assert repr(reader) in str(caught.value)
        assert "'mask'" in str(caught.value)
        assert "no pass before it" in str(caught.value)

    # Refused before anything was opened, read or written.
    assert len(opens) == 0
    assert opener.events == []
    assert tree(settings.previews) == {}
    assert not settings.weights_file.exists()
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert [event.action for event in catalogue.events(roll_id=roll.id)] == ["roll_created"]


def test_two_passes_may_not_hand_on_results_of_one_name(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, opens: ImageOpens
) -> None:
    make_roll(ROLL, burst_of_five())
    opener = FakeOpener()
    place(settings.models_dir, MASK, DETECTOR)
    subject = FakeSignalPass("subject", (MASK,), opener=opener, gives=("mask",))
    depth = FakeSignalPass("depth", (DETECTOR,), opener=opener, gives=("mask",))

    with pytest.raises(ValueError, match="'mask'") as caught:
        analyse_roll(
            settings,
            catalogue,
            ROLL,
            model_signals=(subject, depth),
            look_alikes=None,
            open_model=opener,
        )

    assert "'subject'" in str(caught.value) and "'depth'" in str(caught.value)
    assert len(opens) == 0
    assert opener.events == []


def test_a_signal_passes_readings_may_not_take_a_name_another_signal_or_pass_has(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, opens: ImageOpens
) -> None:
    make_roll(ROLL, burst_of_five())
    opener = FakeOpener()
    place(settings.models_dir, MASK, DETECTOR)
    faces = FakeModelSignal("faces", (DETECTOR,), opener=opener)

    def composition(*readings: str, name: str = "composition") -> FakeSignalPass:
        return FakeSignalPass(
            name, (MASK,), opener=opener, readings=tuple(Weight(reading) for reading in readings)
        )

    for passes, clash in (
        ((composition("exposure"),), "exposure"),  # a cheap signal's
        ((faces, composition("faces")), "faces"),  # another pass's reading
        ((composition("size"), composition("place")), "composition"),  # two passes of one name
        # a pass named like a reading that is not its own
        ((composition("size", name="both"), composition("both")), "both"),
        ((composition("size", "size"),), "size"),  # twice in one pass
        ((composition("size", name="total"),), "total"),  # one the seconds use
    ):
        with pytest.raises(ValueError, match=repr(clash)):
            analyse_roll(
                settings,
                catalogue,
                ROLL,
                model_signals=passes,
                look_alikes=None,
                open_model=opener,
            )

    assert len(opens) == 0
    assert opener.events == []
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED


# --- camera-agnostic and single-process ----------------------------------------------------

SOURCES = sorted(Path(image_roll.analysis.__file__).parent.glob("*.py"))

#: "canonical" is no camera: the face models' reference face is MediaPipe's canonical face.
#: Nor is "apple" after "banana": COCO's fruit, a class D-FINE-S finds (``detection.COCO_NAMES``).
CAMERA_NAMES = re.compile(
    r'fuji|x100|x-trans|iphone|(?<!"banana", ")apple|canon(?!ical)|nikon|sony|leica|olympus|'
    r"panasonic|pentax|ricoh|sigma|hasselblad|samsung|gopro|\bdji\b",
    re.IGNORECASE,
)
#: A file extension written as a string literal, which is how a list of them would appear.
EXTENSION_LITERALS = re.compile(
    r"""["']\.?(raf|dng|cr2|cr3|nef|arw|orf|rw2|pef|jpg|jpeg|heic|heif|hif|png|tif|tiff|mov|mp4)["']"""
)


def test_the_analysis_code_names_no_camera_and_keeps_no_extension_list() -> None:
    assert len(SOURCES) >= 6
    for path in SOURCES:
        text = path.read_text(encoding="utf-8")
        assert CAMERA_NAMES.search(text) is None, f"{path.name} names a camera"
        assert EXTENSION_LITERALS.search(text) is None, f"{path.name} lists a file extension"
        assert ".suffix" not in text, f"{path.name} looks at a file's extension"


def test_the_camera_check_would_catch_a_camera_name_and_an_extension_list() -> None:
    assert CAMERA_NAMES.search('if shot.model == "X100VI":') is not None
    assert CAMERA_NAMES.search("FUJIFILM") is not None
    assert CAMERA_NAMES.search("Canon EOS R5") is not None
    assert CAMERA_NAMES.search("the canonical face") is None
    assert CAMERA_NAMES.search('"banana", "apple", "sandwich"') is None
    assert CAMERA_NAMES.search('if make == "Apple":') is not None
    assert EXTENSION_LITERALS.search('RAW = ("raf", "dng")') is not None
    assert EXTENSION_LITERALS.search('if name.endswith(".jpg"):') is not None
    assert EXTENSION_LITERALS.search('image.save(path, "JPEG")') is None


def test_analysis_runs_in_one_process() -> None:
    for path in SOURCES:
        text = path.read_text(encoding="utf-8")
        for banned in ("multiprocessing", "concurrent.futures", "os.fork", "subprocess"):
            assert banned not in text, f"{path.name} uses {banned}"


def test_an_analysis_that_waits_for_the_apps_photo_shows_that_it_is_alive(
    settings: Settings, catalogue: Catalogue
) -> None:
    """Else the app calls it stalled while it waits, and the queue as waiting for nothing."""

    class Signs(Progress):
        def __init__(self) -> None:
            self.seen = threading.Event()

        def tick(self) -> None:
            self.seen.set()

    signs = Signs()

    def analyse() -> None:
        # Refused once it has its turn: no such roll. Only the wait matters here.
        with Catalogue.open(settings.catalogue_db) as own, suppress(UnknownRollError):
            analyse_roll(settings, own, "2026-12-01_none_01", progress=signs)

    with queue_turn(settings) as turn:
        assert turn is not None
        analysis = threading.Thread(target=analyse, daemon=True)
        analysis.start()
        assert signs.seen.wait(30)
    analysis.join(30)
    assert not analysis.is_alive()
