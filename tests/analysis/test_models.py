"""The model store: pinned files, ``image-roll models fetch`` and ``check``, and the session opener.

Every download comes from a server the test runs on 127.0.0.1. No test reaches the network
(``conftest.no_network``) and none downloads a real model.
"""

from __future__ import annotations

import errno
import functools
import hashlib
import os
import socket
import ssl
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import image_roll.cli
from image_roll.analysis import models
from image_roll.analysis.errors import ModelFileError
from image_roll.analysis.models import (
    DFINE_EDGE,
    DFINE_S,
    MIDAS_EDGE,
    MIDAS_MEAN,
    MIDAS_SMALL,
    MIDAS_STD,
    MODEL_FILES,
    NIMA,
    NIMA_EDGE,
    NIMA_MEAN,
    NIMA_STD,
    ModelFile,
    ModelState,
    check_file,
    check_size,
    fetch_file,
    not_ready,
    open_session,
)
from image_roll.config import ENV_MODELS_DIR, ENV_PHOTOS_ROOT
from tests.analysis.conftest import LOOPBACK, NetworkGuard

# A tiny ONNX model, written by hand: one Identity node from ``x`` to ``y``, float[1] each.
from tests.analysis.model_fakes import TINY, identity_model, pinned

# --- a server on 127.0.0.1 -------------------------------------------------------------------


@dataclass
class Served:
    """A folder served over HTTP on 127.0.0.1, and the paths asked for."""

    folder: Path
    base: str
    requests: list[str] = field(default_factory=list)

    def add(self, name: str, data: bytes) -> str:
        (self.folder / name).write_bytes(data)
        return self.base + name


@pytest.fixture
def server(tmp_path: Path, no_network: NetworkGuard) -> Iterator[Served]:
    folder = tmp_path / "served"
    folder.mkdir()
    no_network.allow_loopback()
    requests: list[str] = []

    class Handler(SimpleHTTPRequestHandler):
        def do_GET(self) -> None:
            requests.append(self.path)
            super().do_GET()

        def log_message(self, format: str, *args: Any) -> None:
            pass

    httpd = ThreadingHTTPServer((LOOPBACK, 0), functools.partial(Handler, directory=str(folder)))
    # A short poll, so the shutdown at the end of each test does not wait half a second.
    thread = threading.Thread(target=httpd.serve_forever, args=(0.02,), daemon=True)
    thread.start()
    try:
        yield Served(folder, f"http://{LOOPBACK}:{httpd.server_port}/", requests)
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()


@pytest.fixture
def store(tmp_path: Path) -> Path:
    """The models folder. Not made: fetch makes it."""
    return tmp_path / "models"


def only_final(store: Path, entry: ModelFile) -> None:
    """The folder holds the file at its final name and nothing else: no temporary file."""
    assert sorted(path.name for path in store.iterdir()) == [entry.name]


# --- the pinned files ------------------------------------------------------------------------


def test_the_store_pins_exactly_the_eight_picked_files() -> None:
    assert [entry.name for entry in MODEL_FILES] == [
        "clip_b32_vision.onnx",
        "u2net.onnx",
        "mediapipe_face_detector.onnx",
        "mediapipe_face_landmarks.onnx",
        "mediapipe_face_blendshapes.onnx",
        "dfine_s.onnx",
        "midas_v21_small.onnx",
        "nima.onnx",
    ]


def test_every_pinned_file_has_a_hash_a_size_an_https_url_and_a_licence() -> None:
    for entry in MODEL_FILES:
        assert len(entry.sha256) == 64
        assert int(entry.sha256, 16) >= 0
        assert entry.size > 0
        assert entry.url.startswith("https://")
        assert entry.url.rsplit("/", 1)[1] in (
            entry.name,
            "vision_model.onnx",
            "model.onnx",
            "model-small.onnx",
        )
        assert entry.licence


def test_the_face_models_come_from_image_rolls_own_release() -> None:
    release = "https://github.com/johnmathews/image-roll/releases/download/models-2026-12-17/"
    faces = [entry for entry in MODEL_FILES if entry.name.startswith("mediapipe_")]

    assert [entry.url for entry in faces] == [release + entry.name for entry in faces]
    assert all("Apache-2.0" in entry.licence for entry in faces)


def test_nima_comes_from_the_composition_release_with_its_non_commercial_licences() -> None:
    release = "https://github.com/johnmathews/image-roll/releases/download/models-2026-12-18/"

    assert NIMA.url == release + "nima.onnx"
    assert NIMA.size == 217349881
    assert "CC-BY-NC-SA-4.0" in NIMA.licence
    assert "PolyForm-Noncommercial-1.0.0" in NIMA.licence


def test_the_composition_models_pin_their_upstream_files_and_licences() -> None:
    assert DFINE_S.url.startswith("https://huggingface.co/onnx-community/dfine_s_coco-ONNX/")
    assert "/a3cf03147a9b86c78475139115c8ac142577352d/" in DFINE_S.url
    assert "Apache-2.0" in DFINE_S.licence
    assert (
        MIDAS_SMALL.url
        == "https://github.com/isl-org/MiDaS/releases/download/v2_1/model-small.onnx"
    )
    assert "MIT" in MIDAS_SMALL.licence


def test_every_pinned_name_and_url_is_unique() -> None:
    assert len({entry.name for entry in MODEL_FILES}) == len(MODEL_FILES)
    assert len({entry.url for entry in MODEL_FILES}) == len(MODEL_FILES)
    assert len({entry.sha256 for entry in MODEL_FILES}) == len(MODEL_FILES)


def test_the_composition_models_record_their_input() -> None:
    assert (DFINE_EDGE, MIDAS_EDGE, NIMA_EDGE) == (640, 256, 299)
    assert MIDAS_MEAN == (0.485, 0.456, 0.406)
    assert MIDAS_STD == (0.229, 0.224, 0.225)
    assert NIMA_MEAN == NIMA_STD == (0.5, 0.5, 0.5)


def test_a_pinned_file_cannot_be_changed() -> None:
    with pytest.raises(AttributeError):
        MODEL_FILES[0].sha256 = "0" * 64  # type: ignore[misc]


# --- checking --------------------------------------------------------------------------------


def test_check_says_present_for_the_right_file(store: Path) -> None:
    store.mkdir()
    entry = pinned("tiny.onnx", TINY)
    (store / entry.name).write_bytes(TINY)

    assert check_file(entry, store).state is ModelState.PRESENT
    assert check_size(entry, store).state is ModelState.PRESENT


def test_check_says_missing_for_no_file_and_no_folder(store: Path) -> None:
    entry = pinned("tiny.onnx", TINY)

    assert check_file(entry, store).state is ModelState.MISSING
    assert check_size(entry, store).state is ModelState.MISSING


def test_check_looks_at_the_size_before_the_hash(store: Path) -> None:
    store.mkdir()
    entry = pinned("tiny.onnx", TINY)
    (store / entry.name).write_bytes(TINY + b"!")

    found = check_file(entry, store)

    assert found.state is ModelState.WRONG
    assert found.detail == f"{len(TINY) + 1} bytes, expected {len(TINY)}"


def test_check_hashes_a_file_of_the_right_size_and_the_size_check_does_not(store: Path) -> None:
    store.mkdir()
    entry = pinned("tiny.onnx", TINY)
    wrong = bytes(len(TINY))
    (store / entry.name).write_bytes(wrong)

    found = check_file(entry, store)

    assert found.state is ModelState.WRONG
    got = hashlib.sha256(wrong).hexdigest()
    assert found.detail == f"SHA-256 {got}, expected {entry.sha256}"
    # The size check alone passes it: opening a model checks the size only.
    assert check_size(entry, store).state is ModelState.PRESENT


def test_a_folder_at_a_models_name_is_wrong(store: Path) -> None:
    entry = pinned("tiny.onnx", TINY)
    (store / entry.name).mkdir(parents=True)

    assert check_file(entry, store).state is ModelState.WRONG
    assert check_size(entry, store).detail == "not a file"


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a folder whatever its mode")
def test_a_file_that_cannot_be_read_is_wrong_and_raises_nothing(store: Path) -> None:
    store.mkdir()
    entry = pinned("tiny.onnx", TINY)
    (store / entry.name).write_bytes(TINY)
    (store / entry.name).chmod(0)
    try:
        hashed = check_file(entry, store)
        store.chmod(0)
        try:
            sized = check_size(entry, store)
            listed = not_ready(store, (entry,))
        finally:
            store.chmod(0o755)
    finally:
        (store / entry.name).chmod(0o644)

    assert hashed.state is ModelState.WRONG
    assert hashed.detail.startswith("cannot be read: ")
    assert sized.state is ModelState.WRONG
    assert sized.detail.startswith("cannot be read: ")
    # The health check lists it rather than failing.
    assert listed == ["tiny.onnx"]


def test_not_ready_names_each_file_that_is_missing_or_the_wrong_size(store: Path) -> None:
    store.mkdir()
    right = pinned("right.onnx", TINY)
    (store / right.name).write_bytes(TINY)
    short = pinned("short.onnx", TINY)
    (store / short.name).write_bytes(TINY[:-1])
    missing = pinned("missing.onnx", TINY)

    assert not_ready(store, (right, short, missing)) == ["short.onnx", "missing.onnx"]


def test_not_ready_reads_sizes_only(store: Path) -> None:
    store.mkdir()
    entry = pinned("tiny.onnx", TINY)
    (store / entry.name).write_bytes(bytes(len(TINY)))

    assert not_ready(store, (entry,)) == []


# --- fetching --------------------------------------------------------------------------------


def test_fetch_downloads_a_missing_file_checks_it_and_leaves_only_the_file(
    server: Served, store: Path
) -> None:
    entry = pinned("tiny.onnx", TINY, server.add("tiny.onnx", TINY))

    assert fetch_file(entry, store) is True

    assert (store / entry.name).read_bytes() == TINY
    only_final(store, entry)
    assert check_file(entry, store).state is ModelState.PRESENT


def test_fetch_refuses_a_download_with_the_wrong_hash_and_leaves_nothing(
    server: Served, store: Path
) -> None:
    other = bytes(len(TINY))
    entry = pinned("tiny.onnx", TINY, server.add("tiny.onnx", other))

    with pytest.raises(ModelFileError) as caught:
        fetch_file(entry, store)

    message = caught.value.message
    assert "tiny.onnx" in message
    assert entry.sha256 in message
    assert hashlib.sha256(other).hexdigest() in message
    assert caught.value.hint is not None
    assert "image-roll models fetch" in caught.value.hint
    assert list(store.iterdir()) == []


def test_fetch_refuses_a_download_of_the_wrong_size_and_leaves_nothing(
    server: Served, store: Path
) -> None:
    entry = pinned("tiny.onnx", TINY, server.add("tiny.onnx", TINY[:-3]))

    with pytest.raises(ModelFileError, match=f"{len(TINY) - 3} bytes") as caught:
        fetch_file(entry, store)

    assert str(len(TINY)) in caught.value.message
    assert list(store.iterdir()) == []


def test_fetch_stops_a_download_that_runs_past_its_size(server: Served, store: Path) -> None:
    entry = pinned("tiny.onnx", TINY, server.add("tiny.onnx", TINY * 3))

    with pytest.raises(ModelFileError, match="larger than"):
        fetch_file(entry, store)

    assert list(store.iterdir()) == []


def test_fetch_names_the_file_and_the_address_when_the_server_says_no(
    server: Served, store: Path
) -> None:
    entry = pinned("tiny.onnx", TINY, server.base + "gone.onnx")

    with pytest.raises(ModelFileError) as caught:
        fetch_file(entry, store)

    assert "tiny.onnx" in caught.value.message
    assert "404" in caught.value.message
    answer = caught.value.__cause__
    assert isinstance(answer, urllib.error.HTTPError) and answer.closed
    assert entry.url in caught.value.message
    assert caught.value.hint is not None
    assert LOOPBACK in caught.value.hint
    assert list(store.iterdir()) == []


def test_fetch_names_the_reason_when_nothing_answers(no_network: NetworkGuard, store: Path) -> None:
    no_network.allow_loopback()
    with socket.create_server((LOOPBACK, 0)) as closed:
        port = closed.getsockname()[1]
    entry = pinned("tiny.onnx", TINY, f"http://{LOOPBACK}:{port}/tiny.onnx")

    with pytest.raises(ModelFileError, match=r"tiny\.onnx") as caught:
        fetch_file(entry, store)

    assert "refused" in caught.value.message.lower()
    assert list(store.iterdir()) == []


def test_fetch_gives_up_on_a_server_that_never_answers(
    no_network: NetworkGuard, store: Path
) -> None:
    no_network.allow_loopback()
    # The kernel takes the connection into the backlog, and nothing ever reads the request.
    with socket.create_server((LOOPBACK, 0)) as silent:
        entry = pinned("tiny.onnx", TINY, f"http://{LOOPBACK}:{silent.getsockname()[1]}/t.onnx")

        with pytest.raises(ModelFileError, match=r"tiny\.onnx") as caught:
            fetch_file(entry, store, timeout=0.2)

    assert "timed out" in caught.value.message
    assert list(store.iterdir()) == []


def test_fetch_leaves_a_present_file_alone(server: Served, store: Path) -> None:
    entry = pinned("tiny.onnx", TINY, server.add("tiny.onnx", TINY))
    fetch_file(entry, store)

    assert fetch_file(entry, store) is False
    assert server.requests == ["/tiny.onnx"]


def test_fetch_force_downloads_a_present_file_again(server: Served, store: Path) -> None:
    entry = pinned("tiny.onnx", TINY, server.add("tiny.onnx", TINY))
    fetch_file(entry, store)

    assert fetch_file(entry, store, force=True) is True
    assert server.requests == ["/tiny.onnx", "/tiny.onnx"]
    only_final(store, entry)


def test_a_failed_forced_fetch_keeps_the_present_file(server: Served, store: Path) -> None:
    entry = pinned("tiny.onnx", TINY, server.add("tiny.onnx", TINY))
    fetch_file(entry, store)
    server.add("tiny.onnx", bytes(len(TINY)))

    with pytest.raises(ModelFileError):
        fetch_file(entry, store, force=True)

    assert (store / entry.name).read_bytes() == TINY
    only_final(store, entry)


def test_fetch_replaces_a_wrong_file(server: Served, store: Path) -> None:
    entry = pinned("tiny.onnx", TINY, server.add("tiny.onnx", TINY))
    store.mkdir()
    (store / entry.name).write_bytes(bytes(len(TINY)))

    assert fetch_file(entry, store) is True
    assert (store / entry.name).read_bytes() == TINY


def test_a_failed_fetch_leaves_no_wrong_file_at_the_final_name(server: Served, store: Path) -> None:
    entry = pinned("tiny.onnx", TINY, server.add("tiny.onnx", bytes(len(TINY))))
    store.mkdir()
    # The right size, so a session would open it: it must not survive a failed fetch.
    (store / entry.name).write_bytes(b"\xff" * len(TINY))

    with pytest.raises(ModelFileError):
        fetch_file(entry, store)

    assert list(store.iterdir()) == []


def test_a_fetched_file_is_readable_by_others(server: Served, store: Path) -> None:
    entry = pinned("tiny.onnx", TINY, server.add("tiny.onnx", TINY))
    fetch_file(entry, store)

    assert (store / entry.name).stat().st_mode & 0o777 == 0o644


def test_a_folder_fetch_cannot_write_to_is_an_error_with_a_hint(
    server: Served, tmp_path: Path
) -> None:
    entry = pinned("tiny.onnx", TINY, server.add("tiny.onnx", TINY))
    blocked = tmp_path / "a-file"
    blocked.write_text("not a folder")

    with pytest.raises(ModelFileError) as caught:
        fetch_file(entry, blocked / "models")

    assert "tiny.onnx" in caught.value.message
    assert caught.value.hint is not None
    assert ENV_MODELS_DIR in caught.value.hint


class _BrokenBody:
    """A response whose body breaks after its first chunk, as a dropped TLS link does."""

    def __init__(self, data: bytes, error: OSError) -> None:
        self.data = data
        self.error = error
        self.reads = 0

    def __enter__(self) -> _BrokenBody:
        return self

    def __exit__(self, *exc: object) -> None:
        pass

    def read(self, size: int = -1) -> bytes:
        self.reads += 1
        if self.reads == 1:
            return self.data[: len(self.data) // 2]
        raise self.error


@pytest.mark.parametrize(
    "error",
    [
        ssl.SSLError(1, "[SSL: DECRYPTION_FAILED_OR_BAD_RECORD_MAC] decryption failed"),
        ConnectionResetError(54, "Connection reset by peer"),
        OSError(5, "Input/output error"),
    ],
    ids=["ssl", "reset", "oserror"],
)
def test_a_download_broken_part_way_is_a_download_failure_not_a_write_failure(
    store: Path, monkeypatch: pytest.MonkeyPatch, error: OSError
) -> None:
    entry = pinned("tiny.onnx", TINY, "https://models.example/tiny.onnx")
    monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kwargs: _BrokenBody(TINY, error))

    with pytest.raises(ModelFileError) as caught:
        fetch_file(entry, store)

    message = caught.value.message
    assert message.startswith(f"Couldn't download tiny.onnx from {entry.url}: ")
    assert (error.strerror or str(error)) in message
    assert "Couldn't write" not in message
    assert caught.value.hint is not None
    assert "network" in caught.value.hint
    assert "image-roll models fetch" in caught.value.hint
    assert ENV_MODELS_DIR not in caught.value.hint
    assert list(store.iterdir()) == []


def test_a_write_that_fails_part_way_is_still_a_write_failure(
    server: Served, store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = pinned("tiny.onnx", TINY, server.add("tiny.onnx", TINY))
    real_fdopen = os.fdopen

    class Full:
        def __init__(self, handle: Any) -> None:
            self.handle = handle

        def __enter__(self) -> Full:
            return self

        def __exit__(self, *exc: object) -> None:
            self.handle.close()

        def write(self, data: bytes) -> int:
            raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "fdopen", lambda fd, mode: Full(real_fdopen(fd, mode)))

    with pytest.raises(ModelFileError) as caught:
        fetch_file(entry, store)

    assert caught.value.message.startswith(f"Couldn't write tiny.onnx in {store}: ")
    assert "No space left on device" in caught.value.message
    assert list(store.iterdir()) == []


def test_a_fetch_removes_the_temporary_files_a_killed_fetch_left_and_nothing_else(
    server: Served, store: Path
) -> None:
    entry = pinned("tiny.onnx", TINY, server.add("tiny.onnx", TINY))
    fetch_file(entry, store)
    # What mkstemp names a download of tiny.onnx: the prefix, then 8 of [a-z0-9_].
    stale = [".tiny.onnx.k3j_x9a2", ".tiny.onnx.00000000"]
    kept = [
        ".tiny.onnx.keep",  # not mkstemp's shape
        ".tiny.onnx.k3j-x9a2",  # mkstemp never uses a hyphen
        ".tiny.onnx.k3j_x9a2.bak",
        "tiny.onnx.k3j_x9a2",  # no leading dot
        ".other.onnx.k3j_x9a2",  # another file's
        ".tinyXonnx.k3j_x9a2",  # the dot in the name is a dot, not any character
    ]
    for name in stale + kept:
        (store / name).write_bytes(b"part")

    assert fetch_file(entry, store) is False  # present, so nothing is downloaded

    assert sorted(path.name for path in store.iterdir()) == sorted([entry.name, *kept])


# --- the commands ----------------------------------------------------------------------------


@pytest.fixture
def env(tmp_path: Path, store: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(tmp_path / "photos"))
    monkeypatch.setenv(ENV_MODELS_DIR, str(store))
    return store


def test_models_check_exits_1_when_a_file_is_missing(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert image_roll.cli.main(["models", "check"]) == 1

    captured = capsys.readouterr()
    lines = captured.out.splitlines()
    assert lines == [f"missing  {env / entry.name}" for entry in MODEL_FILES]
    assert f"{len(MODEL_FILES)} of {len(MODEL_FILES)} model files" in captured.err
    assert "image-roll models fetch" in captured.err


def test_models_check_exits_1_on_a_file_of_the_wrong_size(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env.mkdir()
    first = MODEL_FILES[0]
    (env / first.name).write_bytes(b"too short")

    assert image_roll.cli.main(["models", "check"]) == 1

    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"wrong    {env / first.name}: 9 bytes, expected {first.size}"


def test_models_check_exits_0_when_every_file_is_present(
    env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    entries = (pinned("a.onnx", TINY), pinned("b.onnx", TINY * 2))
    monkeypatch.setattr(models, "MODEL_FILES", entries)
    env.mkdir()
    (env / "a.onnx").write_bytes(TINY)
    (env / "b.onnx").write_bytes(TINY * 2)

    assert image_roll.cli.main(["models", "check"]) == 0

    captured = capsys.readouterr()
    assert captured.out.splitlines() == [f"present  {env / 'a.onnx'}", f"present  {env / 'b.onnx'}"]
    assert captured.err == ""


def test_models_fetch_prints_one_line_per_file(
    env: Path,
    server: Served,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    present = pinned("a.onnx", TINY, server.add("a.onnx", TINY))
    missing = pinned("b.onnx", TINY * 2, server.add("b.onnx", TINY * 2))
    monkeypatch.setattr(models, "MODEL_FILES", (present, missing))
    env.mkdir()
    (env / "a.onnx").write_bytes(TINY)

    assert image_roll.cli.main(["models", "fetch"]) == 0

    assert capsys.readouterr().out.splitlines() == [
        f"present  {env / 'a.onnx'}",
        f"fetched  {env / 'b.onnx'}",
    ]
    assert server.requests == ["/b.onnx"]


def test_models_fetch_force_fetches_every_file(
    env: Path,
    server: Served,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    entry = pinned("a.onnx", TINY, server.add("a.onnx", TINY))
    monkeypatch.setattr(models, "MODEL_FILES", (entry,))
    env.mkdir()
    (env / "a.onnx").write_bytes(TINY)

    assert image_roll.cli.main(["models", "fetch", "--force"]) == 0

    assert capsys.readouterr().out.splitlines() == [f"fetched  {env / 'a.onnx'}"]


def test_models_fetch_that_fails_exits_1_with_the_error(
    env: Path,
    server: Served,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    entry = replace(pinned("a.onnx", TINY, server.add("a.onnx", TINY)), sha256="0" * 64)
    monkeypatch.setattr(models, "MODEL_FILES", (entry,))

    assert image_roll.cli.main(["models", "fetch"]) == 1

    err = capsys.readouterr().err
    assert err.startswith("error: ")
    assert "0" * 64 in err
    assert not (env / "a.onnx").exists()


def test_models_needs_an_action(env: Path) -> None:
    with pytest.raises(SystemExit) as caught:
        image_roll.cli.main(["models"])
    assert caught.value.code == 2


# --- opening a session -----------------------------------------------------------------------


def test_opening_a_missing_model_names_it_and_says_to_fetch(store: Path) -> None:
    entry = pinned("tiny.onnx", TINY)

    with pytest.raises(ModelFileError) as caught:
        open_session(entry, store, threads=1)

    assert "tiny.onnx" in caught.value.message
    assert "missing" in caught.value.message
    assert caught.value.hint is not None
    assert "image-roll models fetch" in caught.value.hint


def test_opening_a_model_of_the_wrong_size_is_refused(store: Path) -> None:
    store.mkdir()
    entry = pinned("tiny.onnx", TINY)
    (store / entry.name).write_bytes(TINY[:-1])

    with pytest.raises(ModelFileError) as caught:
        open_session(entry, store, threads=1)

    assert "tiny.onnx" in caught.value.message
    assert f"{len(TINY) - 1} bytes" in caught.value.message
    assert caught.value.hint is not None
    assert "image-roll models fetch" in caught.value.hint


#: Bytes of TINY's size that ONNX Runtime cannot parse: what a damaged copy looks like.
_DAMAGED = {
    "zeros": bytes(len(TINY)),
    "garbage": b"\xff" * len(TINY),
    "truncated": TINY[: len(TINY) // 2] + bytes(len(TINY) - len(TINY) // 2),
}


@pytest.mark.parametrize("damage", sorted(_DAMAGED))
def test_a_model_of_the_right_size_that_does_not_parse_is_damaged_with_the_fetch_hint(
    store: Path, damage: str
) -> None:
    store.mkdir()
    corrupt = _DAMAGED[damage]  # the pinned size, but no model
    entry = pinned("tiny.onnx", corrupt)
    (store / entry.name).write_bytes(corrupt)

    with pytest.raises(ModelFileError) as caught:
        open_session(entry, store, threads=1)

    assert "tiny.onnx" in caught.value.message
    assert "damaged" in caught.value.message
    assert "Protobuf parsing failed" in caught.value.message
    assert caught.value.hint is not None
    assert "image-roll models fetch --force" in caught.value.hint
    assert caught.value.__cause__ is not None  # ONNX Runtime's own error stays attached


def _ort_error(kind: str, message: str) -> Exception:
    """One of ONNX Runtime's own exception types, as its loader raises them."""
    from onnxruntime.capi import onnxruntime_pybind11_state as state

    error: Exception = getattr(state, kind)(message)
    return error


@pytest.mark.parametrize(
    ("kind", "message"),
    [
        ("InvalidProtobuf", "Load model from m.onnx failed:Protobuf parsing failed."),
        ("InvalidGraph", "Load model from m.onnx failed:This is an invalid model."),
        ("InvalidArgument", "Load model from m.onnx failed:Invalid model. Node input 'h4'"),
    ],
)
def test_each_load_error_that_means_damage_says_damaged(
    store: Path, monkeypatch: pytest.MonkeyPatch, kind: str, message: str
) -> None:
    store.mkdir()
    entry = pinned("tiny.onnx", TINY)
    (store / entry.name).write_bytes(TINY)
    raised = _ort_error(kind, message)
    _refuse_to_load(monkeypatch, raised)

    with pytest.raises(ModelFileError) as caught:
        open_session(entry, store, threads=1)

    assert "damaged" in caught.value.message
    assert caught.value.hint is not None
    assert "image-roll models fetch --force" in caught.value.hint
    assert caught.value.__cause__ is raised


def test_a_name_that_is_not_utf8_is_damage_too(
    store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A byte flipped in a node's name: the runtime's Python layer fails to decode it.
    store.mkdir()
    entry = pinned("tiny.onnx", TINY)
    (store / entry.name).write_bytes(TINY)
    _refuse_to_load(monkeypatch, UnicodeDecodeError("utf-8", b"\xb7", 0, 1, "invalid start byte"))

    with pytest.raises(ModelFileError, match="damaged"):
        open_session(entry, store, threads=1)


def _refuse_to_load(monkeypatch: pytest.MonkeyPatch, error: BaseException) -> None:
    import onnxruntime

    def refuse(*args: object, **kwargs: object) -> None:
        raise error

    monkeypatch.setattr(onnxruntime, "InferenceSession", refuse)


def _assert_not_damaged(error: ModelFileError, said: str) -> None:
    assert "tiny.onnx" in error.message
    assert "damaged" not in error.message
    assert said in error.message  # ONNX Runtime's message, quoted
    assert error.hint is not None
    assert "--force" not in error.hint
    assert "memory" in error.hint
    assert "ADR-0026" in error.hint
    assert error.__cause__ is not None


def test_a_model_of_an_opset_the_runtime_lacks_is_not_called_damaged(store: Path) -> None:
    store.mkdir()
    future = identity_model(opset=99)  # a sound file this runtime cannot run
    entry = pinned("tiny.onnx", future)
    (store / entry.name).write_bytes(future)

    with pytest.raises(ModelFileError) as caught:
        open_session(entry, store, threads=1)

    _assert_not_damaged(caught.value, "opset")
    assert "image-roll models fetch" not in caught.value.hint  # type: ignore[operator]


@pytest.mark.parametrize(
    ("raised", "said"),
    [
        (MemoryError(), "MemoryError"),
        (
            "RuntimeException",
            "Exception during initialization: Failed to allocate memory for requested buffer",
        ),
        ("InvalidArgument", "Unknown session option"),
    ],
)
def test_any_other_load_error_quotes_the_runtime_and_gives_a_neutral_hint(
    store: Path, monkeypatch: pytest.MonkeyPatch, raised: object, said: str
) -> None:
    store.mkdir()
    entry = pinned("tiny.onnx", TINY)
    (store / entry.name).write_bytes(TINY)
    error = raised if isinstance(raised, BaseException) else _ort_error(str(raised), said)
    _refuse_to_load(monkeypatch, error)

    with pytest.raises(ModelFileError) as caught:
        open_session(entry, store, threads=1)

    _assert_not_damaged(caught.value, said)
    assert str(store) in caught.value.message
    assert caught.value.__cause__ is error


def test_a_session_needs_at_least_one_thread(store: Path) -> None:
    with pytest.raises(ValueError, match="at least one thread"):
        open_session(pinned("tiny.onnx", TINY), store, threads=0)


def test_a_session_runs_on_the_cpu_with_the_threads_asked_for_and_telemetry_off(
    store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.mkdir()
    entry = pinned("tiny.onnx", TINY)
    (store / entry.name).write_bytes(TINY)
    monkeypatch.setenv("ORT_DISABLE_TELEMETRY", "0")

    session = open_session(entry, store, threads=2)

    assert os.environ["ORT_DISABLE_TELEMETRY"] == "1"
    result = session.run(None, {"x": np.asarray([2.5], dtype=np.float32)})
    assert result[0].tolist() == [2.5]
    assert [put.name for put in session.get_inputs()] == ["x"]
    assert [put.name for put in session.get_outputs()] == ["y"]
    raw: Any = session
    assert raw.get_providers() == ["CPUExecutionProvider"]
    options = raw.get_session_options()
    assert options.intra_op_num_threads == 2
    assert options.inter_op_num_threads == 1
    assert options.execution_mode.name == "ORT_SEQUENTIAL"
    assert options.get_session_config_entry("session.intra_op.allow_spinning") == "0"
    assert options.get_session_config_entry("session.inter_op.allow_spinning") == "0"


#: Run in a fresh interpreter: notes whether telemetry is off when ONNX Runtime first loads.
_IMPORT_ORDER = """
import builtins, os, sys
from pathlib import Path
os.environ.pop("ORT_DISABLE_TELEMETRY", None)
import image_roll.analysis.models as models
assert "onnxruntime" not in sys.modules, "importing the store loaded ONNX Runtime"
seen = []
real_import = builtins.__import__
def spy(name, *args, **kwargs):
    if name == "onnxruntime" and "onnxruntime" not in sys.modules:
        seen.append(os.environ.get("ORT_DISABLE_TELEMETRY"))
    return real_import(name, *args, **kwargs)
builtins.__import__ = spy
entry = models.ModelFile(sys.argv[2], "http://unused.invalid/", "0" * 64, int(sys.argv[3]), "")
models.open_session(entry, Path(sys.argv[1]), threads=1)
print(seen)
"""


def test_telemetry_is_off_before_onnx_runtime_first_loads(store: Path) -> None:
    store.mkdir()
    (store / "tiny.onnx").write_bytes(TINY)
    env = {key: value for key, value in os.environ.items() if key != "ORT_DISABLE_TELEMETRY"}

    result = subprocess.run(
        [sys.executable, "-c", _IMPORT_ORDER, str(store), "tiny.onnx", str(len(TINY))],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "['1']"
