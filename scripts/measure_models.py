"""Measure candidate models on a copy of a real roll: proxies, fetch, measure, report.

A tool for Phase 1's (#76) and Phase 2's (#81) measurements, not part of the package. Run it
from a checkout. ONNX Runtime is a dependency of the package; only the MediaPipe Tasks candidate
needs the ``measure`` dependency group (``uv sync --group measure``)::

    python scripts/measure_models.py proxies --catalogue COPY.db --photos-root ROOT \\
        --roll ROLL --scratch SCRATCH
    python scripts/measure_models.py fetch --cache MODELS
    python scripts/measure_models.py measure --model u2netp --cache MODELS --scratch SCRATCH \\
        --threads 1 --limit 50
    python scripts/measure_models.py report --scratch SCRATCH

``proxies`` makes the package's own 2048 px and 640 px proxies of every photo shot of a roll,
closed or not, without ``analyse``: it links each file from where the catalogue says it is
(``library/`` for a keeper, ``_rejected/<roll>/`` for a file set aside, ``00_inbox/<roll>/``
for an open roll) into a scratch inbox, and calls ``ensure_proxies`` there. It writes nothing
under the photos root, refuses a scratch folder or catalogue inside it, and checks that every
source file's size and modification time are the same after the run. Pass a copy of the
catalogue (``sqlite3 catalogue.db ".backup COPY.db"``): opening it may migrate it.

``measure`` runs one candidate per process, so the peak memory it records is that model's.
``--model`` names one of ``measure_candidates.CANDIDATES`` or one of W12's converted models in
``MODELS/converted/manifest.json``. ``--run-name`` keeps two runs of one model apart (one
thread and two, say). A model that cannot load is recorded in the summary, not raised.

Phase 2's readings:

1. ``saliency`` adds the subject mask's geometry (:func:`mask_geometry`) and a provisional
   placement verdict (:func:`placement_verdict`) for John to mark.
2. ``detection`` keeps every box, and relates those at the candidate's threshold to the subject
   mask an earlier run saved (``--mask-from``, U²-Net's by default): :func:`box_relations`
   and :func:`detection_verdict`.
3. ``depth`` splits the map into foreground, middle and background (:func:`depth_bands`), and
   reads each band's share and sharpness and the subject's band (:func:`band_reading`).
4. ``aesthetic`` keeps the score.

Each argument is a path the caller chooses: nothing here names a host or a mount.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import ipaddress
import json
import math
import os
import platform
import resource
import shutil
import socket
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image

if __package__ in (None, ""):
    # Run as a file: make ``scripts`` importable as a package, as the tests import it.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from image_roll.analysis.preview import Proxies, RawDecoder, RawpyDecoder, ensure_proxies
from image_roll.analysis.signals import load_frame
from image_roll.analysis.subject import MASK_THRESHOLD, MIN_SUBJECT_AREA
from image_roll.catalogue.models import FileKind, FileRecord, Roll, ShotShape, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.upload.close import set_aside_file
from scripts import measure_candidates as mc

MANIFEST = "manifest.jsonl"
RESULTS = "results"
#: The report's sections, in page order (``measure_report``).
SECTIONS = ("faces", "saliency", "embeddings", "placement", "supporting", "depth", "aesthetic")
#: The longest edge of a saved saliency mask, in pixels.
MASK_EDGE = 320
#: Fewer mask pixels than this inside (or outside) the subject give no variance there.
MIN_PIXELS = 64
#: A run stops after this many shots fail in a row: the model, not the photos, is the problem.
MAX_FAILURES_IN_A_ROW = 3
#: The run whose saved masks detection and depth runs read by default.
DEFAULT_MASK_FROM = "u2net"
#: The longest edge of a saved depth map, in pixels.
DEPTH_EDGE = 160

#: A part of the subject smaller than this share of the frame is not counted as a component.
MIN_COMPONENT = MIN_SUBJECT_AREA
#: The rule of thirds' four points, as fractions of the frame's width and height.
THIRDS_POINTS = ((1 / 3, 1 / 3), (2 / 3, 1 / 3), (1 / 3, 2 / 3), (2 / 3, 2 / 3))
#: A centroid this near a thirds point or the centre (in fractions of width and height) is on
#: it. Provisional: John's marks set it at G1.
PLACEMENT_NEAR = 0.08
#: A subject with this share of its border or more on the frame's edge is cut off. Provisional.
CUT_OFF = 0.15
#: A box this near the subject (a share of the frame's longer edge) is beside it. Provisional.
NEAR_SUBJECT = 0.1
#: A box away from the subject covering this share of the frame or more competes. Provisional.
LARGE_BOX = 0.05
#: A box this much subject, or holding this much of the subject, is the subject's own.
SUBJECT_OVERLAP = 0.5
#: The depth bands, nearest first.
BAND_NAMES = ("foreground", "middle", "background")
#: Each band's tint in the report's overlay, nearest first: amber, green, blue.
BAND_TINTS = ((235, 140, 20), (40, 175, 90), (50, 110, 235))


class HarnessError(Exception):
    """A failure a person can act on. The command line prints it and exits 2."""


def peak_rss_bytes() -> int:
    """This process's peak resident memory so far, in bytes.

    ``ru_maxrss`` is in bytes on macOS and in KiB on Linux.
    """
    peak = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return peak if sys.platform == "darwin" else peak * 1024


# --- proxies ---------------------------------------------------------------------------------


def _inside(path: Path, root: Path) -> bool:
    return path.resolve().is_relative_to(root.resolve())


def source_of(real: Settings, roll: Roll, record: FileRecord) -> Path | None:
    """Where the file is on disk now, by its stage, or ``None`` when it was deleted."""
    if record.stage is Stage.DELETED:
        return None
    if record.stage is Stage.ARCHIVED and record.library_path is not None:
        return real.library / record.library_path
    if record.stage is Stage.SET_ASIDE:
        return set_aside_file(real, roll.name, record.rel_path)
    # An open roll keeps every original in its inbox folder until the close.
    return real.inbox / roll.name / record.rel_path


def _stat(path: Path) -> tuple[int, int]:
    status = path.stat()
    return status.st_size, status.st_mtime_ns


def _link(link: Path, target: Path) -> None:
    if link.is_symlink():
        if link.readlink() == target:
            return
        link.unlink()
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target)


def make_proxies(
    catalogue_path: Path,
    photos_root: Path,
    roll_name: str,
    scratch: Path,
    *,
    raw_decoder: RawDecoder | None = None,
) -> dict[str, Any]:
    """Make each photo shot's proxies in ``scratch`` and write the manifest. Returns the counts.

    Raises :class:`HarnessError` before anything is written when the scratch folder or the
    catalogue is under the photos root, and after the run if a source file changed.
    """
    for what, path in (("scratch folder", scratch), ("catalogue copy", catalogue_path)):
        if _inside(path, photos_root):
            raise HarnessError(
                f"The {what} {path} is inside the photos root {photos_root}. The harness "
                "writes nothing there: give a path on another disk."
            )
    if not photos_root.is_dir():
        raise HarnessError(f"The photos root {photos_root} is not a folder.")
    if not catalogue_path.is_file():
        raise HarnessError(
            f"No catalogue copy at {catalogue_path}. Take one with: "
            'sqlite3 <catalogue.db> ".backup <copy.db>"'
        )
    started = time.perf_counter()
    scratch = scratch.resolve()
    real = Settings(photos_root=photos_root.resolve())
    work = Settings(photos_root=scratch / "root", catalogue_db_override=catalogue_path.resolve())
    decoder = raw_decoder if raw_decoder is not None else RawpyDecoder()
    with Catalogue.open(catalogue_path) as catalogue:
        roll = catalogue.get_roll(roll_name)
        shots = catalogue.list_shots(roll.id)
        files: dict[int, list[FileRecord]] = {}
        for record in catalogue.list_files(roll_id=roll.id):
            files.setdefault(record.shot_id, []).append(record)
        stored = {
            result.shot_id: (group, result)
            for group in catalogue.list_analysis_groups(roll.id)
            for result in group.shots
        }
    photos = [shot for shot in shots if shot.shape is not ShotShape.VIDEO]
    sources: dict[Path, tuple[int, int]] = {}
    missing = 0
    for shot in photos:
        for record in files.get(shot.id, []):
            if record.kind not in (FileKind.RENDERED, FileKind.RAW):
                continue
            target = source_of(real, roll, record)
            if target is None or not target.is_file():
                missing += 1
                continue
            sources[target] = _stat(target)
            _link(work.inbox / roll.name / record.rel_path, target)

    rows: list[dict[str, Any]] = []
    made = reused = no_preview = 0
    for index, shot in enumerate(photos, start=1):
        outcome = ensure_proxies(work, roll, files.get(shot.id, []), raw_decoder=decoder)
        if isinstance(outcome, Proxies):
            made += not outcome.reused
            reused += outcome.reused
        else:
            no_preview += 1
        group, result = stored.get(shot.id, (None, None))
        rows.append(
            {
                "shot_id": shot.id,
                "key": shot.key,
                "shape": shot.shape.value,
                "capture_time": (
                    None if shot.capture_time is None else shot.capture_time.isoformat()
                ),
                "decision": shot.decision.value,
                "group": None
                if group is None
                else {
                    "id": group.id,
                    "kind": group.kind.value,
                    "position": group.position,
                    "size": len(group.shots),
                },
                "position": None if result is None else result.position,
                "rank": None if result is None else result.rank,
                "score": None if result is None else result.score,
                "suggestion": None if result is None else result.suggestion.value,
                "suggestion_reason": None if result is None else result.suggestion_reason,
                "readings": {}
                if result is None
                else {
                    signal.name: {
                        "value": signal.value,
                        "score": signal.score,
                        "reasons": list(signal.reasons),
                    }
                    for signal in result.signals
                },
                "preview": _relative(outcome.preview, scratch)
                if isinstance(outcome, Proxies)
                else None,
                "thumb": _relative(outcome.thumbnail, scratch)
                if isinstance(outcome, Proxies)
                else None,
                "source": outcome.source.rel_path.name if isinstance(outcome, Proxies) else None,
                "no_preview_reason": None if isinstance(outcome, Proxies) else outcome.reason,
            }
        )
        if index % 50 == 0:
            print(f"{index} of {len(photos)} photo shots", file=sys.stderr, flush=True)
    changed = [str(path) for path, before in sources.items() if _stat(path) != before]
    if changed:
        raise HarnessError(f"Source files changed during the run: {', '.join(changed)}")
    _write_lines(scratch / MANIFEST, rows)
    summary = {
        "roll": roll.name,
        "roll_state": roll.state.value,
        "photo_shots": len(photos),
        "videos_skipped": len(shots) - len(photos),
        "proxies_made": made,
        "proxies_reused": reused,
        "no_preview": no_preview,
        "source_files": len(sources),
        "source_files_missing": missing,
        "seconds": round(time.perf_counter() - started, 3),
    }
    (scratch / "proxies.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def _relative(path: Path, scratch: Path) -> str:
    return path.resolve().relative_to(scratch).as_posix()


def _write_lines(path: Path, rows: Sequence[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text("".join(json.dumps(row) + "\n" for row in rows))
    temporary.replace(path)


def read_manifest(scratch: Path) -> list[dict[str, Any]]:
    path = scratch / MANIFEST
    if not path.is_file():
        raise HarnessError(f"No {MANIFEST} in {scratch}. Run the proxies command first.")
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


# --- fetch -----------------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch_file(entry: mc.ModelFile, cache: Path) -> str:
    """Put one pinned file in the cache: ``present`` when it already was, else ``fetched``.

    The download goes to a temporary name, and is renamed into place only when its SHA-256
    matches. Raises :class:`HarnessError` when it does not, and leaves nothing behind.
    """
    target = cache / entry.name
    if target.is_file() and _sha256(target) == entry.sha256:
        return "present"
    cache.mkdir(parents=True, exist_ok=True)
    temporary = cache / f".{entry.name}.{os.getpid()}.part"
    digest = hashlib.sha256()
    request = urllib.request.Request(entry.url, headers={"User-Agent": "image-roll-measure"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response, temporary.open("wb") as out:
            for block in iter(lambda: response.read(1 << 20), b""):
                digest.update(block)
                out.write(block)
        if digest.hexdigest() != entry.sha256:
            raise HarnessError(
                f"{entry.name} from {entry.url} has SHA-256 {digest.hexdigest()}, not the "
                f"pinned {entry.sha256}. It was not kept."
            )
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return "fetched"


def check_files(entries: Sequence[mc.ModelFile], cache: Path) -> None:
    """Refuse to measure with a model file that is missing or not the pinned one."""
    for entry in entries:
        path = cache / entry.name
        if not path.is_file():
            raise HarnessError(f"{entry.name} is missing from {cache}. Run the fetch command.")
        if _sha256(path) != entry.sha256:
            raise HarnessError(
                f"{path} does not have the pinned SHA-256 {entry.sha256}. Delete it and run "
                "the fetch command."
            )


def fetch(cache: Path, names: Sequence[str]) -> list[dict[str, Any]]:
    """Fetch every file the named candidates need (all of them when none is named)."""
    wanted = names or list(mc.CANDIDATES)
    files = dict.fromkeys(file for name in wanted for file in mc.CANDIDATES[name]().files)
    rows: list[dict[str, Any]] = []
    for file in files:
        entry = mc.MODEL_FILES[file]
        status = fetch_file(entry, cache)
        rows.append(
            {
                "file": entry.name,
                "status": status,
                "size": entry.size,
                "sha256": entry.sha256,
                "url": entry.url,
                "licence": entry.licence,
            }
        )
        print(f"{status:8} {entry.size:>11} {entry.sha256} {entry.name}", flush=True)
    return rows


# --- watching the network --------------------------------------------------------------------


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]").split("%")[0]).is_loopback
    except ValueError:
        return False


def _proc_hex_address(text: str) -> tuple[str, int]:
    """An address from ``/proc/net/tcp``: hex, each 32-bit word in host (little) byte order."""
    host, port = text.split(":")
    raw = bytes.fromhex(host)
    words = b"".join(raw[i : i + 4][::-1] for i in range(0, len(raw), 4))
    return str(ipaddress.ip_address(words)), int(port, 16)


def _linux_sockets() -> set[str]:
    inodes = set()
    for fd in Path("/proc/self/fd").iterdir():
        try:
            link = str(fd.readlink())
        except OSError:
            continue
        if link.startswith("socket:["):
            inodes.add(link[8:-1])
    found: set[str] = set()
    for table in ("tcp", "tcp6", "udp", "udp6"):
        path = Path("/proc/self/net") / table
        if not path.is_file():
            continue
        for line in path.read_text().splitlines()[1:]:
            fields = line.split()
            if len(fields) < 10 or fields[9] not in inodes:
                continue
            host, port = _proc_hex_address(fields[2])
            if port and not ipaddress.ip_address(host).is_unspecified and not _is_loopback(host):
                found.add(f"{table} {host}:{port}")
    return found


def _lsof_sockets() -> set[str]:
    result = subprocess.run(
        ["lsof", "-nP", "-a", "-p", str(os.getpid()), "-i", "-F", "n"],
        capture_output=True,
        text=True,
        check=False,
    )
    found: set[str] = set()
    for line in result.stdout.splitlines():
        if line.startswith("n") and "->" in line:
            remote = line[1:].split("->", 1)[1]
            host = remote.rsplit(":", 1)[0]
            if not _is_loopback(host):
                found.add(remote)
    return found


class NetworkWatch:
    """Records connections this process opens that leave the machine.

    Two views: every ``connect`` made through Python's ``socket`` module, and the process's
    open internet sockets sampled from ``/proc`` (Linux) or ``lsof`` (macOS) every
    ``interval`` seconds, which also sees sockets a native library opens. A native connection
    that opens and closes between two samples is missed: on Linux, ``strace -f -e
    trace=connect`` around the run is the complete check.
    """

    def __init__(self, interval: float = 0.2) -> None:
        self.interval = interval
        self.python_connects: list[str] = []
        self.native: set[str] = set()
        self.samples = 0
        self._sample: Callable[[], set[str]] | None
        if sys.platform.startswith("linux") and Path("/proc/self/net/tcp").exists():
            self.method = "python socket.connect patched; /proc/self/net sampled"
            self._sample = _linux_sockets
        elif shutil.which("lsof"):
            self.method = "python socket.connect patched; lsof sampled"
            self._sample = _lsof_sockets
        else:
            self.method = "python socket.connect patched; no socket sampler on this system"
            self._sample = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _record(self, address: Any) -> None:
        if isinstance(address, tuple) and len(address) >= 2:
            host = str(address[0])
            if not _is_loopback(host):
                self.python_connects.append(f"{host}:{address[1]}")

    def sample(self) -> None:
        if self._sample is not None:
            self.native |= self._sample()
            self.samples += 1

    def _run(self) -> None:
        while not self._stop.is_set():
            self.sample()
            self._stop.wait(self.interval)

    @contextmanager
    def watching(self) -> Iterator[NetworkWatch]:
        real_connect = socket.socket.connect
        real_connect_ex = socket.socket.connect_ex
        watch = self

        def connect(sock: socket.socket, address: Any) -> None:
            watch._record(address)
            real_connect(sock, address)

        def connect_ex(sock: socket.socket, address: Any) -> int:
            watch._record(address)
            return real_connect_ex(sock, address)

        socket.socket.connect = connect  # type: ignore[method-assign,assignment]
        socket.socket.connect_ex = connect_ex  # type: ignore[method-assign,assignment]
        self._thread = threading.Thread(target=self._run, name="network-watch", daemon=True)
        self._thread.start()
        try:
            yield self
        finally:
            self._stop.set()
            self._thread.join()
            self.sample()
            socket.socket.connect = real_connect  # type: ignore[method-assign]
            socket.socket.connect_ex = real_connect_ex  # type: ignore[method-assign]

    def result(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "samples": self.samples,
            "interval_seconds": self.interval,
            "python_connects": self.python_connects,
            "native_sockets": sorted(self.native),
        }


# --- measure ---------------------------------------------------------------------------------


def _open_preview(path: Path) -> Image.Image:
    with Image.open(path) as image:
        image.load()
        return image.convert("RGB")


def _laplacian(grey: NDArray[np.float32]) -> NDArray[np.float64]:
    """The 4-neighbour Laplacian of ``signals.Sharpness``, over the frame's inner pixels."""
    return (
        grey[:-2, 1:-1] + grey[2:, 1:-1] + grey[1:-1, :-2] + grey[1:-1, 2:] - 4.0 * grey[1:-1, 1:-1]
    ).astype(np.float64)


def _variance(values: NDArray[np.float64]) -> float | None:
    return float(values.var()) if values.size >= MIN_PIXELS else None


# --- Phase 2: the subject mask's geometry ----------------------------------------------------


def component_sizes(subject: NDArray[np.bool_]) -> list[int]:
    """The pixel counts of the mask's connected parts, largest first (8-connectivity).

    Runs of subject pixels along each row are joined to the runs of the row above that touch
    them, side or corner, with a union-find: fast on the smooth masks U²-Net gives.
    """
    parent: list[int] = []
    sizes: list[int] = []

    def find(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    above: list[tuple[int, int, int]] = []
    for row in np.asarray(subject, dtype=bool):
        edges = np.flatnonzero(np.diff(np.concatenate(([False], row, [False])).astype(np.int8)))
        here: list[tuple[int, int, int]] = []
        first = 0
        for start, end in zip(edges[0::2].tolist(), edges[1::2].tolist(), strict=True):
            run = len(parent)
            parent.append(run)
            sizes.append(end - start)
            while first < len(above) and above[first][1] < start:
                first += 1
            for other_start, _, other in above[first:]:
                if other_start > end:
                    break
                parent[find(other)] = find(run)
            here.append((start, end, run))
        above = here
    totals: dict[int, int] = {}
    for run, size in enumerate(sizes):
        root = find(run)
        totals[root] = totals.get(root, 0) + size
    return sorted(totals.values(), reverse=True)


def _border(subject: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """Subject pixels with a side neighbour outside the subject; outside the frame counts."""
    padded = np.pad(subject, 1, constant_values=False)
    inner = padded[:-2, 1:-1] & padded[2:, 1:-1] & padded[1:-1, :-2] & padded[1:-1, 2:]
    border: NDArray[np.bool_] = subject & ~inner
    return border


def mask_geometry(subject: NDArray[np.bool_]) -> dict[str, Any]:
    """Where the subject sits in the frame and how whole it is, from its mask.

    Positions are fractions of the frame's width and height. ``area`` is the mask's share of
    the frame; ``centroid`` its pixels' mean; ``thirds_distance`` and ``centre_distance`` how
    far that is from the nearest rule-of-thirds point and from the centre; ``edges`` the share
    of each frame edge the mask covers; ``cut_off`` the share of the mask's border that lies on
    the frame's edge; ``components`` its parts of :data:`MIN_COMPONENT` of the frame or more,
    and ``largest_component`` the largest part's share of the mask.
    """
    subject = np.asarray(subject, dtype=bool)
    height, width = subject.shape
    edges = {
        "top": float(subject[0].mean()),
        "bottom": float(subject[-1].mean()),
        "left": float(subject[:, 0].mean()),
        "right": float(subject[:, -1].mean()),
    }
    count = int(subject.sum())
    if count == 0:
        return {
            "area": 0.0,
            "centroid": None,
            "thirds_distance": None,
            "centre_distance": None,
            "edges": edges,
            "cut_off": 0.0,
            "components": 0,
            "largest_component": None,
        }
    rows, columns = np.nonzero(subject)
    x = (float(columns.mean()) + 0.5) / width
    y = (float(rows.mean()) + 0.5) / height
    border = _border(subject)
    frame_edge = np.zeros_like(subject)
    frame_edge[0, :] = frame_edge[-1, :] = frame_edge[:, 0] = frame_edge[:, -1] = True
    sizes = component_sizes(subject)
    return {
        "area": count / subject.size,
        "centroid": [x, y],
        "thirds_distance": min(math.hypot(x - tx, y - ty) for tx, ty in THIRDS_POINTS),
        "centre_distance": math.hypot(x - 0.5, y - 0.5),
        "edges": edges,
        "cut_off": float((border & frame_edge).sum() / border.sum()),
        "components": sum(1 for size in sizes if size >= MIN_COMPONENT * subject.size),
        "largest_component": sizes[0] / count,
    }


def placement_verdict(geometry: dict[str, Any]) -> str:
    """A provisional word on the subject's placement, for John to mark right or wrong.

    "no subject" under the analysis's subject floor; "cut off" when :data:`CUT_OFF` of its
    border or more is on the frame's edge; "on a third" or "centred" when its centroid is within
    :data:`PLACEMENT_NEAR` of a thirds point or the centre, whichever is nearer; else
    "elsewhere".
    """
    if geometry["centroid"] is None or geometry["area"] < MIN_SUBJECT_AREA:
        return "no subject"
    if geometry["cut_off"] >= CUT_OFF:
        return "cut off"
    thirds, centre = geometry["thirds_distance"], geometry["centre_distance"]
    if min(thirds, centre) <= PLACEMENT_NEAR:
        return "centred" if centre <= thirds else "on a third"
    return "elsewhere"


# --- Phase 2: detections against the subject -------------------------------------------------


def box_relations(
    boxes: Sequence[mc.Box], subject: NDArray[np.bool_] | None, size: tuple[int, int]
) -> list[dict[str, Any]]:
    """How each box sits against the subject mask, in the boxes' order.

    ``size`` is the preview's, whose pixels the boxes are in; the mask may be smaller, with the
    same aspect. ``overlap`` is the share of the box that is subject, ``holds`` the share of the
    subject inside the box, ``distance`` the gap from the box to the nearest subject pixel as a
    share of the frame's longer edge (0 when they meet), and ``area`` the box's share of the
    frame. The role: "subject" when either share is :data:`SUBJECT_OVERLAP` or more;
    "supporting" within :data:`NEAR_SUBJECT` of it; "competing" farther and
    :data:`LARGE_BOX` of the frame or more; else "minor". With no subject, no role.
    """
    width, height = size
    frame = float(width * height)
    if subject is None or not subject.any():
        return [
            {"overlap": None, "holds": None, "distance": None, "area": b.area / frame, "role": None}
            for b in boxes
        ]
    mask_height, mask_width = subject.shape
    sx, sy = mask_width / width, mask_height / height
    rows, columns = np.nonzero(subject)
    cx, cy = columns + 0.5, rows + 0.5
    total = len(cx)
    longer = float(max(mask_width, mask_height))
    relations: list[dict[str, Any]] = []
    for box in boxes:
        x1, x2, y1, y2 = box.left * sx, box.right * sx, box.top * sy, box.bottom * sy
        inside = (cx >= x1) & (cx <= x2) & (cy >= y1) & (cy <= y2)
        count = int(inside.sum())
        overlap = min(1.0, count / max((x2 - x1) * (y2 - y1), 1e-9))
        holds = count / total
        if count:
            distance = 0.0
        else:
            dx = np.maximum(np.maximum(x1 - cx, 0.0), cx - x2)
            dy = np.maximum(np.maximum(y1 - cy, 0.0), cy - y2)
            distance = float(np.sqrt(dx * dx + dy * dy).min()) / longer
        area = box.area / frame
        if overlap >= SUBJECT_OVERLAP or holds >= SUBJECT_OVERLAP:
            role = "subject"
        elif distance <= NEAR_SUBJECT:
            role = "supporting"
        elif area >= LARGE_BOX:
            role = "competing"
        else:
            role = "minor"
        relations.append(
            {"overlap": overlap, "holds": holds, "distance": distance, "area": area, "role": role}
        )
    return relations


def detection_verdict(relations: Sequence[dict[str, Any]], *, has_subject: bool) -> dict[str, Any]:
    """The frame's provisional word from its boxes' roles, and the count of each role.

    "no subject" without a mask; "cluttered" with two competing boxes or more; "with competing"
    with one; "with supporting" with none competing and one beside the subject; else "lone
    subject".
    """
    counts = {
        role: sum(1 for relation in relations if relation["role"] == role)
        for role in ("subject", "supporting", "competing", "minor")
    }
    if not has_subject:
        verdict = "no subject"
    elif counts["competing"] >= 2:
        verdict = "cluttered"
    elif counts["competing"] == 1:
        verdict = "with competing"
    elif counts["supporting"]:
        verdict = "with supporting"
    else:
        verdict = "lone subject"
    return {"verdict": verdict, **counts}


def box_row(box: mc.Box) -> dict[str, Any]:
    return {
        "box": [box.left, box.top, box.right, box.bottom],
        "score": box.score,
        "label": box.label,
        "name": box.name,
    }


# --- Phase 2: depth bands --------------------------------------------------------------------


def depth_bands(nearness: NDArray[Any]) -> tuple[NDArray[np.uint8], dict[str, Any]]:
    """Split a nearness map (larger nearer) into foreground (0), middle (1), background (2).

    The split is a one-dimensional k-means with three centres on the map's values, not equal
    thirds by quantile: a quantile split gives every band a third of the frame by construction,
    so a band's share, the thing that says the foreground is empty or the background fills the
    frame, would carry nothing. k-means lets a band be small, large or empty and puts each cut
    where the values part. The values are first stretched between their 2nd and 98th
    percentiles (the models' depth is relative and has stray extremes) and clipped to 0..1; the
    centres start at 1/6, 1/2 and 5/6 and move by Lloyd's steps on a 256-bin histogram until
    they settle; each pixel then takes its nearest centre. ``separation`` is the share of the
    values' variance between the bands (Otsu's measure): near 1 for clear layers, 0 for a flat
    map. A map with no spread is all middle.
    """
    values = np.asarray(nearness, dtype=np.float64)
    low, high = (float(v) for v in np.percentile(values, (2, 98)))
    if high - low <= 1e-9 * max(1.0, abs(high)):
        return np.ones(values.shape, np.uint8), {
            "shares": [0.0, 1.0, 0.0],
            "centres": [None, 0.5, None],
            "cuts": None,
            "separation": 0.0,
            "range": [low, high],
        }
    stretched = np.clip((values - low) / (high - low), 0.0, 1.0)
    counts, edges = np.histogram(stretched, bins=256, range=(0.0, 1.0))
    middles = (edges[:-1] + edges[1:]) / 2
    centres = np.asarray([1 / 6, 1 / 2, 5 / 6])
    for _ in range(200):
        which = np.searchsorted((centres[:-1] + centres[1:]) / 2, middles)
        moved = centres.copy()
        for band in range(3):
            weight = counts[which == band]
            if weight.sum():
                moved[band] = float((middles[which == band] * weight).sum() / weight.sum())
        if np.allclose(moved, centres, atol=1e-7):
            break
        centres = moved
    cuts = (centres[:-1] + centres[1:]) / 2
    # Clusters run far (0) to near (2); the labels run near (0) to far (2).
    labels = (2 - np.searchsorted(cuts, stretched)).astype(np.uint8)
    shares = [float((labels == band).mean()) for band in range(3)]
    overall = float(stretched.mean())
    between = sum(
        share * (float(stretched[labels == band].mean()) - overall) ** 2
        for band, share in enumerate(shares)
        if share > 0
    )
    total = float(stretched.var())
    return labels, {
        "shares": shares,
        "centres": [float(c) for c in centres[::-1]],
        "cuts": [float(c) for c in cuts[::-1]],
        "separation": between / total if total > 0 else 0.0,
        "range": [low, high],
    }


def _resize_float(values: NDArray[Any], size: tuple[int, int]) -> NDArray[np.float32]:
    """A float map resized bilinearly to ``size`` (width, height)."""
    image = Image.fromarray(np.asarray(values, dtype=np.float32), mode="F")
    return np.asarray(image.resize(size, Image.Resampling.BILINEAR), dtype=np.float32)


def frame_bands(
    nearness: NDArray[Any], shape: tuple[int, int]
) -> tuple[NDArray[np.uint8], dict[str, Any]]:
    """:func:`depth_bands` of the map laid on a frame of ``shape`` (rows, columns)."""
    if nearness.shape != shape:
        nearness = _resize_float(nearness, (shape[1], shape[0]))
    return depth_bands(nearness)


def read_bands(
    labels: NDArray[np.uint8],
    info: dict[str, Any],
    grey: NDArray[np.float32],
    subject: NDArray[np.bool_] | None,
) -> dict[str, Any]:
    """Each band's share and sharpness, the sharpest band and the subject's band.

    Sharpness is the Laplacian variance of the band's pixels on the grey frame, as the
    sharpness signal measures it (none under :data:`MIN_PIXELS`). The subject's band is the one
    under its mask's centroid; its majority band the one holding most of its pixels.
    """
    laplacian = _laplacian(grey)
    inner = labels[1:-1, 1:-1]
    bands = [
        {
            "name": name,
            "share": info["shares"][band],
            "centre": info["centres"][band],
            "sharpness": _variance(laplacian[inner == band]),
        }
        for band, name in enumerate(BAND_NAMES)
    ]
    measured = [band for band in bands if band["sharpness"] is not None]
    reading: dict[str, Any] = {
        "bands": bands,
        "separation": info["separation"],
        "cuts": info["cuts"],
        "range": info["range"],
        "sharpest_band": max(measured, key=lambda b: b["sharpness"])["name"] if measured else None,
        "subject_band": None,
        "subject_band_majority": None,
        "subject_shares": None,
    }
    if subject is not None and subject.any():
        rows, columns = np.nonzero(subject)
        centre = labels[int(rows.mean()), int(columns.mean())]
        shares = [float((labels[subject] == band).mean()) for band in range(3)]
        reading["subject_band"] = BAND_NAMES[int(centre)]
        reading["subject_band_majority"] = BAND_NAMES[int(np.argmax(shares))]
        reading["subject_shares"] = shares
    return reading


def band_reading(
    nearness: NDArray[Any], grey: NDArray[np.float32], subject: NDArray[np.bool_] | None
) -> dict[str, Any]:
    """:func:`read_bands` of a nearness map on the grey frame (the map resized to it first)."""
    labels, info = frame_bands(nearness, grey.shape)
    return read_bands(labels, info, grey, subject)


def band_overlay(labels: NDArray[np.uint8], path: Path) -> None:
    """The bands as a tinted, half-clear picture at most :data:`MASK_EDGE` long, for the page."""
    height, width = labels.shape
    scale = MASK_EDGE / max(width, height)
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    small = np.asarray(Image.fromarray(labels).resize(size, Image.Resampling.NEAREST))
    tints = np.asarray([(*tint, 120) for tint in BAND_TINTS], dtype=np.uint8)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(tints[small], mode="RGBA").save(path)


def load_subject(path: Path, shape: tuple[int, int] | None = None) -> NDArray[np.bool_] | None:
    """A saved saliency mask cut at :data:`~image_roll.analysis.subject.MASK_THRESHOLD`, laid
    on a frame of ``shape`` (rows, columns) when given, or ``None`` when there is none."""
    if not path.is_file():
        return None
    with Image.open(path) as saved:
        grey = saved.convert("L")
        if shape is not None and grey.size != (shape[1], shape[0]):
            grey = grey.resize((shape[1], shape[0]), Image.Resampling.BILINEAR)
        mask: NDArray[np.bool_] = np.asarray(grey, dtype=np.float32) / 255.0 > MASK_THRESHOLD
    return mask


def saliency_reading(
    mask: NDArray[np.float32], preview: Path, saved: Path, scratch: Path
) -> dict[str, Any]:
    """Sharpness inside and outside the mask on the frame the sharpness signal reads, and the
    mask's geometry on that frame."""
    grey = load_frame(preview).grey
    height, width = grey.shape
    scaled = Image.fromarray(np.clip(mask * 255.0, 0, 255).astype(np.uint8))
    on_frame = np.asarray(scaled.resize((width, height), Image.Resampling.BILINEAR)) / 255.0
    subject = (on_frame > 0.5)[1:-1, 1:-1]
    laplacian = _laplacian(grey)
    small = scaled.resize(
        (
            max(1, round(width * MASK_EDGE / max(width, height))),
            max(1, round(height * MASK_EDGE / max(width, height))),
        ),
        Image.Resampling.BILINEAR,
    )
    saved.parent.mkdir(parents=True, exist_ok=True)
    small.save(saved)
    geometry = mask_geometry(on_frame > MASK_THRESHOLD)
    return {
        "area": float(subject.mean()) if subject.size else 0.0,
        "inside": _variance(laplacian[subject]),
        "outside": _variance(laplacian[~subject]),
        "whole": float(laplacian.var()),
        "mask": saved.relative_to(scratch).as_posix(),
        "geometry": geometry,
        "placement": placement_verdict(geometry),
    }


def face_reading(face: mc.Face) -> dict[str, Any]:
    """One face as a row keeps it: box, blink scores, gaze, the head's angles and extras."""
    reading: dict[str, Any] = {
        "box": list(face.box),
        "blink_left": face.blink_left,
        "blink_right": face.blink_right,
        "blink": face.blink,
        "gaze": dict(face.gaze),
        "head": None
        if face.head is None
        else {"yaw": face.head.yaw, "pitch": face.head.pitch, "roll": face.head.roll},
    }
    if face.extra:
        reading["extra"] = dict(face.extra)
    return reading


def mask_path(scratch: Path, mask_from: str | None, shot_id: int) -> Path | None:
    """Where the run ``mask_from`` saved a shot's mask, or ``None`` when it saved none."""
    if mask_from is None:
        return None
    path = scratch / RESULTS / mask_from / "masks" / f"{shot_id}.png"
    return path if path.is_file() else None


def detection_reading(
    output: mc.Output, size: tuple[int, int], subject_path: Path | None, mask_from: str | None
) -> dict[str, Any]:
    """Every box, best first, and those at the threshold related to the subject's mask."""
    threshold = float(output.extra.get("threshold", mc.DETECTION_FLOOR))
    boxes = sorted(output.boxes or (), key=lambda box: -box.score)
    counted = [box for box in boxes if box.score >= threshold]
    subject = load_subject(subject_path) if subject_path is not None else None
    has_subject = subject is not None and bool(subject.any())
    relations = box_relations(counted, subject, size)
    return {
        "size": list(size),
        "threshold": threshold,
        "boxes": [box_row(box) for box in boxes],
        "mask_from": mask_from if subject is not None else None,
        "relations": relations,
        **detection_verdict(relations, has_subject=has_subject),
    }


def depth_reading(
    output: mc.Output,
    preview: Path,
    folder: Path,
    shot_id: int,
    scratch: Path,
    subject_path: Path | None,
    mask_from: str | None,
) -> dict[str, Any]:
    """The bands on the grey frame, the tinted overlay and a small copy of the map, saved."""
    assert output.depth is not None
    grey = load_frame(preview).grey
    subject = load_subject(subject_path, grey.shape) if subject_path is not None else None
    labels, info = frame_bands(output.depth, grey.shape)
    reading = read_bands(labels, info, grey, subject)
    overlay = folder / "bands" / f"{shot_id}.png"
    band_overlay(labels, overlay)
    height, width = output.depth.shape
    scale = min(1.0, DEPTH_EDGE / max(width, height))
    small = _resize_float(
        output.depth, (max(1, round(width * scale)), max(1, round(height * scale)))
    )
    saved = folder / "depth" / f"{shot_id}.npy"
    saved.parent.mkdir(parents=True, exist_ok=True)
    np.save(saved, small.astype(np.float16))
    reading["overlay"] = overlay.relative_to(scratch).as_posix()
    reading["map"] = saved.relative_to(scratch).as_posix()
    reading["mask_from"] = mask_from if subject is not None else None
    return reading


def _reading(
    output: mc.Output,
    row: dict[str, Any],
    scratch: Path,
    folder: Path,
    size: tuple[int, int],
    mask_from: str | None = None,
) -> dict[str, Any]:
    reading: dict[str, Any]
    subject_path = mask_path(scratch, mask_from, row["shot_id"])
    if output.faces is not None:
        reading = {
            "faces": [face_reading(face) for face in output.faces],
            "max_blink": max((face.blink for face in output.faces), default=None),
        }
    elif output.mask is not None:
        reading = saliency_reading(
            output.mask,
            scratch / row["preview"],
            folder / "masks" / f"{row['shot_id']}.png",
            scratch,
        )
    elif output.vector is not None:
        path = folder / "vectors" / f"{row['shot_id']}.npy"
        path.parent.mkdir(parents=True, exist_ok=True)
        np.save(path, output.vector.astype(np.float32))
        reading = {"vector": path.relative_to(scratch).as_posix(), "dim": int(output.vector.size)}
    elif output.boxes is not None:
        reading = detection_reading(output, size, subject_path, mask_from)
    elif output.depth is not None:
        reading = depth_reading(
            output,
            scratch / row["preview"],
            folder,
            row["shot_id"],
            scratch,
            subject_path,
            mask_from,
        )
    elif output.score is not None:
        reading = {"score": output.score}
    else:
        raise HarnessError("the candidate gave no faces, mask, vector, boxes, depth or score")
    if output.extra:
        reading["extra"] = output.extra
    return reading


def _stats(values: Sequence[float]) -> dict[str, float | None]:
    if not values:
        return {"median": None, "mean": None, "p90": None, "max": None}
    ordered = sorted(values)
    return {
        "median": statistics.median(ordered),
        "mean": statistics.fmean(ordered),
        "p90": ordered[min(len(ordered) - 1, int(0.9 * len(ordered)))],
        "max": ordered[-1],
    }


def _version(package: str) -> str | None:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


def measure(
    scratch: Path,
    candidate: mc.Candidate,
    cache: Path,
    *,
    threads: int,
    limit: int | None = None,
    network_check: bool = False,
    grace: float = 5.0,
    mask_from: str | None = DEFAULT_MASK_FROM,
    run_name: str | None = None,
) -> dict[str, Any]:
    """Run one candidate over the manifest's shots and write its rows and summary.

    Rows go to ``results/<run>.jsonl``, one per shot, with the reading and the seconds; the
    summary, with peak memory, to ``results/<run>.summary.json``. The run is ``run_name``, else
    the model's name. A shot that fails is recorded with its error and the run goes on, unless
    :data:`MAX_FAILURES_IN_A_ROW` fail. A model that cannot load is recorded as ``load_error``.
    Detection and depth read the masks the run ``mask_from`` saved, where it saved them.
    """
    scratch = scratch.resolve()
    shots = [row for row in read_manifest(scratch) if row.get("preview")]
    if limit is not None:
        shots = shots[:limit]
    entries = mc.pinned_files(candidate)
    check_files(entries, cache)
    results = scratch / RESULTS
    run = run_name or candidate.name
    folder = results / run
    if mask_from is not None and not (results / mask_from / "masks").is_dir():
        mask_from = None
    started_at = datetime.now(UTC)
    wall = time.perf_counter()
    rss_start = peak_rss_bytes()
    watch = NetworkWatch() if network_check else None
    rows: list[dict[str, Any]] = []
    timings: dict[str, list[float]] = {
        "load_image": [],
        "prepare": [],
        "inference": [],
        "total": [],
        "after": [],
    }
    stopped: str | None = None
    load_error: str | None = None
    with watch.watching() if watch is not None else _nothing():
        before_load = time.perf_counter()
        try:
            candidate.load(cache, threads)
        except Exception as failure:
            # Too large for the machine, say: the summary says so, and no shot is read.
            load_error = f"{type(failure).__name__}: {failure}"
            shots = []
        load_seconds = time.perf_counter() - before_load
        rss_loaded = peak_rss_bytes()
        in_a_row = 0
        for row in shots:
            seconds: dict[str, float] = {}
            reading: dict[str, Any] | None = None
            error: str | None = None
            try:
                t0 = time.perf_counter()
                image = _open_preview(scratch / row["preview"])
                t1 = time.perf_counter()
                prepared = candidate.prepare(image)
                t2 = time.perf_counter()
                output = candidate.infer(prepared)
                t3 = time.perf_counter()
                reading = _reading(output, row, scratch, folder, image.size, mask_from)
                t4 = time.perf_counter()
                seconds = {
                    "load_image": t1 - t0,
                    "prepare": t2 - t1,
                    "inference": t3 - t2,
                    "total": t3 - t0,
                    "after": t4 - t3,
                }
                for name, value in seconds.items():
                    timings[name].append(value)
                in_a_row = 0
            except Exception as failure:
                error = f"{type(failure).__name__}: {failure}"
                in_a_row += 1
            rows.append(
                {
                    "shot_id": row["shot_id"],
                    "key": row["key"],
                    "model": candidate.name,
                    "seconds": seconds,
                    "reading": reading,
                    "error": error,
                }
            )
            if in_a_row >= MAX_FAILURES_IN_A_ROW:
                stopped = f"stopped after {in_a_row} shots failed in a row; last: {error}"
                break
        candidate.close()
        if watch is not None and grace > 0:
            # A native library may send what it logged when the task closes.
            time.sleep(grace)
    _write_lines(results / f"{run}.jsonl", rows)
    summary: dict[str, Any] = {
        "model": candidate.name,
        "run": run,
        "kind": candidate.kind,
        "files": [
            {"name": e.name, "sha256": e.sha256, "size": e.size, "licence": e.licence}
            for e in entries
        ],
        "load_error": load_error,
        "mask_from": mask_from if candidate.kind in ("detection", "depth") else None,
        "threads": threads,
        "threads_note": candidate.threads_note,
        "limit": limit,
        "shots": len(rows),
        "errors": sum(1 for row in rows if row["error"] is not None),
        "stopped": stopped,
        "seconds_load_model": load_seconds,
        "seconds_per_shot": {name: _stats(values) for name, values in timings.items()},
        "peak_rss_bytes": {"start": rss_start, "loaded": rss_loaded, "end": peak_rss_bytes()},
        "platform": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "cpus": os.cpu_count(),
            "onnxruntime": _version("onnxruntime"),
            "mediapipe": _version("mediapipe"),
        },
        "started": started_at.isoformat(timespec="seconds"),
        "seconds_wall": time.perf_counter() - wall,
        "network_check": None if watch is None else watch.result(),
    }
    (results / f"{run}.summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


@contextmanager
def _nothing() -> Iterator[None]:
    yield None


# --- command line ----------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    commands = parser.add_subparsers(dest="command", required=True)

    proxies = commands.add_parser("proxies", help="make a roll's proxies in a scratch folder")
    proxies.add_argument("--catalogue", type=Path, required=True, help="a COPY of catalogue.db")
    proxies.add_argument("--photos-root", type=Path, required=True, help="read only")
    proxies.add_argument("--roll", required=True)
    proxies.add_argument("--scratch", type=Path, required=True)

    fetching = commands.add_parser("fetch", help="download the pinned model files")
    fetching.add_argument("--cache", type=Path, required=True)
    fetching.add_argument("--model", action="append", default=[], choices=sorted(mc.CANDIDATES))

    measuring = commands.add_parser("measure", help="run one candidate over the proxies")
    measuring.add_argument(
        "--model", required=True, help="a candidate, or a converted model in CACHE/converted/"
    )
    measuring.add_argument("--cache", type=Path, required=True)
    measuring.add_argument("--scratch", type=Path, required=True)
    measuring.add_argument("--threads", type=int, default=1)
    measuring.add_argument("--limit", type=int, default=None, help="the first N shots only")
    measuring.add_argument("--network-check", action="store_true")
    measuring.add_argument("--network-grace", type=float, default=5.0, metavar="SECONDS")
    measuring.add_argument(
        "--mask-from",
        default=DEFAULT_MASK_FROM,
        metavar="RUN",
        help="the saliency run whose masks detection and depth read (default: u2net)",
    )
    measuring.add_argument(
        "--no-mask", action="store_true", help="read no saliency masks: for timing runs"
    )
    measuring.add_argument("--run-name", default=None, help="default: the model's name")

    reporting = commands.add_parser("report", help="write the HTML report John marks")
    reporting.add_argument("--scratch", type=Path, required=True)
    reporting.add_argument("--out", type=Path, default=None, help="default: SCRATCH/report.html")
    reporting.add_argument(
        "--section",
        action="append",
        default=[],
        choices=SECTIONS,
        help="only these sections (repeat it); default: all",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "proxies":
            summary = make_proxies(args.catalogue, args.photos_root, args.roll, args.scratch)
            print(json.dumps(summary))
            return 0
        if args.command == "fetch":
            fetch(args.cache, args.model)
            return 0
        if args.command == "measure":
            try:
                candidate = mc.resolve(args.model, args.cache)
            except KeyError as error:
                raise HarnessError(str(error.args[0])) from error
            except mc.ManifestError as error:
                raise HarnessError(str(error)) from error
            result = measure(
                args.scratch,
                candidate,
                args.cache,
                threads=args.threads,
                limit=args.limit,
                network_check=args.network_check,
                grace=args.network_grace,
                mask_from=None if args.no_mask else args.mask_from,
                run_name=args.run_name,
            )
            keys = ("model", "run", "shots", "errors", "stopped", "load_error")
            print(json.dumps({k: result[k] for k in keys}))
            print(json.dumps(result["seconds_per_shot"]["inference"]))
            print(json.dumps(result["peak_rss_bytes"]))
            return 0 if result["errors"] == 0 and result["load_error"] is None else 1
        from scripts import measure_report

        print(measure_report.write_report(args.scratch, args.out, args.section or None))
        return 0
    except HarnessError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
