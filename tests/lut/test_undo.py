"""``--correct`` and the distorted charts: a wrong LUT is refused, never written in silence.

All of it runs through the command, on charts as an editor would export them.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image

from image_roll.cli import main
from image_roll.lut.apply import sample
from image_roll.lut.chart import chart_pixels
from image_roll.lut.cli import CHART_NAME
from image_roll.lut.colour import delta_e, srgb_decode, srgb_encode
from image_roll.lut.cube import Lut, read_cube
from image_roll.lut.matching import UNTOUCHED
from tests.lut.colours import film_look
from tests.lut.test_chart import developed, export

type Colours = NDArray[np.floating]
type Look = Callable[[Colours], NDArray[np.float64]]


def exposure(stops: float) -> Look:
    return lambda rgb: srgb_encode(np.clip(srgb_decode(rgb) * 2**stops, 0, 1))


def contrast(strength: float) -> Look:
    def curve(rgb: Colours) -> NDArray[np.float64]:
        ends = np.tanh(strength / 4)
        bent = np.tanh(strength / 2 * (np.asarray(rgb, dtype=np.float64) - 0.5))
        return np.asarray((bent / ends + 1) / 2, dtype=np.float64)

    return curve


def saturation(amount: float) -> Look:
    def look(rgb: Colours) -> NDArray[np.float64]:
        light = srgb_decode(rgb)
        grey = (light @ np.array([0.2126, 0.7152, 0.0722]))[..., None]
        return srgb_encode(np.clip(grey + amount * (light - grey), 0, 1))

    return look


def swap(rgb: Colours) -> NDArray[np.float64]:
    """Every colour becomes another, so all can be undone, and none by small steps."""
    return np.asarray(rgb, dtype=np.float64)[..., [1, 2, 0]]


def after(change: Look) -> Look:
    return lambda rgb: film_look(change(rgb))


def convert(tmp_path: Path, untouched: Look, preset: Look, *options: str) -> int:
    for folder, look in ((UNTOUCHED, untouched), ("Look", preset)):
        (tmp_path / "exports" / folder).mkdir(parents=True)
        export(tmp_path / "exports" / folder / CHART_NAME, developed(look))
    out = str(tmp_path / "luts")
    return main(["lut", "convert", str(tmp_path / "exports"), "--out", out, *options])


# --- undoing the editor's own change -------------------------------------------------------


@pytest.mark.parametrize(
    "change",
    [exposure(1), exposure(1.25), exposure(1.5), exposure(2), contrast(8), contrast(12)],
    ids=["+1", "+1.25", "+1.5", "+2", "contrast 8", "contrast 12"],
)
def test_a_steep_change_is_taken_out_whole(
    tmp_path: Path, change: Look, capsys: pytest.CaptureFixture[str]
) -> None:
    assert convert(tmp_path, change, after(change), "--correct") == 0

    lut = read_cube(tmp_path / "luts" / "Look.cube")
    colours = np.random.default_rng(2).random((50_000, 3))
    error = delta_e(sample(lut, change(colours)), film_look(change(colours)))
    assert error.max() < 1
    greys = lut.table[range(64), range(64), range(64)]
    assert (np.diff(greys, axis=0) >= 0).all()
    said = capsys.readouterr().out
    assert re.search(r"0\.0% of the colours were missed, and the worst is off by 0\.\d\d", said)


def test_what_a_correction_leaves_is_said(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def lifted(rgb: Colours) -> NDArray[np.float64]:
        return 0.02 + 0.98 * np.asarray(rgb, dtype=np.float64)

    assert convert(tmp_path, lifted, after(lifted), "--correct") == 0

    said = capsys.readouterr().out
    assert re.search(r"0\.4% of the colours were missed, and the worst is off by 2\.\d\d", said)
    assert re.search(r"off by 0\.\d\d at most", said)


@pytest.mark.parametrize("change", [exposure(-0.5), saturation(0.5)], ids=["darker", "less colour"])
def test_colours_the_change_lost_are_called_lost(
    tmp_path: Path, change: Look, capsys: pytest.CaptureFixture[str]
) -> None:
    assert convert(tmp_path, change, after(change), "--correct") == 1

    said = capsys.readouterr().err
    assert "clipped or faded away" in said
    assert "no way back" not in said
    assert not (tmp_path / "luts").exists()


def test_a_change_that_does_not_converge_is_not_called_lost(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert convert(tmp_path, swap, after(swap), "--correct") == 1

    said = capsys.readouterr().err
    assert "no way back was found" in said
    assert "clipped or faded away" not in said
    assert not (tmp_path / "luts").exists()


def test_a_preset_that_sees_what_the_change_clipped_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The preset replaced the exposure, so it still has the highlights the change lost."""
    assert convert(tmp_path, exposure(1), film_look, "--correct") == 1

    said = capsys.readouterr().err
    assert re.search(r"Look.* wrong for \d+\.\d% of the colours, by up to \d+\.\d", said)
    assert not (tmp_path / "luts" / "Look.cube").exists()


# --- a chart whose pixels moved ------------------------------------------------------------


type Distortion = Callable[[NDArray[np.float64]], NDArray[np.floating]]


def crop(left: int, top: int, right: int, bottom: int) -> Distortion:
    def distort(picture: NDArray[np.float64]) -> NDArray[np.floating]:
        box = (left, top, 512 - right, 512 - bottom)
        channels = [
            np.asarray(
                Image.fromarray(channel.astype(np.float32))
                .crop(box)
                .resize((512, 512), Image.Resampling.BICUBIC)
            )
            for channel in np.moveaxis(picture, -1, 0)
        ]
        return np.stack(channels, axis=-1)

    return distort


def blurred(picture: NDArray[np.float64]) -> NDArray[np.float64]:
    padded = np.pad(picture, ((1, 1), (1, 1), (0, 0)), "edge")
    parts = [padded[y : y + 512, x : x + 512] for y in range(3) for x in range(3)]
    return np.asarray(sum(parts) / 9, dtype=np.float64)


def sharpened(amount: float) -> Distortion:
    return lambda picture: picture + amount * (picture - blurred(picture))


def vignetted(amount: float) -> Distortion:
    y, x = np.mgrid[-1:1:512j, -1:1:512j]
    return lambda picture: picture * (1 - amount * (x**2 + y**2) / 2)[..., None]


def grainy(picture: NDArray[np.float64]) -> NDArray[np.float64]:
    return picture + np.random.default_rng(0).normal(0, 0.01, (512, 512, 1))


def black_and_white(rgb: Colours) -> NDArray[np.float64]:
    grey = np.asarray(rgb) @ np.array([0.2126, 0.7152, 0.0722])
    return np.repeat(grey[..., None], 3, axis=-1).astype(np.float64)


def preset_chart(tmp_path: Path, picture: NDArray[np.floating]) -> int:
    (tmp_path / "exports" / UNTOUCHED).mkdir(parents=True)
    (tmp_path / "exports" / "Look").mkdir()
    export(tmp_path / "exports" / UNTOUCHED / CHART_NAME, chart_pixels())
    pixels = np.rint(np.clip(picture, 0, 1) * 65535).astype(np.uint16)
    export(tmp_path / "exports" / "Look" / CHART_NAME, pixels)
    return main(["lut", "convert", str(tmp_path / "exports"), "--out", str(tmp_path / "luts")])


@pytest.mark.parametrize("look", [film_look, black_and_white], ids=["film", "black and white"])
@pytest.mark.parametrize(
    "distort",
    [
        crop(1, 1, 1, 1),
        crop(2, 2, 2, 2),
        crop(1, 0, 0, 0),
        crop(0, 1, 0, 0),
        lambda picture: picture[:, ::-1],
        lambda picture: picture[::-1],
        lambda picture: np.rot90(picture),
        blurred,
        vignetted(0.2),
        vignetted(0.1),
        sharpened(0.4),
        sharpened(0.1),
        grainy,
    ],
    ids=[
        "crop 1", "crop 2", "crop left", "crop top", "mirror", "upside down", "quarter turn",
        "blur", "vignette 20%", "vignette 10%", "sharpen 0.4", "sharpen 0.1", "grain",
    ],
)  # fmt: skip
def test_a_distorted_preset_chart_is_refused(
    tmp_path: Path, look: Look, distort: Distortion, capsys: pytest.CaptureFixture[str]
) -> None:
    assert preset_chart(tmp_path, distort(look(chart_pixels() / 65535))) == 1

    assert "is not the chart with only its colours changed" in capsys.readouterr().err
    assert not (tmp_path / "luts").exists()


@pytest.mark.parametrize("look", [film_look, black_and_white], ids=["film", "black and white"])
def test_a_chart_turned_upside_down_is_refused_and_a_negative_is_named(
    tmp_path: Path, look: Look, capsys: pytest.CaptureFixture[str]
) -> None:
    assert preset_chart(tmp_path, look(chart_pixels() / 65535)[::-1, ::-1]) == 1

    said = capsys.readouterr().err
    assert "half a turn" in said
    assert "negative" in said


def steps(rgb: Colours) -> NDArray[np.float64]:
    """A posterising curve of six soft steps."""
    scaled = np.asarray(rgb, dtype=np.float64) * 6
    stepped: NDArray[np.float64] = np.clip((np.floor(scaled) + contrast(12)(scaled % 1)) / 6, 0, 1)
    return stepped


def split_tones(rgb: Colours) -> NDArray[np.float64]:
    hard = contrast(10)(rgb)
    grey = black_and_white(hard)
    cold, warm = np.array([-0.15, 0.02, 0.2]), np.array([0.2, 0.05, -0.2])
    toned: NDArray[np.float64] = np.clip(hard + cold * (1 - grey) ** 2 + warm * grey**2, 0, 1)
    return toned


def green_clip(rgb: Colours) -> NDArray[np.float64]:
    """The green curve alone bends at a quarter and at three quarters, by chance at a seam."""
    red, green, blue = np.moveaxis(np.asarray(rgb, dtype=np.float64), -1, 0)
    return np.stack([red, np.clip(green * 2 - 0.5, 0, 1), blue], axis=-1)


def everything(rgb: Colours) -> NDArray[np.float64]:
    return np.clip((saturation(3)(exposure(1)(contrast(10)(rgb))) - 0.1) / 0.8, 0, 1)


@pytest.mark.parametrize(
    "look",
    [
        steps,
        split_tones,
        everything,
        green_clip,
        exposure(3),
        saturation(3),
        lambda rgb: contrast(14)(black_and_white(rgb)),
        lambda rgb: np.clip((np.asarray(rgb) - 0.4) / 0.2, 0, 1),
        lambda rgb: np.clip(np.asarray(rgb) * 2, 0, 1),
        lambda rgb: (np.asarray(rgb) > 0.5).astype(np.float64),
    ],
    ids=[
        "posterised", "split tones", "everything", "green clip", "+3 stops", "saturation 3",
        "hard black and white", "hard clip", "clip at the middle", "threshold",
    ],
)  # fmt: skip
def test_a_harsh_look_is_still_a_look(tmp_path: Path, look: Look) -> None:
    assert preset_chart(tmp_path, look(chart_pixels() / 65535)) == 0

    table = read_cube(tmp_path / "luts" / "Look.cube").table
    np.testing.assert_allclose(table, look(Lut.identity(64).table), atol=0.001)
