"""``image-roll demo-upload``: the demo roll past review, with files not in Immich."""

from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath

import pytest

from image_roll.catalogue.models import Decision, RollState, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.demo import cli as demo_cli
from image_roll.demo import stand_in
from image_roll.demo.build import DEMO_SHOTS
from image_roll.demo.upload import (
    LEFT_OUT,
    DemoUploadError,
    kept_stems,
    upload_demo_roll,
)
from image_roll.upload.immich_check import ImmichCheckError, check_in_immich
from image_roll.upload.immich_go import scan_log
from tests.demo import support

UNKNOWN = "discovered unknown file: useless file"
UNSUPPORTED = "discovered unsupported file: unsupported file type"


def run(argv: list[str], settings: Settings) -> int:
    parser = argparse.ArgumentParser(prog="image-roll")
    demo_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    code: int = args.handler(args, settings)
    return code


@pytest.fixture
def copy(demo: Settings, tmp_path: Path) -> Settings:
    return support.copy_of(demo, tmp_path / "photos")


def not_in_immich(settings: Settings) -> dict[str, tuple[str | None, PurePosixPath | None]]:
    """Each file recorded as not in Immich: its path in the roll, the reason, the library path."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return {
            str(record.rel_path): (record.not_in_immich, record.library_path)
            for record in catalogue.list_files()
            if record.not_in_immich is not None
        }


def test_the_choices_are_none_one_and_many() -> None:
    assert tuple(LEFT_OUT) == ("none", "one", "many")


def test_one_leaves_out_the_file_of_unknown_type_and_closes_the_roll(copy: Settings) -> None:
    result = upload_demo_roll(copy, "one")

    assert result.closed is True
    assert result.not_in_immich == ("DCIM/MISC/INDEX.BIN",)
    found = not_in_immich(copy)
    assert list(found) == ["DCIM/MISC/INDEX.BIN"]
    reason, library_path = found["DCIM/MISC/INDEX.BIN"]
    assert reason == UNKNOWN
    # The file is a kept file like the others: it went into the library.
    assert library_path is not None
    assert (copy.library / library_path).is_file()
    roll = support.demo_roll(copy)
    assert roll.state is RollState.CLOSED


def test_many_leaves_out_14_files_each_of_a_kept_shot_and_each_in_the_library(
    copy: Settings,
) -> None:
    result = upload_demo_roll(copy, "many")

    found = not_in_immich(copy)
    assert len(found) == 14
    assert len(result.not_in_immich) == 14
    for path, (reason, library_path) in found.items():
        suffix = PurePosixPath(path).suffix.lower()
        assert suffix not in (".jpg", ".heic"), path
        assert reason == (UNKNOWN if suffix in (".bin", ".xmp") else UNSUPPORTED), path
        assert library_path is not None
    with Catalogue.open(copy.catalogue_db) as catalogue:
        records = catalogue.list_files()
    archived = {str(record.rel_path) for record in records if record.stage is Stage.ARCHIVED}
    assert set(found) <= archived


def test_none_closes_the_roll_with_every_kept_file_in_immich(copy: Settings) -> None:
    result = upload_demo_roll(copy, "none")

    assert result.closed is True
    assert result.not_in_immich == ()
    assert not_in_immich(copy) == {}


def test_it_keeps_the_best_shot_of_each_burst_and_every_single(copy: Settings) -> None:
    upload_demo_roll(copy, "one")

    expected = {shot.stem for shot in DEMO_SHOTS if shot.burst is None or shot.best}
    assert kept_stems() == expected
    with Catalogue.open(copy.catalogue_db) as catalogue:
        roll = catalogue.list_rolls()[0]
        decisions = {shot.id: shot.decision for shot in catalogue.list_shots(roll.id)}
        records = catalogue.list_files()
    kept = {
        record.rel_path.stem for record in records if decisions[record.shot_id] is Decision.KEEP
    }
    stages = {record.stage for record in records}
    assert kept == expected
    # The shots that were not kept are set aside by the close.
    assert stages == {Stage.ARCHIVED, Stage.SET_ASIDE}


def test_a_dataset_with_no_demo_roll_is_refused(empty: Settings) -> None:
    empty.ensure_layout()
    Catalogue.open(empty.catalogue_db).close()

    with pytest.raises(DemoUploadError) as raised:
        upload_demo_roll(empty, "one")

    assert "holds no demo roll" in str(raised.value)
    assert raised.value.hint is not None
    assert "image-roll demo-roll" in raised.value.hint


def test_a_demo_roll_past_review_is_refused_and_left_alone(copy: Settings) -> None:
    upload_demo_roll(copy, "one")
    before = support.tree(copy.photos_root / "library")

    with pytest.raises(DemoUploadError) as raised:
        upload_demo_roll(copy, "many")

    assert "is already closed" in str(raised.value)
    assert raised.value.hint is not None
    assert support.tree(copy.photos_root / "library") == before
    assert list(not_in_immich(copy)) == ["DCIM/MISC/INDEX.BIN"]


def test_the_shell_s_immich_settings_never_reach_the_stand_in(copy: Settings) -> None:
    from dataclasses import replace

    real = replace(
        copy,
        immich_go="/nonexistent/immich-go",
        immich_server="https://photos.example.invalid",
        immich_api_key="a-real-key-0123456789",
    )

    result = upload_demo_roll(real, "one")

    assert result.closed is True
    assert result.log_path is not None
    assert "a-real-key-0123456789" not in result.log_path.read_text()


def test_the_command_prints_the_upload_summary_and_exits_0(
    copy: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(["demo-upload", "one"], copy) == 0

    out = capsys.readouterr().out
    assert "2026-12-11_demo_01" in out
    assert "INDEX.BIN" in out
    assert "contacts no server" in out


def test_the_command_refuses_an_unknown_choice(copy: Settings) -> None:
    with pytest.raises(SystemExit):
        run(["demo-upload", "some"], copy)


def test_the_stand_in_writes_a_log_that_upload_reads_as_left_out(tmp_path: Path) -> None:
    folder = tmp_path / "2026-12-11_demo_01"
    folder.mkdir()
    (tmp_path / stand_in.LEFT_OUT_FILE).write_text(
        json.dumps([["DCIM/MISC/INDEX.BIN", "discovered unknown file", "useless file"]])
    )
    log = tmp_path / "logs" / "upload.log"

    code = stand_in.main(
        ["upload", "from-folder", f"--log-file={log}", "--log-type=JSON", str(folder)],
        here=tmp_path,
    )

    assert code == 0
    scan = scan_log(log)
    assert scan.problem is None
    assert scan.error_count == 0
    assert [(each.file, each.reason) for each in scan.left_out] == [
        ("2026-12-11_demo_01:DCIM/MISC/INDEX.BIN", UNKNOWN)
    ]


def test_the_stand_in_without_a_log_file_writes_nothing_and_exits_0(tmp_path: Path) -> None:
    folder = tmp_path / "roll"
    folder.mkdir()

    assert stand_in.main(["upload", "from-folder", str(folder)], here=tmp_path) == 0
    assert sorted(path.name for path in tmp_path.iterdir()) == ["roll"]


def test_a_dataset_with_no_catalogue_is_refused_and_left_without_one(empty: Settings) -> None:
    with pytest.raises(DemoUploadError) as raised:
        upload_demo_roll(empty, "none")

    assert "holds no demo roll" in str(raised.value)
    assert not empty.catalogue_db.exists()


def test_an_unknown_choice_is_a_programming_error(copy: Settings) -> None:
    with pytest.raises(ValueError, match="left_out must be one of"):
        upload_demo_roll(copy, "some")
    assert support.demo_roll(copy).state is RollState.ANALYSED


def test_the_stand_in_immich_holds_every_file_it_is_asked_about(tmp_path: Path) -> None:
    photo = tmp_path / "IMG_0001.JPG"
    photo.write_bytes(b"a photo")

    with stand_in.immich("the-key") as server:
        assert server.startswith("http://127.0.0.1:")
        assert check_in_immich(server, "the-key", [("1", photo)]) == {}


def test_the_stand_in_immich_refuses_another_key_and_answers_nothing_else(
    tmp_path: Path,
) -> None:
    photo = tmp_path / "IMG_0001.JPG"
    photo.write_bytes(b"a photo")

    with stand_in.immich("the-key") as server:
        with pytest.raises(ImmichCheckError, match="HTTP 401"):
            check_in_immich(server, "another-key", [("1", photo)])
        request = urllib.request.Request(f"{server}/api/elsewhere", data=b"{}", method="POST")
        request.add_header("x-api-key", "the-key")
        with pytest.raises(urllib.error.HTTPError) as raised:
            urllib.request.urlopen(request, timeout=5)
        with raised.value as answer:
            assert answer.code == 404


def test_the_stand_in_immich_stops_with_its_block(tmp_path: Path) -> None:
    photo = tmp_path / "IMG_0001.JPG"
    photo.write_bytes(b"a photo")
    with stand_in.immich("the-key") as server:
        pass

    with pytest.raises(ImmichCheckError, match="could not be reached"):
        check_in_immich(server, "the-key", [("1", photo)])
