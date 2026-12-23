"""Run darktable's command-line program on one RAW file.

darktable gets a folder of its own for everything it writes but the picture: its settings,
its cache, its home and its log. It keeps its library in memory, never uses a graphics card,
and is told to write no sidecar. Its log is no verdict: a good render can log "corrupt",
because darktable has a second RAW reader to fall back on. ``docs/render.md`` §4.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

from image_roll.config import ENV_DARKTABLE_CLI, Settings
from image_roll.render.errors import EngineError, FileNotRenderedError
from image_roll.render.recipe import ENGINE_VERSION, Recipe

#: A render took 22 s on the server. One that takes this long hangs.
TIME_LIMIT_SECONDS = 600.0
_VERSION_SECONDS = 60.0
#: How often a running render says that it is alive.
_TICK_SECONDS = 1.0
_VERSION = re.compile(r"^darktable(?:-cli)?\s+v?(\S+)", re.MULTILINE)
_INSTALL = (
    f"Install darktable {ENGINE_VERSION} as docs/runbook.md §3.2 says, and set "
    f"{ENV_DARKTABLE_CLI} to the full path of its darktable-cli."
)
#: How much of darktable's log a failure quotes.
_LOG_LINES = 3
_LOG_CHARACTERS = 400


@dataclass(frozen=True, slots=True)
class Engine:
    """darktable's command-line program, found and of the right version."""

    program: Path

    def develop(
        self,
        raw: Path,
        recipe: Recipe,
        output: Path,
        work: Path,
        *,
        alive: Callable[[], None] = lambda: None,
        keep_open: Sequence[int] = (),
        time_limit: float = TIME_LIMIT_SECONDS,
    ) -> None:
        """Develop ``raw`` into the TIFF ``output``, which must not exist yet.

        ``work`` is an empty folder for darktable alone. ``alive`` is called about once a
        second. The process inherits the descriptors in ``keep_open``. Returning says only
        that a file is there: :func:`image_roll.render.check.tiff_fault` says whether it is
        a picture. Raises :class:`FileNotRenderedError` when there is none, or when
        darktable was killed or ran out of time.
        """
        raw, output, work = raw.absolute(), output.absolute(), work.absolute()
        recipe_file = work / "recipe.xmp"
        recipe_file.write_bytes(recipe.xmp)
        folders = {name: work / name for name in ("config", "cache", "tmp", "home")}
        for folder in folders.values():
            folder.mkdir()
        command = [
            *(str(self.program), str(raw), str(recipe_file), str(output)),
            *recipe.options,
            *("--core", "--disable-opencl", "--library", ":memory:"),
            *("--configdir", str(folders["config"])),
            *("--cachedir", str(folders["cache"])),
            *("--tmpdir", str(folders["tmp"])),
            *(part for setting in recipe.settings for part in ("--conf", setting)),
        ]
        log = work / "darktable.log"
        code = self._run(command, work, folders["home"], log, alive, keep_open, time_limit)
        if code is None:
            raise FileNotRenderedError(
                f"darktable was stopped after {time_limit:g} seconds without an answer"
            )
        if code < 0:
            raise FileNotRenderedError(
                f"darktable was ended by signal {-code}"
                + (", most likely because it ran out of memory" if code == -9 else "")
            )
        if not output.is_file():
            raise FileNotRenderedError(
                f"darktable wrote no picture (exit code {code}){_last_words(log)}"
            )

    def _run(
        self,
        command: Sequence[str],
        work: Path,
        home: Path,
        log: Path,
        alive: Callable[[], None],
        keep_open: Sequence[int],
        time_limit: float,
    ) -> int | None:
        """The exit code, or ``None`` when the time ran out. Never leaves the process running."""
        with log.open("wb") as said:
            try:
                child = subprocess.Popen(
                    command,
                    cwd=work,
                    env=_environment(home),
                    stdin=subprocess.DEVNULL,
                    stdout=said,
                    stderr=subprocess.STDOUT,
                    pass_fds=tuple(keep_open),
                )
            except OSError as error:
                raise _does_not_start(self.program, error.strerror or str(error)) from error
            deadline = monotonic() + time_limit
            try:
                while (left := deadline - monotonic()) > 0:
                    try:
                        return child.wait(timeout=min(left, _TICK_SECONDS))
                    except subprocess.TimeoutExpired:
                        alive()
                return None
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()


def find_engine(settings: Settings) -> Engine:
    """The program the settings name. Raises :class:`EngineError` unless it is the right one."""
    found = shutil.which(str(Path(settings.darktable_cli).expanduser()))
    if found is None:
        raise EngineError(
            f"Couldn't render: darktable is not installed. There is no program "
            f"{settings.darktable_cli!r}. Nothing was rendered.",
            hint=_INSTALL,
        )
    program = Path(found).absolute()
    try:
        answer = subprocess.run(
            [str(program), "--version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=_VERSION_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise _does_not_start(program, "it did not answer when asked for its version") from error
    except OSError as error:
        raise _does_not_start(program, error.strerror or str(error)) from error
    version = _VERSION.search(answer.stdout)
    if version is None:
        said = " ".join((answer.stderr or answer.stdout).split())[:_LOG_CHARACTERS]
        raise _does_not_start(
            program, f"it did not say which version it is (exit code {answer.returncode}). {said}"
        )
    if version[1] != ENGINE_VERSION:
        raise EngineError(
            f"Couldn't render: {program} is darktable {version[1]}, and renders are made with "
            f"{ENGINE_VERSION} only, because another version gives other colours. Nothing was "
            "rendered.",
            hint=_INSTALL,
        )
    return Engine(program)


def _does_not_start(program: Path, why: str) -> EngineError:
    return EngineError(f"Couldn't render: {program} does not run: {why}", hint=_INSTALL)


def _environment(home: Path) -> dict[str, str]:
    """Nothing of the caller's but its search path: no display, no settings of its own."""
    return {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(home), "LC_ALL": "C.UTF-8"}


def _last_words(log: Path) -> str:
    """The end of darktable's log, to put behind a failure."""
    text = log.read_text(encoding="utf-8", errors="replace")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return f": {' / '.join(lines[-_LOG_LINES:])[-_LOG_CHARACTERS:]}" if lines else ""
