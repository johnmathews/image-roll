"""The demo roll: a synthetic card through the real ingest and the real analysis."""

from __future__ import annotations

from collections import Counter
from pathlib import Path, PurePosixPath

import numpy as np
import pytest
from PIL import Image

from image_roll.analysis.preview import ProxySize, proxy_path
from image_roll.analysis.scoring import REASON_BLURRY, REASON_DUPLICATE
from image_roll.analysis.signals import REASON_HIGHLIGHTS
from image_roll.catalogue.analysis_models import AnalysisGroup, GroupKind, ShotAnalysis, Suggestion
from image_roll.catalogue.models import (
    Decision,
    FileKind,
    FileRecord,
    RollState,
    ScannedFile,
    Shot,
    ShotDraft,
    ShotShape,
    Stage,
)
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.demo.build import (
    DEFAULT_SEED,
    DEMO_DECISIONS,
    DEMO_KEEPERS,
    DEMO_SHOTS,
    DEMO_SOURCE,
    DemoError,
    DemoMetadataReader,
    DemoResult,
    build_demo_roll,
    write_demo_card,
)
from image_roll.ingest.run import ingest
from image_roll.web.review import undoable
from tests.demo import support


class Loaded:
    """The demo roll as the catalogue holds it."""

    def __init__(self, settings: Settings) -> None:
        with Catalogue.open(settings.catalogue_db) as catalogue:
            (self.roll,) = catalogue.list_rolls()
            self.shots: list[Shot] = catalogue.list_shots(self.roll.id)
            self.files: list[FileRecord] = catalogue.list_files(roll_id=self.roll.id)
            self.groups: list[AnalysisGroup] = catalogue.list_analysis_groups(self.roll.id)
        self.by_name = {PurePosixPath(shot.key).name: shot for shot in self.shots}
        self.analysis: dict[int, ShotAnalysis] = {
            result.shot_id: result for group in self.groups for result in group.shots
        }

    def files_of(self, shot: Shot) -> list[FileRecord]:
        return [record for record in self.files if record.shot_id == shot.id]

    def group_of(self, shot: Shot) -> AnalysisGroup:
        return next(g for g in self.groups if any(s.shot_id == shot.id for s in g.shots))


@pytest.fixture(scope="module")
def loaded(demo: Settings) -> Loaded:
    return Loaded(demo)


def test_the_demo_roll_is_one_analysed_roll_of_forty_to_fifty_shots(loaded: Loaded) -> None:
    assert loaded.roll.source == DEMO_SOURCE
    assert loaded.roll.state is RollState.ANALYSED
    assert 40 <= len(loaded.shots) <= 50
    assert len(loaded.shots) == len(DEMO_SHOTS)
    kept = [shot for shot in loaded.shots if shot.decision is Decision.KEEP]
    assert len(kept) == len(DEMO_KEEPERS)
    assert all(shot.decision is Decision.UNDECIDED for shot in loaded.shots if shot not in kept)
    assert all(record.stage is Stage.INBOX for record in loaded.files)


def test_the_demo_roll_keeps_the_bridge_s_best_frame_with_three_stars_and_the_forest_with_none(
    loaded: Loaded,
) -> None:
    """A rated and an unrated keeper, set by the build and not by the reviewer (ADR-0022)."""
    bridge = next(shot for shot in DEMO_SHOTS if shot.scene == "bridge" and shot.best)
    (forest,) = [shot for shot in DEMO_SHOTS if shot.scene == "forest"]
    kept = {
        PurePosixPath(shot.key).name: shot.rating
        for shot in loaded.shots
        if shot.decision is Decision.KEEP
    }

    assert kept == {bridge.stem: 3, forest.stem: None}
    assert all(shot.rating is None for shot in loaded.shots if shot.decision is not Decision.KEEP)


def test_the_demo_s_own_decisions_are_no_action_an_undo_takes_back(demo: Settings) -> None:
    with Catalogue.open(demo.catalogue_db) as catalogue:
        (roll,) = catalogue.list_rolls()
        events = catalogue.events(roll_id=roll.id)
        assert undoable(catalogue, roll) == 0
    (decided,) = [event for event in events if event.action == DEMO_DECISIONS]
    assert decided.actor == DEMO_SOURCE
    changes = decided.detail["changes"]
    assert sorted(str(change["new_rating"]) for change in changes) == ["3", "None"]
    assert {(change["old"], change["new"]) for change in changes} == {("undecided", "keep")}
    assert not [event for event in events if event.action == "decision_action"]


def test_the_demo_roll_has_every_shot_shape(loaded: Loaded) -> None:
    shapes = Counter(shot.shape for shot in loaded.shots)

    assert set(shapes) == set(ShotShape)
    # Rendered alone comes as JPEG and as HEIC.
    rendered_alone = {
        record.format
        for shot in loaded.shots
        if shot.shape is ShotShape.RENDERED
        for record in loaded.files_of(shot)
        if record.kind is FileKind.RENDERED
    }
    assert {"jpeg", "heic"} <= rendered_alone


def test_the_live_photo_is_a_still_and_a_video_with_one_content_identifier(loaded: Loaded) -> None:
    (live,) = [shot for shot in loaded.shots if shot.shape is ShotShape.LIVE_PHOTO]
    records = loaded.files_of(live)

    assert sorted(record.kind for record in records) == [FileKind.RENDERED, FileKind.VIDEO]
    identifiers = {record.metadata.content_identifier for record in records}
    assert len(identifiers) == 1
    assert identifiers != {None}


def test_one_shot_carries_a_sidecar_and_one_file_is_of_an_unknown_type(loaded: Loaded) -> None:
    with_sidecar = [
        shot
        for shot in loaded.shots
        if any(record.kind is FileKind.SIDECAR for record in loaded.files_of(shot))
    ]
    assert len(with_sidecar) == 1
    assert with_sidecar[0].shape is ShotShape.RAW_RENDERED

    (other,) = [shot for shot in loaded.shots if shot.shape is ShotShape.OTHER]
    assert [record.kind for record in loaded.files_of(other)] == [FileKind.OTHER]


def test_the_first_video_has_a_poster_and_the_stand_in_says_why_it_has_none(
    demo: Settings, loaded: Loaded
) -> None:
    videos = [shot for shot in loaded.shots if shot.shape is ShotShape.VIDEO]

    assert len(videos) == 2
    for video in videos:
        (record,) = loaded.files_of(video)
        assert record.metadata.duration_seconds is not None
        assert 1.0 <= record.metadata.duration_seconds < 1.5  # the sheet reads 0:01
        assert (record.metadata.width, record.metadata.height) == (1920, 1080)
        result = loaded.analysis[video.id]
        assert (result.score, result.rank, result.suggestion) == (None, None, Suggestion.NONE)
        assert result.signals == ()
        assert [s.shot_id for s in loaded.group_of(video).shots] == [video.id]
    clip, standin = videos
    (clip_file,) = loaded.files_of(clip)
    assert loaded.analysis[clip.id].source_file_id == clip_file.id
    with Catalogue.open(demo.catalogue_db) as catalogue:
        path = proxy_path(demo, catalogue, clip.id, ProxySize.PREVIEW)
    assert path is not None
    with Image.open(path) as poster:
        assert poster.size == (1920, 1080)
        # A drawn scene, not a flat frame.
        grey = np.asarray(poster.convert("L"), dtype=np.int16)
        assert int(grey.max()) - int(grey.min()) > 100
    reason = loaded.analysis[standin.id].no_preview_reason
    assert reason is not None
    assert reason.startswith(f"{PurePosixPath(standin.key).name}.MOV could not be read: ")


def test_the_roll_has_bursts_singles_and_a_similar_pair_far_apart_in_time(loaded: Loaded) -> None:
    kinds = Counter(group.kind for group in loaded.groups)
    assert kinds[GroupKind.BURST] >= 4
    assert kinds[GroupKind.SINGLE] >= 2
    assert kinds[GroupKind.SIMILAR] >= 1

    # The pair the card plans: same scene, minutes apart, joined by their look alone.
    twins = [shot for shot in DEMO_SHOTS if shot.twin_of is not None]
    assert twins
    for twin in twins:
        first = loaded.by_name[str(twin.twin_of)]
        second = loaded.by_name[twin.stem]
        assert first.capture_time is not None
        assert second.capture_time is not None
        assert (second.capture_time - first.capture_time).total_seconds() > 600
        group = loaded.group_of(first)
        assert group.kind is GroupKind.SIMILAR
        assert second.id in {result.shot_id for result in group.shots}


def test_different_scenes_never_share_a_group(loaded: Loaded) -> None:
    scene_of = {loaded.by_name[shot.stem].id: shot.scene for shot in DEMO_SHOTS}

    for group in loaded.groups:
        scenes = {scene_of[result.shot_id] for result in group.shots}
        assert len(scenes) == 1, f"group {group.position} mixes the scenes {sorted(scenes)}"


def test_each_burst_has_its_sharp_frame_ranked_first_and_picked(loaded: Loaded) -> None:
    bursts: dict[str, list[str]] = {}
    for shot in DEMO_SHOTS:
        if shot.burst is not None:
            bursts.setdefault(shot.burst, []).append(shot.stem)
    assert len(bursts) >= 4

    for burst, stems in bursts.items():
        planned = {shot.stem: shot for shot in DEMO_SHOTS if shot.burst == burst}
        (sharp,) = [stem for stem in stems if planned[stem].best]
        result = loaded.analysis[loaded.by_name[sharp].id]
        assert result.rank == 1, f"burst {burst}: {sharp} has rank {result.rank}"
        assert result.suggestion is Suggestion.PICK
        # The blurred frames score lower, each by its own amount.
        scores = [
            loaded.analysis[loaded.by_name[stem].id].score
            for stem in stems
            if planned[stem].blur > 0
        ]
        assert scores
        assert all(score is not None and result.score is not None for score in scores)
        assert max(s for s in scores if s is not None) < (result.score or 0)
        assert len(set(scores)) == len(scores)


def test_the_roll_shows_every_state_the_contact_sheet_draws(loaded: Loaded) -> None:
    results = list(loaded.analysis.values())

    assert any(
        result.suggestion is Suggestion.REJECT and result.suggestion_reason == REASON_BLURRY
        for result in results
    )
    assert any(
        result.suggestion is Suggestion.REJECT and result.suggestion_reason == REASON_DUPLICATE
        for result in results
    )
    assert any(REASON_HIGHLIGHTS in result.reasons for result in results)
    # A RAW alone has no preview, and says why.
    raw_alone = [shot for shot in loaded.shots if shot.shape is ShotShape.RAW]
    assert raw_alone
    for shot in raw_alone:
        result = loaded.analysis[shot.id]
        assert not result.has_preview
        assert result.no_preview_reason
        assert result.score is None


def test_the_over_exposed_frame_is_the_one_with_clipped_highlights(loaded: Loaded) -> None:
    planned = [shot.stem for shot in DEMO_SHOTS if shot.gain > 1]
    assert planned

    flagged = {
        PurePosixPath(shot.key).name
        for shot in loaded.shots
        if shot.id in loaded.analysis and REASON_HIGHLIGHTS in loaded.analysis[shot.id].reasons
    }
    assert flagged == set(planned)


def test_the_portrait_frame_has_an_upright_proxy(demo: Settings, loaded: Loaded) -> None:
    planned = [shot.stem for shot in DEMO_SHOTS if shot.portrait]
    assert planned

    with Catalogue.open(demo.catalogue_db) as catalogue:
        for stem in planned:
            path = proxy_path(demo, catalogue, loaded.by_name[stem].id, ProxySize.THUMBNAIL)
            assert path is not None
            with Image.open(path) as image:
                assert image.height > image.width


def test_every_shot_with_a_picture_has_both_proxies(demo: Settings, loaded: Loaded) -> None:
    clip = next(shot for shot in loaded.shots if shot.shape is ShotShape.VIDEO)
    with Catalogue.open(demo.catalogue_db) as catalogue:
        for shot in loaded.shots:
            has_picture = shot.id == clip.id or shot.shape in (
                ShotShape.RAW_RENDERED,
                ShotShape.RENDERED,
                ShotShape.LIVE_PHOTO,
            )
            for size in ProxySize:
                assert (proxy_path(demo, catalogue, shot.id, size) is not None) == has_picture


def test_the_demo_needs_no_exiftool(demo: Settings) -> None:
    """The session's roll was built with settings that name an exiftool that does not exist."""
    assert demo.exiftool == support.NO_EXIFTOOL
    assert not Path(demo.exiftool).exists()


def test_the_same_seed_draws_the_same_card_and_another_seed_draws_other_bytes(
    tmp_path: Path,
) -> None:
    first = write_demo_card(tmp_path / "first", DEFAULT_SEED)
    again = write_demo_card(tmp_path / "again", DEFAULT_SEED)
    other = write_demo_card(tmp_path / "other", DEFAULT_SEED + 1)

    first_tree = support.tree(tmp_path / "first")
    assert first_tree == support.tree(tmp_path / "again")
    other_tree = support.tree(tmp_path / "other")
    assert set(first_tree) == set(other_tree)
    first_sums = {checksum for checksum, _ in first_tree.values()}
    other_sums = {checksum for checksum, _ in other_tree.values()}
    assert first_sums.isdisjoint(other_sums)
    # Every file is its own content, so ingest sets none aside as a duplicate.
    assert len(first_sums) == len(first_tree)
    assert first.files == again.files == other.files


def test_the_reader_supplies_metadata_for_every_file_of_the_card(tmp_path: Path) -> None:
    card = write_demo_card(tmp_path / "card", DEFAULT_SEED)
    paths = [tmp_path / "elsewhere" / rel_path for rel_path in card.files]

    found = DemoMetadataReader(card).read([*paths, tmp_path / "not-on-the-card.jpg"])

    assert set(found) == {*paths, tmp_path / "not-on-the-card.jpg"}
    assert found[tmp_path / "not-on-the-card.jpg"].capture_time is None
    timed = [path for path in paths if found[path].capture_time is not None]
    assert len(timed) >= len(paths) - 2


def test_building_again_reports_the_roll_that_is_there_and_adds_nothing(
    demo: Settings, tmp_path: Path
) -> None:
    settings = support.copy_of(demo, tmp_path / "photos")
    name = support.demo_roll(settings).name
    before = support.tree(settings.photos_root)

    second = build_demo_roll(settings, seed=DEFAULT_SEED + 5)

    assert not second.created
    assert second.roll_name == name
    assert second.summary is None
    with Catalogue.open(settings.catalogue_db) as catalogue:
        assert [roll.name for roll in catalogue.list_rolls()] == [name]
    assert support.tree(settings.photos_root) == before


def real_roll(settings: Settings) -> None:
    """A roll from a camera, as far as the catalogue can tell."""
    settings.ensure_layout()
    scanned = ScannedFile(
        rel_path=PurePosixPath("DCIM/IMG_0001.JPG"),
        size=3,
        sha256="ab" * 32,
        kind=FileKind.RENDERED,
        format="jpeg",
    )
    with Catalogue.open(settings.catalogue_db) as catalogue:
        catalogue.create_roll(
            "2026-11-28_camera_01",
            "camera",
            [ShotDraft(key="DCIM/IMG_0001", shape=ShotShape.RENDERED, files=(scanned,))],
            actor="test",
        )


def test_a_dataset_that_holds_a_real_roll_is_refused(empty: Settings) -> None:
    real_roll(empty)

    with pytest.raises(DemoError) as caught:
        build_demo_roll(empty)

    assert "2026-11-28_camera_01" in caught.value.message
    assert str(empty.photos_root) in caught.value.message
    assert caught.value.hint is not None
    assert "--force" in caught.value.hint
    assert "IMAGE_ROLL_PHOTOS_ROOT" in caught.value.hint
    with Catalogue.open(empty.catalogue_db) as catalogue:
        assert [roll.name for roll in catalogue.list_rolls()] == ["2026-11-28_camera_01"]
    assert list(empty.inbox.iterdir()) == [empty.incoming]


def test_force_adds_the_demo_roll_beside_a_real_roll(empty: Settings) -> None:
    real_roll(empty)

    result = build_demo_roll(empty, force=True)

    assert result.created
    with Catalogue.open(empty.catalogue_db) as catalogue:
        sources = sorted(roll.source for roll in catalogue.list_rolls())
    assert sources == ["camera", DEMO_SOURCE]
    # A second run needs no force: the demo roll is there, so nothing is added.
    assert not build_demo_roll(empty).created


def test_the_result_counts_the_shots_by_shape(demo_result: DemoResult) -> None:
    result = demo_result

    assert result.created
    assert result.shots == len(DEMO_SHOTS)
    assert set(result.shots_by_shape) == set(ShotShape)
    assert sum(result.shots_by_shape.values()) == result.shots
    assert result.summary is not None
    assert result.summary.groups > 0
    assert result.summary.videos == result.shots_by_shape[ShotShape.VIDEO]
    assert result.summary.videos_no_poster == 1


def test_the_roll_in_the_inbox_is_read_only_and_matches_the_card(
    demo: Settings, tmp_path: Path
) -> None:
    write_demo_card(tmp_path / "card", DEFAULT_SEED)

    in_roll = support.tree(demo.inbox / support.demo_roll(demo).name)

    on_card = support.tree(tmp_path / "card")
    assert {path: checksum for path, (checksum, _) in in_roll.items()} == {
        path: checksum for path, (checksum, _) in on_card.items()
    }
    assert all(mode & 0o222 == 0 for _, mode in in_roll.values())


def test_a_dataset_whose_folders_cannot_be_made_is_an_error_that_names_the_setting(
    tmp_path: Path,
) -> None:
    (tmp_path / "a-file").write_text("not a folder")

    with pytest.raises(DemoError) as caught:
        build_demo_roll(support.new_settings(tmp_path / "a-file" / "photos"))

    assert str(tmp_path / "a-file" / "photos") in caught.value.message
    assert caught.value.hint is not None
    assert "IMAGE_ROLL_PHOTOS_ROOT" in caught.value.hint


def test_a_card_the_catalogue_already_holds_under_another_source_is_an_error(
    empty: Settings, tmp_path: Path
) -> None:
    """Ingest finds nothing new, so there is no demo roll to analyse. The error offers a way on."""
    empty.ensure_layout()
    with Catalogue.open(empty.catalogue_db):
        pass
    card = write_demo_card(tmp_path / "card", 3)
    ingest(card.root, empty, source_name="camera", reader=DemoMetadataReader(card))

    with pytest.raises(DemoError) as caught:
        build_demo_roll(empty, seed=3, force=True)

    assert "seed 3" in caught.value.message
    assert caught.value.hint is not None
    assert "--seed 4" in caught.value.hint
    with Catalogue.open(empty.catalogue_db) as catalogue:
        assert [roll.source for roll in catalogue.list_rolls()] == ["camera"]
