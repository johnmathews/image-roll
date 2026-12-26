"""The preview cache's naming rule: where a derived file goes, and which ones a clean-up removes.

Analysis and the render stage write under ``10_cull/previews/<area>/<roll>/``. The area names
one kind of file and its version (``v1`` for previews, ``renders-v1`` for renders). A file made
from an original is named for that original's SHA-256, so the catalogue alone says which cached
files belong to it. :func:`cache_file` builds such a name, and the close, ``remove-roll`` and
the sweep remove files by the same rule, whatever area they are in and however deep.
``docs/analysis.md`` §2.3 states the rule.

Three things about a roll go whole with every clean-up of it, the close included: the reduced
pictures of its RAW files (:data:`REDUCED_RAWS`), the pictures made from them (:data:`EDITED`)
and what the app asked the render queue for.

The clean-up deletes files, so it goes in through folders it holds open, by name, and follows
no link: it cannot reach anything outside ``10_cull/previews`` (``CLAUDE.md`` §1 rule 1). It
never raises either. A cached file is no record of anything, so one that cannot be removed must
not stop the close or ``remove-roll``: it is left, and the answer names it (:class:`Left`).
"""

from __future__ import annotations

import os
import re
import stat
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

from image_roll.config import Settings
from image_roll.render.queue import Queue

_SHA256 = re.compile(r"[0-9a-f]{64}")
#: A name that starts with a checksum, alone or followed by something that cannot be more of
#: it. The leading dot is a temporary file's, which a killed writer leaves behind.
_NAMED_FOR = re.compile(r"\.?([0-9a-f]{64})(?![0-9A-Za-z])")
#: Why a link was left. The cache never makes one, so what it leads to is not known.
_LINK = "it is a link"
_OPEN_FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
#: The area of the reduced pictures the browser edits (``image_roll.render.reduced``).
REDUCED_RAWS = "reduced-raws-v1"
#: The area of the photos with their saved edit (``image_roll.web.picture``).
EDITED = "edited-v1"
#: What goes whole when a roll is closed.
_GONE_AT_THE_CLOSE = frozenset({REDUCED_RAWS, EDITED})
#: How many left entries :func:`what_was_left` names before it only counts the rest.
_NAMES_SHOWN = 5


@dataclass(frozen=True, slots=True)
class Left:
    """A file or folder of the cache the clean-up could not read or remove, or would not follow."""

    path: Path
    #: Why, in a few words.
    reason: str


@dataclass(frozen=True, slots=True)
class Dropped:
    """What a clean-up of the cache did."""

    #: How many files went.
    removed: int = 0
    #: What was skipped. The rest was still cleaned up.
    left: tuple[Left, ...] = ()

    def __add__(self, other: Dropped) -> Dropped:
        return Dropped(self.removed + other.removed, self.left + other.left)


def what_was_left(dropped: Dropped, roll_name: str) -> str | None:
    """What a person reads about the entries a clean-up left, or ``None`` when it left none."""
    if not dropped.left:
        return None
    named = ", ".join(f"{each.path} ({each.reason})" for each in dropped.left[:_NAMES_SHOWN])
    more = len(dropped.left) - _NAMES_SHOWN
    return (
        f"The clean-up of roll {roll_name}'s cached previews and renders skipped {named}"
        + (f" and {more} more" if more > 0 else "")
        + ". No original is affected. Nothing tries again: remove what is left of the roll "
        "there by hand."
    )


def cache_file(
    settings: Settings, area: str, roll_name: str, source_sha256: str, suffix: str
) -> Path:
    """Where the file derived from the original with this checksum lives.

    ``area`` names the kind of file and the version of how it is made, and ``suffix`` what
    tells the original's files in that area apart, extension included: ``preview.jpg``.
    Raises ``ValueError`` for a name that is not one, so the path is always inside the cache.
    """
    for name in (area, roll_name):
        _check_folder_name(name)
    _check_checksum(source_sha256)
    if not suffix or "/" in suffix or "\0" in suffix:
        raise ValueError(f"cache suffix {suffix!r} is not the end of a file name")
    return settings.previews / area / roll_name / f"{source_sha256}.{suffix}"


def inside(settings: Settings, path: Path) -> bool:
    """Whether ``path``, with every link followed, is a file's place under the previews folder."""
    root = settings.previews.resolve()
    resolved = path.resolve()
    return resolved != root and resolved.is_relative_to(root)


def through_a_link(settings: Settings, path: Path) -> bool:
    """Whether ``path``, a place under the previews folder, is a link or is reached through one,
    the previews folder included. The cache never makes a link."""
    parts = path.relative_to(settings.previews).parts
    steps = (settings.previews.joinpath(*parts[:count]) for count in range(len(parts) + 1))
    return any(step.is_symlink() for step in steps)


def drop_some(
    settings: Settings,
    area: str,
    roll_name: str,
    source_sha256: str,
    goes: Callable[[str], bool],
    *,
    empty_folder: bool = False,
) -> Dropped:
    """Remove those files of one original in one area whose name ``goes`` says yes to, and with
    ``empty_folder`` the roll's folder there when nothing is left in it.

    It goes in as the other clean-ups do: it follows no link, and what it can't remove never
    raises. ``ValueError`` is for a name that is none, as in :func:`cache_file`.
    """
    for each in (area, roll_name):
        _check_folder_name(each)
    _check_checksum(source_sha256)
    dropped, path = Dropped(), settings.previews / area / roll_name
    try:
        with _opened(str(settings.previews), None) as cache, _opened(area, cache) as parent:
            with _opened(roll_name, parent) as folder:
                for name in _names(folder):
                    named_for = _NAMED_FOR.match(name)
                    if named_for is not None and named_for[1] == source_sha256 and goes(name):
                        dropped += _drop_entry(path / name, folder, None)
            if empty_folder:
                with suppress(OSError):
                    os.rmdir(roll_name, dir_fd=parent)
    except FileNotFoundError:
        pass  # nothing was made yet
    except OSError as error:
        dropped += _left(path, _why(error))
    return dropped


def drop_files(settings: Settings, roll_name: str, source_sha256s: Collection[str]) -> Dropped:
    """Remove every cached file made from these originals of the roll. Never raises.

    Those are the files named for one of the checksums, and everything in a
    folder named for one, at any depth under the roll's folder of every area.
    A name is a checksum's when it starts with it and goes on with anything
    but a letter or a digit. Folders left empty go too. Links stay. With a key
    that is no checksum among them, nothing is removed.

    This is the close's clean-up. The roll's review is over, so the reduced
    pictures of all its RAW files go with the pictures made from them, and so do its requests
    in the render queue.
    """
    return _drop(settings, roll_name, frozenset(source_sha256s))


def drop_roll(settings: Settings, roll_name: str) -> Dropped:
    """Remove every cached file of the roll, whatever its name, and its folders. Links stay.

    Its requests in the render queue go too. Never raises.
    """
    return _drop(settings, roll_name, None)


def _drop(settings: Settings, roll_name: str, wanted: frozenset[str] | None) -> Dropped:
    """Remove the roll's files made from ``wanted``, or all of them when it is ``None``."""
    root = settings.previews
    try:
        _check_folder_name(roll_name)
        for sha256 in wanted or ():
            _check_checksum(sha256)
    except ValueError as error:
        return _left(root, str(error))
    # First, so that the queue starts on none of them while the files go.
    dropped = Dropped(left=tuple(Left(*each) for each in Queue(settings).forget(roll_name)))
    try:
        mode = os.lstat(root).st_mode
        if not stat.S_ISDIR(mode):
            return dropped + _left(root, _LINK if stat.S_ISLNK(mode) else "it is not a folder")
        with _opened(str(root), None) as cache:
            for area in _names(cache):
                mine = None if area in _GONE_AT_THE_CLOSE else wanted
                dropped += _drop_area(root / area, cache, roll_name, mine)
    except FileNotFoundError:
        pass  # no cache, so nothing to remove
    except OSError as error:
        dropped += _left(root, _why(error))
    return dropped


def _drop_area(path: Path, cache: int, roll_name: str, wanted: frozenset[str] | None) -> Dropped:
    """Clean up one area, ``path``, of the open cache folder."""
    try:
        mode = os.stat(path.name, dir_fd=cache, follow_symlinks=False).st_mode
        if stat.S_ISLNK(mode):
            return _left(path, _LINK)
        if not stat.S_ISDIR(mode):
            return Dropped()
        with _opened(path.name, cache) as area:
            mode = os.stat(roll_name, dir_fd=area, follow_symlinks=False).st_mode
            if stat.S_ISDIR(mode):
                return _drop_folder(path / roll_name, area, wanted)
            return _left(path / roll_name, _LINK if stat.S_ISLNK(mode) else "it is not a folder")
    except FileNotFoundError:
        return Dropped()  # the area holds nothing of the roll
    except OSError as error:
        return _left(path, _why(error))


def _drop_folder(path: Path, parent: int, wanted: frozenset[str] | None) -> Dropped:
    """Remove what is wanted of the folder ``path``, whose parent is open, then the folder
    itself when that left it empty."""
    dropped = Dropped()
    try:
        with _opened(path.name, parent) as folder:
            for name in _names(folder):
                dropped += _drop_entry(path / name, folder, wanted)
    except FileNotFoundError:
        return dropped  # another run got there first
    except OSError as error:
        return dropped + _left(path, _why(error))
    if dropped.removed or wanted is None:
        with suppress(OSError):
            os.rmdir(path.name, dir_fd=parent)  # only when nothing is left in it
    return dropped


def _drop_entry(path: Path, folder: int, wanted: frozenset[str] | None) -> Dropped:
    named_for = _NAMED_FOR.match(path.name)
    mine = wanted is None or (named_for is not None and named_for[1] in wanted)
    try:
        mode = os.stat(path.name, dir_fd=folder, follow_symlinks=False).st_mode
        if stat.S_ISDIR(mode):
            return _drop_folder(path, folder, None if mine else wanted)
        if stat.S_ISLNK(mode):
            return _left(path, _LINK)
        if not mine:
            return Dropped()
        if not stat.S_ISREG(mode):
            return _left(path, "it is not a regular file")
        os.unlink(path.name, dir_fd=folder)
    except FileNotFoundError:
        return Dropped()  # another run got there first
    except OSError as error:
        return _left(path, _why(error))
    return Dropped(removed=1)


def _left(path: Path, reason: str) -> Dropped:
    return Dropped(left=(Left(path, reason),))


def _why(error: OSError) -> str:
    return error.strerror or type(error).__name__


@contextmanager
def _opened(name: str, parent: int | None) -> Iterator[int]:
    """A folder held open, so what is done in it is done in this folder and no other.

    A link in its place is refused by the system (``O_NOFOLLOW``), with an ``OSError``.
    """
    descriptor = os.open(name, _OPEN_FOLDER, dir_fd=parent)
    try:
        yield descriptor
    finally:
        os.close(descriptor)


def _names(folder: int) -> list[str]:
    with os.scandir(folder) as entries:
        return sorted(entry.name for entry in entries)


def _check_folder_name(name: str) -> None:
    if name in ("", ".", "..") or "/" in name or "\0" in name:
        raise ValueError(f"{name!r} is not a folder name inside the preview cache")


def _check_checksum(sha256: str) -> None:
    if _SHA256.fullmatch(sha256) is None:
        raise ValueError(
            f"cache key {sha256!r} is not a sha256 checksum (64 lower-case hex digits)"
        )
