"""Measure candidate models on a copy of a real roll: proxies, fetch, measure, report.

A tool for Phase 1's measurements (#76), not part of the package. Run it from a checkout with
the ``measure`` dependency group installed (``uv sync --group measure``)::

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
Each argument is a path the caller chooses: nothing here names a host or a mount.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import ipaddress
import json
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
from image_roll.catalogue.models import FileKind, FileRecord, Roll, ShotShape, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.upload.close import set_aside_file
from scripts import measure_candidates as mc

MANIFEST = "manifest.jsonl"
RESULTS = "results"
#: The longest edge of a saved saliency mask, in pixels.
MASK_EDGE = 320
#: Fewer mask pixels than this inside (or outside) the subject give no variance there.
MIN_PIXELS = 64
#: A run stops after this many shots fail in a row: the model, not the photos, is the problem.
MAX_FAILURES_IN_A_ROW = 3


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


def saliency_reading(
    mask: NDArray[np.float32], preview: Path, saved: Path, scratch: Path
) -> dict[str, Any]:
    """Sharpness inside and outside the mask on the frame the sharpness signal reads."""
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
    return {
        "area": float(subject.mean()) if subject.size else 0.0,
        "inside": _variance(laplacian[subject]),
        "outside": _variance(laplacian[~subject]),
        "whole": float(laplacian.var()),
        "mask": saved.relative_to(scratch).as_posix(),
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


def _reading(output: mc.Output, row: dict[str, Any], scratch: Path, folder: Path) -> dict[str, Any]:
    reading: dict[str, Any]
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
    else:
        raise HarnessError("the candidate gave no faces, mask or vector")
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
) -> dict[str, Any]:
    """Run one candidate over the manifest's shots and write its rows and summary.

    Rows go to ``results/<model>.jsonl``, one per shot, with the reading and the seconds;
    the summary, with peak memory, to ``results/<model>.summary.json``. A shot that fails is
    recorded with its error and the run goes on, unless :data:`MAX_FAILURES_IN_A_ROW` fail.
    """
    scratch = scratch.resolve()
    shots = [row for row in read_manifest(scratch) if row.get("preview")]
    if limit is not None:
        shots = shots[:limit]
    entries = [mc.MODEL_FILES[file] for file in candidate.files]
    check_files(entries, cache)
    results = scratch / RESULTS
    folder = results / candidate.name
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
    with watch.watching() if watch is not None else _nothing():
        before_load = time.perf_counter()
        candidate.load(cache, threads)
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
                reading = _reading(output, row, scratch, folder)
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
    _write_lines(results / f"{candidate.name}.jsonl", rows)
    summary: dict[str, Any] = {
        "model": candidate.name,
        "kind": candidate.kind,
        "files": [
            {"name": e.name, "sha256": e.sha256, "size": e.size, "licence": e.licence}
            for e in entries
        ],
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
    (results / f"{candidate.name}.summary.json").write_text(json.dumps(summary, indent=2) + "\n")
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
    measuring.add_argument("--model", required=True, choices=sorted(mc.CANDIDATES))
    measuring.add_argument("--cache", type=Path, required=True)
    measuring.add_argument("--scratch", type=Path, required=True)
    measuring.add_argument("--threads", type=int, default=1)
    measuring.add_argument("--limit", type=int, default=None, help="the first N shots only")
    measuring.add_argument("--network-check", action="store_true")
    measuring.add_argument("--network-grace", type=float, default=5.0, metavar="SECONDS")

    reporting = commands.add_parser("report", help="write the HTML report John marks")
    reporting.add_argument("--scratch", type=Path, required=True)
    reporting.add_argument("--out", type=Path, default=None, help="default: SCRATCH/report.html")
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
            result = measure(
                args.scratch,
                mc.CANDIDATES[args.model](),
                args.cache,
                threads=args.threads,
                limit=args.limit,
                network_check=args.network_check,
                grace=args.network_grace,
            )
            print(json.dumps({k: result[k] for k in ("model", "shots", "errors", "stopped")}))
            print(json.dumps(result["seconds_per_shot"]["inference"]))
            return 0 if result["errors"] == 0 else 1
        from scripts import measure_report

        print(measure_report.write_report(args.scratch, args.out))
        return 0
    except HarnessError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
