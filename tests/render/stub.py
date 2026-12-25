"""A stand-in for darktable-cli: a small script that notes how it was called.

It writes the picture it was given beforehand and never looks at the RAW, so any bytes will
do for one. ``how`` picks what goes wrong. The engine gets none of the caller's environment,
so everything the script needs is written into it.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import tifffile
from numpy.typing import NDArray

from image_roll.lut.colour import srgb_profile

_SCRIPT = """#!{python} -IS
import hashlib, json, os, signal, sys

here = {here!r}
if sys.argv[1:] == ["--version"]:
    with open(here + "/version-env", "w") as file:
        json.dump(dict(os.environ), file)
    print(open(here + "/version").read())
    sys.exit(0)
raw, xmp, output = sys.argv[1:4]
with open(raw, "rb") as file:
    sha256 = hashlib.sha256(file.read()).hexdigest()
note = {{
    "argv": sys.argv[1:], "raw_sha256": sha256, "cwd": os.getcwd(), "env": dict(os.environ),
    "xmp": open(xmp).read(), "output_was_there": os.path.exists(output),
    "beside_raw": sorted(os.listdir(os.path.dirname(raw))),
}}
with open(here + "/calls", "a") as calls:
    calls.write(json.dumps(note) + "\\n")
# As darktable would, if it were let: a sidecar beside the RAW.
open(raw + ".xmp", "w").close()
how = open(here + "/how").read()
once = here + "/how-" + sha256
if os.path.exists(once):
    how = open(once).read()
print("[rawspeed] corrupt: rawspeed", file=sys.stderr)
own = here + "/picture-" + sha256 + ".tif"
picture = open(own if os.path.exists(own) else here + "/picture.tif", "rb").read()
if how == "nothing":
    print("no pixels came out", file=sys.stderr)
    sys.exit(0)
if how == "cut short":
    picture = picture[: len(picture) // 2]
if how == "killed":
    with open(output, "wb") as file:
        file.write(picture[:100])
    os.kill(os.getpid(), signal.SIGKILL)
if how == "held":
    with open(output, "wb") as file:
        file.write(picture[:100])
    with open(here + "/pid", "w") as file:
        file.write(str(os.getpid()))
    os.rename(here + "/pid", here + "/held")
    with open(here + "/pipe", "w") as pipe:
        pipe.write("held\\n")
    signal.pause()
with open(output, "wb") as file:
    file.write(picture)
sys.exit(1 if how == "exit 1" else 0)
"""


@dataclass(frozen=True, slots=True)
class StubEngine:
    """The script and the files that steer it."""

    folder: Path

    @property
    def program(self) -> Path:
        return self.folder / "darktable-cli"

    @property
    def calls(self) -> list[dict[str, Any]]:
        """Every photo the script was asked to render, in order."""
        path = self.folder / "calls"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines()]

    @property
    def version_environment(self) -> dict[str, str]:
        """What the script was given when it was asked for its version."""
        found: dict[str, str] = json.loads((self.folder / "version-env").read_text())
        return found

    @property
    def held(self) -> Path:
        """Holds the script's process id from the moment it hangs."""
        return self.folder / "held"

    def goes(self, how: str, sha256: str | None = None) -> None:
        """What happens from now on, for every photo or for the one with this checksum."""
        (self.folder / ("how" if sha256 is None else f"how-{sha256}")).write_text(how)

    def says_version(self, text: str) -> None:
        (self.folder / "version").write_text(text)

    def makes(self, pixels: NDArray[Any], *, of: str | None = None, **options: Any) -> None:
        """What it renders from now on, for every photo or for the one with this checksum."""
        name = "picture.tif" if of is None else f"picture-{of}.tif"
        write_tiff(self.folder / name, pixels, **options)

    def wait_until_held(self) -> int:
        """Block until the script hangs. Its process id."""
        with (self.folder / "pipe").open() as pipe:
            assert pipe.readline() == "held\n"
        return int(self.held.read_text())

    def end(self) -> None:
        """Kill a script that hangs, if there is one."""
        if self.held.exists():
            with contextlib.suppress(ProcessLookupError):
                os.kill(int(self.held.read_text()), signal.SIGKILL)
            self.held.unlink()


def picture(height: int = 1000, width: int = 1500) -> NDArray[np.uint16]:
    """A smooth 16-bit picture, large enough to pass for a photo's render."""
    row = np.linspace(0, 60_000, width, dtype=np.uint16)
    return np.broadcast_to(row[None, :, None], (height, width, 3)).copy()


def write_tiff(path: Path, pixels: NDArray[Any], **options: Any) -> None:
    """A TIFF of the kind darktable writes."""
    given: dict[str, Any] = {
        "photometric": "rgb",
        "compression": "adobe_deflate",
        "predictor": True,
        "rowsperstrip": 100,
        "iccprofile": srgb_profile(),
        "metadata": None,
    }
    tifffile.imwrite(path, pixels, **{**given, **options})


def make_stub(folder: Path) -> StubEngine:
    folder.mkdir()
    stub = StubEngine(folder)
    stub.program.write_text(_SCRIPT.format(python=sys.executable, here=str(folder)))
    stub.program.chmod(0o755)
    os.mkfifo(folder / "pipe")
    stub.says_version("darktable 5.8.0\ncopyright")
    stub.goes("well")
    stub.makes(picture())
    return stub
