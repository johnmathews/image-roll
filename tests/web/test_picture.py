"""The photo with its edit, made from the files of the cache: what the browser drew."""

from __future__ import annotations

import errno
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image, ImageCms

from image_roll.analysis.preview import ProxySize
from image_roll.catalogue.edit import NO_EDIT, Crop, Edit, checked
from image_roll.catalogue.look import Look
from image_roll.catalogue.look import checked as checked_look
from image_roll.config import Settings
from image_roll.edit.finish import cut_of_camera, cut_of_raw, shape_of
from image_roll.edit.reshape import reshaped
from image_roll.edit.shape import NO_SHAPE, WHOLE, Rect, cut
from image_roll.lut.cube import write_cube
from image_roll.lut.matching import Camera
from image_roll.lut.own_change import Tones
from image_roll.presets.fitted import Fitted
from image_roll.preview_cache import EDITED, REDUCED_RAWS, cache_file
from image_roll.render.reduced import MAGIC, Measured
from image_roll.web import picture as picture_module
from image_roll.web.picture import (
    DamagedError,
    FromPreview,
    FromRaw,
    Wanted,
    drawn,
    drop,
    drop_earlier,
    make,
    stamp_of,
)
from scripts import edit_drawing_cases as script
from tests.edit.test_shape import CASES as SHAPES
from tests.edit.test_shape import shape_of as shape_in
from tests.lut.colours import lut_of
from tests.presets.luts import sha256_of

FILE: dict[str, Any] = json.loads(script.FILE.read_text(encoding="utf-8"))
#: Two tones of 255.
TWO_TONES = 2 * 257
TWO_OF_65535 = 2
OWNER = "ab" * 32
ROLL = "2026-12-26_x_01"

type Pixels = NDArray[np.uint16]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(photos_root=tmp_path / "photos")


def in_cache(settings: Settings, name: str) -> Path:
    path = cache_file(settings, REDUCED_RAWS, ROLL, OWNER, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def raw_file(settings: Settings, pixels: Pixels) -> Path:
    height, width = pixels.shape[:2]
    path = in_cache(settings, "rgb16")
    sizes = b"".join(number.to_bytes(4, "little") for number in (width, height))
    path.write_bytes(MAGIC + sizes + pixels.astype("<u2").tobytes())
    return path


def jpg_file(settings: Settings, pixels: Pixels, profile: bytes | None = None) -> Path:
    """The camera's picture as a preview, but with no loss, so that single tones can be compared."""
    path = in_cache(settings, "preview.jpg")
    Image.fromarray((pixels // 257).astype(np.uint8)).save(path, "PNG", icc_profile=profile)
    return path


def from_raw(settings: Settings, pixels: Pixels, edit: Edit, **changes: Any) -> Wanted:
    source = FromRaw(
        raw_file(settings, pixels), (1, 1), Measured(Tones(1, 0), WHOLE), None, None, None
    )
    return Wanted(ROLL, OWNER, edit, replace(source, **changes))


def from_jpg(settings: Settings, pixels: Pixels, edit: Edit, **changes: Any) -> Wanted:
    source = FromPreview(jpg_file(settings, pixels, **changes), (1, 1), None)
    return Wanted(ROLL, OWNER, edit, source)


def noise(width: int, height: int) -> Pixels:
    values = np.random.default_rng(3).integers(0, 256, (height, width, 3)) * 257
    return values.astype(np.uint16)


# --- the same as the browser's ---------------------------------------------------------------


@pytest.mark.parametrize("case", FILE["cases"], ids=lambda case: case["name"])
def test_it_is_what_the_browser_draws(
    settings: Settings, tmp_path: Path, case: dict[str, Any]
) -> None:
    """The cases the browser's drawing is held to, by way of the files of the cache."""
    given = FILE["pictures"][case["picture"]]
    pixels = np.array(given["values"], dtype=np.uint16).reshape(given["height"], given["width"], 3)
    edit, entry = checked(case["document"]), case["drawn_with"]
    if entry is None:
        wanted = from_jpg(settings, pixels, edit)
    else:
        rule, tones = script._always(entry["stops"], entry["contrast"])
        fitted = None
        if entry["lut"] is not None:
            cube = tmp_path / "preset.cube"
            write_cube(cube, script.LUTS[entry["lut"]])
            fitted = Fitted("Warm", Camera("a", "b"), "r", rule, cube, sha256_of(cube))
        wanted = from_raw(
            settings,
            pixels,
            edit,
            measured=Measured(tones, WHOLE),
            fitted=fitted,
            look=checked_look(entry["look"]),
        )
    out = np.array(case["out"], dtype=np.uint16).reshape(pixels.shape)
    size = (given["width"], given["height"])
    expected = reshaped(out, cut(shape_of(edit), size))

    ours = drawn(wanted)

    assert ours.shape == expected.shape
    # Within two tones of 255 is asked for. The steps are the same ones, so it is far closer.
    assert np.abs(ours.astype(np.int64) - expected).max() <= TWO_OF_65535


@pytest.mark.parametrize("case", SHAPES, ids=lambda case: case["name"])
def test_each_file_is_cut_as_the_browser_cuts_it(case: dict[str, Any]) -> None:
    shape, raw, camera = shape_in(case["shape"]), tuple(case["raw"]), tuple(case["camera"])
    if case["file"] == "camera":
        ours = cut_of_camera(shape, camera, raw)
    else:
        ours = cut_of_raw(shape, raw, camera, Rect(**case["place"]))
    assert [ours.width, ours.height] == case["size"]
    assert np.abs(np.array(ours.corners) - np.array(case["corners"])).max() < 0.01


def test_a_raw_that_cannot_be_lined_up_is_its_own_frame() -> None:
    crop = replace(NO_SHAPE, crop=Rect(0.25, 0.25, 0.5, 0.5), ratio="free")
    for camera, place in (((1600, 900), None), (None, WHOLE)):
        ours = cut_of_raw(crop, (1200, 800), camera, place)
        assert (ours.width, ours.height, ours.corners[0]) == (600, 400, (300, 200))


def test_the_raw_is_cut_where_it_lies_beside_the_jpg(settings: Settings) -> None:
    """A JPG of 16:9 and no crop: the RAW shows the JPG's part."""
    camera = in_cache(settings, "preview.jpg")
    Image.new("RGB", (160, 90)).save(camera, "JPEG")
    pixels = noise(160, 120)
    ours = drawn(from_raw(settings, pixels, Edit(shadows=0), camera=camera))
    assert np.array_equal(ours, pixels[15:105])


def test_a_photo_in_another_colour_space_is_drawn_in_srgb(settings: Settings) -> None:
    lab = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    pixels = noise(30, 20)
    same = drawn(from_jpg(settings, pixels, Edit(ratio="1:1"), profile=lab))
    assert np.abs(same.astype(np.int64) - pixels[:, 5:25]).max() <= TWO_TONES
    # One that nobody can read counts as none.
    odd = drawn(from_jpg(settings, pixels, Edit(ratio="1:1"), profile=b"no profile"))
    assert np.array_equal(odd, pixels[:, 5:25])


# --- the files -------------------------------------------------------------------------------


def test_both_sizes_are_made_and_the_earlier_ones_go(settings: Settings) -> None:
    pixels = np.full((1500, 2048, 3), 30000, dtype=np.uint16)
    first = from_raw(settings, pixels, Edit(exposure=3))
    second = from_raw(settings, pixels, Edit(exposure=3, crop=Crop(0, 0, 0.5, 0.5), ratio="free"))
    make(settings, first)
    folder = first.file(settings, ProxySize.PREVIEW).parent
    assert folder == settings.previews / EDITED / ROLL
    # Another photo of the roll, whose files stay.
    other = folder / f"{'cd' * 32}.0123456789abcdef.preview.jpg"
    other.write_bytes(b"other")

    make(settings, second)

    assert set(folder.iterdir()) == {other, *(second.file(settings, size) for size in ProxySize)}
    sizes = {}
    for size in ProxySize:
        with Image.open(second.file(settings, size)) as image:
            assert image.format == "JPEG"
            sizes[size] = image.size
    assert sizes == {ProxySize.PREVIEW: (1024, 750), ProxySize.THUMBNAIL: (640, 469)}

    drop_earlier(settings, ROLL, OWNER)
    assert set(folder.iterdir()) == {other}


def test_dropping_the_last_one_takes_the_folder_too(settings: Settings) -> None:
    wanted = from_raw(settings, noise(30, 20), Edit(exposure=3))
    make(settings, wanted)
    drop(settings, wanted)
    drop(settings, wanted)  # Nothing there is no failure.
    drop_earlier(settings, ROLL, OWNER)
    assert not wanted.file(settings, ProxySize.PREVIEW).parent.exists()


def test_a_write_that_fails_leaves_nothing(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    wanted = from_raw(settings, noise(30, 20), Edit(exposure=3))

    def full(self: Path, target: Path) -> Path:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "replace", full)
    with pytest.raises(OSError, match="No space"):
        make(settings, wanted)
    assert list(wanted.file(settings, ProxySize.PREVIEW).parent.iterdir()) == []


@pytest.mark.parametrize("which", ["picture", "camera", "lut", "preview"])
def test_a_damaged_file_is_told(settings: Settings, tmp_path: Path, which: str) -> None:
    pixels, broken = noise(30, 20), in_cache(settings, "broken")
    broken.write_bytes(b"no picture")
    cube = tmp_path / "preset.cube"
    cube.write_text("no LUT")
    fitted = Fitted("Warm", Camera("a", "b"), "r", None, cube, "0" * 64)
    wanted = {
        "picture": from_raw(settings, pixels, Edit(exposure=3), picture=broken),
        "camera": from_raw(settings, pixels, Edit(exposure=3), camera=broken),
        "lut": from_raw(settings, pixels, Edit(exposure=3), fitted=fitted),
        "preview": Wanted(ROLL, OWNER, NO_EDIT, FromPreview(broken, (1, 1), None)),
    }[which]
    with pytest.raises(DamagedError):
        make(settings, wanted)
    assert not wanted.file(settings, ProxySize.PREVIEW).exists()


@pytest.mark.parametrize("which", ["picture", "camera", "lut", "preview"])
@pytest.mark.parametrize("error", [errno.EIO, errno.EMFILE, errno.ENOENT])
def test_an_error_of_the_disk_is_never_taken_for_damage(
    settings: Settings, tmp_path: Path, which: str, error: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    pixels, camera, cube = noise(30, 20), in_cache(settings, "camera.jpg"), tmp_path / "x.cube"
    Image.new("RGB", (30, 20)).save(camera, "JPEG")
    write_cube(cube, lut_of(3))
    sha256 = hashlib.sha256(cube.read_bytes()).hexdigest()
    fitted = Fitted("Warm", Camera("a", "b"), "r", None, cube, sha256)
    wanted = from_raw(settings, pixels, Edit(exposure=3), camera=camera, fitted=fitted)
    if which == "preview":
        wanted = Wanted(ROLL, OWNER, NO_EDIT, FromPreview(camera, (1, 1), None))
    source = wanted.source
    failing = {"picture": source.picture, "camera": camera, "lut": cube, "preview": camera}[which]
    real = Path.open

    def opened(self: Path, *args: Any, **more: Any) -> Any:
        file = real(self, *args, **more)
        if self != failing or "w" in (args[0] if args else more.get("mode", "r")):
            return file
        if error != errno.EIO:
            file.close()
            raise OSError(error, "cannot be opened", str(self))
        return Failing(file)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", opened)
        with pytest.raises(OSError) as raised:
            make(settings, wanted)
        assert raised.value.errno == error
    make(settings, wanted)


class Failing:
    """An open file on a disk that gives its first bytes and then an error."""

    def __init__(self, file: Any) -> None:
        self._file = file

    def __enter__(self) -> Failing:
        return self

    def __exit__(self, *_: object) -> None:
        self._file.close()

    def fileno(self) -> int:
        number: int = self._file.fileno()
        return number

    def read(self, count: int = -1) -> bytes:
        if count < 0:
            raise OSError(errno.EIO, "Input/output error")
        first: bytes = self._file.read(count)
        return first

    def readinto(self, _: object) -> int:
        raise OSError(errno.EIO, "Input/output error")


def test_too_little_memory_is_no_damage(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(self: Image.Image, mode: str) -> Image.Image:
        raise MemoryError

    wanted = from_jpg(settings, noise(30, 20), Edit(ratio="1:1"))
    monkeypatch.setattr(Image.Image, "convert", full)
    with pytest.raises(MemoryError):
        make(settings, wanted)


def test_a_picture_that_was_cut_short_is_damaged(settings: Settings) -> None:
    """Its header says more than there is, and so does its length when it was read."""
    wanted = from_raw(settings, noise(30, 20), Edit(exposure=3))
    whole = wanted.source.picture.read_bytes()
    wanted.source.picture.write_bytes(whole[:-6])
    with pytest.raises(DamagedError):
        make(settings, wanted)


@pytest.mark.parametrize("linked", ["the cache", "the area", "the roll"])
def test_nothing_is_written_or_removed_through_a_link_inside_the_cache(
    settings: Settings, tmp_path: Path, linked: str
) -> None:
    """Everything it leads to is under the previews folder, or was, so only the link tells."""
    wanted = from_raw(settings, noise(30, 20), Edit(exposure=3))
    folder = wanted.file(settings, ProxySize.PREVIEW).parent
    plain = settings.previews / "v1" / ROLL
    if linked == "the roll":
        folder.parent.mkdir()
        folder.symlink_to(plain)
    elif linked == "the area":
        folder.parent.symlink_to(settings.previews / "v1")
    else:
        settings.previews.rename(tmp_path / "moved")
        settings.previews.symlink_to(tmp_path / "moved")
        folder.mkdir(parents=True)
        plain = folder
    plain.mkdir(parents=True, exist_ok=True)
    preview = plain / f"{OWNER}.preview.jpg"
    preview.write_bytes(b"plain")
    before = set(plain.iterdir())

    with pytest.raises(OSError, match="reached through a link"):
        make(settings, wanted)
    drop(settings, wanted)
    drop_earlier(settings, ROLL, OWNER)

    assert set(plain.iterdir()) == before


def test_what_a_killed_server_left_half_written_goes_with_the_next_picture(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    wanted = from_raw(settings, noise(30, 20), Edit(exposure=3))
    folder = wanted.file(settings, ProxySize.PREVIEW).parent
    folder.mkdir(parents=True)
    left = folder / f".{OWNER}.0123456789abcdef.preview.jpg.deadbeef.part"
    # This run may be writing this one at the moment.
    ours = folder / f".{OWNER}.0123456789abcdef.preview.jpg.{picture_module._THIS_RUN}.part"
    for each in (left, ours):
        each.write_bytes(b"half")
    make(settings, wanted)
    assert not left.exists()
    assert ours.exists()


def test_a_link_out_of_the_cache_is_neither_read_nor_written_through(
    settings: Settings, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    wanted = from_raw(settings, noise(30, 20), Edit(exposure=3))
    (settings.previews / EDITED).symlink_to(outside)
    with pytest.raises(OSError, match="link"):
        make(settings, wanted)
    theirs = outside / ROLL / f"{OWNER}.JPG"
    theirs.parent.mkdir()
    theirs.write_bytes(b"theirs")
    drop_earlier(settings, ROLL, OWNER)
    drop(settings, wanted)
    assert theirs.exists()
    theirs.unlink()
    theirs.parent.rmdir()

    (settings.previews / EDITED).unlink()
    picture = wanted.source.picture
    picture.rename(outside / "original")
    picture.symlink_to(outside / "original")
    with pytest.raises(OSError, match="link"):
        make(settings, wanted)


# --- the key ---------------------------------------------------------------------------------


def test_the_key_changes_with_all_that_the_picture_depends_on(settings: Settings) -> None:
    pixels = noise(30, 20)
    wanted = from_raw(settings, pixels, Edit(preset="Warm"))
    source = wanted.source
    assert isinstance(source, FromRaw)
    rule, _ = script._always(0.2, 1.1)
    fitted = Fitted("Warm", Camera("a", "b"), "r", None, Path("x"), "0" * 64)
    others = [
        replace(wanted, edit=Edit(preset="Warm", straighten=1)),
        replace(wanted, source=replace(source, stamp=(2, 1))),
        replace(wanted, source=replace(source, look=Look(shadows=1))),
        replace(wanted, source=replace(source, fitted=fitted)),
        replace(wanted, source=replace(source, fitted=replace(fitted, sha256="1" * 64))),
        # The same table with another rule beside it.
        replace(wanted, source=replace(source, fitted=replace(fitted, rule=rule))),
        replace(wanted, source=replace(source, measured=Measured(Tones(1, 0), None))),
        replace(wanted, source=replace(source, camera=Path("x"), camera_stamp=(1, 1))),
        replace(wanted, source=replace(source, camera=Path("x"), camera_stamp=(2, 1))),
        replace(wanted, source=FromPreview(source.picture, (1, 1), None)),
        replace(wanted, source=FromPreview(source.picture, (1, 1), (3, 2))),
        replace(wanted, source=FromPreview(source.picture, (1, 1), (3, 2), quick=True)),
    ]
    assert len({wanted.key, *(each.key for each in others)}) == len(others) + 1
    assert from_raw(settings, pixels, Edit(preset="Warm")).key == wanted.key


def test_a_file_that_is_not_there_has_no_stamp(tmp_path: Path) -> None:
    assert stamp_of(tmp_path / "x") is None
