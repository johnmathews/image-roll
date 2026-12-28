"""The pixels of a finished photo: those that the Edit view shows, at full size."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image, ImageCms

from image_roll.catalogue.edit import Crop, Edit, checked
from image_roll.catalogue.finished import Frozen, FrozenOriginal, Lies
from image_roll.catalogue.look import NO_LOOK, Look
from image_roll.catalogue.look import checked as checked_look
from image_roll.catalogue.models import FileKind
from image_roll.config import Settings
from image_roll.edit.finish import edited, finished, shape_of, turned_edit
from image_roll.edit.reshape import reshaped
from image_roll.edit.shape import Rect, cut
from image_roll.edit.tones import ends_of
from image_roll.finished import picture as picture_module
from image_roll.finished.picture import NoPictureError, Source, in_eight_bits, write_picture
from image_roll.lut.colour import is_srgb
from image_roll.lut.cube import Lut, write_cube
from image_roll.lut.errors import LutError
from image_roll.lut.matching import Camera
from image_roll.lut.own_change import Part, Rule, tones_of
from image_roll.presets.fitted import Fitted
from image_roll.preview_cache import REDUCED_RAWS, cache_file
from image_roll.render.reduced import MAGIC, Measured, reduced
from image_roll.web.picture import FromPreview, FromRaw, Wanted, drawn, stamp_of
from scripts import edit_drawing_cases as script
from tests.edit.test_place import jpg_of, raw_of
from tests.lut.scenes import scene as made_up
from tests.presets.luts import sha256_of
from tests.render.stub import write_tiff

type Pixels = NDArray[np.uint16]
type Bytes = NDArray[np.uint8]

FILE: dict[str, Any] = json.loads(script.FILE.read_text(encoding="utf-8"))
RAW = FrozenOriginal("1" * 64, "A.RAF", FileKind.RAW)
JPG = FrozenOriginal("2" * 64, "A.JPG", FileKind.RENDERED)
RULE = Rule(Part(-2.0, 1.5, 0.3, 0.1), Part(1.5, 0.8, -0.1, 0.05))
LOOK = Look(shadows=15, midtone_contrast=20, darkest=8, black_point=40, white_point=30)
TURNED = Edit(preset="Warm", exposure=4, shadows=10, points=((60, 70),), straighten=37, vertical=20)
CROPPED = replace(TURNED, straighten=0, vertical=0, crop=Crop(0.1, 0.05, 0.7, 0.8), ratio="free")


#: Quarter turns, on top of either.
EDITS = [TURNED, CROPPED, turned_edit(TURNED), turned_edit(turned_edit(turned_edit(CROPPED)))]
EDIT_NAMES = ["turned", "cropped", "turned and a quarter", "cropped and three quarters"]


def frozen(edit: Edit, original: FrozenOriginal = RAW, **changes: Any) -> Frozen:
    return Frozen(edit, original.sha256, (original,), **changes)


def waves(height: int, width: int) -> Pixels:
    """A picture with something else in each row and column, and no hard edges."""
    down, across = np.mgrid[0:height, 0:width] / max(height, width)
    bands = [np.sin(across * a + down * b) for a, b in ((31, 14), (17, 40), (50, 9))]
    return np.asarray(np.rint((0.5 + 0.45 * np.stack(bands, axis=-1)) * 65535), dtype=np.uint16)


def rendered(tmp_path: Path, pixels: Pixels) -> Path:
    path = tmp_path / "render.tif"
    write_tiff(path, pixels)
    return path


@pytest.fixture
def warm(tmp_path: Path) -> Path:
    cube = tmp_path / "warm.cube"
    write_cube(cube, Lut(Lut.identity(17).table ** 0.8))
    return cube


def in_bytes(pixels: Pixels) -> Bytes:
    return np.asarray((pixels.astype(np.uint32) + 128) // 257, dtype=np.uint8)


# --- the same as the Edit view -----------------------------------------------------------------


@pytest.mark.parametrize("case", FILE["cases"], ids=lambda case: case["name"])
def test_it_is_what_the_browser_draws(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: dict[str, Any]
) -> None:
    """The cases that the browser's drawing is held to, by way of the files a photo is made of."""
    given = FILE["pictures"][case["picture"]]
    pixels = np.array(given["values"], dtype=np.uint16).reshape(given["height"], given["width"], 3)
    edit, entry = checked(case["document"]), case["drawn_with"]
    if entry is None:
        path = tmp_path / "photo.png"
        Image.fromarray((pixels // 257).astype(np.uint8)).save(path)
        ours = in_eight_bits(Source(path, is_render=False), frozen(edit, JPG))
    else:
        rule, tones = script._always(entry["stops"], entry["contrast"])
        monkeypatch.setattr(picture_module, "tones_of", lambda _: tones)
        lut = None
        if entry["lut"] is not None:
            write_cube(tmp_path / "x.cube", script.LUTS[entry["lut"]])
            lut = (tmp_path / "x.cube").read_bytes()
        frame = frozen(edit, look=checked_look(entry["look"]), rule=rule.to_json())
        ours = in_eight_bits(Source(rendered(tmp_path, pixels), True, lut), frame)
    out = np.array(case["out"], dtype=np.uint16).reshape(pixels.shape)
    expected = reshaped(out, cut(shape_of(edit), (given["width"], given["height"])))

    assert ours.shape == expected.shape
    # One tone of 255: a value half way between two may be rounded to either.
    assert np.abs(ours.astype(int) - in_bytes(expected)).max() <= 1


@pytest.mark.parametrize("edit", EDITS, ids=EDIT_NAMES)
@pytest.mark.parametrize("place", [None, Rect(0.02, 0.01, 0.96, 0.98)])
def test_it_is_the_picture_that_the_app_shows_of_the_same_size(
    settings: Settings, tmp_path: Path, warm: Path, edit: Edit, place: Rect | None
) -> None:
    """A RAW small enough to be shown at its own size: every pixel is the app's."""
    pixels = waves(400, 600)
    reduced_picture = cache_file(settings, REDUCED_RAWS, "r", "a" * 64, "rgb16")
    reduced_picture.parent.mkdir(parents=True)
    sizes = b"".join(number.to_bytes(4, "little") for number in (600, 400))
    reduced_picture.write_bytes(MAGIC + sizes + pixels.astype("<u2").tobytes())
    camera = tmp_path / "camera.jpg"
    Image.new("RGB", (160, 90)).save(camera)
    source = FromRaw(
        reduced_picture,
        (1, 1),
        Measured(tones_of(pixels), place),
        camera,
        stamp_of(camera),
        Fitted("Warm", Camera("a", "b"), "r", RULE, warm, sha256_of(warm)),
        LOOK,
    )
    shown = in_bytes(drawn(Wanted("r", "a" * 64, edit, source)))

    lies = Lies(measured=True)
    if place is not None:
        found = (place.left, place.top, place.width, place.height)
        lies = Lies(measured=True, camera_size=(160, 90), place=found)
    ours = in_eight_bits(
        Source(rendered(tmp_path, pixels), True, warm.read_bytes()),
        frozen(edit, look=LOOK, rule=RULE.to_json(), lies=lies),
    )
    assert np.array_equal(ours, shown)


def test_a_crop_of_the_jpg_lies_in_the_frame_of_the_raw(settings: Settings, tmp_path: Path) -> None:
    path = tmp_path / "photo.png"
    Image.fromarray(in_bytes(waves(90, 160))).save(path)
    edit = Edit(crop=Crop(0.25, 0.25, 0.5, 0.5), ratio="free", straighten=20)
    source = FromPreview(path, (1, 1), (160, 120))
    shown = in_bytes(drawn(Wanted("r", "a" * 64, edit, source)))
    ours = in_eight_bits(
        Source(path, is_render=False), frozen(edit, JPG, lies=Lies(raw_size=(1600, 1200)))
    )
    assert np.abs(ours.astype(int) - shown).max() <= 1


def test_the_ends_are_those_of_the_picture_that_the_edit_view_had(tmp_path: Path) -> None:
    """Fine dark grain is averaged away in the reduced picture. Were the darkest tone read from
    the full one, the photo would come out another way than it was shown."""
    pixels = (waves(1300, 4200) // 2 + 15_000).astype(np.uint16)
    pixels[::16, ::16] = 0
    edit = Edit(black_point=100)
    ours = in_eight_bits(Source(rendered(tmp_path, pixels), True), frozen(edit))
    of_the_small, of_the_full = (ends_of(finished(each)) for each in (reduced(pixels), pixels))
    assert of_the_small != of_the_full
    expected = in_bytes(edited(pixels, edit, look=NO_LOOK, ends=of_the_small))
    assert np.array_equal(ours, expected)


def test_two_files_nobody_compared_are_compared_when_the_photo_is_made(tmp_path: Path) -> None:
    """The roll was approved without a reduced picture: the camera's edge is still the one kept."""
    whole = made_up(4)
    raw, seen = raw_of(whole), jpg_of(whole, Rect(0, 0.078125, 1, 0.84375), (1200, 675))
    camera = tmp_path / "camera.jpg"
    Image.fromarray(seen).save(camera, quality=95)
    source = Source(rendered(tmp_path, raw), True, camera=camera)
    ours = in_eight_bits(source, frozen(Edit(black_point=0)))
    alone = in_eight_bits(replace(source, camera=None), frozen(Edit(black_point=0)))
    assert alone.shape[:2] == raw.shape[:2]
    height, width = ours.shape[:2]
    assert (abs(width - 1200) <= 2, abs(height - 675) <= 2) == (True, True)
    # Nothing alike: the whole RAW is the frame then, as in the Edit view.
    Image.new("RGB", (1200, 675), (128, 128, 128)).save(camera)
    assert in_eight_bits(source, frozen(Edit(black_point=0))).shape == alone.shape


# --- the strips --------------------------------------------------------------------------------


@pytest.mark.parametrize("edit", EDITS, ids=EDIT_NAMES)
@pytest.mark.parametrize("strip", [picture_module.STRIP, 61])
def test_the_strips_give_the_pixels_of_the_whole(
    tmp_path: Path, warm: Path, edit: Edit, strip: int
) -> None:
    """The picture is so high that edges of strips, of the photo's and of the result's, lie inside
    the crop."""
    pixels = waves(1300, 700)
    source = Source(rendered(tmp_path, pixels), True, warm.read_bytes())
    frame = frozen(edit, look=LOOK, rule=RULE.to_json())
    in_one_go = in_eight_bits(source, frame, strip=10_000)
    assert max(in_one_go.shape) > 2 * picture_module.STRIP - 100
    assert np.array_equal(in_eight_bits(source, frame, strip=strip), in_one_go)


# --- the camera's JPG and HEIC -----------------------------------------------------------------


def test_a_photo_on_its_side_comes_out_upright(tmp_path: Path) -> None:
    upright = Image.fromarray(in_bytes(waves(300, 200)))
    exif = Image.Exif()
    exif[0x0112] = 6
    path = tmp_path / "side.png"
    upright.transpose(Image.Transpose.ROTATE_90).save(path, exif=exif)
    ours = in_eight_bits(Source(path, is_render=False), frozen(Edit(ratio="1:1"), JPG))
    assert np.array_equal(ours, np.asarray(upright)[50:250])
    # A person's own turn comes on top of the camera's, and once.
    ours = in_eight_bits(Source(path, is_render=False), frozen(Edit(turn=1), JPG))
    assert np.array_equal(ours, np.rot90(np.asarray(upright), -1))


def test_a_wide_colour_space_becomes_srgb_and_an_odd_profile_counts_as_none(
    tmp_path: Path,
) -> None:
    photo, path = Image.fromarray(in_bytes(waves(60, 90))), tmp_path / "photo.png"
    edit = frozen(Edit(ratio="1:1"), JPG)

    def made(profile: bytes | None) -> Bytes:
        photo.save(path, icc_profile=profile)
        return in_eight_bits(Source(path, is_render=False), edit)

    plain = made(None)
    same = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    assert np.abs(made(same).astype(int) - plain).max() <= 2
    assert np.array_equal(made(b"no profile"), plain)


def test_a_grey_photo_of_16_bits_is_not_clipped_to_white(tmp_path: Path) -> None:
    path = tmp_path / "grey.png"
    Image.fromarray(np.full((40, 60), 32768, dtype=np.uint16)).save(path)
    ours = in_eight_bits(Source(path, is_render=False), frozen(Edit(ratio="1:1"), JPG))
    assert set(np.unique(ours)) == {128}


def test_a_photo_that_cannot_be_decoded_is_told(tmp_path: Path) -> None:
    path = tmp_path / "photo.jpg"
    path.write_bytes(b"no photo")
    with pytest.raises(NoPictureError, match="cannot identify"):
        in_eight_bits(Source(path, is_render=False), frozen(Edit(ratio="1:1"), JPG))


@pytest.mark.parametrize("read", ["render", "photo"])
def test_a_disk_that_fails_is_no_damaged_photo(tmp_path: Path, read: str) -> None:
    source = Source(tmp_path / "gone", is_render=read == "render")
    with pytest.raises(FileNotFoundError):
        in_eight_bits(source, frozen(Edit(exposure=1)))


def test_a_disk_that_stops_in_the_middle_of_a_render_is_no_damaged_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """numpy takes the error for the end of the file, so what comes out first is a short render."""
    path = rendered(tmp_path, waves(40, 60))
    path.write_bytes(path.read_bytes()[:500])
    opened = Path.open

    class Failing(io.RawIOBase):
        def readinto(self, buffer: object) -> int:
            raise OSError(5, "Input/output error")

        def readable(self) -> bool:
            return True

    def fails(self: Path, *args: Any, **kwargs: Any) -> Any:
        return Failing() if self == path else opened(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fails)
    with pytest.raises(OSError, match="Input/output error"):
        in_eight_bits(Source(path, True), frozen(Edit(exposure=1)))


def test_a_damaged_render_or_lut_is_told(tmp_path: Path) -> None:
    path = rendered(tmp_path, waves(40, 60))
    with pytest.raises(LutError):
        in_eight_bits(Source(path, True, b"no LUT"), frozen(Edit(exposure=1)))
    path.write_bytes(path.read_bytes()[:500])
    with pytest.raises(LutError):
        in_eight_bits(Source(path, True), frozen(Edit(exposure=1)))


# --- the file ----------------------------------------------------------------------------------


def test_the_file_is_a_jpeg_with_whole_colours_in_srgb(tmp_path: Path) -> None:
    target = tmp_path / "photo.jpg"
    size = write_picture(
        Source(rendered(tmp_path, waves(200, 300)), True), frozen(Edit(exposure=1)), target
    )
    with Image.open(target) as image:
        assert (image.format, image.size, size) == ("JPEG", (300, 200), (300, 200))
        assert is_srgb(image.info["icc_profile"])
        # No colour of two pixels is kept as one.
        assert {(h, v) for _, h, v, _ in image.layer} == {(1, 1)}  # type: ignore[attr-defined]
        quantization: Callable[..., Any] = image.quantization  # type: ignore[attr-defined]
    with Image.new("RGB", (8, 8)) as plain:
        plain.save(tmp_path / "95.jpg", quality=95)
    with Image.open(tmp_path / "95.jpg") as image:
        assert image.quantization == quantization  # type: ignore[attr-defined]


def test_an_edit_nobody_can_read_makes_no_picture(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="without an edit"):
        in_eight_bits(Source(tmp_path / "x", True), replace(frozen(Edit()), edit=None))
