"""Run one half of the finished photos and kill the process outright at one step of it.

``python -m tests.finished.killed <what> <before|after> <module> <name>``: ``what`` is ``make`` or
``send``, ``ahead`` for the kept photos on a disk of any size (``image_roll.render.ahead``), or
``approve`` for the roll of the tests, and the process ends by SIGKILL before or after
the first call of ``name``. No ``finally`` runs then, as with a power cut. The settings come from
the environment.
"""

from __future__ import annotations

import importlib
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any

from image_roll.config import (
    ENV_CATALOGUE_DB,
    ENV_DARKTABLE_CLI,
    ENV_EXIFTOOL,
    ENV_IMMICH_API_KEY,
    ENV_IMMICH_SERVER,
    ENV_PHOTOS_ROOT,
    ENV_QUIET_HOURS,
    Settings,
)

REPOSITORY = Path(__file__).parents[2]


def kill_at(settings: Settings, what: str, step: str) -> None:
    """Run that half in a process of its own until ``step``: ``before module:name``."""
    when, _, at = step.partition(" ")
    module, _, name = at.partition(":")
    given = {
        ENV_PHOTOS_ROOT: str(settings.photos_root),
        ENV_CATALOGUE_DB: str(settings.catalogue_db),
        ENV_DARKTABLE_CLI: settings.darktable_cli,
        ENV_EXIFTOOL: settings.exiftool,
        ENV_IMMICH_SERVER: settings.immich_server or "",
        ENV_IMMICH_API_KEY: settings.immich_api_key or "",
        ENV_QUIET_HOURS: "none",
    }
    ended = subprocess.run(
        [sys.executable, "-m", "tests.finished.killed", what, when, module, name],
        cwd=REPOSITORY,
        env={**os.environ, **given},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert ended.returncode == -signal.SIGKILL, f"{step}: not reached.\n{ended.stderr}"


def main(what: str, when: str, module: str, name: str) -> None:
    owner: Any = importlib.import_module(module)
    *inside, last = name.split(".")
    for part in inside:
        owner = getattr(owner, part)
    real = getattr(owner, last)

    def killed(*args: Any, **kwargs: Any) -> None:
        if when == "after":
            real(*args, **kwargs)
        os.kill(os.getpid(), signal.SIGKILL)

    setattr(owner, last, killed)
    settings = Settings.from_env()
    if what in ("make", "ahead"):
        from image_roll.render import ahead
        from image_roll.render.worker import work_off

        if what == "ahead":
            ahead.ROOM_FOR_A_CARD = ahead.ROOM_BESIDE_THE_CATALOGUE = 0

        work_off(settings, print)
    elif what == "approve":
        from image_roll.catalogue.store import Catalogue
        from image_roll.promote.promote import promote_roll
        from tests.finished.rolls import ROLL

        with Catalogue.open(settings.catalogue_db) as catalogue:
            promote_roll(catalogue, settings, ROLL)
    else:
        from image_roll.finished.send import send_due

        send_due(settings, print)


if __name__ == "__main__":
    main(*sys.argv[1:])
