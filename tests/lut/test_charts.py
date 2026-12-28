"""From the exported charts to where each preset's LUT starts, and what is said on the way."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
import tifffile
from numpy.typing import NDArray
from PIL import Image

from image_roll.lut import tiff as tiff_module
from image_roll.lut.apply import sample
from image_roll.lut.chart import chart_pixels
from image_roll.lut.charts import DEPENDS_ON_PLACE, NO_EFFECT, ChartChange, Charts, PresetChart
from image_roll.lut.colour import delta_e, srgb_decode, srgb_encode, srgb_profile
from image_roll.lut.cube import Lut
from image_roll.lut.errors import ExportError, LutError
from image_roll.lut.matching import CHART_NAME, UNTOUCHED
from image_roll.lut.settings import settings_of
from tests.lut.colours import film_look, lut_of
from tests.lut.test_chart import developed, export, slight_change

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


def unchanged(rgb: Colours) -> NDArray[np.float64]:
    return np.asarray(rgb, dtype=np.float64)


def start_of(chart: PresetChart) -> Lut:
    assert chart.lut is not None, "the chart was not used"
    return chart.lut


def chart_of(
    tmp_path: Path, untouched: Look, preset: Look, choice: ChartChange | None = None
) -> PresetChart:
    """What becomes of a preset's chart, beside the one exported with no preset."""
    for folder, look in ((UNTOUCHED, untouched), ("Look", preset)):
        (tmp_path / folder).mkdir()
        export(tmp_path / folder / CHART_NAME, developed(look))
    return Charts(tmp_path / UNTOUCHED, choice).of(tmp_path / "Look")


# --- a preset's chart as it comes -----------------------------------------------------------


def test_a_presets_chart_is_where_its_lut_starts(tmp_path: Path) -> None:
    chart = chart_of(tmp_path, unchanged, film_look)

    np.testing.assert_allclose(start_of(chart).table, lut_of(64).table, atol=2 / 65535)
    assert chart.remarks == ()


def test_a_preset_that_did_nothing_is_pointed_out(tmp_path: Path) -> None:
    assert chart_of(tmp_path, unchanged, unchanged).remarks == (NO_EFFECT,)


def test_a_chart_the_editor_changed_waits_for_a_decision(tmp_path: Path) -> None:
    changed = after(slight_change)

    with pytest.raises(ExportError, match=r"changed .* by \d+\.\d+ on average") as refusal:
        chart_of(tmp_path, slight_change, changed)

    assert "--correct" in (refusal.value.hint or "")
    assert "--as-is" in (refusal.value.hint or "")


def test_the_change_is_taken_out_or_left_in_and_either_is_said(tmp_path: Path) -> None:
    charts = {}
    for choice in ChartChange:
        (tmp_path / choice).mkdir()
        charts[choice] = chart_of(tmp_path / choice, slight_change, after(slight_change), choice)

    grey, level = (32, 32, 32), np.full(3, 32 / 63)
    corrected, plain = charts[ChartChange.CORRECT], charts[ChartChange.AS_IS]
    np.testing.assert_allclose(start_of(corrected).table[grey], film_look(level), atol=0.002)
    np.testing.assert_allclose(
        start_of(plain).table[grey], film_look(slight_change(level)), atol=1e-4
    )
    assert ["taken out of" in each for each in corrected.remarks] == [True]
    assert ["left in" in each for each in plain.remarks] == [True]


def test_without_the_untouched_chart_no_preset_has_one(tmp_path: Path) -> None:
    (tmp_path / "Look").mkdir()
    export(tmp_path / "Look" / CHART_NAME, developed(film_look))
    charts = Charts(tmp_path / UNTOUCHED, None)

    for _ in range(2):
        with pytest.raises(ExportError, match="is missing: the chart exported with no preset"):
            charts.of(tmp_path / "Look")


def test_a_numbered_chart_beside_the_chart_is_pointed_out(tmp_path: Path) -> None:
    chart_of(tmp_path, unchanged, film_look)
    chart = tmp_path / "Look" / CHART_NAME
    chart.with_name("image-roll-chart-2.tif").write_bytes(chart.read_bytes())

    with pytest.raises(ExportError, match=r"image-roll-chart-2\.tif, which is probably newer"):
        Charts(tmp_path / UNTOUCHED, None).of(tmp_path / "Look")


# --- undoing the editor's own change -------------------------------------------------------


@pytest.mark.parametrize(
    "change",
    [exposure(1), exposure(1.25), exposure(1.5), exposure(2), contrast(8), contrast(12)],
    ids=["+1", "+1.25", "+1.5", "+2", "contrast 8", "contrast 12"],
)
def test_a_steep_change_is_taken_out_whole(tmp_path: Path, change: Look) -> None:
    chart = chart_of(tmp_path, change, after(change), ChartChange.CORRECT)

    colours = np.random.default_rng(2).random((50_000, 3))
    error = delta_e(sample(start_of(chart), change(colours)), film_look(change(colours)))
    assert error.max() < 1
    greys = start_of(chart).table[range(64), range(64), range(64)]
    assert (np.diff(greys, axis=0) >= 0).all()
    assert re.search(r"0\.0% of all colours were missed, by up to 0\.\d\d", chart.remarks[-1])


def test_what_a_correction_leaves_is_said(tmp_path: Path) -> None:
    def lifted(rgb: Colours) -> NDArray[np.float64]:
        return 0.02 + 0.98 * np.asarray(rgb, dtype=np.float64)

    chart = chart_of(tmp_path, lifted, after(lifted), ChartChange.CORRECT)

    assert re.search(r"off by 0\.\d\d at most", chart.remarks[-1])
    assert re.search(r"0\.4% of all colours were missed, by up to 2\.\d\d", chart.remarks[-1])


@pytest.mark.parametrize("change", [exposure(-0.5), saturation(0.5)], ids=["darker", "less colour"])
def test_colours_the_change_lost_are_called_lost(tmp_path: Path, change: Look) -> None:
    with pytest.raises(LutError, match="clipped or faded away") as refusal:
        chart_of(tmp_path, change, after(change), ChartChange.CORRECT)

    assert "no way back" not in str(refusal.value)


def test_a_change_that_does_not_converge_is_not_called_lost(tmp_path: Path) -> None:
    with pytest.raises(LutError, match="no way back was found") as refusal:
        chart_of(tmp_path, swap, after(swap), ChartChange.CORRECT)

    assert "clipped or faded away" not in str(refusal.value)


def test_a_preset_that_sees_what_the_change_clipped_is_refused(tmp_path: Path) -> None:
    """The preset replaced the exposure, so it still has the highlights the change lost."""
    with pytest.raises(LutError, match=r"wrong for \d+\.\d% of the colours, by up to \d+\.\d"):
        chart_of(tmp_path, exposure(1), film_look, ChartChange.CORRECT)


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


def distorted(tmp_path: Path, folder: str, picture: NDArray[np.floating]) -> PresetChart:
    """A chart whose pixels moved, in the folder of a preset or in the one with none."""
    pixels = np.rint(np.clip(picture, 0, 1) * 65535).astype(np.uint16)
    for name in (UNTOUCHED, "Look"):
        (tmp_path / name).mkdir()
        export(tmp_path / name / CHART_NAME, pixels if name == folder else chart_pixels())
    return Charts(tmp_path / UNTOUCHED, None).of(tmp_path / "Look")


looks = pytest.mark.parametrize("look", [film_look, black_and_white], ids=["film", "grey"])


def rolled_off(picture: NDArray[np.float64]) -> NDArray[np.float64]:
    """What Highlights and Shadows do: how a pixel changes hangs on the light round it."""
    light = np.asarray(
        Image.fromarray(picture.mean(axis=-1).astype(np.float32)).resize(
            (16, 16), Image.Resampling.BOX
        )
    )
    round_it = np.asarray(
        Image.fromarray(light).resize((512, 512), Image.Resampling.BICUBIC), dtype=np.float64
    )
    return picture * (1.12 - 0.24 * round_it)[..., None]


def strong_tones(picture: NDArray[np.float64]) -> NDArray[np.float64]:
    """The same at the strength of two real presets: the rows score 0.43, and theirs 0.38 and 0.42.

    What lies right beside a pixel counts, so the chart's hard edges show.
    """
    return picture * (1.6 - 1.2 * blurred(picture).mean(axis=-1, keepdims=True))


REFUSED: dict[str, Distortion] = {
    "crop 1": crop(1, 1, 1, 1),
    "crop 2": crop(2, 2, 2, 2),
    "mirror": lambda picture: picture[:, ::-1],
    "upside down": lambda picture: picture[::-1],
    "quarter turn": lambda picture: np.rot90(picture),
    "blur": blurred,
}
#: These cannot be told from a preset that looks at the light round a pixel.
REMARKED: dict[str, Distortion] = {
    "crop left": crop(1, 0, 0, 0),
    "vignette 20%": vignetted(0.2),
    "vignette 10%": vignetted(0.1),
    "sharpen 0.1": sharpened(0.1),
    "local tone": rolled_off,
}
#: Refused or remarked on, as the look has it.
EITHER: dict[str, Distortion] = {
    "crop top": crop(0, 1, 0, 0),
    "sharpen 0.4": sharpened(0.4),
    "grain": grainy,
}


@looks
@pytest.mark.parametrize("distort", REFUSED.values(), ids=REFUSED)
def test_a_presets_chart_whose_colours_moved_is_refused(
    tmp_path: Path, look: Look, distort: Distortion
) -> None:
    with pytest.raises(ExportError, match="is not the chart with only its colours changed"):
        distorted(tmp_path, "Look", distort(look(chart_pixels() / 65535)))


@pytest.mark.parametrize("turn", [np.s_[:, ::-1], np.s_[::-1]], ids=["mirror", "upside down"])
def test_a_turned_chart_is_refused_under_a_dark_look_too(
    tmp_path: Path, turn: tuple[slice, slice] | slice
) -> None:
    """Its steps are small, so nothing bends enough to show. Only their direction tells."""
    picture = exposure(-2)(chart_pixels() / 65535)

    with pytest.raises(ExportError, match="is not the chart with only its colours changed"):
        distorted(tmp_path, "Look", picture[turn])


@looks
@pytest.mark.parametrize("distort", REMARKED.values(), ids=REMARKED)
def test_a_chart_that_gives_one_colour_two_results_is_used_and_said(
    tmp_path: Path, look: Look, distort: Distortion
) -> None:
    """Highlights and Shadows do that, so two of the first real presets were refused for it."""
    chart = distorted(tmp_path, "Look", distort(look(chart_pixels() / 65535)))

    assert DEPENDS_ON_PLACE in chart.remarks


@looks
@pytest.mark.parametrize("distort", EITHER.values(), ids=EITHER)
def test_no_distorted_chart_goes_by_in_silence(
    tmp_path: Path, look: Look, distort: Distortion
) -> None:
    try:
        chart = distorted(tmp_path, "Look", distort(look(chart_pixels() / 65535)))
    except ExportError as error:
        assert "is not the chart with only its colours changed" in error.message
    else:
        assert DEPENDS_ON_PLACE in chart.remarks


@pytest.mark.parametrize(
    "distort",
    [*REFUSED.values(), *REMARKED.values(), *EITHER.values()],
    ids=[*REFUSED, *REMARKED, *EITHER],
)
def test_a_distorted_chart_with_no_preset_is_always_refused(
    tmp_path: Path, distort: Distortion
) -> None:
    """No setting can explain it there, and every preset is compared with it."""
    with pytest.raises(ExportError, match="is not the chart with only its colours changed"):
        distorted(tmp_path, UNTOUCHED, distort(chart_pixels() / 65535))


# --- what the export says of its own settings ---------------------------------------------------

#: As five real presets were exported.
CLEAN = {
    "AlreadyApplied": "True",
    "HasCrop": "False",
    "CropBottom": "1",
    "CropAngle": "0",
    "Sharpness": "0",
    "Dehaze": "0",
}
TONES = {**CLEAN, "Highlights2012": "-64", "Shadows2012": "+31", "AutoLateralCA": "1"}


def write_with_settings(
    path: Path, settings: dict[str, str], picture: NDArray[np.floating]
) -> None:
    """A chart whose file names the settings it was exported with, as the editor writes them."""
    xmp = "".join(f' crs:{name}="{value}"' for name, value in settings.items())
    content = (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
        'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" '
        f'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"{xmp}/></rdf:RDF></x:xmpmeta>'
    ).encode()
    pixels = np.rint(np.clip(picture, 0, 1) * 65535).astype(np.uint16)
    tifffile.imwrite(
        path,
        pixels,
        photometric="rgb",
        iccprofile=srgb_profile(),
        metadata=None,
        extratags=[(700, "B", len(content), content, True)],
    )


def exported_with(
    tmp_path: Path, settings: dict[str, str], picture: NDArray[np.floating], folder: str = "Look"
) -> PresetChart:
    for name in (UNTOUCHED, "Look"):
        (tmp_path / name).mkdir()
        if name == folder:
            write_with_settings(tmp_path / name / CHART_NAME, settings, picture)
        else:
            export(tmp_path / name / CHART_NAME, chart_pixels())
    return Charts(tmp_path / UNTOUCHED, None).of(tmp_path / "Look")


@pytest.mark.parametrize("folder", [UNTOUCHED, "Look"])
@pytest.mark.parametrize(
    ("setting", "name"),
    [
        ({"HasCrop": "True", "CropBottom": "0.998"}, "a crop"),
        ({"CropAngle": "-0.1"}, "a crop"),
        ({"PerspectiveScale": "101"}, "Transform"),
        ({"LensManualDistortionAmount": "+5"}, "Distortion"),
    ],
)
def test_a_chart_that_says_its_pixels_were_moved_is_refused_with_the_setting(
    tmp_path: Path, setting: dict[str, str], name: str, folder: str
) -> None:
    """By a pixel at the bottom, some looks showed nothing but what every real preset shows."""
    with pytest.raises(ExportError, match=f"was exported with {name}") as refusal:
        exported_with(tmp_path, CLEAN | setting, chart_pixels() / 65535, folder)

    assert "export the chart again" in (refusal.value.hint or "")


def test_a_preset_with_tone_settings_is_told_by_their_names(tmp_path: Path) -> None:
    (remark,) = exported_with(tmp_path, TONES, rolled_off(chart_pixels() / 65535)).remarks

    assert "Highlights, Shadows and Remove Chromatic Aberration" in remark
    assert "crop" not in remark


def test_a_chart_that_depends_on_place_for_no_named_reason_stands_out(tmp_path: Path) -> None:
    """Sharpening for the screen belongs to the export, and the file does not name it."""
    (remark,) = exported_with(tmp_path, CLEAN, sharpened(0.4)(chart_pixels() / 65535)).remarks

    assert "names no setting that does so" in remark
    assert "Output Sharpening" in remark


def test_a_chart_without_the_helper_preset_says_which_setting_was_left(tmp_path: Path) -> None:
    """A slight one leaves too little in the pixels to be seen there."""
    remarks = exported_with(
        tmp_path, TONES | {"PostCropVignetteAmount": "-3"}, vignetted(0.03)(chart_pixels() / 65535)
    ).remarks

    assert len(remarks) == 1
    assert "was exported with Vignetting" in remarks[0]


@looks
def test_a_chart_that_strong_tones_spoilt_is_left_out_and_said(tmp_path: Path, look: Look) -> None:
    """Two of ten real presets are like that. Their photos are as good as any (ADR-0052)."""
    chart = exported_with(tmp_path, TONES, strong_tones(look(chart_pixels() / 65535)))

    assert chart.lut is None, "nothing of a chart that may be damaged gets into the LUT"
    (remark,) = chart.remarks
    assert "from the photos alone, without its chart" in remark
    assert "Highlights, Shadows and Remove Chromatic Aberration can do that" in remark
    assert "If they are not, look for a crop, Output Sharpening or a Watermark" in remark
    assert "A colour that no photo shows is a guess" in remark


@pytest.mark.parametrize(
    "settings",
    [
        CLEAN,
        CLEAN | {"AutoLateralCA": "1"},
        TONES | {"GrainAmount": "20"},
        TONES | {"HasCrop": "True"},
        TONES | {"AlreadyApplied": "False"},
    ],
    ids=["none", "fringes alone", "grain too", "a crop too", "not applied"],
)
def test_the_same_chart_is_refused_when_its_file_does_not_put_it_down_to_tones(
    tmp_path: Path, settings: dict[str, str]
) -> None:
    with pytest.raises(ExportError):
        exported_with(tmp_path, settings, strong_tones(chart_pixels() / 65535))


@pytest.mark.parametrize(
    "distort",
    [
        grainy,
        lambda picture: picture[:, ::-1],
        lambda picture: picture[::-1],
        lambda picture: np.rot90(picture),
        lambda picture: picture[::-1, ::-1],
    ],
    ids=["grain", "mirror", "upside down", "quarter turn", "half a turn"],
)
def test_strong_tones_excuse_no_other_fault(tmp_path: Path, distort: Distortion) -> None:
    """The photos were exported the same way, so they are not to be trusted either."""
    with pytest.raises(ExportError):
        exported_with(tmp_path, TONES, distort(strong_tones(chart_pixels() / 65535)))


def test_a_refusal_says_that_strong_tones_may_be_the_cause(tmp_path: Path) -> None:
    with pytest.raises(ExportError, match="moved or mixed") as refusal:
        exported_with(tmp_path, TONES, grainy(chart_pixels() / 65535))

    assert "but Highlights, Shadows and Remove Chromatic Aberration" in (refusal.value.hint or "")


def test_settings_that_were_never_applied_say_nothing_about_the_pixels(tmp_path: Path) -> None:
    """The editor can also save its settings beside the pixels of the file it was given."""
    unapplied = TONES | {"AlreadyApplied": "False", "HasCrop": "True", "GrainAmount": "20"}

    assert exported_with(tmp_path, unapplied, rolled_off(chart_pixels() / 65535)).remarks == (
        DEPENDS_ON_PLACE,
    )


def test_a_refused_chart_with_no_preset_is_not_put_down_to_a_preset(tmp_path: Path) -> None:
    with pytest.raises(ExportError, match="moved or mixed") as refusal:
        exported_with(tmp_path, TONES, blurred(chart_pixels() / 65535), UNTOUCHED)

    assert "this preset" not in (refusal.value.hint or "")


@pytest.mark.parametrize("content", [b"<x", b"", b"<!DOCTYPE x><x/>", b"<x/>"])
def test_settings_that_cannot_be_read_are_as_good_as_none(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / CHART_NAME
    tags = [(700, "B", len(content), content, True)] if content else []
    tifffile.imwrite(path, chart_pixels(), photometric="rgb", metadata=None, extratags=tags)

    assert settings_of(path) is None


def test_settings_of_an_absurd_size_are_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tiff_module, "_LARGEST_XMP", 100)
    path = tmp_path / CHART_NAME
    for size, expected in ((100, 100), (101, 0)):
        tags = [(700, "B", size, b"x" * size, True)]
        tifffile.imwrite(path, chart_pixels(), photometric="rgb", metadata=None, extratags=tags)
        assert len(tiff_module.read_xmp(path)) == expected


@looks
def test_a_chart_turned_upside_down_is_refused_and_a_negative_is_named(
    tmp_path: Path, look: Look
) -> None:
    with pytest.raises(ExportError, match="half a turn") as refusal:
        distorted(tmp_path, "Look", look(chart_pixels() / 65535)[::-1, ::-1])

    assert "negative" in str(refusal.value)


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
    chart = distorted(tmp_path, "Look", look(chart_pixels() / 65535))

    np.testing.assert_allclose(start_of(chart).table, look(Lut.identity(64).table), atol=0.001)
    assert chart.remarks == ()
