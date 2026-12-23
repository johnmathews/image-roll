"""scripts/measure_models.py and scripts/measure_report.py: the model measurement harness.

The harness is a tool for Phase 1's measurements, not part of the package. These tests run it
on generated images with stub candidates: no model is downloaded and no model runtime is
needed. The roll the proxies are made from goes through the real analyse, promote, archive and
close, so its files sit where a closed roll's files sit: keepers under ``library/``, the rest
under ``_rejected/<roll>/``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import resource
import socket
import sqlite3
import sys
from contextlib import closing, suppress
from pathlib import Path, PurePosixPath
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image, ImageFilter

from image_roll.analysis.run import analyse_roll
from image_roll.catalogue.models import FileKind, ScannedFile, ShotDraft, ShotShape, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from scripts import measure_candidates as mc
from scripts import measure_models as mm
from scripts import measure_report as mr
from tests.analysis.conftest import at, jpeg_bytes, scene
from tests.ingest.support import finish_roll
from tests.promote.rolls import make_read_only
from tests.support.rolls import tree_snapshot

ROLL = "2026-12-01_test_01"


# --- a closed roll of RAW+JPEG pairs and one video -------------------------------------------


def pair(key: str, image: Image.Image) -> tuple[str, ShotShape, list[tuple[str, bytes, FileKind]]]:
    """A RAW+JPEG pair. The RAW holds bytes no decoder reads: the JPEG is tried first."""
    return (
        key,
        ShotShape.RAW_RENDERED,
        [
            (f"DCIM/100TEST/{key}.JPG", jpeg_bytes(image), FileKind.RENDERED),
            (f"DCIM/100TEST/{key}.RAF", b"raw sensor data of " + key.encode(), FileKind.RAW),
        ],
    )


def build_closed_roll(settings: Settings) -> dict[str, int]:
    """Three pairs and a video, analysed, then closed with A and C kept. Returns shot ids."""
    shots = [
        (*pair("A", scene(1, (480, 360))), at(0)),
        (*pair("B", scene(1, (480, 360), shift=6)), at(1)),
        (*pair("C", scene(7, (480, 360))), at(100)),
        ("V", ShotShape.VIDEO, [("DCIM/100TEST/V.MOV", b"not a movie", FileKind.VIDEO)], at(200)),
    ]
    folder = settings.inbox / ROLL
    drafts: list[ShotDraft] = []
    for key, shape, files, capture_time in shots:
        scanned: list[ScannedFile] = []
        for path, data, kind in files:
            target = folder / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            scanned.append(
                ScannedFile(
                    rel_path=PurePosixPath(path),
                    size=len(data),
                    sha256=hashlib.sha256(data).hexdigest(),
                    kind=kind,
                    format=PurePosixPath(path).suffix[1:].lower(),
                )
            )
        drafts.append(
            ShotDraft(key=key, shape=shape, files=tuple(scanned), capture_time=capture_time)
        )
    make_read_only(folder)
    with Catalogue.open(settings.catalogue_db) as catalogue:
        roll = catalogue.create_roll(ROLL, "test", drafts, actor="ingest")
        analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)
        ids = {shot.key: shot.id for shot in catalogue.list_shots(roll.id)}
    finish_roll(settings, ROLL, not_kept=("B", "V"))
    return ids


def copy_catalogue(settings: Settings, target: Path) -> Path:
    """A copy of the catalogue taken the way the lead takes one: SQLite's backup."""
    with (
        closing(sqlite3.connect(settings.catalogue_db)) as source,
        closing(sqlite3.connect(target)) as copy,
    ):
        source.backup(copy)
    return target


def every_entry(root: Path) -> dict[str, tuple[int, int]]:
    """Every path under ``root``, folders included: its mode and modification time."""
    return {
        path.relative_to(root).as_posix(): (path.lstat().st_mode, path.lstat().st_mtime_ns)
        for path in sorted(root.rglob("*"))
    }


@pytest.fixture
def closed(settings: Settings, tmp_path: Path) -> tuple[Path, dict[str, int]]:
    ids = build_closed_roll(settings)
    return copy_catalogue(settings, tmp_path / "copy.db"), ids


def test_proxies_link_the_roll_and_make_a_proxy_per_photo_shot_without_touching_the_source(
    settings: Settings, tmp_path: Path, closed: tuple[Path, dict[str, int]]
) -> None:
    copy, ids = closed
    with Catalogue.open(settings.catalogue_db) as catalogue:
        stages = {str(f.rel_path): f.stage for f in catalogue.list_files()}
    assert stages["DCIM/100TEST/A.JPG"] is Stage.ARCHIVED
    assert stages["DCIM/100TEST/B.JPG"] is Stage.SET_ASIDE
    files_before = tree_snapshot(settings.photos_root)
    entries_before = every_entry(settings.photos_root)
    scratch = tmp_path / "scratch"

    code = mm.main(
        [
            "proxies",
            "--catalogue",
            str(copy),
            "--photos-root",
            str(settings.photos_root),
            "--roll",
            ROLL,
            "--scratch",
            str(scratch),
        ]
    )

    assert code == 0
    assert tree_snapshot(settings.photos_root) == files_before
    assert every_entry(settings.photos_root) == entries_before
    rows = [json.loads(line) for line in (scratch / "manifest.jsonl").read_text().splitlines()]
    assert [row["key"] for row in rows] == ["A", "B", "C"]
    for row in rows:
        assert row["shot_id"] == ids[row["key"]]
        assert row["source"] == f"{row['key']}.JPG"
        for size in ("preview", "thumb"):
            proxy = scratch / row[size]
            assert proxy.is_file()
            assert proxy.resolve().is_relative_to(scratch.resolve())
        with Image.open(scratch / row["preview"]) as preview:
            assert preview.size == (480, 360)
        assert row["readings"]["sharpness"]["value"] > 0
        assert row["group"]["kind"] in ("burst", "similar", "single")
        assert row["rank"] is not None
    a, b, c = rows
    assert a["group"]["id"] == b["group"]["id"] != c["group"]["id"]
    assert a["group"]["size"] == 2 and c["group"]["size"] == 1
    assert c["suggestion"] == "pick"
    assert a["decision"] == "keep" and b["decision"] == "undecided"
    # Each file of a photo shot is linked from the scratch inbox to where the close left it.
    inbox = scratch / "root" / "00_inbox" / ROLL / "DCIM" / "100TEST"
    assert (inbox / "A.JPG").is_symlink()
    assert (inbox / "A.JPG").resolve().is_relative_to(settings.library.resolve())
    assert (inbox / "B.JPG").resolve().is_relative_to((settings.rejected / ROLL).resolve())
    assert not (inbox / "V.MOV").exists()
    summary = json.loads((scratch / "proxies.json").read_text())
    assert summary["photo_shots"] == 3 and summary["videos_skipped"] == 1
    assert summary["proxies_made"] == 3 and summary["no_preview"] == 0

    # A second run reuses every proxy and still changes nothing under the photos root.
    again = ["proxies", "--catalogue", str(copy), "--photos-root", str(settings.photos_root)]
    assert mm.main([*again, "--roll", ROLL, "--scratch", str(scratch)]) == 0
    assert json.loads((scratch / "proxies.json").read_text())["proxies_reused"] == 3
    assert tree_snapshot(settings.photos_root) == files_before


@pytest.mark.parametrize("inside", ["scratch", "catalogue"])
def test_proxies_refuse_to_write_under_the_photos_root(
    settings: Settings, tmp_path: Path, inside: str, capsys: pytest.CaptureFixture[str]
) -> None:
    under = settings.photos_root / "10_cull" / "measure"
    scratch = under if inside == "scratch" else tmp_path / "scratch"
    copy = under / "copy.db" if inside == "catalogue" else tmp_path / "copy.db"
    entries_before = every_entry(settings.photos_root)

    code = mm.main(
        [
            "proxies",
            "--catalogue",
            str(copy),
            "--photos-root",
            str(settings.photos_root),
            "--roll",
            ROLL,
            "--scratch",
            str(scratch),
        ]
    )

    assert code == 2
    assert "photos root" in capsys.readouterr().err
    assert every_entry(settings.photos_root) == entries_before


# --- measuring with stub candidates ----------------------------------------------------------


def frame(seed: int, *, sharp_centre: bool) -> Image.Image:
    """A frame whose centre or border holds the fine detail, the other part blurred."""
    sharp = scene(seed, (400, 300))
    soft = sharp.filter(ImageFilter.GaussianBlur(4))
    inner, outer = (sharp, soft) if sharp_centre else (soft, sharp)
    result = outer.copy()
    result.paste(inner.crop((100, 75, 300, 225)), (100, 75))
    return result


def manifest_row(
    shot_id: int, key: str, group: int, size: int, position: int, suggestion: str
) -> dict[str, Any]:
    return {
        "shot_id": shot_id,
        "key": key,
        "capture_time": None,
        "decision": "undecided",
        "group": {
            "id": group,
            "kind": "burst" if size > 1 else "single",
            "position": group,
            "size": size,
        },
        "position": position,
        "rank": position + 1,
        "score": 50.0,
        "suggestion": suggestion,
        "suggestion_reason": None,
        "readings": {},
        "preview": f"previews/{key}.jpg",
        "thumb": f"previews/{key}.jpg",
        "source": f"{key}.JPG",
        "no_preview_reason": None,
    }


@pytest.fixture
def scratch(tmp_path: Path) -> Path:
    """Four frames in three groups: G1 is P (picked today, soft subject) and Q (sharp subject),
    G2 is R alone and G3 is S alone."""
    folder = tmp_path / "scratch"
    (folder / "previews").mkdir(parents=True)
    frames = {
        "P": frame(1, sharp_centre=False),
        "Q": frame(1, sharp_centre=True),
        "R": frame(5, sharp_centre=True),
        "S": frame(9, sharp_centre=True),
    }
    for key, image in frames.items():
        image.save(folder / "previews" / f"{key}.jpg", quality=90)
    rows = [
        manifest_row(11, "P", 1, 2, 0, "pick"),
        manifest_row(12, "Q", 1, 2, 1, "none"),
        manifest_row(13, "R", 2, 1, 0, "pick"),
        manifest_row(14, "S", 3, 1, 0, "pick"),
    ]
    (folder / "manifest.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    return folder


class Stub:
    """A candidate that needs no model file. Each kind gives an answer the report can flag.

    The frames are 400 by 300 and the saliency stub's subject is the middle half of each side,
    x 100 to 300 and y 75 to 225, so the other kinds' answers are made to sit around it.
    """

    files: tuple[str, ...] = ()
    threads_note = "a stub: no threads"

    def __init__(self, kind: mc.Kind, name: str | None = None, *, reverse: bool = False) -> None:
        self.name = name or f"stub-{kind}"
        self.kind: mc.Kind = kind
        self.reverse = reverse
        self.seen = 0
        self.loaded_with: int | None = None
        self.closed = False

    def load(self, cache: Path, threads: int) -> None:
        self.loaded_with = threads

    def prepare(self, image: Image.Image) -> Any:
        return np.asarray(image, dtype=np.float32)

    def infer(self, prepared: Any) -> mc.Output:
        index, self.seen = self.seen, self.seen + 1
        if self.kind == "faces":
            # The second frame has a face with a shut left eye, the third an open-eyed face.
            faces = {
                1: (mc.Face(box=(0.2, 0.1, 0.3, 0.4), blink_left=0.83, blink_right=0.1),),
                2: (mc.Face(box=(0.5, 0.5, 0.2, 0.2), blink_left=0.1, blink_right=0.2),),
            }
            return mc.Output(faces=faces.get(index, ()))
        if self.kind == "saliency":
            height, width = prepared.shape[:2]
            mask = np.zeros((64, 64), dtype=np.float32)
            mask[16:48, 16:48] = 1.0
            assert (height, width) == (300, 400)
            return mc.Output(mask=mask, extra={"raw_max": 1.0})
        if self.kind == "detection":
            # The subject's own box, a dog just right of it, a faint bottle in a corner, and from
            # the third frame on a car along the left edge: large and away from the subject.
            boxes = [
                mc.Box(100, 75, 300, 225, 0.9, 0),
                mc.Box(310, 120, 340, 200, 0.8, 16),
                mc.Box(380, 5, 395, 20, 0.3, 39),
            ]
            if index >= 2:
                boxes.append(mc.Box(0, 0, 40, 300, 0.7, 2))
            return mc.Output(boxes=tuple(boxes), extra={"threshold": 0.5})
        if self.kind == "depth":
            # Far at the top, near at the bottom, at a quarter of the frame's size.
            rows = np.repeat(np.linspace(0.0, 10.0, 75, dtype=np.float32)[:, None], 100, axis=1)
            return mc.Output(depth=rows)
        if self.kind == "aesthetic":
            scores = [6.0, 5.0, 4.0, 3.0]
            return mc.Output(score=scores[index] if not self.reverse else -scores[index])
        # Embeddings: P, Q and R look alike, S looks like nothing else.
        vectors = [[1.0, 0.0, 0.0], [0.99, 0.1, 0.0], [0.98, 0.0, 0.2], [0.0, 0.0, 1.0]]
        vector = np.asarray(vectors[index], dtype=np.float32)
        return mc.Output(vector=vector / np.linalg.norm(vector))

    def close(self) -> None:
        self.closed = True


def rows_of(scratch: Path, name: str) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in (scratch / "results" / f"{name}.jsonl").read_text().splitlines()
    ]


@pytest.mark.parametrize(
    "kind", ["faces", "saliency", "embedding", "detection", "depth", "aesthetic"]
)
def test_measure_writes_a_row_per_shot_with_seconds_and_peak_memory(
    scratch: Path, tmp_path: Path, kind: mc.Kind
) -> None:
    stub = Stub(kind)

    summary = mm.measure(scratch, stub, tmp_path / "cache", threads=2)

    rows = rows_of(scratch, stub.name)
    assert [row["key"] for row in rows] == ["P", "Q", "R", "S"]
    for row in rows:
        assert row["error"] is None
        for field in ("load_image", "prepare", "inference", "total", "after"):
            assert row["seconds"][field] >= 0
        assert row["seconds"]["total"] >= row["seconds"]["inference"]
    assert stub.loaded_with == 2 and stub.closed
    assert summary["shots"] == 4 and summary["errors"] == 0
    assert summary["threads"] == 2 and summary["kind"] == kind
    assert summary["peak_rss_bytes"]["end"] > 10 * 2**20
    assert summary["seconds_per_shot"]["inference"]["median"] >= 0
    assert json.loads((scratch / "results" / f"{stub.name}.summary.json").read_text()) == summary
    if kind == "faces":
        assert rows[1]["reading"]["faces"][0]["blink_left"] == pytest.approx(0.83)
        assert rows[1]["reading"]["max_blink"] == pytest.approx(0.83)
        assert rows[0]["reading"] == {"faces": [], "max_blink": None}
    if kind == "saliency":
        p, q = rows[0]["reading"], rows[1]["reading"]
        assert 0.2 < p["area"] < 0.3
        assert q["inside"] > q["outside"] and p["inside"] < p["outside"]
        assert (scratch / p["mask"]).is_file()
        # The whole-frame variance is the one the sharpness signal reads off the same frame.
        from image_roll.analysis.signals import Sharpness, load_frame

        whole = Sharpness().measure(load_frame(scratch / "previews" / "P.jpg")).value
        assert p["whole"] == pytest.approx(whole)
    if kind == "embedding":
        vector = np.load(scratch / rows[0]["reading"]["vector"])
        assert vector.shape == (3,)
        assert float(np.linalg.norm(vector)) == pytest.approx(1.0)
    if kind == "saliency":
        # The mask's geometry: a centred box half the frame's width and height.
        geometry = rows[0]["reading"]["geometry"]
        assert geometry["centroid"] == pytest.approx([0.5, 0.5], abs=0.01)
        assert geometry["centre_distance"] == pytest.approx(0.0, abs=0.01)
        assert geometry["components"] == 1 and geometry["cut_off"] == 0.0
        assert rows[0]["reading"]["placement"] == "centred"
    if kind == "detection":
        reading = rows[2]["reading"]
        assert reading["size"] == [400, 300] and reading["threshold"] == 0.5
        assert [box["name"] for box in reading["boxes"]] == ["person", "dog", "car", "bottle"]
        assert reading["boxes"][0]["box"] == [100, 75, 300, 225]
        # No saliency run in this scratch folder: no subject to relate the boxes to.
        assert reading["mask_from"] is None and reading["verdict"] == "no subject"
    if kind == "depth":
        reading = rows[0]["reading"]
        assert [band["name"] for band in reading["bands"]] == ["foreground", "middle", "background"]
        assert sum(band["share"] for band in reading["bands"]) == pytest.approx(1.0)
        assert reading["subject_band"] is None
        assert (scratch / reading["overlay"]).is_file()
        assert np.load(scratch / reading["map"]).ndim == 2
    if kind == "aesthetic":
        assert [row["reading"]["score"] for row in rows] == [6.0, 5.0, 4.0, 3.0]


def test_detection_and_depth_read_the_subject_mask_of_an_earlier_run(
    scratch: Path, tmp_path: Path
) -> None:
    mm.measure(scratch, Stub("saliency"), tmp_path / "cache", threads=1)

    mm.measure(scratch, Stub("detection"), tmp_path / "cache", threads=1, mask_from="stub-saliency")
    mm.measure(scratch, Stub("depth"), tmp_path / "cache", threads=1, mask_from="stub-saliency")

    detected = rows_of(scratch, "stub-detection")
    first, third = detected[0]["reading"], detected[2]["reading"]
    assert first["mask_from"] == "stub-saliency"
    roles = [relation["role"] for relation in first["relations"]]
    # The bottle scores 0.3, under the threshold: it is kept but not related.
    assert roles == ["subject", "supporting"]
    assert first["verdict"] == "with supporting"
    assert [relation["role"] for relation in third["relations"]] == [
        "subject",
        "supporting",
        "competing",
    ]
    assert third["verdict"] == "with competing"
    depth = rows_of(scratch, "stub-depth")[0]["reading"]
    # The subject is the frame's middle half, which the middle band holds most of.
    assert depth["subject_band"] == "middle" and depth["subject_band_majority"] == "middle"
    summary = json.loads((scratch / "results" / "stub-depth.summary.json").read_text())
    assert summary["mask_from"] == "stub-saliency"


def test_a_run_name_keeps_two_runs_of_one_model_apart(scratch: Path, tmp_path: Path) -> None:
    mm.measure(scratch, Stub("aesthetic"), tmp_path / "cache", threads=1, run_name="stub-t1")
    mm.measure(scratch, Stub("aesthetic"), tmp_path / "cache", threads=2, run_name="stub-t2")

    one = json.loads((scratch / "results" / "stub-t1.summary.json").read_text())
    two = json.loads((scratch / "results" / "stub-t2.summary.json").read_text())
    assert (one["model"], one["run"], one["threads"]) == ("stub-aesthetic", "stub-t1", 1)
    assert (two["model"], two["run"], two["threads"]) == ("stub-aesthetic", "stub-t2", 2)
    assert len(rows_of(scratch, "stub-t1")) == len(rows_of(scratch, "stub-t2")) == 4


def test_a_model_that_cannot_load_is_reported_not_raised(scratch: Path, tmp_path: Path) -> None:
    class TooBig(Stub):
        def load(self, cache: Path, threads: int) -> None:
            raise MemoryError("cannot allocate 5 GiB")

    summary = mm.measure(scratch, TooBig("depth"), tmp_path / "cache", threads=2)

    assert summary["load_error"] == "MemoryError: cannot allocate 5 GiB"
    assert summary["shots"] == 0 and summary["peak_rss_bytes"]["end"] > 0
    assert (
        mm.main(
            ["measure", "--model", "dfine-n", "--cache", str(tmp_path / "none"), "--scratch", "x"]
        )
        == 2
    )


def test_measure_limit_takes_the_first_shots_only(scratch: Path, tmp_path: Path) -> None:
    summary = mm.measure(scratch, Stub("embedding"), tmp_path / "cache", threads=1, limit=2)

    assert [row["key"] for row in rows_of(scratch, "stub-embedding")] == ["P", "Q"]
    assert summary["shots"] == 2 and summary["limit"] == 2


def test_measure_on_the_command_line_runs_a_registered_candidate(
    scratch: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(mc.CANDIDATES, "stub-faces", lambda: Stub("faces"))

    code = mm.main(
        [
            "measure",
            "--model",
            "stub-faces",
            "--cache",
            str(tmp_path / "cache"),
            "--scratch",
            str(scratch),
            "--threads",
            "1",
            "--limit",
            "3",
        ]
    )

    assert code == 0
    assert len(rows_of(scratch, "stub-faces")) == 3


class Caller(Stub):
    """A candidate that opens a connection: one to this machine, one to a documentation address."""

    def infer(self, prepared: Any) -> mc.Output:
        if self.seen == 0:
            with socket.create_server(("127.0.0.1", 0)) as server:
                socket.create_connection(server.getsockname(), timeout=1).close()
            with suppress(OSError):
                socket.create_connection(("192.0.2.1", 9), timeout=0.01).close()
        return super().infer(prepared)


def test_network_check_records_connections_that_leave_the_machine(
    scratch: Path, tmp_path: Path
) -> None:
    summary = mm.measure(
        scratch, Caller("embedding"), tmp_path / "cache", threads=1, network_check=True, grace=0
    )

    check = summary["network_check"]
    assert check["python_connects"] == ["192.0.2.1:9"]
    assert check["samples"] >= 1
    assert check["method"]


def test_a_failing_shot_is_recorded_and_the_run_goes_on(scratch: Path, tmp_path: Path) -> None:
    (scratch / "previews" / "Q.jpg").write_bytes(b"not a jpeg")

    summary = mm.measure(scratch, Stub("faces"), tmp_path / "cache", threads=1)

    rows = rows_of(scratch, "stub-faces")
    assert [row["error"] is None for row in rows] == [True, False, True, True]
    assert summary["errors"] == 1


def test_peak_rss_is_in_bytes_on_every_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    class Usage:
        ru_maxrss = 1000

    monkeypatch.setattr(resource, "getrusage", lambda who: Usage())
    monkeypatch.setattr(sys, "platform", "darwin")
    assert mm.peak_rss_bytes() == 1000
    monkeypatch.setattr(sys, "platform", "linux")
    assert mm.peak_rss_bytes() == 1000 * 1024


# --- fetching pinned files -------------------------------------------------------------------


def pinned(tmp_path: Path, data: bytes, *, sha256: str | None = None) -> mc.ModelFile:
    source = tmp_path / "upstream" / "model.onnx"
    source.parent.mkdir(exist_ok=True)
    source.write_bytes(data)
    return mc.ModelFile(
        name="model.onnx",
        url=source.as_uri(),
        sha256=sha256 or hashlib.sha256(data).hexdigest(),
        size=len(data),
        licence="MIT",
    )


def test_fetch_puts_a_file_in_place_only_when_its_checksum_matches(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    good = pinned(tmp_path, b"weights")

    assert mm.fetch_file(good, cache) == "fetched"
    assert (cache / "model.onnx").read_bytes() == b"weights"
    assert mm.fetch_file(good, cache) == "present"

    bad = pinned(tmp_path, b"other weights", sha256="0" * 64)
    (cache / "model.onnx").unlink()
    with pytest.raises(mm.HarnessError, match="SHA-256"):
        mm.fetch_file(bad, cache)
    assert sorted(path.name for path in cache.iterdir()) == []


def test_measure_refuses_a_model_file_that_is_missing_or_wrong(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    cache.mkdir()
    file = pinned(tmp_path, b"weights")

    with pytest.raises(mm.HarnessError, match="missing"):
        mm.check_files([file], cache)
    (cache / "model.onnx").write_bytes(b"tampered")
    with pytest.raises(mm.HarnessError, match="SHA-256"):
        mm.check_files([file], cache)


def test_every_candidate_names_pinned_files_with_a_licence() -> None:
    assert set(mc.CANDIDATES) >= {
        "mediapipe-tasks",
        "mediapipe-onnx-qtmesh",
        "mediapipe-onnx-t9749",
        "u2netp",
        "u2net",
        "birefnet-lite-512",
        "birefnet-lite-1024",
        "dinov2-small",
        "siglip2-base",
        "clip-b32",
        "dfine-n",
        "dfine-s",
        "rtdetr-v2-s",
        "depth-anything-v2-small-518",
        "depth-anything-v2-small-364",
        "depth-anything-v2-small-int8-518",
        "depth-anything-v2-base-518",
        "depth-anything-v2-large-518",
        "midas-v21-small-256",
    }
    for name, make in mc.CANDIDATES.items():
        candidate = make()
        assert candidate.name == name
        for file in candidate.files:
            entry = mc.MODEL_FILES[file]
            assert entry.url.startswith("https://")
            assert len(entry.sha256) == 64 and entry.size > 0 and entry.licence


# --- the report ------------------------------------------------------------------------------


KINDS: tuple[mc.Kind, ...] = ("faces", "saliency", "embedding")


def run_all_stubs(scratch: Path, tmp_path: Path) -> None:
    for kind in KINDS:
        mm.measure(scratch, Stub(kind), tmp_path / "cache", threads=1)


def test_report_shows_each_flagged_shot_with_marks_and_no_outside_resource(
    scratch: Path, tmp_path: Path
) -> None:
    run_all_stubs(scratch, tmp_path)

    out = mr.write_report(scratch)

    page = out.read_text()
    assert out == scratch / "report.html"
    # Faces: Q's shut eye is flagged, R's open eyes are not.
    faces = section(page, "faces")
    assert 'data-key="faces:stub-faces:12"' in faces
    assert "0.83" in faces
    assert "faces:stub-faces:13" not in faces
    # Saliency: in G1 today's pick P has a soft subject, Q a sharp one.
    saliency = section(page, "saliency")
    assert 'data-key="saliency-pick:stub-saliency:1"' in saliency
    assert "previews/P.jpg" in saliency and "previews/Q.jpg" in saliency
    assert "results/stub-saliency/masks/" in saliency
    # Embeddings: R's group would join G1, S's would not.
    embeddings = section(page, "embeddings")
    assert "embedding:stub-embedding:" in embeddings
    assert "previews/R.jpg" in embeddings
    assert "previews/S.jpg" not in embeddings
    # Marks are kept in the browser and exported, and nothing is fetched from outside.
    assert "localStorage" in page and "Download marks" in page
    for attribute in ("src=", "href="):
        for value in page.split(attribute)[1:]:
            assert not value.lstrip("\"'").startswith(("http:", "https:", "//"))


def test_report_on_the_command_line(scratch: Path, tmp_path: Path) -> None:
    run_all_stubs(scratch, tmp_path)
    out = tmp_path / "elsewhere" / "marks.html"

    assert mm.main(["report", "--scratch", str(scratch), "--out", str(out)]) == 0

    page = out.read_text()
    # Links into the scratch folder are relative to where the report is.
    assert os.path.relpath(scratch / "previews" / "Q.jpg", out.parent) in page


def section(page: str, name: str) -> str:
    start = page.index(f'<section id="{name}">')
    return page[start : page.index("</section>", start)]


# --- faces: MediaPipe's models under ONNX Runtime, and the head angle -------------------------


def test_blazeface_anchors_are_the_896_of_the_short_range_detector() -> None:
    anchors = mc.blazeface_anchors()

    assert anchors.shape == (896, 2)
    # 16 by 16 cells of stride 8 with two anchors each, then 8 by 8 cells with six each.
    assert anchors[0] == pytest.approx((0.5 / 16, 0.5 / 16))
    assert anchors[1] == pytest.approx((0.5 / 16, 0.5 / 16))
    assert anchors[2] == pytest.approx((1.5 / 16, 0.5 / 16))
    assert anchors[512] == pytest.approx((0.5 / 8, 0.5 / 8))
    assert anchors[517] == pytest.approx((0.5 / 8, 0.5 / 8))
    assert anchors[518] == pytest.approx((1.5 / 8, 0.5 / 8))
    assert anchors[-1] == pytest.approx((7.5 / 8, 7.5 / 8))


def test_letterbox_maps_the_detector_tensor_back_to_image_pixels() -> None:
    # A 200 by 100 frame fills the 128 square's width and the middle half of its height.
    box = mc.Letterbox.of((200, 100), 128)

    assert box.scale == pytest.approx(0.64)
    assert (box.pad_x, box.pad_y) == pytest.approx((0.0, 32.0))
    assert box.to_image(np.asarray([[0.5, 0.5], [0.0, 0.25], [1.0, 0.75]])) == pytest.approx(
        np.asarray([[100.0, 50.0], [0.0, 0.0], [200.0, 100.0]])
    )
    assert box.affine() == pytest.approx((1 / 0.64, 0.0, 0.0, 0.0, 1 / 0.64, -32 / 0.64))


def test_decode_detections_reads_boxes_keypoints_and_scores_off_their_anchors() -> None:
    anchors = mc.blazeface_anchors()
    regressors = np.zeros((896, 16), np.float32)
    logits = np.full(896, -10.0, np.float32)
    # Anchor 600: a 32 by 16 box shifted 12.8 px right, keypoints 0 and 1 either side of the
    # anchor (MediaPipe reads keypoints off the anchor, not off the box).
    regressors[600, :4] = (12.8, 0.0, 32.0, 16.0)
    regressors[600, 4:8] = (-6.4, 0.0, 6.4, 0.0)
    logits[600] = 2.0
    logits[601] = 1000.0  # clipped to 100, then the sigmoid: a score of 1
    logits[10] = -0.1  # under 0.5: dropped
    box = mc.Letterbox.of((256, 256), 128)

    found = mc.decode_detections(regressors, logits, anchors, box, min_score=0.5)

    assert [round(d.score, 4) for d in found] == [round(1 / (1 + np.exp(-2.0)), 4), 1.0]
    first = found[0]
    centre = anchors[600] * 256 + (25.6, 0.0)
    assert first.box == pytest.approx((centre[0] - 32, centre[1] - 16, 64.0, 32.0))
    assert first.keypoints[0] == pytest.approx(anchors[600] * 256 - (12.8, 0.0))
    assert first.keypoints[1] == pytest.approx(anchors[600] * 256 + (12.8, 0.0))


def detection(x: float, y: float, size: float, score: float) -> mc.Detection:
    keypoints = np.asarray([[x + 0.3 * size, y + 0.4 * size], [x + 0.7 * size, y + 0.4 * size]])
    return mc.Detection(box=(x, y, size, size), keypoints=keypoints, score=score)


def test_weighted_nms_merges_overlapping_boxes_by_score_and_keeps_the_rest() -> None:
    strong = detection(100, 100, 50, 0.9)
    weaker = detection(110, 100, 50, 0.6)  # IoU 0.67 with the strong one
    apart = detection(400, 400, 50, 0.7)

    kept = mc.weighted_nms([weaker, apart, strong], threshold=0.3)

    assert [d.score for d in kept] == [0.9, 0.7]
    assert kept[0].box[0] == pytest.approx((100 * 0.9 + 110 * 0.6) / 1.5)
    assert kept[0].keypoints[0, 0] == pytest.approx((115 * 0.9 + 125 * 0.6) / 1.5)
    assert kept[1].box == apart.box


def test_face_roi_is_the_detection_box_grown_and_turned_to_the_eye_line() -> None:
    level = mc.face_roi(detection(100, 200, 40, 0.9))
    assert (level.cx, level.cy, level.side, level.angle) == pytest.approx((120, 220, 60, 0))

    # The eye on the image's right sits lower: the face leans that way, a positive angle.
    leaning = mc.Detection(
        box=(100, 200, 40, 30),
        keypoints=np.asarray([[110.0, 210.0], [130.0, 230.0]]),
        score=0.9,
    )
    roi = mc.face_roi(leaning)
    assert roi.angle == pytest.approx(np.pi / 4)
    assert roi.side == pytest.approx(60)


def test_a_crop_point_maps_to_the_same_image_point_by_the_affine_and_the_projection() -> None:
    roi = mc.Roi(cx=300.0, cy=200.0, side=128.0, angle=np.pi / 6)
    crop = 256
    points = np.asarray([[128.0, 128.0, 0.0], [256.0, 128.0, 25.6], [0.0, 0.0, -12.8]])

    projected = mc.project_landmarks(points, roi, crop)

    assert projected[0] == pytest.approx((300.0, 200.0, 0.0))
    half = 64.0
    assert projected[1] == pytest.approx(
        (300 + half * np.cos(np.pi / 6), 200 + half * np.sin(np.pi / 6), 12.8)
    )
    a, b, c, d, e, f = roi.affine(crop)
    for u, v, _ in points:
        assert (a * u + b * v + c, d * u + e * v + f) == pytest.approx(
            tuple(mc.project_landmarks(np.asarray([[u, v, 0.0]]), roi, crop)[0, :2])
        )


def turned(yaw: float, pitch: float) -> NDArray[np.float64]:
    """A rotation in the image's frame (x right, y down, z away from the camera) that turns a
    face looking at the camera ``yaw`` degrees to the image's right, then ``pitch`` down."""
    a, b = np.radians(-yaw), np.radians(pitch)
    about_y = np.asarray([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    about_x = np.asarray([[1, 0, 0], [0, np.cos(b), -np.sin(b)], [0, np.sin(b), np.cos(b)]])
    return about_y @ about_x


@pytest.mark.parametrize(("yaw", "pitch"), [(0, 0), (25, 0), (-30, 0), (0, 20), (0, -15), (20, 25)])
def test_head_pose_from_landmarks_finds_the_turn_of_the_canonical_face(
    yaw: float, pitch: float
) -> None:
    ids = [entry[0] for entry in mc.PROCRUSTES_BASIS]
    canonical = np.asarray([entry[2:] for entry in mc.PROCRUSTES_BASIS], np.float64)
    # The canonical face is y up and z towards the viewer; the image's frame is y down, z away.
    face = canonical * (1.0, -1.0, -1.0)
    points = np.zeros((478, 3))
    points[ids] = 12.0 * face @ turned(yaw, pitch).T + (640.0, 400.0, 0.0)

    pose = mc.head_pose_from_landmarks(points)

    assert (pose.yaw, pose.pitch, pose.roll) == pytest.approx((yaw, pitch, 0.0), abs=1e-6)


@pytest.mark.parametrize(("yaw", "pitch"), [(0, 0), (25, 0), (0, 20), (-20, -10)])
def test_head_pose_from_mediapipes_matrix_uses_the_same_angles(yaw: float, pitch: float) -> None:
    # MediaPipe's matrix is in the camera's frame: y up, z towards the viewer.
    flip = np.diag([1.0, -1.0, -1.0])
    matrix = np.eye(4)
    matrix[:3, :3] = flip @ turned(yaw, pitch) @ flip
    matrix[:3, 3] = (1.0, 2.0, -40.0)

    pose = mc.head_pose_from_matrix(matrix)

    assert (pose.yaw, pose.pitch) == pytest.approx((yaw, pitch), abs=1e-6)


def test_blendshape_input_takes_the_146_landmarks_in_mediapipes_order() -> None:
    points = np.arange(478 * 3, dtype=np.float64).reshape(478, 3)

    tensor = mc.blendshape_input(points)

    assert len(mc.BLENDSHAPE_LANDMARKS) == 146 and len(mc.BLENDSHAPE_NAMES) == 52
    assert tensor.shape == (1, 146, 2) and tensor.dtype == np.float32
    assert tensor[0, 0] == pytest.approx(points[0, :2])
    assert tensor[0, -1] == pytest.approx(points[477, :2])
    assert mc.BLENDSHAPE_NAMES[9:11] == ("eyeBlinkLeft", "eyeBlinkRight")
    assert set(mc.GAZE_SHAPES) <= set(mc.BLENDSHAPE_NAMES) and len(mc.GAZE_SHAPES) == 8


def test_a_mediapipe_result_becomes_a_face_with_gaze_and_head_angles() -> None:
    from types import SimpleNamespace

    ids = [entry[0] for entry in mc.PROCRUSTES_BASIS]
    canonical = np.asarray([entry[2:] for entry in mc.PROCRUSTES_BASIS], np.float64)
    pixels = np.zeros((478, 3))
    pixels[:] = (500.0, 400.0, 0.0)
    pixels[ids] = 10.0 * (canonical * (1.0, -1.0, -1.0)) @ turned(0, 18).T + (500.0, 400.0, 0.0)
    width, height = 1000, 800
    landmarks = [SimpleNamespace(x=x / width, y=y / height, z=z / width) for x, y, z in pixels]
    names = {"eyeBlinkLeft": 0.7, "eyeBlinkRight": 0.4, "eyeLookDownLeft": 0.6, "jawOpen": 0.2}
    shapes = [SimpleNamespace(category_name=name, score=score) for name, score in names.items()]
    flip = np.diag([1.0, -1.0, -1.0])
    matrix = np.eye(4)
    matrix[:3, :3] = flip @ turned(5, 18) @ flip

    face = mc.face_from_mediapipe(landmarks, shapes, matrix, (width, height))

    assert (face.blink_left, face.blink_right) == (0.7, 0.4)
    assert face.gaze["eyeLookDownLeft"] == 0.6 and face.gaze["eyeLookUpRight"] == 0.0
    assert "jawOpen" not in face.gaze
    assert face.head is not None and face.head.pitch == pytest.approx(18, abs=1e-6)
    assert face.extra["matrix_yaw"] == pytest.approx(5) and face.extra["matrix_pitch"] == (
        pytest.approx(18)
    )
    left, top, w, h = face.box
    assert 0 < left < 0.5 < left + w and 0 < top < 0.5 < top + h


def test_a_face_reading_keeps_gaze_head_angles_and_extras() -> None:
    face = mc.Face(
        box=(0.1, 0.2, 0.3, 0.4),
        blink_left=0.8,
        blink_right=0.2,
        gaze={"eyeLookDownLeft": 0.5},
        head=mc.HeadPose(yaw=-3.0, pitch=21.0, roll=1.5),
        extra={"presence": 0.99},
    )

    reading = mm.face_reading(face)

    assert reading["blink"] == 0.8 and reading["gaze"] == {"eyeLookDownLeft": 0.5}
    assert reading["head"] == {"yaw": -3.0, "pitch": 21.0, "roll": 1.5}
    assert reading["extra"] == {"presence": 0.99}
    bare = mm.face_reading(mc.Face(box=(0, 0, 1, 1), blink_left=0.1, blink_right=0.1))
    assert bare["head"] is None and bare["gaze"] == {}


def test_report_shows_look_down_and_head_pitch_beside_the_blink_scores(
    scratch: Path, tmp_path: Path
) -> None:
    class Gazer(Stub):
        def infer(self, prepared: Any) -> mc.Output:
            output = super().infer(prepared)
            faces = tuple(
                mc.Face(
                    box=face.box,
                    blink_left=face.blink_left,
                    blink_right=face.blink_right,
                    gaze={"eyeLookDownLeft": 0.62, "eyeLookDownRight": 0.58},
                    head=mc.HeadPose(yaw=4.0, pitch=23.0, roll=0.0),
                )
                for face in output.faces or ()
            )
            return mc.Output(faces=faces)

    mm.measure(scratch, Gazer("faces"), tmp_path / "cache", threads=1)

    faces = section(mr.write_report(scratch).read_text(), "faces")
    assert "down 0.60" in faces and "pitch 23" in faces


# --- Phase 2: the report's sections for composition -----------------------------------------


def run_phase_two_stubs(scratch: Path, tmp_path: Path) -> None:
    """A subject mask, two detectors, a depth model and two aesthetic models that disagree."""
    cache = tmp_path / "cache"
    mm.measure(scratch, Stub("saliency", "u2net"), cache, threads=1)
    mm.measure(scratch, Stub("detection", "det-a"), cache, threads=1)
    mm.measure(scratch, Stub("detection", "det-b"), cache, threads=1, mask_from=None)
    mm.measure(scratch, Stub("depth"), cache, threads=1)
    mm.measure(scratch, Stub("aesthetic", "aes-up"), cache, threads=1)
    mm.measure(scratch, Stub("aesthetic", "aes-down", reverse=True), cache, threads=1)


def test_report_draws_a_section_per_composition_signal_with_its_marks_asked_up_front(
    scratch: Path, tmp_path: Path
) -> None:
    run_phase_two_stubs(scratch, tmp_path)

    out = mr.write_report(scratch)

    page = out.read_text()
    # The marks asked for are stated before the first section, about 20 each (D23).
    asked = page[page.index('id="asked"') : page.index('<section id="overview">')]
    for name in ("Placement", "Supporting subjects", "Depth bands", "Aesthetic order"):
        assert name in asked
    placement = section(page, "placement")
    assert placement.count('class="marks"') == 4
    assert 'data-key="placement:u2net:11"' in placement and "centred" in placement
    assert 'class="thirds"' in placement
    outline = re.search(r'src="([^"]*outlines/[^"]*)"', placement)
    assert outline is not None and (out.parent / outline.group(1)).is_file()
    supporting = section(page, "supporting")
    # One mark per frame; each frame shows every detector, and the boxes carry their role.
    assert supporting.count('class="marks multi"') == 4
    assert 'data-key="supporting:13"' in supporting
    assert "det-a" in supporting and "det-b" in supporting
    assert 'class="box competing"' in supporting and 'class="box supporting"' in supporting
    depth = section(page, "depth")
    assert depth.count('class="marks multi"') == 4
    assert "results/stub-depth/bands/" in depth
    aesthetic = section(page, "aesthetic")
    # P and Q are the one group of two, and the two models order them each way.
    assert aesthetic.count('class="marks"') == 1
    assert 'data-key="aesthetic:1:11:12"' in aesthetic
    assert "previews/P.jpg" in aesthetic and "previews/Q.jpg" in aesthetic
    # The scores are on the page but hidden until the pair is marked, so they cannot steer it.
    assert aesthetic.count('<span class="scores"> · ') == 2 and "aes-up 6.00" in aesthetic
    assert ".pair .scores{display:none}.pair.marked .scores{display:inline}" in page
    assert 'classList.toggle("marked", block.dataset.key in chosen)' in page
    # What each mark is about goes out with the marks, so they can be scored offline.
    items = json.loads(
        page[page.index('<script type="application/json" id="items">') :]
        .split(">", 1)[1]
        .split("</script>", 1)[0]
    )
    assert items["aesthetic:1:11:12"]["prefer"] == {"aes-up": "left", "aes-down": "right"}
    assert items["supporting:13"]["candidates"]["det-a"]["verdict"] == "with competing"
    assert items["placement:u2net:11"]["verdict"] == "centred"
    for attribute in ("src=", "href="):
        for value in page.split(attribute)[1:]:
            assert not value.lstrip("\"'").startswith(("http:", "https:", "//"))


def test_report_sections_can_be_chosen(scratch: Path, tmp_path: Path) -> None:
    run_phase_two_stubs(scratch, tmp_path)
    out = tmp_path / "phase2.html"

    code = mm.main(
        ["report", "--scratch", str(scratch), "--out", str(out), "--section", "aesthetic"]
    )

    page = out.read_text()
    assert code == 0
    assert '<section id="aesthetic">' in page
    assert '<section id="saliency">' not in page and '<section id="depth">' not in page


def test_aesthetic_pairs_take_every_disagreement_first_group_by_group() -> None:
    groups = {"g1": [1, 2, 3], "g2": [4, 5], "g3": [6], "g4": [7, 8]}
    scores = {
        "a": {1: 3.0, 2: 2.0, 3: 1.0, 4: 1.0, 5: 2.0, 6: 9.0, 7: 1.0, 8: 2.0},
        "b": {1: 1.0, 2: 2.0, 3: 3.0, 4: 1.0, 5: 2.0, 6: 0.0, 7: 2.0, 8: 1.0},
    }

    pairs = mr.aesthetic_pairs(groups, scores, budget=5)

    # g1's three pairs and g4's pair split the two models, taken a group at a time; g2's pair
    # they agree on comes last; g3 has no pair.
    assert [(p.group, p.left, p.right) for p in pairs] == [
        ("g1", 1, 2),
        ("g4", 7, 8),
        ("g1", 1, 3),
        ("g1", 2, 3),
        ("g2", 4, 5),
    ]
    assert pairs[0].prefer == {"a": "left", "b": "right"}
    assert pairs[4].prefer == {"a": "right", "b": "right"}
    assert len(mr.aesthetic_pairs(groups, scores, budget=2)) == 2
    # A tie gives no preference, and a frame a model did not read is left out of its pairs.
    tied = mr.aesthetic_pairs(
        {"g": [1, 2, 3]}, {"a": {1: 1.0, 2: 1.0}, "b": {1: 2.0, 2: 1.0}}, budget=5
    )
    assert [(p.left, p.right, p.prefer) for p in tied] == [(1, 2, {"b": "left"})]


# --- Phase 2: detection decoders ------------------------------------------------------------


def test_coco_names_are_the_80_classes_in_the_detectors_order() -> None:
    assert len(mc.COCO_NAMES) == 80
    assert (mc.COCO_NAMES[0], mc.COCO_NAMES[16], mc.COCO_NAMES[79]) == (
        "person",
        "dog",
        "toothbrush",
    )


def test_decode_detr_takes_the_top_query_class_pairs_over_the_score() -> None:
    logits = np.full((3, 4), -10.0, np.float32)
    logits[0, 2] = 3.0  # 0.953
    logits[1, 0] = -0.5  # 0.378: under 0.5
    logits[2, 1] = 1.0  # 0.731
    logits[2, 3] = 0.5  # 0.622: the same query, a second class
    boxes = np.asarray(
        [[0.5, 0.5, 0.2, 0.4], [0.1, 0.1, 0.1, 0.1], [0.25, 0.75, 0.1, 0.2]], np.float32
    )

    found = mc.decode_detr(logits, boxes, (400, 300), min_score=0.5)

    assert [(b.label, round(b.score, 3)) for b in found] == [(2, 0.953), (1, 0.731), (3, 0.622)]
    assert (found[0].left, found[0].top, found[0].right, found[0].bottom) == pytest.approx(
        (160, 90, 240, 210)
    )
    assert (found[2].left, found[2].top, found[2].right, found[2].bottom) == pytest.approx(
        (80, 195, 120, 255)
    )


def test_decode_detr_keeps_no_more_pairs_than_queries_and_clips_to_the_frame() -> None:
    logits = np.full((2, 3), 5.0, np.float32)
    boxes = np.asarray([[0.95, 0.5, 0.2, 0.2], [0.5, 0.5, 0.1, 0.1]], np.float32)

    found = mc.decode_detr(logits, boxes, (400, 300), min_score=0.5)

    assert len(found) == 2
    assert max(b.right for b in found) <= 400.0


def test_geometry_maps_model_input_pixels_back_to_the_frame() -> None:
    squash = mc.Geometry.squash((400, 300), (640, 640))
    assert squash.to_frame(np.asarray([[640.0, 640.0], [320.0, 0.0]])) == pytest.approx(
        np.asarray([[400.0, 300.0], [200.0, 0.0]])
    )
    # A 1280 by 640 frame letterboxed into 640: half size, 160 px of padding above and below.
    letterbox = mc.Geometry.letterbox((1280, 640), 640)
    assert letterbox.scale == pytest.approx((0.5, 0.5))
    assert letterbox.offset == (0, 160)
    assert letterbox.to_frame(np.asarray([[100.0, 200.0]])) == pytest.approx(
        np.asarray([[200.0, 80.0]])
    )
    # The shorter side to 224, then the middle 224 of the longer one.
    # As torchvision: the longer side truncates (298.67 to 298), the offset rounds.
    crop = mc.Geometry.centre_crop((400, 300), 224)
    assert crop.resized == (298, 224) and crop.offset == (-37, 0)
    assert crop.to_frame(np.asarray([[0.0, 0.0]])) == pytest.approx(
        np.asarray([[37 * 400 / 298, 0.0]])
    )
    image = Image.new("RGB", (400, 300), (10, 20, 30))
    assert crop.image(image, Image.Resampling.BICUBIC).size == (224, 224)
    boxed = letterbox.image(Image.new("RGB", (1280, 640), (200, 200, 200)), fill=114)
    assert boxed.size == (640, 640)
    assert boxed.getpixel((5, 5)) == (114, 114, 114) and boxed.getpixel((5, 320)) == (
        200,
        200,
        200,
    )


def test_decode_yolo_reads_an_nms_output_in_input_pixels() -> None:
    geometry = mc.Geometry.letterbox((1280, 640), 640)
    rows = [[100, 200, 300, 400, 0.9, 16], [0, 0, 0, 0, 0, 0], [10, 170, 50, 190, 0.1, 0]]

    found = mc.decode_yolo(np.asarray([rows], np.float32), geometry, nms=True, min_score=0.25)

    assert len(found) == 1
    dog = found[0]
    assert (dog.label, dog.name) == (16, "dog") and dog.score == pytest.approx(0.9)
    assert (dog.left, dog.top, dog.right, dog.bottom) == pytest.approx((200, 80, 600, 480))


def test_decode_yolo_suppresses_overlaps_of_one_class_in_a_raw_output() -> None:
    raw = np.zeros((84, 3), np.float32)
    raw[:4, 0] = (200, 300, 100, 100)
    raw[4 + 16, 0] = 0.8  # a dog
    raw[:4, 1] = (210, 300, 100, 100)
    raw[4 + 16, 1] = 0.6  # the same dog again, IoU 0.82: suppressed
    raw[:4, 2] = (210, 300, 100, 100)
    raw[4 + 0, 2] = 0.7  # a person in the same place: another class, kept

    found = mc.decode_yolo(
        raw[np.newaxis], mc.Geometry.squash((640, 640), (640, 640)), nms=False, min_score=0.25
    )

    assert [(b.label, round(b.score, 2)) for b in found] == [(16, 0.8), (0, 0.7)]
    assert (found[0].left, found[0].top, found[0].right, found[0].bottom) == pytest.approx(
        (150, 250, 250, 350)
    )


# --- Phase 2: candidates behind a fake ONNX Runtime session ----------------------------------


class FakeSession:
    """Stands in for an ONNX Runtime session: named outputs, and the feeds it was given."""

    def __init__(self, inputs: list[str], outputs: dict[str, NDArray[Any]]) -> None:
        self.inputs = inputs
        self.outputs = outputs
        self.feeds: list[dict[str, NDArray[Any]]] = []

    def get_inputs(self) -> list[Any]:
        from types import SimpleNamespace

        return [SimpleNamespace(name=name) for name in self.inputs]

    def get_outputs(self) -> list[Any]:
        from types import SimpleNamespace

        return [SimpleNamespace(name=name) for name in self.outputs]

    def run(self, names: list[str] | None, feeds: dict[str, NDArray[Any]]) -> list[NDArray[Any]]:
        self.feeds.append(feeds)
        return [self.outputs[name] for name in (names or list(self.outputs))]


def fake_runtime(monkeypatch: pytest.MonkeyPatch, session: FakeSession) -> list[Path]:
    opened: list[Path] = []

    def open_session(path: Path, threads: int) -> FakeSession:
        opened.append(path)
        return session

    monkeypatch.setattr(mc, "onnx_session", open_session)
    return opened


DETR_CONFIG = {
    "do_normalize": False,
    "do_rescale": True,
    "do_resize": True,
    "rescale_factor": 1 / 255,
    "resample": 2,
    "size": {"height": 640, "width": 640},
}
DPT_CONFIG = {
    "do_normalize": True,
    "do_rescale": True,
    "do_resize": True,
    "ensure_multiple_of": 14,
    "image_mean": [0.485, 0.456, 0.406],
    "image_std": [0.229, 0.224, 0.225],
    "keep_aspect_ratio": True,
    "resample": 3,
    "rescale_factor": 1 / 255,
    "size": {"height": 518, "width": 518},
}


def test_a_detr_detector_squashes_to_640_and_gives_boxes_in_preview_pixels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    logits = np.full((1, 300, 80), -10.0, np.float32)
    logits[0, 0, 16] = 4.0
    boxes = np.zeros((1, 300, 4), np.float32)
    boxes[0, 0] = (0.5, 0.5, 0.5, 0.5)
    session = FakeSession(["pixel_values"], {"logits": logits, "pred_boxes": boxes})
    fake_runtime(monkeypatch, session)
    (tmp_path / "dfine_n.preprocessor_config.json").write_text(json.dumps(DETR_CONFIG))
    detector = mc.CANDIDATES["dfine-n"]()
    detector.load(tmp_path, 1)

    output = detector.infer(detector.prepare(Image.new("RGB", (400, 300), (255, 0, 0))))

    tensor = session.feeds[0]["pixel_values"]
    assert tensor.shape == (1, 3, 640, 640) and tensor.max() == pytest.approx(1.0)
    assert output.boxes is not None and len(output.boxes) == 1
    dog = output.boxes[0]
    assert dog.name == "dog"
    assert (dog.left, dog.top, dog.right, dog.bottom) == pytest.approx((100, 75, 300, 225))
    assert output.extra["threshold"] == 0.5


def test_dpt_size_puts_the_shorter_side_at_the_edge_in_multiples_of_14() -> None:
    assert mc.dpt_size((2048, 1365), 518, 14) == (784, 518)
    assert mc.dpt_size((1365, 2048), 518, 14) == (518, 784)
    assert mc.dpt_size((2048, 1365), 364, 14) == (546, 364)
    # Upscaling takes the scale nearer 1, as Transformers' DPT processor does.
    assert mc.dpt_size((700, 350), 518, 14) == (518, 252)


def test_depth_anything_keeps_the_aspect_and_gives_a_nearness_map(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    depth = np.arange(518 * 784, dtype=np.float32).reshape(1, 518, 784)
    session = FakeSession(["pixel_values"], {"predicted_depth": depth})
    fake_runtime(monkeypatch, session)
    (tmp_path / "depth_anything_v2_small.preprocessor_config.json").write_text(
        json.dumps(DPT_CONFIG)
    )
    model = mc.CANDIDATES["depth-anything-v2-small-518"]()
    model.load(tmp_path, 2)

    output = model.infer(model.prepare(Image.new("RGB", (2048, 1365), (124, 116, 104))))

    tensor = session.feeds[0]["pixel_values"]
    assert tensor.shape == (1, 3, 518, 784)
    # ImageNet's mean, as bytes: very nearly zero after normalising.
    assert np.abs(tensor).max() < 0.01
    assert output.depth is not None and output.depth.shape == (518, 784)


def test_midas_squashes_to_256_with_its_own_constants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = FakeSession(["0"], {"797": np.ones((1, 256, 256), np.float32)})
    opened = fake_runtime(monkeypatch, session)
    model = mc.CANDIDATES["midas-v21-small-256"]()
    model.load(tmp_path, 1)

    output = model.infer(model.prepare(Image.new("RGB", (2048, 1365))))

    assert opened == [tmp_path / "midas_v21_small.onnx"]
    assert session.feeds[0]["0"].shape == (1, 3, 256, 256)
    assert output.depth is not None and output.depth.shape == (256, 256)


# --- Phase 2: W12's converted files, read through the manifest (plan §6) ---------------------


def manifest_entry(name: str, what: str, data: bytes, **changes: Any) -> dict[str, Any]:
    """One entry of W12's manifest for a file holding ``data``, with ``changes`` laid over it."""
    entry: dict[str, Any] = {
        "name": name,
        "kind": what,
        "file": f"{name}.onnx",
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "licence": "Apache-2.0",
        "source": f"example/{name}@v1",
        "input": {
            "edge": 224,
            "resize": "squash",
            "scale": 1 / 255,
            "mean": [0.5, 0.5, 0.5],
            "std": [0.5, 0.5, 0.5],
        },
        "output": {"name": "score", "range": [1.0, 10.0]} if what == "aesthetic" else {"nms": True},
        "max_diff": 0.0004,
    }
    entry.update(changes)
    return entry


def converted_cache(tmp_path: Path, entries: list[dict[str, Any]]) -> Path:
    cache = tmp_path / "cache"
    folder = cache / "converted"
    folder.mkdir(parents=True)
    for entry in entries:
        (folder / entry["file"]).write_bytes(b"onnx bytes of " + entry["name"].encode())
    (folder / "manifest.json").write_text(json.dumps({"candidates": entries}))
    return cache


def test_the_manifest_gives_each_converted_file_as_a_pinned_candidate(tmp_path: Path) -> None:
    entries = [
        manifest_entry("nima", "aesthetic", b"onnx bytes of nima"),
        manifest_entry(
            "yolo11n",
            "detection",
            b"onnx bytes of yolo11n",
            input={
                "edge": 640,
                "resize": "letterbox",
                "scale": 1 / 255,
                "mean": [0, 0, 0],
                "std": [1, 1, 1],
            },
        ),
        manifest_entry(
            "yolo11s", "detection", b"onnx bytes of yolo11s", output={"nms": False}, licence="AGPL"
        ),
    ]
    cache = converted_cache(tmp_path, entries)

    converted = mc.read_converted(cache)

    assert sorted(converted) == ["nima", "yolo11n", "yolo11s"]
    nima = converted["nima"]
    assert nima.kind == "aesthetic" and nima.input.resize == "squash" and nima.max_diff == 0.0004
    assert nima.output["range"] == [1.0, 10.0]
    assert converted["yolo11s"].output["nms"] is False
    candidate = mc.resolve("yolo11n", cache)
    assert candidate.kind == "detection" and candidate.name == "yolo11n"
    pins = mc.pinned_files(candidate)
    assert [pin.name for pin in pins] == ["converted/yolo11n.onnx"]
    mm.check_files(pins, cache)  # the file hashes to the manifest's SHA-256
    (cache / "converted" / "yolo11n.onnx").write_bytes(b"something else")
    with pytest.raises(mm.HarnessError, match="SHA-256"):
        mm.check_files(pins, cache)
    # A bare list of entries is read the same way, and no manifest means no converted files.
    (cache / "converted" / "manifest.json").write_text(json.dumps(entries))
    assert sorted(mc.read_converted(cache)) == ["nima", "yolo11n", "yolo11s"]
    assert mc.read_converted(tmp_path / "empty") == {}
    with pytest.raises(KeyError, match="no-such-model"):
        mc.resolve("no-such-model", cache)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"kind": "segmentation"}, "kind"),
        ({"file": "../escape.onnx"}, "file"),
        ({"sha256": "abc"}, "sha256"),
        ({"size": 0}, "size"),
        ({"licence": ""}, "licence"),
        (
            {
                "input": {
                    "edge": 224,
                    "resize": "stretch",
                    "scale": 1,
                    "mean": [0] * 3,
                    "std": [1] * 3,
                }
            },
            "resize",
        ),
        (
            {
                "input": {
                    "edge": 224,
                    "resize": "squash",
                    "scale": 1,
                    "mean": [0, 0],
                    "std": [1] * 3,
                }
            },
            "mean",
        ),
        (
            {
                "input": {
                    "edge": 224,
                    "resize": "squash",
                    "scale": 1,
                    "mean": [0] * 3,
                    "std": [1, 0, 1],
                }
            },
            "std",
        ),
        (
            {"input": {"edge": 0, "resize": "squash", "scale": 1, "mean": [0] * 3, "std": [1] * 3}},
            "edge",
        ),
        ({"output": {"name": "score", "range": [10, 1]}}, "range"),
        ({"output": {"range": [1, 10]}}, "output"),
    ],
)
def test_a_manifest_entry_that_breaks_the_contract_is_refused(
    tmp_path: Path, change: dict[str, Any], problem: str
) -> None:
    entry = manifest_entry("nima", "aesthetic", b"x", **change)

    with pytest.raises(mc.ManifestError, match=problem):
        mc.parse_converted({"candidates": [entry]})


def test_a_manifest_reports_every_problem_at_once(tmp_path: Path) -> None:
    good = manifest_entry("nima", "aesthetic", b"x")
    missing = {key: value for key, value in good.items() if key != "sha256"}
    detector = manifest_entry("yolo", "detection", b"x", output={})

    with pytest.raises(mc.ManifestError) as raised:
        mc.parse_converted([good, {**good}, missing | {"name": "other"}, detector])

    message = str(raised.value)
    assert "nima" in message and "twice" in message
    assert "other" in message and "sha256" in message
    assert "yolo" in message and "nms" in message
    with pytest.raises(mc.ManifestError, match="list"):
        mc.parse_converted({"something": 1})
    cache = tmp_path / "cache"
    (cache / "converted").mkdir(parents=True)
    (cache / "converted" / "manifest.json").write_text("{not json")
    with pytest.raises(mc.ManifestError, match="JSON"):
        mc.read_converted(cache)


def test_a_converted_aesthetic_model_gives_one_score(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = FakeSession(["image"], {"score": np.asarray([[7.25]], np.float32)})
    fake_runtime(monkeypatch, session)
    cache = converted_cache(tmp_path, [manifest_entry("nima", "aesthetic", b"onnx bytes of nima")])
    candidate = mc.resolve("nima", cache)
    candidate.load(cache, 1)

    output = candidate.infer(candidate.prepare(Image.new("RGB", (400, 300), (255, 255, 255))))

    tensor = session.feeds[0]["image"]
    # Squashed to 224, times 1/255, then (x - 0.5) / 0.5: white is 1.
    assert tensor.shape == (1, 3, 224, 224) and tensor.dtype == np.float32
    assert tensor.min() == pytest.approx(1.0) and tensor.max() == pytest.approx(1.0)
    assert output.score == pytest.approx(7.25)


@pytest.mark.parametrize("nms", [True, False])
def test_a_converted_yolo_detector_gives_boxes_in_preview_pixels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, nms: bool
) -> None:
    if nms:
        answer = np.asarray([[[100, 200, 300, 400, 0.9, 16]]], np.float32)
    else:
        answer = np.zeros((1, 84, 2), np.float32)
        answer[0, :4, 0] = (200, 300, 200, 200)
        answer[0, 4 + 16, 0] = 0.9
    session = FakeSession(["images"], {"output0": answer})
    fake_runtime(monkeypatch, session)
    entry = manifest_entry(
        "yolo",
        "detection",
        b"onnx bytes of yolo",
        input={
            "edge": 640,
            "resize": "letterbox",
            "scale": 1 / 255,
            "mean": [0, 0, 0],
            "std": [1, 1, 1],
        },
        output={"nms": nms},
    )
    cache = converted_cache(tmp_path, [entry])
    candidate = mc.resolve("yolo", cache)
    candidate.load(cache, 1)

    output = candidate.infer(candidate.prepare(Image.new("RGB", (1280, 640))))

    assert session.feeds[0]["images"].shape == (1, 3, 640, 640)
    assert output.boxes is not None and len(output.boxes) == 1
    dog = output.boxes[0]
    assert dog.name == "dog"
    assert (dog.left, dog.top, dog.right, dog.bottom) == pytest.approx((200, 80, 600, 480))


# --- Phase 2: the subject mask's geometry -----------------------------------------------------


def blank(height: int = 90, width: int = 120) -> NDArray[np.bool_]:
    return np.zeros((height, width), dtype=bool)


def test_an_empty_mask_has_no_subject() -> None:
    geometry = mm.mask_geometry(blank())

    assert geometry["area"] == 0.0 and geometry["centroid"] is None
    assert geometry["components"] == 0
    assert mm.placement_verdict(geometry) == "no subject"


def test_a_subject_on_a_thirds_point() -> None:
    mask = blank()
    mask[25:36, 35:46] = True  # centred on row 30, column 40 of 90 by 120

    geometry = mm.mask_geometry(mask)

    assert geometry["area"] == pytest.approx(121 / 10800)
    assert geometry["centroid"] == pytest.approx([40.5 / 120, 30.5 / 90])
    assert geometry["thirds_distance"] < 0.01 < geometry["centre_distance"]
    assert geometry["cut_off"] == 0.0 and geometry["edges"] == {
        "top": 0.0,
        "bottom": 0.0,
        "left": 0.0,
        "right": 0.0,
    }
    assert mm.placement_verdict(geometry) == "on a third"


def test_a_centred_subject() -> None:
    mask = blank()
    mask[40:50, 55:65] = True

    geometry = mm.mask_geometry(mask)

    assert geometry["centre_distance"] == pytest.approx(0.0)
    assert mm.placement_verdict(geometry) == "centred"


def test_a_subject_cut_off_by_the_left_edge() -> None:
    mask = blank()
    mask[30:61, 0:21] = True  # 31 rows by 21 columns against the left edge

    geometry = mm.mask_geometry(mask)

    assert geometry["edges"]["left"] == pytest.approx(31 / 90)
    assert geometry["edges"]["top"] == geometry["edges"]["right"] == 0.0
    # The rectangle's border is 100 pixels, 31 of them on the frame's edge.
    assert geometry["cut_off"] == pytest.approx(31 / 100)
    assert mm.placement_verdict(geometry) == "cut off"


def test_components_count_parts_over_the_floor_joined_corner_to_corner() -> None:
    mask = blank()
    mask[10:20, 10:20] = True
    mask[20:30, 20:30] = True  # touches the first at one corner: the same part
    mask[60:80, 80:110] = True
    mask[5, 115] = True  # one pixel: under the floor of 0.2% of the frame

    geometry = mm.mask_geometry(mask)

    assert mm.component_sizes(mask) == [600, 200, 1]
    assert geometry["components"] == 2
    assert geometry["largest_component"] == pytest.approx(600 / 801)


# --- Phase 2: detections against the subject ------------------------------------------------


def test_each_box_is_related_to_the_subject_by_overlap_and_distance() -> None:
    # A 400 by 300 preview; the mask is at 320 by 240, its subject x 150 to 250, y 100 to 200.
    subject = np.zeros((240, 320), dtype=bool)
    subject[80:160, 120:200] = True
    boxes = [
        mc.Box(150, 100, 250, 200, 0.9, 0),  # the subject itself
        mc.Box(260, 120, 290, 180, 0.8, 16),  # 10 px to its right
        mc.Box(0, 0, 100, 300, 0.7, 2),  # 50 px away and a quarter of the frame
        mc.Box(380, 10, 395, 25, 0.6, 39),  # small and far
    ]

    relations = mm.box_relations(boxes, subject, (400, 300))

    assert [r["role"] for r in relations] == ["subject", "supporting", "competing", "minor"]
    assert relations[0]["overlap"] == pytest.approx(1.0) and relations[0]["holds"] == pytest.approx(
        1.0
    )
    assert relations[1]["overlap"] == 0.0
    assert relations[1]["distance"] == pytest.approx(8.5 / 320)
    assert relations[2]["area"] == pytest.approx(0.25)
    verdict = mm.detection_verdict(relations, has_subject=True)
    assert verdict == {
        "verdict": "with competing",
        "subject": 1,
        "supporting": 1,
        "competing": 1,
        "minor": 1,
    }
    two = [*relations, {**relations[2]}]
    assert mm.detection_verdict(two, has_subject=True)["verdict"] == "cluttered"
    assert mm.detection_verdict(relations[:1], has_subject=True)["verdict"] == "lone subject"


def test_boxes_with_no_subject_have_no_role() -> None:
    relations = mm.box_relations([mc.Box(0, 0, 10, 10, 0.9, 0)], None, (400, 300))

    assert relations == [
        {
            "overlap": None,
            "holds": None,
            "distance": None,
            "area": pytest.approx(1 / 1200),
            "role": None,
        }
    ]
    assert mm.detection_verdict(relations, has_subject=False)["verdict"] == "no subject"


# --- Phase 2: depth bands ---------------------------------------------------------------------


def planes(rows: tuple[int, int, int], noise: float = 0.05) -> NDArray[np.float32]:
    """A nearness map of 90 rows by 120: far (1) above, middle (5), near (9) below."""
    far, middle, near = rows
    values = np.concatenate([np.full(far, 1.0), np.full(middle, 5.0), np.full(near, 9.0)])
    noisy: NDArray[np.float64] = values[:, None] + np.random.default_rng(3).uniform(
        -noise, noise, (len(values), 120)
    )
    return noisy.astype(np.float32)


def test_depth_bands_find_three_planes() -> None:
    labels, info = mm.depth_bands(planes((30, 30, 30)))

    assert (labels[:30] == 2).all() and (labels[30:60] == 1).all() and (labels[60:] == 0).all()
    assert info["shares"] == pytest.approx([1 / 3, 1 / 3, 1 / 3])
    assert info["separation"] > 0.95


def test_depth_bands_follow_the_scene_not_equal_thirds() -> None:
    labels, info = mm.depth_bands(planes((63, 18, 9)))

    assert info["shares"] == pytest.approx([0.1, 0.2, 0.7])
    assert (labels[81:] == 0).all()


def test_depth_bands_of_two_planes_leave_the_middle_empty() -> None:
    _, info = mm.depth_bands(planes((45, 0, 45)))

    assert info["shares"] == pytest.approx([0.5, 0.0, 0.5])


def test_a_flat_depth_map_is_all_middle_with_no_separation() -> None:
    labels, info = mm.depth_bands(np.full((40, 50), 3.0, np.float32))

    assert (labels == 1).all()
    assert info["shares"] == [0.0, 1.0, 0.0] and info["separation"] == 0.0


def test_each_band_has_its_sharpness_and_the_subject_has_a_band() -> None:
    nearness = planes((30, 30, 30))
    grey = np.full((90, 120), 128.0, np.float32)
    grey[60:] = np.indices((30, 120)).sum(axis=0) % 2 * 255.0  # a checkerboard near the camera
    subject = blank()
    subject[35:56, 40:81] = True

    reading = mm.band_reading(nearness, grey, subject)

    bands = {band["name"]: band for band in reading["bands"]}
    assert bands["foreground"]["sharpness"] > bands["middle"]["sharpness"]
    assert bands["background"]["sharpness"] == 0.0
    assert reading["sharpest_band"] == "foreground"
    assert reading["subject_band"] == "middle" and reading["subject_band_majority"] == "middle"
    assert reading["subject_shares"] == pytest.approx([0.0, 1.0, 0.0])
    # A map smaller than the frame is laid on it first; with no subject there is no band.
    small = mm.band_reading(nearness[::3, ::3], grey, None)
    assert small["subject_band"] is None and small["subject_shares"] is None
    assert sum(band["share"] for band in small["bands"]) == pytest.approx(1.0)


def test_a_sample_of_one_takes_the_middle_and_none_takes_nothing() -> None:
    """A section with one slot left samples one id, not a division by zero (review of W1)."""
    assert mr._sample([1, 2, 3, 4, 5], 1) == [3]
    assert mr._sample([1, 2, 3], 0) == []
    assert mr._sample([1, 2], 5) == [1, 2]


def test_the_harness_crops_as_the_converter_checked() -> None:
    """The harness's centre crop is the converter's, on 4:3, 3:2 and portrait frames."""
    from scripts import convert_candidates as cc

    for size in ((2048, 1536), (2048, 1365), (1365, 2048), (400, 300)):
        crop = mc.Geometry.centre_crop(size, 224)
        left, top, _, _ = cc.centre_crop_box(cc.resized_size(size, 224), 224)
        assert crop.resized == cc.resized_size(size, 224)
        assert crop.offset == (-left, -top)
