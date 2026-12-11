from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

import pytest

import image_roll.catalogue
from image_roll.catalogue.formats import FORMATS, classify
from image_roll.catalogue.models import FileKind
from tests.support.rolls import make_card

#: Camera makes and models that must never appear in grouping, format or metadata
#: code (README rule 3). Format names such as ``raf`` are formats, not cameras.
CAMERA_NAMES = re.compile(
    r"\b(?:"
    r"fuji\w*|x100\w*|x-?[thse]\d+\w*|gfx\w*|apple|iphone\w*|ipad\w*|canon|nikon\w*|"
    r"sony|olympus|panasonic|lumix|leica|pentax|ricoh|samsung|google|hasselblad|"
    r"phase ?one|kodak|gopro|dji|minolta|epson|mamiya|casio|huawei|xiaomi|oneplus"
    r")\b",
    re.IGNORECASE,
)

CATALOGUE_DIR = Path(image_roll.catalogue.__file__).parent
CAMERA_FREE_MODULES = ("shots.py", "formats.py", "metadata.py")


def camera_names_in(text: str) -> list[str]:
    return sorted({match.group(0).lower() for match in CAMERA_NAMES.finditer(text)})


@pytest.mark.parametrize(
    ("name", "kind", "format_name"),
    [
        ("DSCF0001.JPG", FileKind.RENDERED, "jpeg"),
        ("photo.jpeg", FileKind.RENDERED, "jpeg"),
        ("IMG_0001.HEIC", FileKind.RENDERED, "heic"),
        ("IMG_0001.heif", FileKind.RENDERED, "heic"),
        ("DSCF0001.HIF", FileKind.RENDERED, "heic"),
        ("scan.png", FileKind.RENDERED, "png"),
        ("scan.TIF", FileKind.RENDERED, "tiff"),
        ("scan.tiff", FileKind.RENDERED, "tiff"),
        ("web.webp", FileKind.RENDERED, "webp"),
        ("DSCF0001.RAF", FileKind.RAW, "raf"),
        ("IMG_0001.DNG", FileKind.RAW, "dng"),
        ("a.CR2", FileKind.RAW, "cr2"),
        ("a.cr3", FileKind.RAW, "cr3"),
        ("a.NEF", FileKind.RAW, "nef"),
        ("a.ARW", FileKind.RAW, "arw"),
        ("a.ORF", FileKind.RAW, "orf"),
        ("a.RW2", FileKind.RAW, "rw2"),
        ("a.PEF", FileKind.RAW, "pef"),
        ("a.SRW", FileKind.RAW, "srw"),
        ("a.X3F", FileKind.RAW, "x3f"),
        ("a.3FR", FileKind.RAW, "3fr"),
        ("a.IIQ", FileKind.RAW, "iiq"),
        ("DSCF0001.MOV", FileKind.VIDEO, "mov"),
        ("clip.mp4", FileKind.VIDEO, "mp4"),
        ("clip.M4V", FileKind.VIDEO, "m4v"),
        ("clip.avi", FileKind.VIDEO, "avi"),
        ("00001.MTS", FileKind.VIDEO, "mts"),
        ("00001.m2ts", FileKind.VIDEO, "mts"),
        ("IMG_0001.xmp", FileKind.SIDECAR, "xmp"),
        ("IMG_0001.AAE", FileKind.SIDECAR, "aae"),
    ],
)
def test_known_extensions_map_to_a_kind_and_a_canonical_name(
    name: str, kind: FileKind, format_name: str
) -> None:
    assert classify(PurePosixPath("DCIM/100MEDIA") / name) == (kind, format_name)


def test_the_last_extension_decides() -> None:
    assert classify("DCIM/100MEDIA/IMG_0001.RAF.xmp") == (FileKind.SIDECAR, "xmp")
    assert classify("archive.tar.JPG") == (FileKind.RENDERED, "jpeg")


def test_only_the_file_name_is_read_for_the_extension() -> None:
    assert classify("folder.jpg/README") == (FileKind.OTHER, "unknown")


@pytest.mark.parametrize(
    ("name", "format_name"),
    [
        ("notes.TXT", "txt"),
        ("DATA0001.BIN", "bin"),
        ("index.Dat", "dat"),
        ("README", "unknown"),
        (".DS_Store", "unknown"),
        ("trailing.", "unknown"),
    ],
)
def test_unknown_files_are_other_and_never_an_error(name: str, format_name: str) -> None:
    assert classify(name) == (FileKind.OTHER, format_name)


def test_a_hidden_file_with_an_extension_is_classified_by_it() -> None:
    assert classify("._IMG_0001.JPG") == (FileKind.RENDERED, "jpeg")


def test_classify_accepts_a_string_or_a_path() -> None:
    assert classify("a/b.jpg") == classify(PurePosixPath("a/b.jpg")) == classify(Path("a/b.jpg"))


def test_registry_keys_are_lower_case_extensions_and_names_are_lower_case() -> None:
    assert FORMATS, "the registry is empty"
    for extension, (kind, format_name) in FORMATS.items():
        assert extension == extension.lower() and not extension.startswith(".")
        assert format_name == format_name.lower()
        assert kind is not FileKind.OTHER


def test_registry_covers_every_kind_but_other() -> None:
    assert {kind for kind, _ in FORMATS.values()} == {
        FileKind.RAW,
        FileKind.RENDERED,
        FileKind.VIDEO,
        FileKind.SIDECAR,
    }


def test_every_card_file_classifies_as_the_card_says(tmp_path: Path) -> None:
    card = make_card(tmp_path)
    for file in card.files:
        assert classify(file.rel_path) == (file.kind, file.format), file.rel_path


@pytest.mark.parametrize("module", CAMERA_FREE_MODULES)
def test_no_camera_make_or_model_appears_in_pipeline_code(module: str) -> None:
    """README rule 3: grouping, formats and metadata never name a camera."""
    source = (CATALOGUE_DIR / module).read_text(encoding="utf-8")
    assert len(source) > 500, f"{module} looks empty, so this check proves nothing"
    assert camera_names_in(source) == []


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ('if metadata.make == "FUJIFILM":', ["fujifilm"]),
        ("# the X100VI writes RAF", ["x100vi"]),
        ("iPhone Live Photos from Apple", ["apple", "iphone"]),
        ('MAKES = ("Canon", "NIKON", "Sony")', ["canon", "nikon", "sony"]),
        ("X-T5 and x100v bursts", ["x-t5", "x100v"]),
    ],
)
def test_the_camera_name_check_catches_a_seeded_name(text: str, found: list[str]) -> None:
    assert camera_names_in(text) == found


def test_the_camera_name_check_allows_format_names_and_ordinary_words() -> None:
    text = "canonical lower-case format name: raf, dng, cr2, nef, arw. Live Photo. QuickTime."
    assert camera_names_in(text) == []
