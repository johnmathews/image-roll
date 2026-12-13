"""The upload path unit sees a promote: systemd's watch, reproduced with real inotify (#43).

``image-roll-upload.path`` holds ``PathExistsGlob=<root>/20_outbox/*/READY``.
systemd (``path_spec_watch`` in ``src/core/path.c``) adds an inotify watch on
each prefix of that path that exists. ``20_outbox/*`` does not exist as a
literal name, so the deepest watch is on ``20_outbox/`` itself, with
``IN_MOVE_SELF | IN_DELETE_SELF | IN_CREATE | IN_MOVED_TO`` (see
:data:`SYSTEMD_PREFIX_MASK` for the versions). It checks
the glob when the unit starts, when the service it starts goes inactive
(``path_trigger_notify``, then ``path_enter_waiting``), and on any event on that
watch (``path_dispatch_io``, then ``path_enter_waiting``). A ``READY`` made inside
a roll folder triggers none of these, so while promote runs only events matter.

:class:`PathUnit` models that: :meth:`PathUnit.events_then_glob` reads every
queued event and, when there was one, checks the glob, as systemd does once it
handles the event. systemd handles the rename's event within milliseconds,
before promote has made its stage changes and written ``READY`` (seen on the
guest), so the tests check right after the rename as well as after promote returns.

Linux only: inotify is a Linux interface, and CI runs on Linux.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import struct
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.promote import promote as promote_module
from image_roll.promote.promote import (
    FAILED_MARKER,
    READY_MARKER,
    PromoteStatus,
    promote_roll,
)
from tests.promote.rolls import ROLL, BuiltRoll

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="inotify is Linux only")

# From <sys/inotify.h>.
IN_MOVED_TO = 0x00000080
IN_CREATE = 0x00000100
IN_DELETE_SELF = 0x00000400
IN_MOVE_SELF = 0x00000800
IN_ISDIR = 0x40000000  # set on an event whose subject is a folder
IN_NONBLOCK = os.O_NONBLOCK
IN_CLOEXEC = os.O_CLOEXEC

#: The mask systemd's path unit puts on the deepest existing prefix of its path: the part
#: v252 and v257 share. ``path_spec_watch`` in v252 adds ``IN_ATTRIB`` to these four; v257
#: (the guest's version) drops it, so a change to the outbox folder's times starts nothing
#: there. A nudge has to raise ``IN_CREATE`` or ``IN_MOVED_TO``.
SYSTEMD_PREFIX_MASK = IN_MOVE_SELF | IN_DELETE_SELF | IN_CREATE | IN_MOVED_TO

#: ``struct inotify_event`` without its name: wd, mask, cookie, len.
_EVENT = struct.Struct("iIII")


class PathUnit:
    """systemd's watch on ``<outbox>/*/READY``, on one inotify descriptor."""

    def __init__(self, outbox: Path) -> None:
        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        libc.inotify_init1.argtypes = [ctypes.c_int]
        libc.inotify_init1.restype = ctypes.c_int
        libc.inotify_add_watch.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
        libc.inotify_add_watch.restype = ctypes.c_int
        self.outbox = outbox
        self.descriptor: int = libc.inotify_init1(IN_NONBLOCK | IN_CLOEXEC)
        if self.descriptor < 0:
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error))
        watch: int = libc.inotify_add_watch(
            self.descriptor, os.fsencode(outbox), SYSTEMD_PREFIX_MASK
        )
        if watch < 0:
            error = ctypes.get_errno()
            os.close(self.descriptor)
            raise OSError(error, os.strerror(error))
        #: For each batch of events read: the events' masks and whether the glob matched.
        self.checks: list[tuple[list[int], bool]] = []

    def close(self) -> None:
        os.close(self.descriptor)

    def _read_events(self) -> list[int]:
        masks: list[int] = []
        while True:
            try:
                data = os.read(self.descriptor, 64 * 1024)
            except BlockingIOError:
                return masks
            offset = 0
            while offset < len(data):
                _, mask, _, length = _EVENT.unpack_from(data, offset)
                masks.append(mask & ~IN_ISDIR)
                offset += _EVENT.size + length

    def events_then_glob(self) -> bool:
        """Read the queued events. With any, check the glob as systemd would: True if it matched."""
        masks = self._read_events()
        if not masks:
            return False
        matched = any(self.outbox.glob(f"*/{READY_MARKER}"))
        self.checks.append((masks, matched))
        return matched

    def started_the_upload(self) -> bool:
        """Whether any check after an event found the glob matching."""
        return any(matched for _, matched in self.checks)


@pytest.fixture
def unit(settings: Settings) -> Iterator[PathUnit]:
    watching = PathUnit(settings.outbox)
    yield watching
    watching.close()


def check_right_after_the_rename(monkeypatch: pytest.MonkeyPatch, unit: PathUnit) -> None:
    """Let the unit handle the rename's event at once, as systemd did on the guest."""
    real = promote_module._publish

    def publish_then_check(*args: Any, **kwargs: Any) -> None:
        real(*args, **kwargs)
        unit.events_then_glob()

    monkeypatch.setattr(promote_module, "_publish", publish_then_check)


def test_a_promote_starts_the_upload_path_unit(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    unit: PathUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    check_right_after_the_rename(monkeypatch, unit)

    result = promote_roll(catalogue, settings, ROLL)
    unit.events_then_glob()

    assert result.status is PromoteStatus.PROMOTED
    [after_rename, after_ready] = unit.checks
    assert after_rename == ([IN_MOVED_TO], False)  # READY is not written yet
    assert after_ready == ([IN_CREATE], True)  # the nudge's dot file, after READY
    assert unit.started_the_upload()


def test_without_the_nudge_a_promote_does_not_start_the_upload_path_unit(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    unit: PathUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Issue #43 as it was: READY inside a roll folder raises no event the unit watches."""
    check_right_after_the_rename(monkeypatch, unit)
    monkeypatch.setattr(promote_module, "_nudge_outbox", lambda outbox: None)

    promote_roll(catalogue, settings, ROLL)
    unit.events_then_glob()

    assert (settings.outbox / ROLL / READY_MARKER).is_file()
    assert unit.checks == [([IN_MOVED_TO], False)]
    assert not unit.started_the_upload()


def test_a_rerun_of_promote_starts_the_upload_path_unit_for_a_roll_that_holds_ready(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    unit: PathUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(promote_module, "_nudge_outbox", lambda outbox: None)  # READY unseen
        promote_roll(catalogue, settings, ROLL)
    unit.events_then_glob()  # the rename's event, handled before READY
    unit.checks.clear()

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.ALREADY_PROMOTED
    assert unit.events_then_glob()
    assert unit.checks == [([IN_CREATE], True)]


def test_the_first_fixs_change_of_the_outbox_folders_times_does_not_start_the_unit(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    unit: PathUnit,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The nudge of the first fix for #43, ``os.utime`` on the outbox, under v257's mask."""
    check_right_after_the_rename(monkeypatch, unit)
    monkeypatch.setattr(promote_module, "_nudge_outbox", lambda outbox: os.utime(outbox))

    promote_roll(catalogue, settings, ROLL)
    unit.events_then_glob()

    assert unit.checks == [([IN_MOVED_TO], False)]
    assert not unit.started_the_upload()


def test_ready_touched_by_hand_in_a_roll_folder_does_not_start_the_unit(
    settings: Settings, unit: PathUnit
) -> None:
    """Why the manual retry starts the service itself (runbook §7.2)."""
    folder = settings.outbox / ROLL
    folder.mkdir()
    (folder / FAILED_MARKER).write_text("Reason: the server was down.\n")
    unit.events_then_glob()
    unit.checks.clear()

    (folder / READY_MARKER).touch()
    os.utime(settings.outbox)  # touching the outbox folder does not help either

    assert not unit.events_then_glob()
    assert unit.checks == []

    promote_module._nudge_outbox(settings.outbox)

    assert unit.events_then_glob()
