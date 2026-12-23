"""The chart out and back: chart, a known transform in place of the editor, LUT, image."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import tifffile
from numpy.typing import NDArray
from PIL import Image

from image_roll.lut.apply import apply_lut
from image_roll.lut.chart import (
    CHART_NODES,
    CHART_SIDE,
    Change,
    change_from_chart,
    chart_pixels,
    read_chart,
    undo_change,
    write_chart,
)
from image_roll.lut.colour import is_srgb, srgb_profile
from image_roll.lut.cube import Lut, read_cube, write_cube
from image_roll.lut.errors import ExportError
from tests.lut.colours import film_look, random_image, reference_delta_e, smooth_image
from tests.lut.icc import WIDE_GAMUTS

type Pixels = NDArray[np.uint16]


def export(path: Path, pixels: NDArray[Any], **changes: Any) -> Path:
    """Write what an editor would: a TIFF of its own making, not one from the code under test."""
    options: dict[str, Any] = {"photometric": "rgb", "iccprofile": srgb_profile(), **changes}
    tifffile.imwrite(path, pixels, **options)
    return path


def developed(look: Callable[[NDArray[np.floating]], NDArray[np.float64]]) -> Pixels:
    pixels: Pixels = np.round(look(chart_pixels() / 65535) * 65535).astype(np.uint16)
    return pixels


def slight_change(colours: NDArray[np.floating]) -> NDArray[np.float64]:
    """An import default of the editor's: a little contrast and lifted blacks."""
    rgb = np.asarray(colours, dtype=np.float64)
    changed: NDArray[np.float64] = 0.02 + 0.97 * (rgb + 0.3 * rgb * (1 - rgb) * (2 * rgb - 1))
    return changed


# --- the chart as written ------------------------------------------------------------------


def test_the_chart_is_an_uncompressed_16_bit_srgb_tiff(tmp_path: Path) -> None:
    write_chart(tmp_path / "chart.tif")

    with tifffile.TiffFile(tmp_path / "chart.tif") as tiff:
        page: Any = tiff.pages[0]
        assert len(tiff.pages) == 1
        assert (page.shape, page.dtype) == ((CHART_SIDE, CHART_SIDE, 3), np.uint16)
        assert page.compression == tifffile.COMPRESSION.NONE
        assert page.photometric == tifffile.PHOTOMETRIC.RGB
        assert is_srgb(page.iccprofile)
        np.testing.assert_array_equal(page.asarray(), chart_pixels())


def test_the_chart_holds_every_node_once_in_hald_order() -> None:
    pixels = chart_pixels()

    # Pixel n is the node at red n % 64, green n // 64 % 64, blue n // 4096.
    assert pixels[0, 0].tolist() == [0, 0, 0]
    assert pixels[0, 63].tolist() == [65535, 0, 0]
    assert pixels[0, 64].tolist() == [0, 1040, 0]
    assert pixels[8, 0].tolist() == [0, 0, 1040]
    assert pixels[-1, -1].tolist() == [65535, 65535, 65535]
    assert len(np.unique(pixels.reshape(-1, 3), axis=0)) == CHART_NODES**3


def test_the_chart_never_replaces_a_file(tmp_path: Path) -> None:
    path = tmp_path / "photo.tif"
    path.write_bytes(b"a photo")

    with pytest.raises(ExportError, match="already exists"):
        write_chart(path)

    assert path.read_bytes() == b"a photo"


def test_a_folder_that_is_not_there_is_named(tmp_path: Path) -> None:
    with pytest.raises(ExportError, match="cannot be written"):
        write_chart(tmp_path / "none" / "chart.tif")


# --- reading it back -----------------------------------------------------------------------


def test_an_untouched_chart_gives_exactly_the_identity(tmp_path: Path) -> None:
    write_chart(tmp_path / "chart.tif")

    lut = read_chart(tmp_path / "chart.tif", title="nothing")

    assert lut.title == "nothing"
    np.testing.assert_array_equal(lut.table, Lut.identity(CHART_NODES).table)
    image = random_image(200, 200)
    np.testing.assert_array_equal(apply_lut(image, lut), image)


@pytest.mark.parametrize("image", [random_image(300, 400), smooth_image(300, 400)])
def test_a_known_look_survives_chart_lut_file_and_image(
    tmp_path: Path, image: NDArray[np.uint16]
) -> None:
    export(tmp_path / "look.tif", developed(film_look))
    write_cube(tmp_path / "look.cube", read_chart(tmp_path / "look.tif"))

    through_the_lut = apply_lut(image, read_cube(tmp_path / "look.cube")) / 65535
    directly = film_look(image / 65535)

    difference = reference_delta_e(through_the_lut, directly)
    assert difference.mean() < 0.01
    assert difference.max() < 0.5


@pytest.mark.parametrize("options", [{"byteorder": ">"}, {"compression": "zlib"}])
def test_other_forms_of_the_same_tiff_are_read(tmp_path: Path, options: dict[str, Any]) -> None:
    export(tmp_path / "chart.tif", chart_pixels(), **options)

    np.testing.assert_array_equal(
        read_chart(tmp_path / "chart.tif").table, Lut.identity(CHART_NODES).table
    )


# --- what is refused -----------------------------------------------------------------------


def resized(side: int) -> Pixels:
    return chart_pixels()[:side, :side]


@pytest.mark.parametrize(
    ("pixels", "options", "problem", "advice"),
    [
        (resized(343), {}, "343 by 343 pixels", "Resize to Fit"),
        (chart_pixels()[:, :500], {}, "500 by 512 pixels", "crop"),
        ((chart_pixels() >> 8).astype(np.uint8), {}, "8 bits", "16 bits/component"),
        ((chart_pixels() / 65535).astype(np.float32), {}, "32-bit", "16 bits/component"),
        (chart_pixels(), {"iccprofile": WIDE_GAMUTS["ProPhoto RGB"]}, "ProPhoto RGB", "sRGB"),
        (
            chart_pixels(),
            {"iccprofile": WIDE_GAMUTS["Adobe RGB (1998)"]},
            "Adobe RGB (1998)",
            "sRGB",
        ),
        (chart_pixels(), {"iccprofile": None}, "no colour profile", "sRGB"),
        (
            np.dstack([chart_pixels(), chart_pixels()[..., 0]]),
            {"extrasamples": ["unassalpha"]},
            "4 channels",
            "Save Transparency",
        ),
        (
            np.moveaxis(chart_pixels(), -1, 0),
            {"planarconfig": "separate"},
            "ordinary RGB pixels",
            "TIFF",
        ),
        (np.rot90(chart_pixels()), {}, "is not the chart", "rotation"),
        (
            np.clip(
                chart_pixels() + np.random.default_rng(0).normal(0, 3000, (512, 512, 1)), 0, 65535
            ).astype(np.uint16),
            {},
            "is not the chart",
            "grain",
        ),
    ],
)
def test_a_chart_exported_wrongly_is_refused(
    tmp_path: Path, pixels: NDArray[Any], options: dict[str, Any], problem: str, advice: str
) -> None:
    path = export(tmp_path / "look.tif", pixels, **options)

    with pytest.raises(ExportError) as refusal:
        read_chart(path)

    assert "look.tif" in refusal.value.message
    assert problem in refusal.value.message
    assert refusal.value.hint is not None and advice in refusal.value.hint


def test_a_chart_cropped_and_enlarged_to_its_old_size_is_refused(tmp_path: Path) -> None:
    channels = [
        np.asarray(
            Image.fromarray(channel.astype(np.float32)).crop((5, 5, 507, 507)).resize((512, 512))
        )
        for channel in np.moveaxis(chart_pixels(), -1, 0)
    ]
    path = export(tmp_path / "look.tif", np.stack(channels, axis=-1).astype(np.uint16))

    with pytest.raises(ExportError, match="is not the chart"):
        read_chart(path)


@pytest.mark.parametrize(
    "content", [b"", b"II*\0", b"\xff\xd8\xff\xe0 a JPEG", b"II*\0" + b"\xff" * 99]
)
def test_a_file_that_is_no_tiff_is_refused(tmp_path: Path, content: bytes) -> None:
    (tmp_path / "look.tif").write_bytes(content)

    with pytest.raises(ExportError, match=r"look\.tif is not a TIFF"):
        read_chart(tmp_path / "look.tif")


@pytest.mark.parametrize("options", [{}, {"rowsperstrip": 8}, {"compression": "zlib"}])
@pytest.mark.parametrize("missing", [1, 100_000])
def test_a_tiff_cut_short_is_refused(tmp_path: Path, options: dict[str, Any], missing: int) -> None:
    path = export(tmp_path / "look.tif", chart_pixels(), **options)
    path.write_bytes(path.read_bytes()[:-missing])

    with pytest.raises(ExportError, match=r"look\.tif is not a TIFF that can be read"):
        read_chart(path)


def test_a_tiff_with_an_empty_strip_is_refused(tmp_path: Path) -> None:
    """The library fills such a strip with black, which would be a wrong LUT."""
    path = export(tmp_path / "look.tif", chart_pixels(), rowsperstrip=8)
    with tifffile.TiffFile(path, mode="r+") as tiff:
        page: Any = tiff.pages[0]
        counts = list(page.databytecounts)
        page.tags["StripByteCounts"].overwrite([*counts[:-1], 0])

    with pytest.raises(ExportError, match="part of the picture is missing"):
        read_chart(path)


@pytest.mark.parametrize(
    ("mean", "largest", "visible"),
    [(0.1, 0.9, False), (0.1, 1.1, True), (0.3, 0.5, True)],
)
def test_a_change_counts_from_where_it_can_be_seen(
    mean: float, largest: float, visible: bool
) -> None:
    assert Change(mean, largest).visible is visible


def test_a_missing_chart_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ExportError, match="cannot be read"):
        read_chart(tmp_path / "none.tif")


# --- the export without a preset -----------------------------------------------------------


def test_an_untouched_export_shows_no_change(tmp_path: Path) -> None:
    export(tmp_path / "chart.tif", chart_pixels())

    change = change_from_chart(read_chart(tmp_path / "chart.tif"))

    assert (change.mean, change.largest) == (0, 0)
    assert not change.visible


def test_rounding_in_the_editor_is_no_visible_change(tmp_path: Path) -> None:
    noise = np.random.default_rng(0).integers(-3, 4, chart_pixels().shape)
    pixels = np.clip(chart_pixels().astype(np.int32) + noise, 0, 65535).astype(np.uint16)

    change = change_from_chart(read_chart(export(tmp_path / "chart.tif", pixels)))

    assert 0 < change.largest < 0.1
    assert not change.visible


def test_a_change_by_the_editor_is_measured(tmp_path: Path) -> None:
    untouched = read_chart(export(tmp_path / "chart.tif", developed(slight_change)))

    change = change_from_chart(untouched)

    expected = reference_delta_e(Lut.identity(CHART_NODES).table, untouched.table)
    assert change.visible
    assert change.mean == pytest.approx(expected.mean(), abs=0.02)
    assert change.largest == pytest.approx(expected.max(), abs=0.02)


def test_the_correction_takes_the_editors_own_change_out(tmp_path: Path) -> None:
    """The LUT must turn the editor's picture without the preset into the one with it."""
    untouched = read_chart(export(tmp_path / "none.tif", developed(slight_change)))
    preset = read_chart(
        export(tmp_path / "look.tif", developed(lambda rgb: film_look(slight_change(rgb))))
    )
    photo = random_image(200, 300) / 65535
    without_preset = np.round(slight_change(photo) * 65535).astype(np.uint16)
    with_preset = film_look(slight_change(photo))

    corrected = reference_delta_e(
        apply_lut(without_preset, undo_change(untouched).correct(preset)[0]) / 65535, with_preset
    )
    uncorrected = reference_delta_e(apply_lut(without_preset, preset) / 65535, with_preset)

    assert uncorrected.mean() > 1
    assert corrected.mean() < 0.05


def test_an_untouched_export_corrects_nothing(tmp_path: Path) -> None:
    preset = read_chart(export(tmp_path / "look.tif", developed(film_look)))

    corrected = undo_change(Lut.identity(CHART_NODES)).correct(preset)[0]

    np.testing.assert_allclose(corrected.table, preset.table, atol=1e-5)


def test_a_chart_that_cannot_be_opened_leaves_the_file_there_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "chart.tif"
    path.write_bytes(b"someone's file")

    def too_many_files(*_: object, **__: object) -> None:
        raise OSError(24, "Too many open files")

    monkeypatch.setattr(Path, "open", too_many_files)
    with pytest.raises(ExportError, match="Too many open files"):
        write_chart(path)
    monkeypatch.undo()

    assert path.read_bytes() == b"someone's file"


def test_a_chart_half_written_is_taken_away(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def disk_full(file: Any, *_: object, **__: object) -> None:
        file.write(b"II*")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(tifffile, "imwrite", disk_full)
    with pytest.raises(ExportError, match="No space left"):
        write_chart(tmp_path / "chart.tif")

    assert list(tmp_path.iterdir()) == []
