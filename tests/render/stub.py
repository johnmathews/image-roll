"""Stand-ins for darktable-cli and exiftool: small scripts that note how they were called.

The one for darktable:

It writes the picture it was given beforehand and never looks at the RAW, so any bytes will
do for one. ``how`` picks what goes wrong. The engine gets none of the caller's environment,
so everything the script needs is written into it.

The one for exiftool finds a tag where a file's bytes say ``<tag=value>``, so a test writes
any photo it likes. It knows the two calls the render stage makes: read the tags, and set them.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, sleep
from typing import Any

import numpy as np
import tifffile
from numpy.typing import NDArray

from image_roll.lut.colour import srgb_profile

_SCRIPT = """#!{python} -IS
import hashlib, json, os, signal, sys, time

here = {here!r}
if sys.argv[1:] == ["--version"]:
    with open(here + "/version-env", "w") as file:
        json.dump(dict(os.environ), file)
    print(open(here + "/version").read())
    sys.exit(0)
raw, xmp, output = sys.argv[1:4]
with open(raw, "rb") as file:
    content = file.read()
inherited = []
for descriptor in range(3, 256):
    try:
        inherited.append(os.fstat(descriptor).st_ino)
    except OSError:
        pass
sha256 = hashlib.sha256(content).hexdigest()
with open(here + "/raw-" + sha256, "wb") as file:
    file.write(content)
note = {{
    "argv": sys.argv[1:], "raw_sha256": sha256, "cwd": os.getcwd(), "env": dict(os.environ),
    "xmp": open(xmp).read(), "output_was_there": os.path.exists(output),
    "beside_raw": sorted(os.listdir(os.path.dirname(raw))), "open": inherited,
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
if how in ("held", "waits"):
    with open(output, "wb") as file:
        file.write(picture[:100])
    with open(here + "/pid", "w") as file:
        file.write(str(os.getpid()))
    os.rename(here + "/pid", here + "/held")
    if how == "held":
        signal.pause()
    while not os.path.exists(here + "/go"):
        time.sleep(0.01)
    os.unlink(here + "/go")
    os.unlink(here + "/held")
with open(output, "wb") as file:
    file.write(picture)
sys.exit(1 if how == "exit 1" else 0)
"""


def _until(true: Callable[[], bool], seconds: float = 60) -> None:
    deadline = monotonic() + seconds
    while not true():
        assert monotonic() < deadline, "the stand-in for darktable did not come that far"
        sleep(0.01)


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
    def raws(self) -> list[bytes]:
        """The bytes of every RAW the script was given, in order."""
        return [(self.folder / f"raw-{call['raw_sha256']}").read_bytes() for call in self.calls]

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

    def wait_until_held(self, command: subprocess.Popen[Any] | None = None) -> int:
        """Wait until the script hangs. Its process id. It fails at once when the ``command`` that
        is to start the script ends before that.

        Files, and no named pipes. Under load macOS leaves whoever waits to open one asleep when
        the other side opens and closes it at once: 24 times in 2,100. The script then hung on.
        """

        def held_or_ended() -> bool:
            ended = command is not None and command.poll() is not None
            return ended or self.held.exists()

        _until(held_or_ended)
        if command is not None and not self.held.exists():
            _, said = command.communicate()
            raise AssertionError(
                f"the command ended with {command.returncode} before the stand-in for darktable "
                f"hung: {said}"
            )
        return int(self.held.read_text())

    def let_go(self) -> None:
        """Let a script that ``waits`` make its picture. Returns once it goes on."""
        (self.folder / "go").touch()
        _until(lambda: not self.held.exists())

    def end(self) -> None:
        """Kill a script that hangs, if there is one."""
        if self.held.exists():
            with contextlib.suppress(ProcessLookupError):
                os.kill(int(self.held.read_text()), signal.SIGKILL)
            self.held.unlink()


_EXIFTOOL = """#!{python} -IS
import json, os, re, signal, sys, time

here = {here!r}
args = sys.argv[1:]
if args == ["-ver"]:
    print("13.55")
    sys.exit(0)
path = args[-1]
inherited = []
for descriptor in range(3, 256):
    try:
        inherited.append(os.fstat(descriptor).st_ino)
    except OSError:
        pass
with open(here + "/calls", "a") as calls:
    calls.write(json.dumps({{"argv": args, "env": dict(os.environ), "open": inherited}}) + "\\n")
how = open(here + "/how").read()
with open(path, "rb") as file:
    content = file.read()
if "-json" in args:
    found = {{"SourceFile": path}}
    if how == "cannot read":
        found["ExifTool:Error"] = "Unknown file type"
    for tag, value in re.findall(rb"<([\\w:]+)=([-\\w.]+)>", content):
        name = tag.decode()
        if "-" + name in args:
            try:
                found[name] = float(value)
            except ValueError:
                found[name] = value.decode()
    print(json.dumps([found]))
    sys.exit(0)
if how == "refuses":
    print("Error: Can't write this", file=sys.stderr)
    sys.exit(1)
if how == "killed":
    # As a kill in the middle of the write leaves it.
    open(path + "_exiftool_tmp", "wb").close()
    os.kill(os.getppid(), signal.SIGKILL)
    time.sleep(0.2)
    sys.exit(1)
if how != "changes nothing":
    for each in args:
        if each.endswith("=0"):
            tag = each[1:-2].encode()
            content = re.sub(rb"<" + tag + rb"=[^>]*>", b"<" + tag + b"=0>", content)
    with open(path + "_exiftool_tmp", "wb") as file:
        file.write(content)
    os.replace(path + "_exiftool_tmp", path)
"""


@dataclass(frozen=True, slots=True)
class StubExiftool:
    """The exiftool script and the files that steer it."""

    folder: Path

    @property
    def program(self) -> Path:
        return self.folder / "exiftool"

    @property
    def calls(self) -> list[dict[str, Any]]:
        """Every call but the question for the version, in order."""
        path = self.folder / "calls"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines()]

    @property
    def writes(self) -> list[list[str]]:
        """The arguments of each call that set a tag."""
        return [call["argv"] for call in self.calls if "-json" not in call["argv"]]

    def goes(self, how: str) -> None:
        (self.folder / "how").write_text(how)


def make_stub_exiftool(folder: Path) -> StubExiftool:
    folder.mkdir()
    stub = StubExiftool(folder)
    stub.program.write_text(_EXIFTOOL.format(python=sys.executable, here=str(folder)))
    stub.program.chmod(0o755)
    stub.goes("well")
    return stub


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
    stub.says_version("darktable 5.8.0\ncopyright")
    stub.goes("well")
    stub.makes(picture())
    return stub
