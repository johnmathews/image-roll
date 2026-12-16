"""A stand-in for the ``immich-go`` binary. It never contacts a server.

The ``fake`` fixture copies this file to a temporary folder as an executable
named ``immich-go``, beside a ``config.json`` that says how to behave. Each run:

1. appends a record to ``calls.jsonl``: its arguments, its ``IMMICH_GO_*``
   environment, the marker files in the roll folder and the files it would scan,
2. exits 97 when ``READY`` still exists and this is not a dry run, because the
   systemd path unit would start a second upload,
3. writes a log to the ``--log-file`` path in the shape immich-go v0.32.0 writes
   with ``--log-type=JSON``: one object per line with ``time``, ``level`` and ``msg``.
   A file immich-go does not accept is a ``WARN`` entry whose ``msg`` is the event's
   name (``internal/fileevent/fileevents.go``) and whose ``file`` is the file's name,
   with a ``reason`` when the test gives one. The marker file in the roll folder is
   logged as the real immich-go 0.32.0 logged ``UPLOADING`` against Immich 3.4.2 on
   2026-12-13: ``discovered unknown file``, ``<folder>:<name>``, ``useless file``.
   The log ends with summary lines, as the real one does,
4. unless this is a dry run, puts each file of the roll folder it uploads into the fake
   Immich's holdings (``tests/upload/fake_immich.py``), by its SHA-1. A marker file, and
   a file the test lists in ``not_uploaded``, is not uploaded. A file the test lists in
   ``trashed`` is held in Immich's trash,
5. prints progress lines to stdout, writes the configured text to stderr and
   exits with the configured code. A negative code kills the process with that signal.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any


def entry(level: str, msg: str, **fields: str) -> str:
    """One log line as Go's ``slog`` JSON handler writes it."""
    now = datetime.datetime.now().astimezone().isoformat()
    return json.dumps({"time": now, "level": level, "msg": msg, **fields})


def log_lines(
    kind: str,
    key: str,
    folder: str,
    markers: list[str],
    log_error: str,
    file_events: list[list[str]],
) -> list[str]:
    """The log's lines. Each file event is a level, a message, a file and maybe a reason."""
    lines: list[str] = []
    if kind in ("clean", "error", "severe"):
        lines += [
            entry("INFO", "immich-go version:0.32.0"),
            entry("INFO", "", **{"Configuration file": "none (using defaults)"}),
            entry("INFO", "Command: immich-go upload from-folder"),
            entry("INFO", "Flags:"),
            # immich-go masks the key but logs its last four characters.
            entry("INFO", "", **{"--api-key": "*" * (len(key) - 4) + key[-4:]}),
        ]
        # A marker file has no extension immich-go knows, so it is logged and skipped.
        lines += [
            entry("WARN", "discovered unknown file", file=f"{folder}:{name}", reason="useless file")
            for name in markers
        ]
        for level, msg, file, *reason in file_events:
            lines.append(entry(level, msg, file=file, **({"reason": reason[0]} if reason else {})))
        lines.append(entry("INFO", "uploaded", file="DCIM/100TEST/IMG_0001.JPG"))
        lines += [
            entry("INFO", "Upload summary:"),
            entry("INFO", "  Uploaded:            7  (1.2 MB)"),
            entry("INFO", "  Discarded:           0  (0 B)"),
        ]
    if kind == "error":
        lines.append(entry("ERROR", "Can't create stack", error=log_error.replace("{key}", key)))
    if kind == "severe":
        lines.append(entry("ERROR+4", "panic recovered", error="severe"))
    if kind == "text":
        lines.append("2026-12-12 10:00:00 INF immich-go version:0.32.0")
        lines.append("2026-12-12 10:00:01 ERR Can't create stack error=boom")
    if kind == "truncated":
        lines.append(entry("INFO", "immich-go version:0.32.0"))
        lines.append('{"time":"2026-12-12T10:00:00+01:00","level":"INF')
    return lines


def upload(here: Path, folder: Path, markers: list[str], behaviour: dict[str, Any]) -> None:
    """Put the roll folder's files into the fake Immich's holdings, as an upload would."""
    path = here / "immich_holdings.json"
    held = json.loads(path.read_text()) if path.exists() else {}
    not_uploaded = set(behaviour.get("not_uploaded") or [])
    trashed = set(behaviour.get("trashed") or [])
    for file in sorted(folder.rglob("*")):
        name = file.relative_to(folder).as_posix()
        if not file.is_file() or name in markers or name in not_uploaded:
            continue
        held[hashlib.sha1(file.read_bytes()).hexdigest()] = {"trashed": name in trashed}
    path.write_text(json.dumps(held))


def main() -> int:
    here = Path(__file__).resolve().parent
    config = json.loads((here / "config.json").read_text())
    argv = sys.argv[1:]
    folder = Path(argv[-1])
    behaviour = {**config["default"], **config["rolls"].get(folder.name, {})}
    key = os.environ.get("IMMICH_GO_UPLOAD_API_KEY", "")
    markers = sorted(p.name for p in folder.iterdir() if p.is_file() and p.name.isupper())

    with (here / "calls.jsonl").open("a") as calls:
        record = {
            "argv": argv,
            "env": {k: v for k, v in os.environ.items() if k.startswith("IMMICH_GO_")},
            "markers": markers,
            "files": sorted(
                p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()
            ),
            "stdin_is_a_terminal": sys.stdin.isatty(),
        }
        calls.write(json.dumps(record) + "\n")

    if "READY" in markers and "--dry-run" not in argv:
        sys.stderr.write("fake immich-go: READY still exists, a path unit would start again\n")
        return 97

    log_file = next((a.split("=", 1)[1] for a in argv if a.startswith("--log-file=")), None)
    if log_file is not None and behaviour["log"] != "missing":
        lines = log_lines(
            behaviour["log"],
            key,
            folder.name,
            markers,
            behaviour["log_error"],
            behaviour.get("file_events", []),
        )
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        with Path(log_file).open("a") as log:  # immich-go appends to an existing log
            log.write("".join(line + "\n" for line in lines))

    if "--dry-run" not in argv:
        upload(here, folder, markers, behaviour)

    sys.stdout.write("\rImmich read 100%, Assets found: 8, Upload errors: 0, Uploaded 8 \n" * 50)
    sys.stdout.flush()
    sys.stderr.write(behaviour["stderr"].replace("{key}", key))
    sys.stderr.flush()
    exit_code = int(behaviour["exit_code"])
    if exit_code < 0:
        os.kill(os.getpid(), -exit_code)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
