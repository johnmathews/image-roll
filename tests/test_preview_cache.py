"""``preview_cache``: the one naming rule of the preview cache, and what a clean-up may reach.

The clean-up deletes files, so most of this is about what it must never touch: another
roll, another file, and anything outside ``10_cull/previews`` whatever links stand there.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

import pytest

from image_roll.config import Settings
from image_roll.preview_cache import (
    Dropped,
    Left,
    cache_file,
    drop_files,
    drop_roll,
    what_was_left,
)
from image_roll.render.queue import Queue
from tests.promote.rolls import snapshot

ROLL = "2026-12-01_test_01"
OTHER_ROLL = "2026-12-02_test_01"
GONE = "a" * 64
KEPT = "b" * 64

#: How a cache may name the file it made from ``GONE``, under the roll's folder of any area.
NAMES = (
    f"{GONE}.preview.jpg",
    f"{GONE}.overlay.npz",
    f"{GONE}.9f8e7d.tif",
    f"{GONE}-9f8e7d.tif",
    f"{GONE}_9f8e7d.tif",
    GONE,
    f".{GONE}.9f8e7d.tif.4711.tmp",  # what a killed writer leaves
    f"9f8e7d/{GONE}.tif",
    f"darktable-5.8.0/9f8e7d/{GONE}.tif",
    f"{GONE}/9f8e7d.tif",
    f"{GONE}/deeper/9f8e7d.tif",
)


def put(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"derived")
    return path


@pytest.fixture
def outside(settings: Settings) -> dict[str, Path]:
    """Originals named as cache files are, everywhere but in the cache."""
    return {
        "inbox": put(settings.inbox / ROLL / f"{GONE}.jpg"),
        "library": put(settings.library / ROLL / f"{GONE}.jpg"),
        "beside": put(settings.cull / ROLL / f"{GONE}.jpg"),
        "top": put(settings.previews / f"{GONE}.jpg"),
    }


# --- the name ------------------------------------------------------------------------------


def test_a_cache_file_is_named_for_its_area_roll_and_checksum(settings: Settings) -> None:
    path = cache_file(settings, "renders-v1", ROLL, GONE, "9f8e7d.tif")

    assert path == settings.previews / "renders-v1" / ROLL / f"{GONE}.9f8e7d.tif"
    put(path)
    assert drop_files(settings, ROLL, [GONE]).removed == 1


@pytest.mark.parametrize("bad", ["", ".", "..", "a/b", "../x", "/etc", "nul\0"])
def test_a_name_that_leaves_its_folder_is_refused(settings: Settings, bad: str) -> None:
    with pytest.raises(ValueError, match="folder name"):
        cache_file(settings, bad, ROLL, GONE, "jpg")
    with pytest.raises(ValueError, match="folder name"):
        cache_file(settings, "v1", bad, GONE, "jpg")
    # A clean-up removes nothing and says why: it never raises.
    for dropped in (drop_roll(settings, bad), drop_files(settings, bad, [GONE])):
        assert dropped.removed == 0
        assert "folder name" in dropped.left[0].reason
    if bad not in ("", ".", ".."):
        with pytest.raises(ValueError, match="suffix"):
            cache_file(settings, "v1", ROLL, GONE, bad)


@pytest.mark.parametrize("bad", ["", "a", "A" * 64, "a" * 63 + "*", "../" + "a" * 61])
def test_a_key_that_is_no_checksum_is_refused(
    settings: Settings, outside: dict[str, Path], bad: str
) -> None:
    kept = put(settings.previews / "v1" / ROLL / f"{KEPT}.preview.jpg")

    with pytest.raises(ValueError, match="sha256"):
        cache_file(settings, "v1", ROLL, bad, "jpg")
    dropped = drop_files(settings, ROLL, [GONE, bad])
    assert dropped.removed == 0
    assert "sha256" in dropped.left[0].reason

    assert kept.exists()


# --- what goes -----------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("area", ["v1", "renders-v1"])
def test_every_name_a_cache_can_give_a_file_goes_with_it(
    settings: Settings, area: str, name: str
) -> None:
    folder = settings.previews / area / ROLL
    gone = put(folder / name)
    kept = put(folder / name.replace(GONE, KEPT))
    other = put(settings.previews / area / OTHER_ROLL / name)

    dropped = drop_files(settings, ROLL, [GONE])

    assert (dropped.removed, dropped.left) == (1, ())
    assert not gone.exists()
    assert kept.exists() and other.exists()


def test_a_longer_name_is_another_file(settings: Settings) -> None:
    folder = settings.previews / "v1" / ROLL
    others = [put(folder / f"{GONE}{more}.jpg") for more in ("0", "f", "z")]
    others.append(put(folder / f"x{GONE}.jpg"))

    assert drop_files(settings, ROLL, [GONE]).removed == 0
    assert all(path.exists() for path in others)


def test_folders_left_empty_go_and_the_cache_itself_stays(settings: Settings) -> None:
    put(settings.previews / "v1" / ROLL / "9f8e7d" / f"{GONE}.tif")

    drop_files(settings, ROLL, [GONE])

    assert not (settings.previews / "v1" / ROLL).exists()
    assert (settings.previews / "v1").is_dir()


def test_a_whole_rolls_cache_goes_and_no_other_rolls(settings: Settings) -> None:
    # The bare checksum is a folder here, so it is no file's name too.
    names = [name for name in NAMES if name != GONE] + ["anything.else", "deep/er/still"]
    for name in names:
        put(settings.previews / "v1" / ROLL / name)
        put(settings.previews / "renders-v1" / OTHER_ROLL / name)
    other = snapshot(settings.previews / "renders-v1" / OTHER_ROLL)

    dropped = drop_roll(settings, ROLL)

    assert (dropped.removed, dropped.left) == (len(names), ())
    assert not (settings.previews / "v1" / ROLL).exists()
    assert snapshot(settings.previews / "renders-v1" / OTHER_ROLL) == other


def test_no_cache_at_all_is_nothing_to_drop(settings: Settings) -> None:
    assert drop_roll(settings, ROLL).removed == 0
    settings.previews.rmdir()
    assert drop_roll(settings, ROLL).removed == 0
    assert drop_files(settings, ROLL, [GONE]).removed == 0


# --- what must never go --------------------------------------------------------------------


def both(settings: Settings, *left: Path) -> list[int]:
    """What the two clean-ups removed. Each must name exactly the links ``left``, and no more."""
    dropped = [drop_files(settings, ROLL, [GONE]), drop_roll(settings, ROLL)]
    for each in dropped:
        assert each.left == tuple(Left(path, "it is a link") for path in left)
    return [each.removed for each in dropped]


def test_nothing_outside_the_roll_s_cache_folders_is_touched(
    settings: Settings, outside: dict[str, Path]
) -> None:
    before = {name: path.read_bytes() for name, path in outside.items()}

    assert both(settings) == [0, 0]

    assert {name: path.read_bytes() for name, path in outside.items()} == before


@pytest.mark.parametrize("where", ["area", "roll", "subfolder", "checksum"])
def test_a_link_to_a_folder_outside_is_never_followed(
    settings: Settings, outside: dict[str, Path], where: str
) -> None:
    target = {"area": settings.inbox}.get(where, settings.inbox / ROLL)
    link = {
        "area": settings.previews / "v1",
        "roll": settings.previews / "v1" / ROLL,
        "subfolder": settings.previews / "v1" / ROLL / "9f8e7d",
        "checksum": settings.previews / "v1" / ROLL / GONE,
    }[where]
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target)
    before = snapshot(settings.inbox)

    assert both(settings, link) == [0, 0]

    assert snapshot(settings.inbox) == before
    assert link.is_symlink()


def test_a_cache_that_is_itself_a_link_is_left_alone(
    settings: Settings, outside: dict[str, Path]
) -> None:
    outside["top"].unlink()
    settings.previews.rmdir()
    elsewhere = settings.photos_root / "elsewhere"
    original = put(elsewhere / "v1" / ROLL / f"{GONE}.jpg")
    settings.previews.symlink_to(elsewhere)

    assert both(settings, settings.previews) == [0, 0]

    assert original.exists()


def test_a_link_to_a_file_is_left_and_so_is_its_target(
    settings: Settings, outside: dict[str, Path]
) -> None:
    link = settings.previews / "v1" / ROLL / f"{GONE}.preview.jpg"
    link.parent.mkdir(parents=True)
    link.symlink_to(outside["inbox"])

    assert both(settings, link) == [0, 0]

    assert link.is_symlink()
    assert outside["inbox"].read_bytes() == b"derived"


def test_a_folder_swapped_for_a_link_on_the_way_in_is_not_followed(
    settings: Settings, outside: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = settings.previews / "v1" / ROLL
    folder.mkdir(parents=True)
    before = snapshot(settings.inbox)
    real = os.open

    def swap(path: str, flags: int, *args: int, dir_fd: int | None = None) -> int:
        if path == ROLL:
            folder.rmdir()
            folder.symlink_to(settings.inbox / ROLL)
        return real(path, flags, *args, dir_fd=dir_fd)

    monkeypatch.setattr(os, "open", swap)
    dropped = drop_roll(settings, ROLL)

    assert folder.is_symlink()
    assert dropped.removed == 0
    assert snapshot(settings.inbox) == before


# --- failures ------------------------------------------------------------------------------


def test_a_file_that_cannot_be_removed_is_reported_and_the_rest_still_goes(
    settings: Settings,
) -> None:
    stuck = put(settings.previews / "a" / ROLL / f"{GONE}.jpg")
    free = put(settings.previews / "b" / ROLL / f"{GONE}.jpg")
    stuck.parent.chmod(0o500)
    try:
        dropped = drop_files(settings, ROLL, [GONE])
    finally:
        stuck.parent.chmod(0o700)

    assert dropped == Dropped(1, (Left(stuck, "Permission denied"),))
    assert stuck.exists() and not free.exists()


def test_every_folder_that_cannot_be_read_is_named_and_the_rest_still_goes(
    settings: Settings,
) -> None:
    area, inner = settings.previews / "lost+found", settings.previews / "v1" / ROLL / "renders"
    free = put(settings.previews / "v1" / ROLL / f"{GONE}.jpg")
    for folder in (area, inner):
        folder.mkdir(parents=True)
        folder.chmod(0)
    try:
        dropped = drop_files(settings, ROLL, [GONE])
        settings.previews.chmod(0)
        whole = drop_roll(settings, ROLL)
    finally:
        for folder in (settings.previews, area, inner):
            folder.chmod(0o700)

    assert dropped == Dropped(
        1, (Left(area, "Permission denied"), Left(inner, "Permission denied"))
    )
    assert whole == Dropped(0, (Left(settings.previews, "Permission denied"),))
    assert not free.exists()


def test_what_was_left_is_said_in_one_sentence_that_names_five(settings: Settings) -> None:
    left = tuple(Left(Path(f"/cache/{number}"), "it is a link") for number in range(7))

    assert what_was_left(Dropped(3), ROLL) is None
    said = what_was_left(Dropped(3, left), ROLL)

    assert said is not None and ROLL in said
    assert "/cache/4 (it is a link) and 2 more" in said and "/cache/5" not in said


# --- the render queue ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "drop", [drop_roll, lambda settings, roll: drop_files(settings, roll, {GONE})]
)
def test_what_was_asked_of_the_render_queue_goes_with_the_roll(
    settings: Settings, drop: Callable[[Settings, str], Dropped]
) -> None:
    """The close's clean-up too: a roll past review has no photo that waits to be edited."""
    for roll in (ROLL, OTHER_ROLL):
        Queue(settings).ask(roll, KEPT)
    assert drop(settings, ROLL).left == ()
    assert [path.name for path in settings.render_queue.glob("*.request")] == [
        f"{KEPT}.{OTHER_ROLL}.request"
    ]


def test_a_request_that_cannot_go_is_named_and_the_cache_still_goes(settings: Settings) -> None:
    stuck = settings.render_queue / f"{GONE}.{ROLL}.request"
    stuck.mkdir(parents=True)
    path = put(cache_file(settings, "v1", ROLL, GONE, "screen.jpg"))
    dropped = drop_roll(settings, ROLL)
    assert [left.path for left in dropped.left] == [stuck]
    assert dropped.removed == 1 and not path.exists()


def test_a_request_that_cannot_go_is_named_beside_a_cache_that_is_a_link(
    settings: Settings, tmp_path: Path
) -> None:
    stuck = settings.render_queue / f"{GONE}.{ROLL}.request"
    stuck.mkdir(parents=True)
    settings.previews.rmdir()
    settings.previews.symlink_to(tmp_path)
    assert [left.path for left in drop_roll(settings, ROLL).left] == [stuck, settings.previews]
