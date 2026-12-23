"""``originals.locate_original``: where an original is now, by its row and checked on the disk."""

from __future__ import annotations

import errno
import os
from dataclasses import replace
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from image_roll.catalogue.models import FileKind, FileRecord, Stage
from image_roll.catalogue.store import Catalogue, CataloguedCopy
from image_roll.config import Settings
from image_roll.ingest.run import _places
from image_roll.originals import Original, Place, locate_original
from image_roll.upload.close import close_roll
from tests.ingest.support import delete_set_aside, finish_roll
from tests.promote.rolls import ROLL, VIDEO, build_roll, snapshot

REL_PATH = PurePosixPath("DCIM/100TEST/IMG_0001.RAF")
LIBRARY_PATH = PurePosixPath("2026/12/01/IMG_0001.RAF")


def a_file(stage: Stage) -> FileRecord:
    return FileRecord(
        id=1,
        roll_id=1,
        shot_id=1,
        rel_path=REL_PATH,
        size=8,
        sha256="a" * 64,
        kind=FileKind.RAW,
        format="raf",
        stage=stage,
        library_path=LIBRARY_PATH if stage is Stage.ARCHIVED else None,
    )


def places(settings: Settings) -> dict[str, Path]:
    return {
        "inbox": settings.inbox / ROLL / REL_PATH,
        "incoming": settings.incoming / ROLL / REL_PATH,
        "library": settings.library / LIBRARY_PATH,
        "aside": settings.rejected / ROLL / REL_PATH,
    }


def put(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"original")
    return path


def locate(settings: Settings, stage: Stage) -> Original:
    return locate_original(settings, ROLL, a_file(stage))


#: For each stage, every place the file can stand at, the likeliest first. ``incoming`` is a
#: roll an ingest catalogued and had not renamed yet, and ``aside`` for a rejected file a close
#: that stopped before the catalogue's own change.
WHERE: dict[Stage, tuple[tuple[str, Place], ...]] = {
    Stage.INBOX: (("inbox", Place.INBOX), ("incoming", Place.INBOX)),
    Stage.PROMOTED: (("inbox", Place.INBOX), ("incoming", Place.INBOX)),
    Stage.UPLOADED: (("inbox", Place.INBOX), ("incoming", Place.INBOX)),
    Stage.ARCHIVED: (
        ("library", Place.LIBRARY),
        ("inbox", Place.INBOX),
        ("incoming", Place.INBOX),
    ),
    Stage.REJECTED: (
        ("inbox", Place.INBOX),
        ("incoming", Place.INBOX),
        ("aside", Place.SET_ASIDE),
    ),
    Stage.SET_ASIDE: (("aside", Place.SET_ASIDE),),
    Stage.DELETED: (),
}


def test_every_stage_is_covered() -> None:
    assert set(WHERE) == set(Stage)


@pytest.mark.parametrize("stage", list(Stage))
def test_each_stage_is_looked_for_where_it_can_be_the_likeliest_first(
    settings: Settings, stage: Stage
) -> None:
    paths = {name: put(path) for name, path in places(settings).items()}

    # Everything is there: the first place wins. Then each goes, and the next one answers.
    for name, place in WHERE[stage]:
        assert locate(settings, stage) == Original(place, paths[name])
        paths[name].unlink()

    # A copy at a place the stage does not name is never taken for the original.
    assert locate(settings, stage) == Original(Place.GONE, None)


@pytest.mark.parametrize("stage", list(Stage))
def test_ingest_looks_for_a_catalogued_file_at_the_same_places(
    settings: Settings, stage: Stage
) -> None:
    # Ingest has its own list (``_places``), by a row of another type. The two must agree.
    record = a_file(stage)
    copy = CataloguedCopy(
        sha256=record.sha256,
        roll=ROLL,
        rel_path=record.rel_path,
        size=record.size,
        kind=record.kind,
        stage=stage,
        library_path=record.library_path,
    )

    listed = list(dict.fromkeys(_places(settings, copy)))

    assert listed == [places(settings)[name] for name, _ in WHERE[stage]]


@pytest.mark.parametrize("stage", [stage for stage in Stage if WHERE[stage]])
def test_a_link_or_a_folder_in_its_place_is_not_the_original(
    settings: Settings, stage: Stage
) -> None:
    path = places(settings)[WHERE[stage][0][0]]
    path.parent.mkdir(parents=True)
    path.symlink_to(put(settings.photos_root / "elsewhere"))
    assert locate(settings, stage).place is Place.GONE

    path.unlink()
    path.mkdir()
    assert locate(settings, stage).place is Place.GONE


def test_a_disk_that_does_not_answer_is_an_error_and_never_gone(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stale(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        raise OSError(errno.ESTALE, os.strerror(errno.ESTALE), str(path))

    monkeypatch.setattr(os, "lstat", stale)

    with pytest.raises(OSError) as caught:
        locate(settings, Stage.INBOX)
    assert caught.value.errno == errno.ESTALE


def test_an_archived_file_with_no_library_path_is_looked_for_in_the_inbox(
    settings: Settings,
) -> None:
    path = put(places(settings)["inbox"])
    record = replace(a_file(Stage.ARCHIVED), library_path=None)

    assert locate_original(settings, ROLL, record) == Original(Place.INBOX, path)


def test_every_file_of_a_roll_is_found_with_its_own_bytes_at_each_step(settings: Settings) -> None:
    def found(catalogue: Catalogue) -> dict[Place, set[str]]:
        before = snapshot(settings.photos_root)
        where: dict[Place, set[str]] = {}
        for record in catalogue.list_files(roll_id=built.roll.id):
            original = locate_original(settings, ROLL, record)
            if original.path is not None:
                assert original.path.read_bytes() == built.contents[str(record.rel_path)]
            where.setdefault(original.place, set()).add(str(record.rel_path))
        assert snapshot(settings.photos_root) == before
        return where

    with Catalogue.open(settings.catalogue_db) as catalogue:
        built = build_roll(settings, catalogue)
        everything, set_aside = set(built.contents), built.paths_of(VIDEO)
        kept = everything - set_aside
        assert found(catalogue) == {Place.INBOX: everything}

        finish_roll(settings, ROLL, not_kept=(VIDEO,), close=False)
        assert found(catalogue) == {Place.LIBRARY: kept, Place.INBOX: set_aside}

        close_roll(catalogue, settings, ROLL)
        assert found(catalogue) == {Place.LIBRARY: kept, Place.SET_ASIDE: set_aside}

        delete_set_aside(settings, ROLL)
        assert found(catalogue) == {Place.LIBRARY: kept, Place.GONE: set_aside}
