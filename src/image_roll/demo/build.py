"""Build the demo roll: write a synthetic card, ingest it, analyse it.

The card is planned in :data:`DEMO_SHOTS`: which picture each shot shows, when
it was taken, which files it is made of, and what is wrong with it (a blur, an
over-exposure). The plan covers every shot shape and every state the contact
sheet draws. ``write_demo_card`` turns it into files, and ``build_demo_roll``
runs the real ingest and the real analysis on them, then keeps the shots of
:data:`DEMO_KEEPERS`: one with stars and one without.

RAW files are stand-ins that no decoder reads. A video of a drawn scene is a
short clip of it, written with PyAV, and a video of no scene is a stand-in no
decoder reads. Their metadata comes from :class:`DemoMetadataReader`, so nothing
here needs exiftool or a camera file.
"""

from __future__ import annotations

import io
import struct
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path, PurePosixPath

import av
import numpy as np
import pillow_heif
from PIL import Image, ImageFilter

from image_roll.analysis.run import RollSummary, analyse_roll
from image_roll.catalogue.models import Decision, FileMetadata, ShotShape
from image_roll.catalogue.store import Catalogue
from image_roll.config import ENV_PHOTOS_ROOT, Settings
from image_roll.demo.scenes import SCENES
from image_roll.errors import ImageRollError
from image_roll.ingest.run import ingest

#: The source every demo roll carries, and the middle of its name.
DEMO_SOURCE = "demo"
DEFAULT_SEED = 1
#: Local wall-clock time of the card's first capture.
BASE_TIME = datetime(2026, 12, 11, 13, 30, 0)
UTC_OFFSET_MINUTES = 60

_CAMERA = ("Demo", "Demo Camera")
_PHONE = ("Demo", "Demo Phone")
_CAMERA_FOLDER = PurePosixPath("DCIM/100DEMO")
_PHONE_FOLDER = PurePosixPath("DCIM/101PHONE")
#: Every demo clip: 12 frames at 10 a second, 1920 by 1080, MPEG-4 Part 2 in a QuickTime file.
#: The sheet reads its length as 0:01 and its tag as "MOV 1080p". Analysis takes the frame
#: at 1 second as its poster.
_CLIP_RATE = 10
_CLIP_FRAMES = 12
_CLIP_SECONDS = _CLIP_FRAMES / _CLIP_RATE
_CLIP_SIZE = (1920, 1080)
_CLIP_CODEC = "mp4v"
#: How far a clip pans across its scene between two frames, in pixels of the drawn scene.
_CLIP_PAN = 4
#: How strong the fine detail of a sharp frame is, as the spread of its grain.
_GRAIN = 9.0
_JPEG_QUALITY = 92

_EXIF_MAKE = 0x010F
_EXIF_MODEL = 0x0110
_EXIF_ORIENTATION = 0x0112
_EXIF_DATE_TIME = 0x0132
#: EXIF orientation 6: the stored picture is turned a quarter to the right for display.
_TURNED_RIGHT = 6

pillow_heif.register_heif_opener()


class DemoError(ImageRollError):
    """The demo roll was not built."""


@dataclass(frozen=True, slots=True)
class DemoShot:
    """One shot of the plan."""

    stem: str
    #: The picture, by its name in :data:`~image_roll.demo.scenes.SCENES`, or a label for a
    #: shot with no picture.
    scene: str
    #: Seconds after :data:`BASE_TIME`. ``None`` for a file that records no time.
    seconds: float | None
    #: The extensions of the shot's files, the sidecar left out.
    files: tuple[str, ...]
    #: Shots that share a value were taken as one burst.
    burst: str | None = None
    #: The frame of its burst that is in focus and well exposed.
    best: bool = False
    #: Radius of the blur, in pixels. 0 is sharp.
    blur: float = 0.0
    #: How far the subject sits from its place, in pixels.
    shift: int = 0
    #: Above 1 the frame is over-exposed.
    gain: float = 1.0
    #: The frame is upright and stored turned, with an EXIF orientation.
    portrait: bool = False
    #: The stem of an earlier shot this one is a near-identical frame of.
    twin_of: str | None = None
    #: The stem of an earlier shot whose pixels this one repeats exactly.
    copy_of: str | None = None
    sidecar: bool = False
    phone: bool = False

    @property
    def folder(self) -> PurePosixPath:
        if self.seconds is None:
            return PurePosixPath("DCIM/MISC")
        return _PHONE_FOLDER if self.phone else _CAMERA_FOLDER

    @property
    def paths(self) -> tuple[PurePosixPath, ...]:
        """Every file of the shot, relative to the card."""
        names = [f"{self.stem}.{extension}" for extension in self.files]
        if self.sidecar:
            names.append(f"{self.stem}.xmp")
        return tuple(self.folder / name for name in names)


def _plan() -> tuple[DemoShot, ...]:
    pair = ("JPG", "DNG")
    shots: list[DemoShot] = []

    def add(shot: DemoShot) -> str:
        """Give the shot the next file number of its device and add it to the roll."""
        number = 1 + sum(1 for other in shots if other.phone == shot.phone)
        stem = f"IMG_{number:04d}" if shot.phone else f"DEMO{number:04d}"
        shots.append(replace(shot, stem=stem))
        return stem

    def burst(
        scene: str, start: float, frames: Sequence[tuple[float, int]], files: tuple[str, ...]
    ) -> list[str]:
        """Frames 0.6 seconds apart. Each is a blur radius and a shift. The sharpest is best."""
        sharpest = min(range(len(frames)), key=lambda index: frames[index][0])
        return [
            add(
                DemoShot(
                    "",
                    scene,
                    start + 0.6 * index,
                    files,
                    burst=scene,
                    blur=blur,
                    shift=shift,
                    best=index == sharpest,
                )
            )
            for index, (blur, shift) in enumerate(frames)
        ]

    first = add(DemoShot("", "hills", 0, pair, sidecar=True))
    burst("lighthouse", 300, [(1.1, 0), (0.0, 3), (0.7, 6), (2.2, 9), (1.5, 12)], pair)
    # One burst in three shapes: RAW with JPEG, RAW alone and JPEG alone.
    add(DemoShot("", "street", 600.0, pair, burst="street", best=True))
    add(DemoShot("", "street", 600.6, ("DNG",), burst="street", shift=5))
    add(DemoShot("", "street", 601.2, ("JPG",), burst="street", shift=10, blur=0.9))
    burst("portrait", 900, [(0.0, 0), (0.6, 4), (1.0, -3), (6.0, 6), (2.6, 9)], pair)
    add(DemoShot("", "beach", 1200.0, ("JPG",), burst="beach", best=True))
    add(DemoShot("", "beach", 1200.6, ("JPG",), burst="beach", shift=6, gain=1.9))
    add(DemoShot("", "beach", 1201.2, ("JPG",), burst="beach", shift=12, blur=1.2))
    # A clip of the beach a minute after its burst, and later a video no decoder reads.
    add(DemoShot("", "beach", 1260, ("MOV",)))
    add(DemoShot("", "forest", 1500, ("JPG",), portrait=True))
    lake = burst("lake", 1800, [(1.3, 0), (0.0, 8), (0.8, 16), (1.9, 24), (5.0, 32)], ("JPG",))
    # The same pixels as the burst's best frame, written a few seconds later.
    add(DemoShot("", "lake", 1803.0, ("JPG",), burst="lake", shift=8, copy_of=lake[1]))
    burst("city", 2100, [(0.0, 0), (0.9, 7), (1.8, 14)], pair)
    add(DemoShot("", "hills", 2400, pair, shift=3, twin_of=first))
    add(DemoShot("", "garden", 2700, ("JPG", "MOV"), phone=True))
    add(DemoShot("", "mountain", 2760, ("HEIC",), phone=True))
    burst("cafe", 3000, [(0.8, 0), (1.6, 4), (0.0, 8), (3.2, 12), (1.2, 16)], pair)
    add(DemoShot("", "harbour", 3300, ("DNG",)))
    add(DemoShot("", "clip", 3400, ("MOV",)))
    burst("bridge", 3600, [(0.5, 0), (0.0, 6), (1.4, 12), (2.4, 18)], pair)
    # A file with no capture time and a type the format registry does not know.
    shots.append(DemoShot("INDEX", "index", None, ("BIN",)))
    return tuple(shots)


#: The roll, shot by shot, in the order the card was shot.
DEMO_SHOTS: tuple[DemoShot, ...] = _plan()

#: The shots a new demo roll starts with kept, by scene, with their stars (ADR-0022): the
#: best frame of the bridge burst with three, the forest picture with none. A burst's
#: scene stands for its best frame.
DEMO_KEEPERS: Mapping[str, int | None] = {"bridge": 3, "forest": None}
#: The action the build logs its keeps as. No ``decision_action``, so no undo takes it back.
DEMO_DECISIONS = "demo_decisions"


@dataclass(frozen=True, slots=True)
class DemoCard:
    """A card on disk and what a metadata reader should say about each file."""

    root: Path
    #: Every file by its path relative to :attr:`root`.
    files: Mapping[PurePosixPath, FileMetadata] = field(default_factory=dict)


class DemoMetadataReader:
    """The ``MetadataReader`` for a demo card: it answers from the plan and runs no tool.

    Files are matched by name, which is unique on the card, so the reader works
    on any copy of the card. A file it does not know gets empty metadata.
    """

    def __init__(self, card: DemoCard) -> None:
        self._by_name = {rel_path.name: metadata for rel_path, metadata in card.files.items()}

    def read(self, paths: Sequence[Path]) -> dict[Path, FileMetadata]:
        return {path: self._by_name.get(path.name, FileMetadata()) for path in paths}


def write_demo_card(folder: Path, seed: int = DEFAULT_SEED) -> DemoCard:
    """Write the planned card under ``folder`` and return it.

    The same seed writes the same bytes. Another seed writes the same pictures
    with other grain, so no file of one card has the checksum of a file of the
    other. Every file on a card has content of its own.
    """
    files: dict[PurePosixPath, FileMetadata] = {}
    pictures: dict[str, Image.Image] = {}
    for index, shot in enumerate(DEMO_SHOTS):
        # A file that records no time gets none in its metadata below. The value is unused.
        when = BASE_TIME + timedelta(seconds=shot.seconds or 0.0)
        make, model = _PHONE if shot.phone else _CAMERA
        identifier = f"DEMO-LIVE-{shot.stem}" if _is_live(shot) else None
        tag = f"image-roll demo, seed {seed}, {shot.stem}".encode()
        for rel_path in shot.paths:
            target = folder / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            extension = rel_path.suffix.lstrip(".")
            if extension in ("JPG", "HEIC"):
                picture = (
                    pictures[shot.copy_of]
                    if shot.copy_of is not None
                    else _picture(shot, np.random.default_rng([seed, index]))
                )
                pictures[shot.stem] = picture
                target.write_bytes(_encode(picture, extension, shot, when, make, model))
                files[rel_path] = FileMetadata(
                    capture_time=when,
                    utc_offset_minutes=UTC_OFFSET_MINUTES,
                    make=make,
                    model=model,
                    width=picture.width,
                    height=picture.height,
                    content_identifier=identifier,
                )
            elif extension == "MOV":
                if shot.scene in SCENES:
                    # A QuickTime file is a list of atoms. One more ``free`` atom keeps it a
                    # valid clip and makes this copy's bytes its own.
                    clip = _clip(shot.scene)
                    target.write_bytes(clip + struct.pack(">I", 8 + len(tag)) + b"free" + tag)
                else:
                    target.write_bytes(
                        b"A stand-in for a video file. No decoder reads it.\n" + tag + b"\n"
                    )
                # The stand-in gets the clip's metadata too, like a damaged file whose header
                # exiftool could still read.
                files[rel_path] = FileMetadata(
                    capture_time=when,
                    utc_offset_minutes=UTC_OFFSET_MINUTES,
                    make=make,
                    model=model,
                    width=_CLIP_SIZE[0],
                    height=_CLIP_SIZE[1],
                    duration_seconds=_CLIP_SECONDS,
                    codec=_CLIP_CODEC,
                    content_identifier=identifier,
                )
            elif extension == "DNG":
                target.write_bytes(
                    b"A stand-in for a RAW file. No decoder reads it.\n" + tag + b"\n"
                )
                files[rel_path] = FileMetadata(
                    capture_time=when,
                    utc_offset_minutes=UTC_OFFSET_MINUTES,
                    make=make,
                    model=model,
                )
            elif extension == "xmp":
                target.write_bytes(
                    b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><!-- ' + tag + b" --></x:xmpmeta>\n"
                )
                files[rel_path] = FileMetadata()
            else:
                target.write_bytes(b"A file of a type image-roll does not know.\n" + tag + b"\n")
                files[rel_path] = FileMetadata()
    return DemoCard(root=folder, files=files)


@cache
def _clip(scene: str) -> bytes:
    """A short clip panning across the scene, cut to 16:9 and written with PyAV.

    The scene is drawn once. The same scene gives the same bytes, and the clip is
    made once per process.
    """
    buffer = io.BytesIO()
    width, height = _CLIP_SIZE
    drawn = SCENES[scene](0)
    crop_width = drawn.width - _CLIP_PAN * (_CLIP_FRAMES - 1)
    crop_height = crop_width * height // width
    top = (drawn.height - crop_height) // 2
    with av.open(buffer, "w", format="mov") as output:
        stream = output.add_stream("mpeg4", rate=_CLIP_RATE)
        stream.codec_context.width = width
        stream.codec_context.height = height
        stream.codec_context.pix_fmt = "yuv420p"
        stream.codec_context.bit_rate = 4_000_000
        for index in range(_CLIP_FRAMES):
            left = index * _CLIP_PAN
            box = (left, top, left + crop_width, top + crop_height)
            frame = drawn.crop(box).resize(_CLIP_SIZE)
            for packet in stream.encode(av.VideoFrame.from_image(frame)):
                output.mux(packet)
        for packet in stream.encode():
            output.mux(packet)
    return buffer.getvalue()


def _keep_the_keepers(catalogue: Catalogue, roll_id: int) -> None:
    """Keep the shots of :data:`DEMO_KEEPERS` with their stars, as one logged action."""
    keys = {
        str(shot.folder / shot.stem): DEMO_KEEPERS[shot.scene]
        for shot in DEMO_SHOTS
        if shot.scene in DEMO_KEEPERS and (shot.burst is None or shot.best)
    }
    shots = catalogue.list_shots(roll_id)
    ratings = {shot.id: keys[shot.key] for shot in shots if shot.key in keys}
    catalogue.set_decisions(
        roll_id,
        [(shot_id, Decision.KEEP) for shot_id in ratings],
        actor=DEMO_SOURCE,
        action=DEMO_DECISIONS,
        ratings=ratings,
    )


def _is_live(shot: DemoShot) -> bool:
    return "MOV" in shot.files and len(shot.files) > 1


def _picture(shot: DemoShot, rng: np.random.Generator) -> Image.Image:
    """Draw the shot's scene, then spoil it the way the plan says."""
    drawn = np.asarray(SCENES[shot.scene](shot.shift), dtype=np.float32)
    # Fine detail, the same in all three channels, so a sharp frame measures as sharp.
    grain = rng.normal(0.0, _GRAIN, drawn.shape[:2]).astype(np.float32)
    detailed = drawn * shot.gain + grain[:, :, None]
    picture = Image.fromarray(np.clip(detailed, 0, 255).astype(np.uint8), "RGB")
    if shot.blur > 0:
        picture = picture.filter(ImageFilter.GaussianBlur(shot.blur))
    return picture


def _encode(
    picture: Image.Image,
    extension: str,
    shot: DemoShot,
    when: datetime,
    make: str,
    model: str,
) -> bytes:
    exif = Image.Exif()
    exif[_EXIF_MAKE] = make
    exif[_EXIF_MODEL] = model
    exif[_EXIF_DATE_TIME] = when.strftime("%Y:%m:%d %H:%M:%S")
    stored = picture
    if shot.portrait:
        stored = picture.transpose(Image.Transpose.ROTATE_90)
        exif[_EXIF_ORIENTATION] = _TURNED_RIGHT
    buffer = io.BytesIO()
    if extension == "HEIC":
        stored.save(buffer, "HEIF", quality=_JPEG_QUALITY, exif=exif.tobytes())
    else:
        stored.save(buffer, "JPEG", quality=_JPEG_QUALITY, exif=exif.tobytes())
    return buffer.getvalue()


@dataclass(frozen=True, slots=True)
class DemoResult:
    """What :func:`build_demo_roll` did."""

    roll_name: str
    shots: int = 0
    shots_by_shape: Mapping[ShotShape, int] = field(default_factory=dict)
    #: What the analysis found. ``None`` when the dataset already held a demo roll.
    summary: RollSummary | None = None

    @property
    def created(self) -> bool:
        """False when the dataset already held a demo roll and nothing was added."""
        return self.summary is not None


def build_demo_roll(
    settings: Settings, *, seed: int = DEFAULT_SEED, force: bool = False
) -> DemoResult:
    """Put one analysed demo roll into the dataset and say what happened.

    Creates the dataset folders and the catalogue when they are missing. A
    dataset that already holds a demo roll is left alone. A dataset that holds
    any other roll is refused unless ``force`` is set, so the drawn pictures
    never land in a real library by accident.
    """
    try:
        settings.ensure_layout()
    except OSError as error:
        raise DemoError(
            f"Couldn't build the demo roll: the dataset folders under {settings.photos_root} "
            f"could not be created ({error}).",
            hint=f"Point {ENV_PHOTOS_ROOT} at a folder this user can write to, for example "
            f"{ENV_PHOTOS_ROOT}=.local/photos",
        ) from error
    with Catalogue.open(settings.catalogue_db) as catalogue:
        rolls = catalogue.list_rolls()
    existing = next((roll for roll in rolls if roll.source == DEMO_SOURCE), None)
    if existing is not None:
        return DemoResult(roll_name=existing.name)
    if rolls and not force:
        raise DemoError(
            f"Couldn't add the demo roll to the dataset at {settings.photos_root}: it already "
            f"holds {len(rolls)} roll{'' if len(rolls) == 1 else 's'} from a real source (the "
            f"newest is {rolls[0].name!r}), and the demo's drawn pictures do not belong in a "
            "real library.",
            hint=f"Use a local folder for development: {ENV_PHOTOS_ROOT}=.local/photos. To add "
            "the demo roll to this dataset anyway: image-roll demo-roll --force",
        )
    with tempfile.TemporaryDirectory(prefix="image-roll-demo-") as temporary:
        card = write_demo_card(Path(temporary) / "card", seed)
        ingested = ingest(
            card.root, settings, source_name=DEMO_SOURCE, reader=DemoMetadataReader(card)
        )
    if ingested.roll is None:
        raise DemoError(
            f"Couldn't build the demo roll: the catalogue at {settings.catalogue_db} already "
            f"holds every file the demo card has for seed {seed}, under another source.",
            hint=f"Draw the card with another seed: image-roll demo-roll --force --seed {seed + 1}",
        )
    with Catalogue.open(settings.catalogue_db) as catalogue:
        summary = analyse_roll(settings, catalogue, ingested.roll.name)
        _keep_the_keepers(catalogue, ingested.roll.id)
    return DemoResult(
        roll_name=ingested.roll.name,
        shots=ingested.shots,
        shots_by_shape=dict(ingested.shots_by_shape),
        summary=summary,
    )
