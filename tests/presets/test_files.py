"""The pictures a page shows hold the colours that were judged."""

from __future__ import annotations

import io
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageCms

from image_roll.lut.colour import delta_e, is_srgb
from image_roll.lut.matching import find_photos, read_fitted
from image_roll.lut.own_change import Change
from image_roll.lut.pairs import Pairs
from image_roll.lut.validate import Compared, compare_pair
from image_roll.presets.files import (
    PictureKind,
    key_of,
    luts_folder,
    picture_path,
    store_result,
    stored_result,
)
from image_roll.render.recipe import RECIPE
from image_roll.render.run import AREA, OUTSIDE
from tests.lut.scenes import Floats
from tests.presets.support import Shoot


@pytest.fixture(scope="module")
def compared(finished: Shoot, tmp_path_factory: pytest.TempPathFactory) -> Compared:
    """P2 with no preset, compared once more, by the LUT that is for use."""
    settings = finished.settings
    kept = [read_fitted(path) for path in luts_folder(settings).glob("*/preset.cube")]
    (fitted,) = (each for each in kept if each.preset is None)
    photos = find_photos(settings.preset_raws, settings.previews / AREA / OUTSIDE, RECIPE.identity)
    photo = next(each for each in photos if each.name == "P2")
    export = settings.preset_exports / "no-preset" / "P2.tif"
    pairs = Pairs(tmp_path_factory.mktemp("reduced"))
    render, laid = pairs.render(photo), pairs.laid(photo, export)
    return compare_pair(render, Change(0.03, 0.99), laid, fitted.lut, None, fitted.coverage)


def as_a_browser_shows(path: Path) -> Floats:
    """The pixels after the picture's own profile, on a screen that is sRGB."""
    with Image.open(path) as picture:
        profile = picture.info["icc_profile"]
        assert is_srgb(profile)
        shown = ImageCms.profileToProfile(
            picture.convert("RGB"),
            ImageCms.ImageCmsProfile(io.BytesIO(profile)),
            ImageCms.createProfile("sRGB"),
        )
        assert shown is not None
        return np.asarray(shown, dtype=np.float64) / 255


def averaged(picture: Floats) -> Floats:
    """As the judge averages before it compares."""
    return (picture[::2, ::2] + picture[1::2, ::2] + picture[::2, 1::2] + picture[1::2, 1::2]) / 4


def test_the_jpegs_have_the_colours_that_were_judged(shoot: Shoot, compared: Compared) -> None:
    key = key_of(["a test"])
    result = store_result(shoot.settings, key, compared)

    pictures = {}
    for kind, judged in (
        (PictureKind.OURS, compared.ours),
        (PictureKind.LIGHTROOM, compared.theirs),
    ):
        path = picture_path(shoot.settings, key, kind)
        with Image.open(path) as picture:
            assert picture.size == (result.width, result.height)
            assert picture.mode == "RGB"
        shown = as_a_browser_shows(path)
        judged_pixels = judged[: result.height, : result.width] / 255
        off = delta_e(averaged(shown), averaged(judged_pixels))
        assert np.median(off) < 0.6
        assert np.percentile(off, 99) < 2
        # Another curve or colour space would move every colour one way.
        cast = np.abs((shown - judged_pixels).mean(axis=(0, 1)))
        assert cast.max() < 0.001
        pictures[kind] = shown

    halves = [averaged(each) for each in pictures.values()]
    off = delta_e(halves[0], halves[1])[compared.inside]
    assert np.median(off) == pytest.approx(result.typical, abs=0.3)
    assert np.percentile(off, 95) == pytest.approx(result.worst, abs=0.6)


@pytest.mark.parametrize(
    ("shape", "size"),
    [((600, 900), (252, 168)), ((900, 600), (112, 168)), ((300, 900), (252, 84))],
)
def test_the_small_picture_is_the_whole_photo_as_image_roll_made_it(
    shoot: Shoot, compared: Compared, shape: tuple[int, int], size: tuple[int, int]
) -> None:
    """Whatever its shape, it fits the 84 by 56 px of the page's row at three times that size."""
    height, width = shape
    left, right = (200, 40, 30), (30, 60, 200)
    ours = np.zeros((height, width, 3), dtype=np.uint8)
    ours[:, : width // 2], ours[:, width // 2 :] = left, right
    other = replace(
        compared,
        ours=ours,
        theirs=np.zeros_like(ours),
        off=np.zeros((height // 2, width // 2), dtype=compared.off.dtype),
        inside=np.ones((height // 2, width // 2), dtype=np.bool_),
    )

    result = store_result(shoot.settings, key_of(["small", shape]), other)

    path = picture_path(shoot.settings, result.key, PictureKind.SMALL)
    with Image.open(path) as picture:
        assert picture.size == size
    shown = as_a_browser_shows(path) * 255
    assert np.abs(shown[:, : size[0] // 4].mean(axis=(0, 1)) - left).max() < 2
    assert np.abs(shown[:, -size[0] // 4 :].mean(axis=(0, 1)) - right).max() < 2


def test_the_two_jpegs_lie_pixel_on_pixel(finished: Shoot, compared: Compared) -> None:
    """The export was shifted by 1.5 pixels. Moved by one pixel, the two agree less."""
    ours, theirs = compared.ours.astype(int), compared.theirs.astype(int)

    def gap(across: int, down: int) -> float:
        moved = np.roll(theirs, (down, across), axis=(0, 1))
        return float(np.abs(ours - moved)[40:-40, 40:-40].mean())

    here = gap(0, 0)
    assert all(here < gap(*by) for by in ((1, 0), (-1, 0), (0, 1), (0, -1)))


def test_the_map_is_where_the_difference_is(shoot: Shoot, compared: Compared) -> None:
    compared.off[:] = 0
    compared.off[100:120, 50:100] = 5
    compared.off[200:210, 50:100] = 8.04  # shown as 8.0, which is not over 8
    compared.off[300:320, 50:100] = 9
    compared.off[0, :] = 99  # the border was not judged

    result = store_result(shoot.settings, key_of(["map"]), compared)

    judged = compared.inside.sum()
    assert result.seen == pytest.approx(1500 / judged, abs=1e-4)
    assert result.over == pytest.approx(1000 / judged, abs=1e-4)
    for kind, rows in ((PictureKind.SEEN, (100, 200)), (PictureKind.OVER, (300,))):
        with Image.open(picture_path(shoot.settings, result.key, kind)) as picture:
            clear = np.asarray(picture)[..., 1]
            assert picture.size == (result.width // 2, result.height // 2)
        assert sorted({row // 100 * 100 for row in np.nonzero(clear)[0]}) == list(rows)


def test_a_result_that_is_not_whole_is_not_used(shoot: Shoot, compared: Compared) -> None:
    settings, key = shoot.settings, key_of(["whole"])
    result = store_result(settings, key, compared)
    assert stored_result(settings, key) == result
    assert result.change == Change(0.03, 0.99)

    figures = picture_path(settings, key, PictureKind.OURS).with_name(f"{key}.json")
    text = figures.read_text()
    figures.write_text(text[:40])
    assert stored_result(settings, key) is None
    figures.write_text(text.replace(key, key_of(["other"])))
    assert stored_result(settings, key) is None
    figures.write_text(text)
    assert stored_result(settings, key) == result


@pytest.mark.parametrize("kind", ["ours", "lightroom", "small", "seen", "over"])
def test_a_result_without_one_of_its_pictures_is_not_used(
    shoot: Shoot, compared: Compared, kind: str
) -> None:
    """Results from before the small picture lack that one, and the next check makes them again."""
    settings, key = shoot.settings, key_of(["without", kind])
    store_result(settings, key, compared)
    assert stored_result(settings, key) is not None

    picture_path(settings, key, PictureKind(kind)).unlink()

    assert stored_result(settings, key) is None


@pytest.mark.parametrize("key", ["", "../../secret", "A" * 64, "a" * 63, "a" * 64 + "\n"])
def test_only_a_key_names_a_picture(finished: Shoot, key: str) -> None:
    with pytest.raises(ValueError, match="no key"):
        picture_path(finished.settings, key, PictureKind.OURS)
