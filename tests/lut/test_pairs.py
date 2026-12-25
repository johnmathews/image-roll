"""The reduced pictures on the disk: read once, one at a time, and never taken for others."""

from __future__ import annotations

import os
import weakref
from pathlib import Path

import numpy as np
import pytest

from image_roll.lut import pairs as pairs_module
from image_roll.lut.errors import PairError, ScratchError
from image_roll.lut.fit import gather
from image_roll.lut.matching import UNTOUCHED, Photo, find_photos
from image_roll.lut.pair import FRAME, align, reduce_picture
from image_roll.lut.pairs import Pairs
from image_roll.lut.tiff import read_rgb16
from image_roll.render.recipe import RECIPE
from tests.lut.colours import film_look
from tests.lut.scenes import Pixels, Shoot, develop, scene

SEEN = develop(scene(40))
THEIRS = develop(scene(40), film_look, shift=(1.5, -1), bend=0.001)


class One:
    """One photo with one export, and a folder for what is kept of them."""

    def __init__(self, root: Path, render: Pixels = SEEN, export: Pixels = THEIRS) -> None:
        shoot = Shoot(root)
        shoot.add_raw("P1", render)
        self.export = shoot.add_export(UNTOUCHED, "P1", export)
        self.photo: Photo = find_photos(shoot.raws, shoot.renders, RECIPE.identity)[0]
        self.shoot, self.folder = shoot, root / "kept"
        self.folder.mkdir()
        self.pairs = Pairs(self.folder)


@pytest.fixture
def one(tmp_path: Path) -> One:
    return One(tmp_path)


@pytest.fixture
def read(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The names of the full pictures that were read. Two are never in memory at one time."""
    names: list[str] = []
    before: list[weakref.ref[Pixels]] = []

    def one_at_a_time(path: Path) -> Pixels:
        assert all(each() is None for each in before), "another full picture is still held"
        pixels = read_rgb16(path)
        before.append(weakref.ref(pixels))
        names.append(path.name)
        return pixels

    monkeypatch.setattr(pairs_module, "read_rgb16", one_at_a_time)
    return names


def test_each_full_picture_is_read_once(one: One, read: list[str]) -> None:
    render = one.photo.render.path.name
    one.pairs.evidence(one.photo, one.export)
    assert read == [render, "P1.tif"]

    later = Pairs(one.folder)
    later.laid(one.photo, one.export)
    later.render(one.photo)
    later.evidence(one.photo, one.export)

    assert read == [render, "P1.tif"], "all of it was on the disk"


def test_what_is_kept_is_what_the_pair_shows(one: One) -> None:
    first = reduce_picture(SEEN, clipping=True)
    second = reduce_picture(THEIRS, clipping=True)
    alignment = align(first, second, "P1")
    expected = gather(first, second, alignment, "P1")

    for _ in range(2):  # As it is made, and from the disk.
        found = one.pairs.evidence(one.photo, one.export)
        np.testing.assert_allclose(found.colours, expected.colours, atol=1e-4)
        np.testing.assert_allclose(found.wanted, expected.wanted, atol=1e-4)
        assert found.left_out_edges == pytest.approx(expected.left_out_edges, abs=1e-3)
    laid = one.pairs.laid(one.photo, one.export)
    brought, inside = alignment.bring(second.colours, first.colours.shape)
    np.testing.assert_allclose(laid.export / 65535, brought, atol=1e-5)
    np.testing.assert_array_equal(laid.inside, inside)
    np.testing.assert_allclose(one.pairs.render(one.photo) / 65535, first.colours, atol=1e-5)


def test_a_rule_learns_only_from_places_that_are_judged(tmp_path: Path) -> None:
    """The outer 1% is judged nowhere, and an export may lack a part of it."""
    render = SEEN.copy()
    edge = round(max(render.shape) * FRAME) - 2
    for border in (np.s_[:edge], np.s_[-edge:], np.s_[:, :edge], np.s_[:, -edge:]):
        render[border] = (0, 65535, 0)
    one = One(tmp_path, render)

    places = one.pairs.places(one.photo, one.export)

    assert len(places.render) == len(places.export) > 500
    assert not (places.render[:, 1] - places.render[:, 0] > 0.7).any(), "none of the painted edge"


def test_an_export_that_changed_is_read_again(one: One, read: list[str]) -> None:
    before = one.pairs.laid(one.photo, one.export).export
    one.shoot.add_export(
        UNTOUCHED, "P1", develop(scene(40), lambda c: np.asarray(c, dtype=np.float64) * 0.5)
    )
    os.utime(one.export, ns=(1, 1))

    after = one.pairs.laid(one.photo, one.export).export

    assert read.count("P1.tif") == 2
    assert after.mean() < 0.8 * before.mean()


def test_a_file_that_is_not_whole_is_made_again(one: One, read: list[str]) -> None:
    one.pairs.evidence(one.photo, one.export)
    for path in one.folder.iterdir():
        path.write_bytes(path.read_bytes()[:-5000])

    one.pairs.evidence(one.photo, one.export)

    assert len(read) == 4


def test_forgetting_takes_only_its_own_files(one: One) -> None:
    one.pairs.evidence(one.photo, one.export)
    mine = one.folder / "notes.txt"
    mine.write_text("mine")
    left = one.folder / f".export-{'a' * 64}.npz.123.tmp"
    left.write_text("half")

    one.pairs.forget()
    assert sorted(path.name.split("-")[0] for path in one.folder.iterdir()) == [
        "notes.txt",
        "render",
    ]
    one.pairs.forget(renders=True)
    assert list(one.folder.iterdir()) == [mine]


def test_a_full_disk_is_no_fault_of_a_photo(one: One, monkeypatch: pytest.MonkeyPatch) -> None:
    """Else every photo would be called unusable, and the run would end as if it were whole."""

    def full(*_: object, **__: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(np, "savez", full)
    with pytest.raises(ScratchError, match="No space left"):
        one.pairs.evidence(one.photo, one.export)
    assert list(one.folder.iterdir()) == []


def test_an_export_a_pixel_narrower_is_reduced_like_its_render(tmp_path: Path) -> None:
    """3,840 pixels are reduced by 2, and 3,839 on their own by 1."""
    pixels = SEEN[:140, :960].repeat(4, axis=0).repeat(4, axis=1)
    one = One(tmp_path, pixels, pixels[:, :3839])

    laid = one.pairs.laid(one.photo, one.export)

    assert laid.export.shape == one.pairs.render(one.photo).shape == (280, 1920, 3)


def test_an_export_that_lacks_a_strip_of_the_photo_is_refused(tmp_path: Path) -> None:
    one = One(tmp_path, export=THEIRS[18:, 18:])

    with pytest.raises(PairError, match=r"lacks .* of the photo at its borders"):
        one.pairs.evidence(one.photo, one.export)


def test_an_export_of_another_photo_is_refused(one: One) -> None:
    one.shoot.add_export(UNTOUCHED, "P1", THEIRS, taken="2026:12:01 10:00:01")
    with pytest.raises(PairError, match="two photos"):
        one.pairs.evidence(one.photo, one.export)

    one.shoot.add_export(UNTOUCHED, "P1", develop(scene(99)))
    with pytest.raises(PairError, match="do not show the same photo"):
        one.pairs.evidence(one.photo, one.export)
