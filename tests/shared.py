"""What several pytest workers need and is slow to make: the first one makes it for all."""

from __future__ import annotations

import fcntl
import os
import pickle
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest


def folder_of_the_run(factory: pytest.TempPathFactory) -> Path:
    """The folder that all workers of this run have in common. pytest removes it like the others."""
    own = factory.getbasetemp()
    return own.parent if "PYTEST_XDIST_WORKER" in os.environ else own


def made_once[Made](folder: Path, make: Callable[[Path], Made]) -> Made:
    """What ``make`` returned for ``folder``, called by whoever comes first. The others wait for it
    and get a copy, so it has to go through ``pickle``. The files in the folder are for all: read
    them, never change them.

    After a ``make`` that failed, or was killed, the next one starts from an empty folder.
    """
    folder.mkdir(exist_ok=True)
    files, made = folder / "files", folder / "made"
    with (folder / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not made.exists():
            shutil.rmtree(files, ignore_errors=True)
            files.mkdir()
            content = pickle.dumps(make(files))
            part = folder / "part"
            part.write_bytes(content)
            part.replace(made)
        found: Made = pickle.loads(made.read_bytes())
        return found
