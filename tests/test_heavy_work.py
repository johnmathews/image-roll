"""A render and an analysis never run together, in either order. Two analyses still may."""

from __future__ import annotations

import errno
import fcntl
import os
import pwd
import stat
from pathlib import Path

import pytest

from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.heavy_work import BusyError, analysis_turn, render_turn


def test_a_render_waits_for_the_analysis_to_end(settings: Settings) -> None:
    with analysis_turn(settings), pytest.raises(BusyError) as caught, render_turn(settings):
        pass
    assert "an analysis is running" in caught.value.message
    assert "Wait for an analysis to end" in (caught.value.hint or "")
    with render_turn(settings):
        pass


def test_a_second_render_is_told_that_it_is_a_render_that_runs(settings: Settings) -> None:
    with render_turn(settings), pytest.raises(BusyError) as caught, render_turn(settings):
        pass
    assert "another render is running" in caught.value.message


def test_an_analysis_waits_for_the_render_to_end(settings: Settings) -> None:
    with render_turn(settings), pytest.raises(BusyError) as caught, analysis_turn(settings):
        pass
    assert "a render is running" in caught.value.message
    assert "pgrep -l darktable-cli" in (caught.value.hint or "")
    with analysis_turn(settings):
        pass


def test_a_refused_render_does_not_keep_the_next_one_out(settings: Settings) -> None:
    with analysis_turn(settings), pytest.raises(BusyError), render_turn(settings):
        pass
    with render_turn(settings):
        pass


def test_two_analyses_may_run_together(settings: Settings) -> None:
    with analysis_turn(settings), analysis_turn(settings):
        pass


def test_the_lock_is_beside_the_catalogue_and_stays(settings: Settings, tmp_path: Path) -> None:
    moved = Settings(
        photos_root=settings.photos_root, catalogue_db_override=tmp_path / "catalogue.db"
    )
    with render_turn(moved):
        pass
    assert (tmp_path / ".heavy-work.lock").is_file()


def test_a_lock_that_cannot_be_opened_says_which_file(settings: Settings) -> None:
    settings.heavy_work_lock.mkdir()
    for turn in (analysis_turn, render_turn):
        with pytest.raises(ImageRollError, match="heavy-work"), turn(settings):
            pass


def test_a_lock_file_that_can_only_be_read_still_locks(settings: Settings) -> None:
    """As root's file is to the service user, when a command was once run as root."""
    settings.heavy_work_lock.touch()
    settings.heavy_work_lock.chmod(0o444)
    with analysis_turn(settings), pytest.raises(BusyError), render_turn(settings):
        pass
    with render_turn(settings), pytest.raises(BusyError), analysis_turn(settings):
        pass


def test_a_lock_file_root_makes_belongs_to_the_folders_owner(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    given: list[tuple[int, int]] = []
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(os, "fchown", lambda descriptor, user, group: given.append((user, group)))
    before = os.umask(0o077)  # A strict root shell.
    try:
        for _ in range(2):  # Only the run that makes the file gives it away.
            with analysis_turn(settings):
                pass
    finally:
        os.umask(before)
    folder = settings.heavy_work_lock.parent.stat()
    assert given == [(folder.st_uid, folder.st_gid)]
    assert stat.S_IMODE(settings.heavy_work_lock.stat().st_mode) == 0o644


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
def test_a_lock_file_nobody_else_may_read_names_its_owner_and_the_fix(settings: Settings) -> None:
    path = settings.heavy_work_lock
    path.touch()
    path.chmod(0)
    user = pwd.getpwuid(os.getuid()).pw_name
    with pytest.raises(ImageRollError) as caught, analysis_turn(settings):
        pass
    assert f"belongs to {user} with mode 000" in caught.value.message
    assert f"sudo chown {user} {path} && sudo chmod 644 {path}" in (caught.value.hint or "")


def no_locks(descriptor: int, operation: int) -> None:
    raise OSError(errno.ENOLCK, os.strerror(errno.ENOLCK))


def test_a_disk_that_cannot_lock_is_an_error_a_person_can_read(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fcntl, "flock", no_locks)
    for turn in (analysis_turn, render_turn):
        with pytest.raises(ImageRollError, match="could not be locked") as caught, turn(settings):
            pass
        assert "IMAGE_ROLL_CATALOGUE_DB" in (caught.value.hint or "")
