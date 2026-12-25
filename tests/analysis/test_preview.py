"""Previews: which file a shot is seen through, the two cached proxies and the RAW seam."""

from __future__ import annotations

import io
import stat
from dataclasses import replace
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import rawpy
from PIL import Image, ImageCms

from image_roll.analysis.errors import PreviewCacheError
from image_roll.analysis.preview import (
    CACHE_VERSION,
    EDGES,
    NO_PHOTO_FILE,
    NoPreview,
    Proxies,
    ProxySize,
    RawpyDecoder,
    RawReadError,
    cache_path,
    ensure_proxies,
)
from image_roll.catalogue.models import FileKind, FileRecord, Roll, ShotShape, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from tests.analysis.conftest import (
    FakeRawDecoder,
    ImageOpens,
    MakeRoll,
    NewFile,
    NewShot,
    at,
    heic_bytes,
    jpeg_bytes,
    jpeg_shot,
    orientation_exif,
    raw_shot,
    scene,
    synthetic_dng,
    tree,
)

ROLL = "2026-12-01_test_01"
RED = (250, 20, 20)
BLUE = (20, 20, 250)
GREEN = (20, 220, 40)


def one_shot(
    make_roll: MakeRoll, catalogue: Catalogue, shot: NewShot
) -> tuple[Roll, list[FileRecord]]:
    roll = make_roll(ROLL, [shot])
    return roll, catalogue.list_files(roll_id=roll.id)


def ensure(
    settings: Settings,
    roll: Roll,
    files: list[FileRecord],
    decoder: Any = None,
    **options: Any,
) -> Proxies | NoPreview:
    return ensure_proxies(settings, roll, files, raw_decoder=decoder or FakeRawDecoder(), **options)


def made(result: Proxies | NoPreview) -> Proxies:
    assert isinstance(result, Proxies), result
    return result


def none(result: Proxies | NoPreview) -> NoPreview:
    assert isinstance(result, NoPreview), result
    return result


def two_tone(size: tuple[int, int] = (60, 40)) -> Image.Image:
    """Red on the left half, blue on the right."""
    image = Image.new("RGB", size, BLUE)
    image.paste(RED, (0, 0, size[0] // 2, size[1]))
    return image


def close_to(pixel: Any, colour: tuple[int, int, int]) -> bool:
    return all(abs(int(a) - b) < 40 for a, b in zip(pixel, colour, strict=True))


# --- the two proxies -----------------------------------------------------------------------


def test_a_jpeg_gets_a_thumbnail_and_a_preview(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, jpeg_shot("big", scene(1, (3000, 2000)), at(0)))

    proxies = made(ensure(settings, roll, files))

    assert proxies.source == files[0]
    assert proxies.reused is False
    with Image.open(proxies.preview) as preview, Image.open(proxies.thumbnail) as thumbnail:
        assert (preview.format, preview.mode, preview.size) == ("JPEG", "RGB", (2048, 1365))
        assert (thumbnail.format, thumbnail.mode, thumbnail.size) == ("JPEG", "RGB", (640, 427))
    assert EDGES == {ProxySize.THUMBNAIL: 640, ProxySize.PREVIEW: 2048}


def test_a_small_image_is_never_enlarged(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, jpeg_shot("small", scene(1, (300, 200)), at(0)))

    proxies = made(ensure(settings, roll, files))

    with Image.open(proxies.preview) as preview, Image.open(proxies.thumbnail) as thumbnail:
        assert preview.size == (300, 200)
        assert thumbnail.size == (300, 200)


def test_exif_orientation_is_applied(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    # Stored 60 wide by 40 high with "rotate 90 clockwise to view": red ends up on top.
    shot = jpeg_shot("turned", two_tone(), at(0), quality=95, exif=orientation_exif(6))
    roll, files = one_shot(make_roll, catalogue, shot)

    proxies = made(ensure(settings, roll, files))

    for path in (proxies.preview, proxies.thumbnail):
        with Image.open(path) as proxy:
            assert proxy.size == (40, 60)
            assert close_to(proxy.getpixel((20, 5)), RED)
            assert close_to(proxy.getpixel((20, 55)), BLUE)
            assert proxy.getexif().get(0x0112) in (None, 1)


def test_a_heic_is_read(settings: Settings, catalogue: Catalogue, make_roll: MakeRoll) -> None:
    shot = NewShot(
        "phone", (NewFile("phone.HEIC", heic_bytes(two_tone((320, 240))), format="heic"),)
    )
    roll, files = one_shot(make_roll, catalogue, shot)

    proxies = made(ensure(settings, roll, files))

    with Image.open(proxies.thumbnail) as proxy:
        assert (proxy.format, proxy.size) == ("JPEG", (320, 240))
        assert close_to(proxy.getpixel((40, 120)), RED)
        assert close_to(proxy.getpixel((280, 120)), BLUE)


def test_the_colour_profile_is_kept(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    roll, files = one_shot(
        make_roll, catalogue, jpeg_shot("profiled", scene(1), at(0), icc_profile=profile)
    )

    proxies = made(ensure(settings, roll, files))

    for path in (proxies.preview, proxies.thumbnail):
        with Image.open(path) as proxy:
            assert proxy.info.get("icc_profile") == profile


@pytest.mark.parametrize("mode", ["L", "P", "RGBA", "CMYK"])
def test_other_colour_modes_become_rgb(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, mode: str
) -> None:
    buffer = io.BytesIO()
    scene(1).convert(mode).save(buffer, "TIFF")
    shot = NewShot("odd", (NewFile("odd.tif", buffer.getvalue(), format="tiff"),))
    roll, files = one_shot(make_roll, catalogue, shot)

    proxies = made(ensure(settings, roll, files))

    with Image.open(proxies.preview) as proxy:
        assert (proxy.format, proxy.mode, proxy.size) == ("JPEG", "RGB", (320, 240))


@pytest.mark.parametrize("file_format", ["TIFF", "PNG"])
def test_a_16_bit_greyscale_image_keeps_its_tones(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, file_format: str
) -> None:
    ramp = np.linspace(0, 65535, 300 * 200).reshape(200, 300).astype(np.uint16)
    buffer = io.BytesIO()
    Image.fromarray(ramp).save(buffer, file_format)
    shot = NewShot("scan", (NewFile("scan.bin", buffer.getvalue(), format=file_format.lower()),))
    roll, files = one_shot(make_roll, catalogue, shot)

    proxies = made(ensure(settings, roll, files))

    with Image.open(proxies.preview) as proxy:
        pixels = np.asarray(proxy.convert("L"), dtype=np.float64)
    assert proxy.mode == "RGB"
    assert pixels[:20].mean() < 40  # dark at the top
    assert pixels[-20:].mean() > 215  # bright at the bottom
    assert 110 < pixels.mean() < 145  # and not clipped to white


# --- the cache -----------------------------------------------------------------------------


def test_the_cache_is_keyed_by_the_source_checksum_under_the_previews_folder(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, jpeg_shot("a", scene(1), at(0)))

    proxies = made(ensure(settings, roll, files))

    folder = settings.previews / CACHE_VERSION / ROLL
    assert CACHE_VERSION == "v1"
    assert proxies.preview == folder / f"{files[0].sha256}.preview.jpg"
    assert proxies.thumbnail == folder / f"{files[0].sha256}.thumb.jpg"
    assert proxies.preview == cache_path(settings, ROLL, files[0].sha256, ProxySize.PREVIEW)
    assert proxies.thumbnail == cache_path(settings, ROLL, files[0].sha256, ProxySize.THUMBNAIL)
    assert sorted(entry.name for entry in folder.iterdir()) == [
        f"{files[0].sha256}.preview.jpg",
        f"{files[0].sha256}.thumb.jpg",
    ]  # and no temporary file is left behind


@pytest.mark.parametrize("key", ["", "abc", "../../etc/passwd", "A" * 64, "g" * 64, "a" * 63 + "/"])
def test_a_cache_key_that_is_not_a_checksum_is_refused(settings: Settings, key: str) -> None:
    with pytest.raises(ValueError, match="sha256"):
        cache_path(settings, ROLL, key, ProxySize.PREVIEW)


def test_a_second_call_reuses_the_cache_without_opening_the_original(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, opens: ImageOpens
) -> None:
    roll, files = one_shot(make_roll, catalogue, jpeg_shot("a", scene(1), at(0)))
    first = made(ensure(settings, roll, files))
    before = tree(settings.previews)
    assert opens.under(settings.inbox) == [settings.inbox / ROLL / "a.JPG"]
    opens.clear()

    second = made(ensure(settings, roll, files))

    assert second.reused is True
    assert (second.source, second.preview, second.thumbnail) == (
        first.source,
        first.preview,
        first.thumbnail,
    )
    assert len(opens) == 0
    assert tree(settings.previews) == before  # same bytes, same modification times


def test_half_a_cache_entry_is_rebuilt(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, jpeg_shot("a", scene(1), at(0)))
    first = made(ensure(settings, roll, files))
    first.thumbnail.unlink()

    second = made(ensure(settings, roll, files))

    assert second.reused is False
    assert second.thumbnail.is_file()


def test_rebuild_ignores_the_cache(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, jpeg_shot("a", scene(1), at(0)))
    first = made(ensure(settings, roll, files))
    first.preview.write_bytes(b"damaged")

    second = made(ensure(settings, roll, files, rebuild=True))

    assert second.reused is False
    with Image.open(second.preview) as proxy:
        assert proxy.size == (320, 240)


def test_a_cache_that_cannot_be_written_is_an_error_with_the_path_and_a_fix(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, jpeg_shot("a", scene(1), at(0)))
    settings.previews.rmdir()
    settings.previews.write_text("a file where the cache folder belongs")

    with pytest.raises(PreviewCacheError) as caught:
        ensure(settings, roll, files)

    assert isinstance(caught.value, ImageRollError)
    assert str(settings.previews) in caught.value.message
    assert "a.JPG" in caught.value.message
    assert caught.value.hint is not None


def test_a_failed_write_leaves_no_partial_file(
    settings: Settings,
    catalogue: Catalogue,
    make_roll: MakeRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    roll, files = one_shot(make_roll, catalogue, jpeg_shot("a", scene(1), at(0)))
    real_save = Image.Image.save
    saves: list[Any] = []

    def failing_save(self: Image.Image, fp: Any, *args: Any, **kwargs: Any) -> None:
        saves.append(fp)
        if len(saves) == 2:  # the preview is written, the thumbnail fails half-way
            Path(fp).write_bytes(b"half a JPEG")
            raise OSError(28, "No space left on device")
        real_save(self, fp, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "save", failing_save)

    with pytest.raises(PreviewCacheError) as caught:
        ensure(settings, roll, files)

    assert "No space left on device" in caught.value.message
    folder = settings.previews / CACHE_VERSION / ROLL
    assert [entry.name for entry in folder.iterdir()] == [f"{files[0].sha256}.preview.jpg"]
    monkeypatch.undo()
    assert made(ensure(settings, roll, files)).reused is False  # half an entry is no entry


# --- which file a shot is seen through -----------------------------------------------------


def raw_plus_jpeg(image: Image.Image | None, raw: bytes = b"raw sensor data") -> NewShot:
    rendered = jpeg_bytes(image) if image is not None else b"\xff\xd8 this is not a JPEG"
    return NewShot(
        "pair",
        (
            NewFile("pair.JPG", rendered),
            NewFile("pair.RAF", raw, FileKind.RAW, "raf"),
        ),
        shape=ShotShape.RAW_RENDERED,
        capture_time=at(0),
    )


def test_a_rendered_file_wins_over_the_raw_which_is_never_opened(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, raw_plus_jpeg(scene(1)))
    decoder = FakeRawDecoder(embedded=scene(2))

    proxies = made(ensure(settings, roll, files, decoder))

    assert proxies.source.kind is FileKind.RENDERED
    assert decoder.calls == []


def test_the_order_of_the_files_does_not_matter_only_their_kind(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, raw_plus_jpeg(scene(1)))
    decoder = FakeRawDecoder(embedded=scene(2))

    proxies = made(ensure(settings, roll, list(reversed(files)), decoder))

    assert proxies.source.kind is FileKind.RENDERED
    assert decoder.calls == []


def test_an_unreadable_rendered_file_falls_back_to_the_raw(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, raw_plus_jpeg(None))
    decoder = FakeRawDecoder(embedded=scene(2, (800, 600)))

    proxies = made(ensure(settings, roll, files, decoder))

    assert proxies.source.kind is FileKind.RAW
    assert proxies.preview.name == f"{proxies.source.sha256}.preview.jpg"
    assert decoder.calls == [("embedded_preview", settings.inbox / ROLL / "pair.RAF")]


def test_a_truncated_rendered_file_falls_back_too(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    whole = jpeg_bytes(scene(1))
    shot = NewShot(
        "pair",
        (
            NewFile("pair.JPG", whole[: len(whole) // 2]),
            NewFile("pair.RAF", b"raw", FileKind.RAW, "raf"),
        ),
        shape=ShotShape.RAW_RENDERED,
    )
    roll, files = one_shot(make_roll, catalogue, shot)

    proxies = made(ensure(settings, roll, files, FakeRawDecoder(embedded=scene(2, (800, 600)))))

    assert proxies.source.kind is FileKind.RAW


def test_a_live_photo_is_seen_through_its_still(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    shot = NewShot(
        "live",
        (
            NewFile("live.HEIC", heic_bytes(scene(1)), format="heic"),
            NewFile("live.MOV", b"the moving half", FileKind.VIDEO, "mov"),
        ),
        shape=ShotShape.LIVE_PHOTO,
    )
    roll, files = one_shot(make_roll, catalogue, shot)

    proxies = made(ensure(settings, roll, files))

    assert proxies.source.rel_path.name == "live.HEIC"


def test_a_raw_uses_its_embedded_preview_when_that_is_large_enough(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, raw_shot("r", b"raw", at(0)))
    decoder = FakeRawDecoder(
        embedded=two_tone((640, 400)), rendered=Image.new("RGB", (900, 600), GREEN)
    )

    proxies = made(ensure(settings, roll, files, decoder))

    assert [name for name, _ in decoder.calls] == ["embedded_preview"]
    with Image.open(proxies.preview) as proxy:
        assert proxy.size == (640, 400)
        assert close_to(proxy.getpixel((100, 200)), RED)


def test_an_embedded_preview_has_its_own_orientation_applied(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    turned = Image.open(io.BytesIO(jpeg_bytes(two_tone((800, 600)), exif=orientation_exif(6))))
    roll, files = one_shot(make_roll, catalogue, raw_shot("r", b"raw", at(0)))

    proxies = made(ensure(settings, roll, files, FakeRawDecoder(embedded=turned)))

    with Image.open(proxies.preview) as proxy:
        assert proxy.size == (600, 800)


def test_a_raw_with_no_embedded_preview_is_rendered(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, raw_shot("r", b"raw", at(0)))
    decoder = FakeRawDecoder(embedded=None, rendered=Image.new("RGB", (900, 600), GREEN))

    proxies = made(ensure(settings, roll, files, decoder))

    assert [name for name, _ in decoder.calls] == ["embedded_preview", "render"]
    with Image.open(proxies.preview) as proxy:
        assert proxy.size == (900, 600)
        assert close_to(proxy.getpixel((450, 300)), GREEN)


def test_a_small_embedded_preview_gives_way_to_a_render(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, raw_shot("r", b"raw", at(0)))
    decoder = FakeRawDecoder(
        embedded=two_tone((160, 120)), rendered=Image.new("RGB", (900, 600), GREEN)
    )

    proxies = made(ensure(settings, roll, files, decoder))

    assert [name for name, _ in decoder.calls] == ["embedded_preview", "render"]
    with Image.open(proxies.preview) as proxy:
        assert proxy.size == (900, 600)


def test_a_small_embedded_preview_is_used_when_the_render_fails(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, raw_shot("r", b"raw", at(0)))
    decoder = FakeRawDecoder(embedded=two_tone((160, 120)), rendered=RawReadError("data corrupted"))

    proxies = made(ensure(settings, roll, files, decoder))

    with Image.open(proxies.preview) as proxy:
        assert proxy.size == (160, 120)


def test_an_embedded_preview_that_fails_gives_way_to_a_render(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, raw_shot("r", b"raw", at(0)))
    decoder = FakeRawDecoder(
        embedded=RawReadError("thumbnail damaged"), rendered=Image.new("RGB", (900, 600), GREEN)
    )

    proxies = made(ensure(settings, roll, files, decoder))

    assert [name for name, _ in decoder.calls] == ["embedded_preview", "render"]
    assert proxies.source.kind is FileKind.RAW


def test_a_raw_that_cannot_be_read_at_all_is_no_preview_with_the_reason(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, raw_shot("r", b"raw", at(0)))
    decoder = FakeRawDecoder(
        embedded=RawReadError("Unsupported file format or not RAW file"),
        rendered=RawReadError("Unsupported file format or not RAW file"),
    )

    result = none(ensure(settings, roll, files, decoder))

    assert "r.RAF" in result.reason
    assert "Unsupported file format or not RAW file" in result.reason
    assert not (settings.previews / CACHE_VERSION / ROLL).exists()


def test_every_file_that_was_tried_is_in_the_reason(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, raw_plus_jpeg(None))
    decoder = FakeRawDecoder(embedded=None, rendered=RawReadError("data corrupted"))

    result = none(ensure(settings, roll, files, decoder))

    assert "pair.JPG" in result.reason
    assert "pair.RAF" in result.reason
    assert "data corrupted" in result.reason


def test_a_decoder_that_blows_up_in_an_unexpected_way_is_still_only_one_shot(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, raw_shot("r", b"raw", at(0)))
    decoder = FakeRawDecoder(embedded=RuntimeError("boom"), rendered=MemoryError())

    result = none(ensure(settings, roll, files, decoder))

    assert "boom" in result.reason
    assert "MemoryError" in result.reason


def test_a_shot_with_no_photo_or_video_file_is_no_preview(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    shot = NewShot(
        "notes",
        (
            NewFile("notes.txt", b"hello", FileKind.OTHER, "txt"),
            NewFile("notes.xmp", b"<xmp/>", FileKind.SIDECAR, "xmp"),
        ),
        shape=ShotShape.OTHER,
    )
    roll, files = one_shot(make_roll, catalogue, shot)
    decoder = FakeRawDecoder()

    result = none(ensure(settings, roll, files, decoder))

    assert result.reason == NO_PHOTO_FILE
    assert decoder.calls == []


def test_a_shot_with_no_still_is_seen_through_its_video_file(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    shot = NewShot(
        "notes",
        (
            NewFile("notes.txt", b"hello", FileKind.OTHER, "txt"),
            NewFile("notes.MOV", b"movie", FileKind.VIDEO, "mov"),
        ),
        shape=ShotShape.OTHER,
    )
    roll, files = one_shot(make_roll, catalogue, shot)
    decoder = FakeRawDecoder()

    result = none(ensure(settings, roll, files, decoder))

    assert result.reason.startswith("notes.MOV could not be read: ")
    assert decoder.calls == []


def test_a_file_missing_from_the_inbox_is_no_preview(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, jpeg_shot("gone", scene(1), at(0)))
    folder = settings.inbox / ROLL
    folder.chmod(folder.stat().st_mode | stat.S_IWUSR)
    (folder / "gone.JPG").unlink()

    result = none(ensure(settings, roll, files))

    assert "gone.JPG" in result.reason


def test_nothing_in_the_inbox_changes(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, raw_plus_jpeg(scene(1)))
    before = tree(settings.inbox)

    made(ensure(settings, roll, files))

    assert tree(settings.inbox) == before


# --- the real rawpy decoder ----------------------------------------------------------------


def test_rawpy_says_a_file_that_is_not_raw_cannot_be_read(tmp_path: Path) -> None:
    path = tmp_path / "fake.RAF"
    path.write_bytes(b"this was never a RAW file" * 40)
    decoder = RawpyDecoder()

    with pytest.raises(RawReadError, match="not RAW file"):
        decoder.embedded_preview(path)
    with pytest.raises(RawReadError, match="not RAW file"):
        decoder.render(path)


def test_rawpy_reports_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(RawReadError):
        RawpyDecoder().render(tmp_path / "missing.RAF")


def test_a_file_that_is_not_raw_is_no_preview_through_the_real_decoder(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, raw_shot("fake", b"never a RAW file" * 60, at(0)))

    result = none(ensure(settings, roll, files, RawpyDecoder()))

    assert "fake.RAF" in result.reason
    assert "not RAW file" in result.reason


def test_rawpy_renders_a_synthetic_dng_that_has_no_embedded_preview(tmp_path: Path) -> None:
    path = tmp_path / "plain.DNG"
    path.write_bytes(synthetic_dng())
    decoder = RawpyDecoder()

    assert decoder.embedded_preview(path) is None
    rendered = decoder.render(path)

    assert rendered.mode == "RGB"
    assert rendered.size == (48, 32)  # half of the 96 by 64 mosaic
    left = np.asarray(rendered)[:, :16].mean()
    right = np.asarray(rendered)[:, 32:].mean()
    assert left > right + 50  # bright on the left, as the mosaic is


def test_rawpy_finds_the_jpeg_embedded_in_a_synthetic_dng(tmp_path: Path) -> None:
    path = tmp_path / "with-preview.DNG"
    path.write_bytes(synthetic_dng(preview=Image.new("RGB", (640, 428), GREEN)))

    embedded = RawpyDecoder().embedded_preview(path)

    assert embedded is not None
    assert embedded.size == (640, 428)
    assert close_to(embedded.convert("RGB").getpixel((320, 200)), GREEN)


def test_a_raw_only_shot_goes_from_synthetic_dng_to_proxies_through_rawpy(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    with_preview = raw_shot(
        "emb", synthetic_dng(preview=Image.new("RGB", (640, 428), GREEN)), at(0)
    )
    roll = make_roll(ROLL, [with_preview, raw_shot("plain", synthetic_dng(), at(5))])
    embedded_file, plain_file = catalogue.list_files(roll_id=roll.id)

    from_embedded = made(ensure(settings, roll, [embedded_file], RawpyDecoder()))
    from_render = made(ensure(settings, roll, [plain_file], RawpyDecoder()))

    with Image.open(from_embedded.preview) as proxy:
        assert proxy.size == (640, 428)
        assert close_to(proxy.getpixel((320, 200)), GREEN)
    with Image.open(from_render.preview) as proxy:
        assert proxy.size == (48, 32)


def test_rawpy_bitmap_thumbnails_become_images(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """LibRaw hands some embedded previews over as a pixel array. No test file holds one,
    so this drives the adapter with a stand-in for the opened RAW."""
    pixels = np.full((30, 40, 3), 200, dtype=np.uint8)

    class Opened:
        def __enter__(self) -> Opened:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

        def extract_thumb(self) -> Any:
            return SimpleNamespace(format=rawpy.ThumbFormat.BITMAP, data=pixels)

    monkeypatch.setattr(rawpy, "imread", lambda path: Opened())

    embedded = RawpyDecoder().embedded_preview(tmp_path / "any.RAW")

    assert embedded is not None
    assert embedded.size == (40, 30)
    assert embedded.getpixel((5, 5)) == (200, 200, 200)


def test_rawpy_reports_an_unsupported_thumbnail_as_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Opened:
        def __enter__(self) -> Opened:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

        def extract_thumb(self) -> Any:
            raise rawpy.LibRawUnsupportedThumbnailError(b"Unsupported thumbnail format")

    monkeypatch.setattr(rawpy, "imread", lambda path: Opened())

    assert RawpyDecoder().embedded_preview(tmp_path / "any.RAW") is None


# --- where the original is -----------------------------------------------------------------


def test_a_photo_that_is_not_there_is_named_and_the_next_file_of_the_shot_is_tried(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll, files = one_shot(make_roll, catalogue, jpeg_shot("gone", scene(1), at(0)))
    folder = settings.inbox / ROLL
    folder.chmod(0o755)
    (folder / files[0].rel_path).unlink()

    reason = none(ensure(settings, roll, files)).reason

    name = files[0].rel_path.name
    assert reason == f"{name} could not be read: the file is missing from the roll folder."


def test_a_dataset_that_does_not_answer_is_named_in_the_reason_and_not_called_missing(
    settings: Settings,
    catalogue: Catalogue,
    make_roll: MakeRoll,
) -> None:
    roll, files = one_shot(make_roll, catalogue, jpeg_shot("locked", scene(1), at(0)))
    folder = (settings.inbox / ROLL / files[0].rel_path).parent
    mode = stat.S_IMODE(folder.stat().st_mode)
    folder.chmod(0)
    try:
        reason = none(ensure(settings, roll, files)).reason
    finally:
        folder.chmod(mode)

    assert "Permission denied" in reason
    assert "missing" not in reason


def test_a_keeper_that_has_moved_to_the_library_is_seen_through_its_library_file(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    # As the close leaves it: the inbox copy gone, the row at 'archived'.
    roll, files = one_shot(make_roll, catalogue, jpeg_shot("kept", scene(1), at(0)))
    inbox = settings.inbox / ROLL / files[0].rel_path
    kept = settings.library / "2026" / "12" / "01" / inbox.name
    kept.parent.mkdir(parents=True)
    (settings.inbox / ROLL).chmod(0o755)
    inbox.parent.chmod(0o755)
    inbox.rename(kept)
    record = replace(
        files[0], stage=Stage.ARCHIVED, library_path=PurePosixPath("2026/12/01", inbox.name)
    )
    before = tree(settings.library)

    proxies = made(ensure(settings, roll, [record]))

    assert proxies.source == record and proxies.preview.is_file()
    assert tree(settings.library) == before
