"""The RAW files the app asked for: one small file each, in a folder beside the catalogue.

``<sha256 of the RAW>.<roll>.request`` asks for one, and a systemd path unit starts
``image-roll render-queue`` when such a file appears. ``….failed`` in its place says why one
could not be prepared. A request goes when its RAW is ready, so an empty folder is an empty
queue, and there is no other record of it. ``docs/render.md`` §10 and ADR-0044.

A file is written under a name that starts with a dot, flushed, and renamed. Every change is
made under one lock, held for as long as the change takes. So a kill or a power cut at any
moment leaves a whole request or none. What a request is for is in its name, which is why one
with damaged content still counts.

``finished.wake`` starts the same command for another kind of work: the finished photos of closed
rolls (:mod:`image_roll.finished`). ``ahead.wake`` does so for the RAW files of kept photos, before
anyone opens them (:mod:`image_roll.render.ahead`). Which they are is in the catalogue, so each file
says only that there are some to make now. ``….ahead`` notes a photo that was started ahead of time
and is not ready.

The catalogue and the cache are not read here: whoever asks and whoever works off the queue
checks that the shot is there and under review.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from time import time

from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.heavy_work import open_lock
from image_roll.render.errors import Why

REQUEST = ".request"
FAILED = ".failed"
#: The note of a photo that was started ahead of time and is not ready.
STARTED_AHEAD = ".ahead"
#: The file that says that finished photos can be made. The path unit looks for it too.
WAKE = "finished.wake"
#: The file that says the same of the kept photos to prepare ahead of time.
WAKE_AHEAD = "ahead.wake"
#: Both, and what every such file ends in for the path unit.
_WAKES = (WAKE, WAKE_AHEAD)
_WAKE = ".wake"
#: What is put behind the name of a ``*.wake`` that this command does not know.
SET_ASIDE = ".set-aside"
#: The file that says that the kept photos wait for room or for a program, and for which.
PAUSED = "ahead.paused"
_ENTRY = re.compile(r"(?P<sha256>[0-9a-f]{64})\.(?P<roll>.+)(?P<kind>\.request|\.failed|\.ahead)")

#: How often a request is started. A run that is killed starts it again, and a photo that takes
#: the whole command down with it must not do so for ever.
STARTS_AT_MOST = 3
#: After so many seconds without anybody at work, a request is told as one that nobody starts.
#: systemd starts the command within seconds, and 30 seconds after one that failed.
NOBODY_AT_WORK_SECONDS = 120.0


@dataclass(frozen=True, slots=True)
class Request:
    """One RAW file somebody asked for."""

    sha256: str
    roll: str
    #: The higher, the later it was asked for.
    asked: int = 0
    #: How often a run has started on it.
    starts: int = 0

    @property
    def name(self) -> str:
        return f"{self.sha256}.{self.roll}"


class Standing(StrEnum):
    """How a RAW file stands in the queue."""

    WAITING = "waiting"
    PREPARING = "preparing"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class Entry:
    """What the queue says about one RAW file."""

    standing: Standing
    #: Only for one that failed.
    why: Why | None = None


class Queue:
    """The queue of one dataset. Any process may open it, and any thread."""

    def __init__(self, settings: Settings) -> None:
        self.folder: Path = settings.render_queue

    # --- for the app -----------------------------------------------------------------------

    def ask(self, roll: str, sha256: str) -> None:
        """Ask for a RAW file, before every other one. One that is asked for already moves up."""
        try:
            self.folder.mkdir(exist_ok=True)
            with self._locked():
                requests = self._requests()
                mine = next((each for each in requests if each.name == f"{sha256}.{roll}"), None)
                last = max((each.asked for each in requests), default=0)
                starts = 0 if mine is None else mine.starts
                request = Request(sha256, roll, last + 1, starts)
                self._write(request.name + REQUEST, {"asked": request.asked, "starts": starts})
                (self.folder / (request.name + FAILED)).unlink(missing_ok=True)
        except OSError as error:
            raise ImageRollError(
                "Couldn't ask for the RAW file: the server could not write to its queue "
                f"{self.folder} ({error.strerror or error}). Nothing was changed.",
                hint=f"Check that the disk of {self.folder.parent} has room and that image-roll's "
                "user can write to it.",
            ) from error

    def look(self, roll: str, sha256: str) -> Entry | None:
        """How this RAW file stands, or ``None`` when nobody has asked for it."""
        name = f"{sha256}.{roll}"
        try:
            if not self.folder.is_dir():
                return None
            with self._locked():
                try:
                    changed = (self.folder / (name + REQUEST)).stat().st_mtime
                except FileNotFoundError:
                    return self._failure(name)
                return self._waiting(name, changed)
        except OSError as error:
            raise ImageRollError(
                f"Couldn't see how the RAW file stands: the server could not read its queue "
                f"{self.folder} ({error.strerror or error}).",
                hint="Check that image-roll's user can read that folder.",
            ) from error

    def _waiting(self, name: str, changed: float) -> Entry:
        with contextlib.suppress(FileNotFoundError), self._worker_file.open("rb") as worker:
            try:
                fcntl.flock(worker, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                on = worker.read().decode(errors="replace")
                return Entry(Standing.PREPARING if on == name else Standing.WAITING)
            changed = max(changed, os.fstat(worker.fileno()).st_mtime)
        if time() - changed > NOBODY_AT_WORK_SECONDS:
            return Entry(Standing.FAILED, Why.NOT_STARTED)
        return Entry(Standing.WAITING)

    def _failure(self, name: str) -> Entry | None:
        try:
            content = self._read(self.folder / (name + FAILED))
        except FileNotFoundError:
            return None
        return Entry(Standing.FAILED, _why_in(content))

    def wake(self, which: str = WAKE) -> None:
        """Have the command started for the finished photos, or with :data:`WAKE_AHEAD` for the
        kept ones. Twice is as good as once, and the file keeps the time of the first."""
        try:
            self.folder.mkdir(exist_ok=True)
            with self._locked():
                since = self._woken_since(which)
                self._write(which, {"since": time() if since is None else since})
        except OSError as error:
            photos = "finished photos to be made" if which == WAKE else "kept photos to be prepared"
            raise ImageRollError(
                f"Couldn't ask for the {photos}: the server could not write to its "
                f"queue {self.folder} ({error.strerror or error}).",
                hint=f"Check that the disk of {self.folder.parent} has room and that image-roll's "
                "user can write to it.",
            ) from error

    def nobody_comes(self, which: str = WAKE) -> bool:
        """Whether the command was to be started for the finished photos, or with
        :data:`WAKE_AHEAD` for the kept ones, and nobody was at work for so long that something is
        wrong with its service."""
        try:
            with self._worker_file.open("rb") as worker:
                try:
                    fcntl.flock(worker, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    return False
                worked = os.fstat(worker.fileno()).st_mtime
        except OSError:  # Nobody has worked it off yet, most often.
            worked = 0.0
        since = self._woken_since(which)
        return since is not None and time() - max(since, worked) > NOBODY_AT_WORK_SECONDS

    def _woken_since(self, which: str = WAKE) -> float | None:
        try:
            since = self._read(self.folder / which).get("since")
            if isinstance(since, (int, float)):
                return since
            # A hand made it. It has the time of its file.
            return (self.folder / which).stat().st_mtime
        except OSError:
            return None

    def working_on(self) -> str | None:
        """What the run that works off the queue is on now, or ``None`` when there is no run."""
        try:
            with self._worker_file.open("rb") as worker:
                try:
                    fcntl.flock(worker, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    return worker.read().decode(errors="replace")
        except OSError:  # Nobody has worked it off yet, most often.
            pass
        return None

    # --- for the command that works it off -------------------------------------------------

    @contextmanager
    def at_work(self) -> Iterator[None]:
        """Be the one that works off the queue. Waits while another run is."""
        self.folder.mkdir(exist_ok=True)
        descriptor = open_lock(self._worker_file, "work off the queue")
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            self._says_it_is_on("")
            yield
        finally:
            os.close(descriptor)

    def is_woken(self, which: str = WAKE) -> bool:
        # A link that leads nowhere starts the service too.
        return os.path.lexists(self.folder / which)

    def rest(self, which: str = WAKE) -> None:
        """Take the wake away. With it there, systemd would start the command again at once."""
        (self.folder / which).unlink(missing_ok=True)

    def set_aside_strange_wakes(self) -> list[tuple[Path, Path]]:
        """Rename each ``*.wake`` that is no file of :meth:`wake`: of another release, or a hand's.
        With it there, systemd would start the command again at once, for ever. From where to
        where. Raises ``OSError`` when one can't be renamed."""
        moved: list[tuple[Path, Path]] = []
        for path in sorted(self.folder.glob(f"*{_WAKE}")):
            if path.name in _WAKES and (path.is_symlink() or not path.is_dir()):
                continue
            target, number = path.with_name(path.name + SET_ASIDE), 1
            while os.path.lexists(target):
                number += 1
                target = path.with_name(f"{path.name}{SET_ASIDE}-{number}")
            path.rename(target)
            moved.append((path, target))
        return moved

    def says_it_is_on(self, name: str) -> None:
        """Tell what the run is on, for :meth:`working_on`. Empty for nothing."""
        self._says_it_is_on(name)

    def is_empty(self) -> bool:
        with self._locked():
            return not self._requests()

    def someone_waits_for_another(self, name: str) -> bool:
        """Whether a RAW file is asked for that is not the one with this name."""
        with self._locked():
            return any(request.name != name for request in self._requests())

    def is_asked_for(self, name: str) -> bool:
        """Whether somebody waits for the RAW file with this name."""
        return (self.folder / (name + REQUEST)).exists()

    def strangers(self) -> list[Path]:
        """What looks like a request to systemd and is none. A person put it there."""
        requests = {request.name + REQUEST for request in self._requests()}
        return [path for path in self.folder.glob(f"*{REQUEST}") if path.name not in requests]

    def take(self) -> Request | None:
        """Start on the RAW file asked for last. ``None`` when there is none.

        It stays in the queue until :meth:`done` or :meth:`fail`, so a run that is killed
        loses nothing.
        """
        with self._locked():
            for request in sorted(self._requests(), key=lambda each: each.asked, reverse=True):
                if request.starts >= STARTS_AT_MOST:
                    self._failed(request, Why.UNKNOWN)
                    continue
                with contextlib.suppress(OSError):  # A full disk. It is prepared all the same.
                    self._write(
                        request.name + REQUEST,
                        {"asked": request.asked, "starts": request.starts + 1},
                    )
                self._says_it_is_on(request.name)
                return request
        return None

    def done(self, request: Request) -> None:
        """The RAW file is ready, or nobody needs it any more."""
        with self._locked():
            (self.folder / (request.name + REQUEST)).unlink(missing_ok=True)
            (self.folder / (request.name + FAILED)).unlink(missing_ok=True)
            (self.folder / (request.name + STARTED_AHEAD)).unlink(missing_ok=True)
            self._says_it_is_on("")

    # The notes of the photos that were started ahead of time. What is in one is the business of
    # :mod:`image_roll.render.ahead`.

    def notes(self) -> dict[str, dict[str, object]]:
        """Every note, by the name that a request for the photo would have."""
        found: dict[str, dict[str, object]] = {}
        for path in self.folder.glob(f"*{STARTED_AHEAD}"):
            with contextlib.suppress(OSError):  # One bad file does not stop the others.
                found[path.name.removesuffix(STARTED_AHEAD)] = self._read(path)
        return found

    def note(
        self, name: str, content: dict[str, object] | None, *, only_in_place: bool = False
    ) -> None:
        """Keep the note of a photo in place of the one before, or take it away.

        With ``only_in_place`` nothing is written when there is none any more: :meth:`forget`
        took it away with its roll, and nothing would take this one."""
        path = self.folder / (name + STARTED_AHEAD)
        with self._locked():
            if content is None:
                path.unlink(missing_ok=True)
            elif not only_in_place or path.exists():
                self._write(path.name, content)

    def pause(self, why: Why) -> bool:
        """Keep that nothing can be prepared ahead of time. Whether that is news."""
        with contextlib.suppress(OSError):
            if self._read(self.folder / PAUSED).get("why") == why.value:
                return False
        with contextlib.suppress(OSError):  # A full disk. It is told again then.
            self._write(PAUSED, {"why": why.value})
        return True

    def is_paused(self) -> bool:
        return (self.folder / PAUSED).exists()

    def why_paused(self) -> Why | None:
        """For which reason nothing could be prepared ahead of time, or ``None`` when that is not
        so. Raises when the queue can't be read."""
        try:
            return _why_in(self._read(self.folder / PAUSED))
        except FileNotFoundError:
            return None
        except OSError as error:
            raise ImageRollError(
                "Couldn't see how the kept photos stand: the server could not read its queue "
                f"{self.folder} ({error.strerror or error}).",
                hint="Check that image-roll's user can read that folder.",
            ) from error

    def resume(self) -> None:
        (self.folder / PAUSED).unlink(missing_ok=True)

    def fail(self, request: Request, why: Why) -> None:
        """Keep why the RAW file could not be prepared, until somebody asks again."""
        with self._locked():
            # A request that has gone was taken away with its roll. Nothing is left of it.
            if (self.folder / (request.name + REQUEST)).exists():
                self._failed(request, why)
            self._says_it_is_on("")

    def _failed(self, request: Request, why: Why) -> None:
        asked = self.folder / (request.name + REQUEST)
        try:
            self._write(request.name + FAILED, {"why": why.value})
        except OSError:
            # A full disk still renames. The reason is lost, and the request does not come back.
            asked.replace(self.folder / (request.name + FAILED))
        else:
            asked.unlink()

    # --- for the clean-up ------------------------------------------------------------------

    def forget(self, roll: str) -> list[tuple[Path, str]]:
        """Take away everything about a roll. What could not go is named, with the reason."""
        left: list[tuple[Path, str]] = []
        try:
            if not self.folder.is_dir():
                return left
            with self._locked():
                for path in sorted(self.folder.iterdir()):
                    entry = _ENTRY.fullmatch(path.name.removeprefix(".").removesuffix(".tmp"))
                    if entry is not None and entry["roll"] == roll:
                        try:
                            path.unlink()
                        except OSError as error:
                            left.append((path, error.strerror or str(error)))
        except OSError as error:
            left.append((self.folder, error.strerror or str(error)))
        except ImageRollError as error:
            left.append((self.folder, error.message))
        return left

    # --- files -----------------------------------------------------------------------------

    @property
    def _worker_file(self) -> Path:
        """Locked by the run that works off the queue. It holds the name of what it is on."""
        return self.folder / ".worker"

    @contextmanager
    def _locked(self) -> Iterator[None]:
        descriptor = open_lock(self.folder / ".lock", "use the queue of RAW files")
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            yield
        finally:
            os.close(descriptor)

    def _requests(self) -> list[Request]:
        found: list[Request] = []
        for path in self.folder.glob(f"*{REQUEST}"):
            entry = _ENTRY.fullmatch(path.name)
            if entry is not None and path.is_file():
                content: dict[str, object] = {}
                with contextlib.suppress(OSError):  # One bad file does not stop the others.
                    content = self._read(path)
                asked, starts = (_whole(content.get(key)) for key in ("asked", "starts"))
                found.append(Request(entry["sha256"], entry["roll"], asked, starts))
        return found

    def _says_it_is_on(self, name: str) -> None:
        with contextlib.suppress(OSError):  # A full disk. The app then says that it waits.
            self._worker_file.write_text(name, encoding="utf-8")

    def _read(self, path: Path) -> dict[str, object]:
        """A file's content, or nothing when a power cut or a hand damaged it."""
        try:
            content = json.loads(path.read_bytes())
        except ValueError:
            return {}
        return content if isinstance(content, dict) else {}

    def _write(self, name: str, content: dict[str, object]) -> None:
        temporary = self.folder / f".{name}.tmp"
        try:
            with temporary.open("w", encoding="utf-8") as file:
                json.dump(content, file)
                file.flush()
                os.fsync(file.fileno())
            temporary.replace(self.folder / name)
        except BaseException:
            with contextlib.suppress(OSError):
                temporary.unlink()
            raise
        folder = os.open(self.folder, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)


def _why_in(content: dict[str, object]) -> Why:
    found = content.get("why")
    return Why(found) if isinstance(found, str) and found in Why else Why.UNKNOWN


def _whole(value: object) -> int:
    return value if isinstance(value, int) and value >= 0 else 0
