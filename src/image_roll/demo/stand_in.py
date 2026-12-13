"""The demo's stand-in for immich-go. It contacts no server.

``image-roll demo-upload`` writes a two-line script named ``immich-go`` into a
temporary folder that runs this module (:func:`script`), beside a :data:`LEFT_OUT_FILE` that
lists the files to leave out. The real upload runs that script as it runs
immich-go (``image_roll.upload.immich_go``), so the upload, the archive and the
close are the real ones.

The log has the shape immich-go v0.32.0 writes with ``--log-type=JSON``: one
object per line with ``time``, ``level`` and ``msg``. A file left out is a
``WARN`` entry whose ``msg`` is one of immich-go's file events and whose
``file`` is ``<roll folder>:<path in the folder>``, with a ``reason``, as the
real run of 2026-12-13 logged ``NOTES.TXT`` (docs/promote-upload.md §7.1).
"""

from __future__ import annotations

import datetime
import json
import shlex
import sys
from collections.abc import Sequence
from pathlib import Path

#: The file beside the script that lists the files to leave out: a JSON list of
#: ``[path in the roll folder, event name, reason]``.
LEFT_OUT_FILE = "left_out.json"


def script(here: Path, python: str = sys.executable) -> str:
    """The text of the ``immich-go`` script: :func:`main` run by ``python``, reading ``here``.

    A shell script, so a folder whose path holds a space still works, which a
    ``#!`` line naming the interpreter would not.
    """
    return (
        "#!/bin/sh\n"
        f'exec {shlex.quote(python)} -m image_roll.demo.stand_in {shlex.quote(str(here))} "$@"\n'
    )


def _entry(level: str, msg: str, **fields: str) -> str:
    now = datetime.datetime.now().astimezone().isoformat()
    return json.dumps({"time": now, "level": level, "msg": msg, **fields})


def main(argv: Sequence[str], *, here: Path) -> int:
    """Write the log immich-go would write for the roll folder ``argv`` ends with, and exit 0.

    ``here`` is the folder that holds :data:`LEFT_OUT_FILE`. With no
    ``--log-file`` the stand-in writes nothing.
    """
    folder = Path(argv[-1])
    log_file = next((a.split("=", 1)[1] for a in argv if a.startswith("--log-file=")), None)
    if log_file is None:
        return 0
    listed = here / LEFT_OUT_FILE
    left_out: list[list[str]] = json.loads(listed.read_text()) if listed.exists() else []
    lines = [
        _entry("INFO", "immich-go version:0.32.0 (a stand-in that contacts no server)"),
        *(
            _entry("WARN", event, file=f"{folder.name}:{path}", reason=reason)
            for path, event, reason in left_out
        ),
        _entry("INFO", "Upload summary:"),
    ]
    log = Path(log_file)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a") as written:  # immich-go appends to an existing log
        written.write("".join(line + "\n" for line in lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[2:], here=Path(sys.argv[1])))
