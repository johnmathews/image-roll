"""Reading the colour table a creative profile carries."""

from __future__ import annotations

import os
import tracemalloc
from pathlib import Path
from xml.sax.saxutils import quoteattr

import numpy as np
import pytest

from image_roll.lut.apply import sample
from image_roll.lut.cube import Lut
from image_roll.lut.errors import ProfileError
from image_roll.lut.profile import read_profile
from tests.lut.colours import film_look, lut_of, reference
from tests.lut.profiles import (
    ADOBE_RGB,
    CURVE_1_8,
    CURVE_2_2,
    CURVE_SRGB,
    P3,
    PROPHOTO,
    as_text,
    binary,
    settings_for,
    write_profile,
    xmp,
)

ENV_PROFILES = "IMAGE_ROLL_TEST_PROFILES_DIR"


@pytest.mark.parametrize("size", [2, 16, 25, 32])
def test_a_table_is_read_as_it_was_written(tmp_path: Path, size: int) -> None:
    lut = lut_of(size)

    profile = read_profile(write_profile(tmp_path / "look.xmp", binary(lut)))

    np.testing.assert_allclose(profile.table.table, lut.table, atol=1 / 65535)
    assert profile.table.title == "Quiet film"
    assert (profile.primaries, profile.curve) == ("sRGB", "sRGB")
    assert profile.left_out == ()


def test_an_srgb_table_is_the_lut(tmp_path: Path) -> None:
    profile = read_profile(write_profile(tmp_path / "look.xmp", binary(lut_of(16))))

    assert profile.to_lut() is profile.table


@pytest.mark.parametrize(
    ("primaries", "curve", "space", "gamma"),
    [
        (ADOBE_RGB, CURVE_2_2, "Adobe RGB (1998)", 2.2),
        (PROPHOTO, CURVE_1_8, "ProPhoto RGB", 1.8),
    ],
)
def test_a_table_in_another_space_is_brought_to_srgb(
    tmp_path: Path, primaries: int, curve: int, space: str, gamma: float
) -> None:
    """Compared with colour-science converting there and back around the look itself."""
    data = binary(lut_of(32), primaries=primaries, curve=curve)
    lut = read_profile(write_profile(tmp_path / "look.xmp", data)).to_lut()
    srgb, other = reference.RGB_COLOURSPACES["sRGB"], reference.RGB_COLOURSPACES[space]
    colours = np.random.default_rng(5).random((20_000, 3)) * 0.96 + 0.02

    there = reference.RGB_to_RGB(srgb.cctf_decoding(colours), srgb, other)
    looked = film_look(np.maximum(there, 0) ** (1 / gamma))
    back = reference.RGB_to_RGB(looked**gamma, other, srgb)
    expected = srgb.cctf_encoding(np.clip(back, 0, 1))

    assert np.abs(sample(lut, colours) - expected).mean() < 0.002


def test_an_identity_table_in_another_space_is_the_identity(tmp_path: Path) -> None:
    data = binary(Lut.identity(32), primaries=ADOBE_RGB, curve=CURVE_2_2)

    lut = read_profile(write_profile(tmp_path / "look.xmp", data)).to_lut()

    np.testing.assert_allclose(lut.table, Lut.identity(lut.size).table, atol=0.002)


def test_settings_beside_the_table_are_named(tmp_path: Path) -> None:
    curve = "<crs:ToneCurvePV2012><rdf:Seq>{}</rdf:Seq></crs:ToneCurvePV2012>"
    straight = curve.format("<rdf:li>0, 0</rdf:li><rdf:li>255, 255</rdf:li>")
    bent = curve.format("<rdf:li>0, 20</rdf:li><rdf:li>255, 255</rdf:li>")
    settings = settings_for(
        binary(lut_of(4)), LookTable="ABC", Saturation="+12", Exposure2012="0.00", Texture="0"
    )
    path = tmp_path / "look.xmp"

    path.write_text(xmp(settings, inside=straight))
    assert read_profile(path).left_out == ("LookTable", "Saturation")
    path.write_text(xmp(settings, inside=bent))
    assert read_profile(path).left_out == ("LookTable", "Saturation", "ToneCurvePV2012")


def test_a_table_held_as_an_element_is_read(tmp_path: Path) -> None:
    settings = settings_for(binary(lut_of(4)))
    name = next(key for key in settings if key.startswith("Table_"))
    text = settings.pop(name)
    path = tmp_path / "look.xmp"
    path.write_text(xmp(settings, inside=f"<crs:{name}>{text}</crs:{name}>"))

    np.testing.assert_allclose(read_profile(path).table.table, lut_of(4).table, atol=1 / 65535)


# --- what is refused -----------------------------------------------------------------------


def refusal(path: Path) -> ProfileError:
    with pytest.raises(ProfileError) as caught:
        read_profile(path)
    assert path.name in caught.value.message
    assert caught.value.hint
    return caught.value


def test_a_preset_of_sliders_is_sent_to_the_chart(tmp_path: Path) -> None:
    path = tmp_path / "preset.xmp"
    path.write_text(xmp({"PresetType": "Normal", "Exposure2012": "+0.50"}))

    error = refusal(path)

    assert "holds no colour table" in error.message
    assert error.hint is not None and "chart" in error.hint


def test_a_table_kept_in_another_file_is_said_to_be_missing(tmp_path: Path) -> None:
    path = tmp_path / "preset.xmp"
    path.write_text(xmp({"RGBTable": "0" * 32}))

    assert "does not hold it" in refusal(path).message


def test_a_table_that_does_not_match_its_fingerprint_is_refused(tmp_path: Path) -> None:
    settings = settings_for(binary(lut_of(4)))
    name = next(key for key in settings if key.startswith("Table_"))
    settings[name] = as_text(binary(Lut.identity(4)))
    path = tmp_path / "look.xmp"
    path.write_text(xmp(settings))

    assert "damaged" in refusal(path).message


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"short",
        binary(lut_of(4))[:-1],
        binary(lut_of(4)) + bytes(9),
        binary(lut_of(4), dimensions=1),
        bytes(4) + binary(lut_of(4))[4:],
        binary(lut_of(33)),
    ],
)
def test_a_table_of_an_unknown_form_is_refused(tmp_path: Path, data: bytes) -> None:
    assert "in a form" in refusal(write_profile(tmp_path / "look.xmp", data)).message


def test_a_table_its_maker_marked_not_to_be_copied_is_refused(tmp_path: Path) -> None:
    data = binary(lut_of(4), flags=1)

    assert "must not be copied" in refusal(write_profile(tmp_path / "look.xmp", data)).message


@pytest.mark.parametrize(("primaries", "curve"), [(P3, CURVE_SRGB), (99, CURVE_SRGB), (0, 0)])
def test_a_colour_space_that_was_never_checked_is_refused(
    tmp_path: Path, primaries: int, curve: int
) -> None:
    data = binary(lut_of(4), primaries=primaries, curve=curve)

    assert "colour space" in refusal(write_profile(tmp_path / "look.xmp", data)).message


@pytest.mark.parametrize("amount", ["0.75", "2", "much"])
def test_a_table_used_at_part_strength_is_refused(tmp_path: Path, amount: str) -> None:
    path = write_profile(tmp_path / "look.xmp", binary(lut_of(4)), RGBTableAmount=amount)

    assert "strength" in refusal(path).message


@pytest.mark.parametrize("amount", ["0.5", "1.5"])
def test_a_profile_a_preset_uses_at_part_strength_is_refused(tmp_path: Path, amount: str) -> None:
    """A preset holds its profile as a Look, with the strength beside it."""
    look = settings_for(binary(lut_of(4)))
    attributes = " ".join(f"crs:{key}={quoteattr(value)}" for key, value in look.items())
    inside = f"""<crs:Look><rdf:Description crs:Name="Quiet film" crs:Amount="{amount}">
      <crs:Parameters><rdf:Description {attributes}/></crs:Parameters>
    </rdf:Description></crs:Look>"""
    path = tmp_path / "preset.xmp"

    path.write_text(xmp({"PresetType": "Normal"}, inside=inside))
    assert "strength" in refusal(path).message

    path.write_text(xmp({"PresetType": "Normal"}, inside=inside.replace(amount, "1.000000")))
    np.testing.assert_allclose(read_profile(path).table.table, lut_of(4).table, atol=1 / 65535)


@pytest.mark.parametrize("claimed_size", [None, 1000])
def test_a_small_file_cannot_unpack_into_a_large_one(
    tmp_path: Path, claimed_size: int | None
) -> None:
    """Neither when it says how large it is, nor when it says less."""
    settings = {"RGBTable": "0" * 32}
    settings[f"Table_{'0' * 32}"] = as_text(bytes(200_000_000), claimed_size=claimed_size)
    path = tmp_path / "look.xmp"
    path.write_text(xmp(settings))

    tracemalloc.start()
    try:
        assert "in a form" in refusal(path).message
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()

    assert peak < 20_000_000


@pytest.mark.parametrize(
    "text",
    [
        "",
        "not XML",
        "<open>",
        '<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]><x>&b;</x>',
        '<?xml version="1.0" encoding="foo"?><x/>',
        '<?xml version="1.0" encoding="shift_jis"?><x/>',
        '<?xml version="1.0" encoding="undefined"?><x/>',
        '<!DOCTYPE x SYSTEM "file:///etc/hosts"><x/>',
    ],
)
def test_xml_that_is_broken_or_declares_entities_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "look.xmp"
    path.write_text(text)

    assert "not an .xmp file" in refusal(path).message


def test_an_enormous_file_is_not_read(tmp_path: Path) -> None:
    path = tmp_path / "look.xmp"
    with path.open("wb") as file:
        file.truncate(100_000_000)

    assert "too large" in refusal(path).message


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    assert "cannot be read" in refusal(tmp_path / "none.xmp").message


@pytest.mark.skipif(ENV_PROFILES not in os.environ, reason=f"{ENV_PROFILES} names no folder")
def test_every_installed_profile_is_read_or_refused_in_words() -> None:
    """Opt-in: the real profiles an editor installed. Each table's name is its own checksum."""
    read = 0
    for path in Path(os.environ[ENV_PROFILES]).rglob("*.xmp"):
        try:
            lut = read_profile(path).to_lut()
        except ProfileError:
            continue
        assert np.isfinite(lut.table).all()
        read += 1
    assert read > 0
