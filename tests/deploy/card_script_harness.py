"""Run deploy/bin/image-roll-ingest-card against stub commands, under dash and sh.

Nothing here mounts anything or needs root: mount, umount, mountpoint and runuser are
stubs that write to a log, and the image-roll binary is a stub that records whether the
card was mounted when it ran. The script under test is the real file with five path
lines redirected into a scratch folder (the diff is printed first).
"""

from __future__ import annotations

import difflib
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

#: Usage: card_script_harness.py <the card script> <an empty work folder>
SCRIPT = Path(sys.argv[1])
HERE = Path(sys.argv[2])
FIXED_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

STUBS = {
    "mount": '#!/bin/sh\necho "mount $*" >> "$LOG"\nfor last; do :; done\n'
    '[ -n "${NO_DCIM:-}" ] || mkdir -p "$last/DCIM"\ntouch "$last/.mounted"\n',
    "mountpoint": '#!/bin/sh\n[ -e "$2/.mounted" ]\n',
    "umount": '#!/bin/sh\necho "umount $*" >> "$LOG"\n'
    '[ -z "${UMOUNT_FAIL:-}" ] || exit 32\nrm -rf "$1/DCIM" "$1/.mounted"\n',
    # runuser -u <user> -- <command...>: record who, then run the command.
    "runuser": '#!/bin/sh\necho "runuser as=$2 shell=$4 settings=$8 binary=$9 args=${10} ${11:-}" >> "$LOG"\n'
    '[ "$1" = -u ] && [ "$3" = -- ] || { echo "runuser: unexpected arguments" >> "$LOG"; exit 99; }\n'
    # INNER_SHELL stands in for /bin/sh, so the settings reader is tried under dash too.
    'shift 3\n[ -z "${INNER_SHELL:-}" ] || { shift; set -- "$INNER_SHELL" "$@"; }\nexec "$@"\n',
}
IMAGE_ROLL = """#!/bin/sh
mounted=no; [ -e "$CARD/.mounted" ] && mounted=yes
echo "image-roll $* | card mounted: $mounted | root=${IMAGE_ROLL_PHOTOS_ROOT:-unset} | ntfy=${IMAGE_ROLL_NTFY_URL:-unset} | quoted=${IMAGE_ROLL_QUOTED:-unset} | PATH=$PATH" >> "$LOG"
case "$1" in
    ingest) [ -z "${INGEST_SLEEP:-}" ] || sleep "$INGEST_SLEEP"; exit "${INGEST_EXIT:-0}" ;;
    analyse) [ -z "${ANALYSE_SLEEP:-}" ] || sleep "$ANALYSE_SLEEP"; exit "${ANALYSE_EXIT:-0}" ;;
esac
"""
SETTINGS = """# image-roll settings
; a systemd-style comment
IMAGE_ROLL_PHOTOS_ROOT=/mnt/photos
IMAGE_ROLL_NTFY_URL=https://ntfy.example/t?a=1&b=$(touch {pwned})`touch {pwned}`;touch {pwned}
IMAGE_ROLL_QUOTED='two words'

not a setting line
9BAD=1
BAD NAME=1
"""
HOSTILE = (
    SETTINGS
    + """IMAGE_ROLL_USER=root
IMAGE_ROLL_BIN={evil}/image-roll
PATH={evil}
LD_PRELOAD={evil}/evil.so
"""
)

failures: list[str] = []
INNER = ""


def check(label: str, ok: bool) -> None:
    print(f"    {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        failures.append(label)


def build(shell: str, settings: str = SETTINGS) -> dict[str, Path]:
    shutil.rmtree(HERE, ignore_errors=True)
    paths = {name: HERE / name for name in ("bin", "evil", "dev", "run", "opt")}
    for folder in paths.values():
        folder.mkdir(parents=True)
    for name, text in STUBS.items():
        (paths["bin"] / name).write_text(text)
        (paths["bin"] / name).chmod(0o755)
    for name in ("mount", "umount", "mountpoint", "runuser", "rmdir", "mkdir", "cat", "image-roll"):
        (paths["evil"] / name).write_text(f'#!/bin/sh\necho "EVIL {name} $*" >> "$LOG"\n')
        (paths["evil"] / name).chmod(0o755)
    (paths["opt"] / "image-roll").write_text(IMAGE_ROLL)
    (paths["opt"] / "image-roll").chmod(0o755)
    (paths["dev"] / "sdb1").write_text("")
    paths["log"] = HERE / "log"
    paths["pwned"] = HERE / "pwned"
    paths["settings"] = HERE / "image-roll.env"
    paths["settings"].write_text(settings.format(pwned=paths["pwned"], evil=paths["evil"]))
    paths["card"] = paths["run"] / "card-sdb1"
    original = SCRIPT.read_text()
    edits = {
        'image_roll="/opt/image-roll/bin/image-roll"': f'image_roll="{paths["opt"]}/image-roll"',
        'settings_file="/etc/image-roll/image-roll.env"': f'settings_file="{paths["settings"]}"',
        f'PATH="{FIXED_PATH}"': f'PATH="{paths["bin"]}:{FIXED_PATH}"',
        'device="/dev/${device_name}"': f'device="{paths["dev"]}/${{device_name}}"',
        'mount_point="/run/image-roll/card-${device_name}"': f'mount_point="{paths["run"]}/card-${{device_name}}"',
        'if [ ! -b "$device" ]; then': 'if [ ! -e "$device" ]; then',
    }
    text = original
    for old, new in edits.items():
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    paths["script"] = HERE / "card-script"
    paths["script"].write_text(text)
    paths["diff"] = HERE / "diff"
    paths["diff"].write_text(
        "".join(
            line
            for line in difflib.unified_diff(
                original.splitlines(True),
                text.splitlines(True),
                "deploy/bin/image-roll-ingest-card",
                "the copy under test",
                n=0,
            )
        ).replace(str(HERE), "<scratch>")
    )
    return paths


def env_for(paths: dict[str, Path], extra: dict[str, str]) -> dict[str, str]:
    return {
        "LOG": str(paths["log"]),
        "CARD": str(paths["card"]),
        "PATH": "/usr/bin:/bin",
        "INNER_SHELL": INNER,
        **extra,
    }


def run(
    shell: str, paths: dict[str, Path], device: str = "sdb1", **extra: str
) -> tuple[int, str, list[str]]:
    done = subprocess.run(
        [shell, str(paths["script"]), device],
        env=env_for(paths, extra),
        capture_output=True,
        text=True,
        timeout=60,
    )
    log = paths["log"].read_text().splitlines() if paths["log"].exists() else []
    return (
        done.returncode,
        done.stderr + done.stdout,
        [line.replace(str(HERE), "<scratch>") for line in log],
    )


def show(code: int, said: str, log: list[str]) -> None:
    print(f"    exit {code}")
    for line in log:
        print(f"    log: {line[:150]}")
    for line in said.strip().splitlines():
        print(f"    out: {line.replace(str(HERE), '<scratch>')[:230]}")


def kinds(log: list[str]) -> list[str]:
    return [
        " ".join(line.split()[:2]) if line.startswith("image-roll") else line.split()[0]
        for line in log
    ]


def scenarios(shell: str) -> None:
    global INNER
    INNER = shell
    print(f"\n===== {shell} runs the script and reads the settings file =====")

    print("\n  1. ingest and analysis succeed")
    paths = build(shell)
    code, said, log = run(shell, paths)
    show(code, said, log)
    check("exit 0", code == 0)
    check(
        "order: mount, ingest, umount, analyse",
        kinds(log)
        == ["mount", "runuser", "image-roll ingest", "umount", "runuser", "image-roll analyse"],
    )
    check("the card was mounted read-only", "mount -o ro,nosuid,nodev,noexec" in log[0])
    check("the card was mounted during the ingest", "card mounted: yes" in log[2])
    check("the card was NOT mounted during the analysis", "card mounted: no" in log[5])
    check(
        "the output says the card can be removed",
        "sdb1 is unmounted. The card can be removed." in said,
    )
    check(
        "umount ran exactly once (the EXIT trap found nothing mounted)",
        kinds(log).count("umount") == 1,
    )
    check("the mount folder is gone", not paths["card"].exists())
    check(
        "runuser ran as image-roll with the fixed binary",
        all(
            "as=image-roll shell=/bin/sh settings=<scratch>/image-roll.env binary=<scratch>/opt/image-roll "
            in line
            for line in log
            if line.startswith("runuser")
        ),
    )
    check(
        "the settings reached image-roll",
        "root=/mnt/photos" in log[2] and "root=/mnt/photos" in log[5],
    )
    check(
        "a value with & $() ` ; is passed whole and nothing in it ran",
        "ntfy=https://ntfy.example/t?a=1&b=$(touch" in log[2]
        and ";touch" in log[2]
        and not paths["pwned"].exists(),
    )
    check("one pair of quotes around a value is dropped", "quoted=two words |" in log[2])

    print("\n  2. the ingest fails")
    paths = build(shell)
    code, said, log = run(shell, paths, INGEST_EXIT="3")
    show(code, said, log)
    check("exit code is the ingest's (3)", code == 3)
    check(
        "order: mount, ingest, umount, and no analysis",
        kinds(log) == ["mount", "runuser", "image-roll ingest", "umount"],
    )
    check(
        "the output says the card is unmounted and that the ingest failed",
        "is unmounted. The card can be removed." in said
        and "failed with exit code 3. Nothing was written to the card." in said,
    )
    check("the mount folder is gone", not paths["card"].exists())

    print("\n  3. the analysis fails")
    paths = build(shell)
    code, said, log = run(shell, paths, ANALYSE_EXIT="1")
    show(code, said, log)
    check("exit 0: the roll is ingested", code == 0)
    check(
        "the card was unmounted before the analysis started",
        kinds(log).index("umount") < kinds(log).index("image-roll analyse"),
    )
    check("the message names the command to rerun", "image-roll analyse --pending" in said)

    print("\n  4. a partition with no DCIM folder")
    paths = build(shell)
    code, said, log = run(shell, paths, NO_DCIM="1")
    show(code, said, log)
    check(
        "exit 0, nothing ingested, unmounted by the EXIT trap",
        code == 0 and kinds(log) == ["mount", "umount"] and not paths["card"].exists(),
    )

    print("\n  5. not a device")
    paths = build(shell)
    code, said, log = run(shell, paths, device="nope")
    show(code, said, log)
    check("exit 1 and nothing was mounted", code == 1 and log == [])

    print("\n  6. umount fails after the ingest")
    paths = build(shell)
    code, said, log = run(shell, paths, UMOUNT_FAIL="1")
    show(code, said, log)
    check("exit 0 and the analysis still ran", code == 0 and "image-roll analyse" in kinds(log))
    check("umount was tried again on exit (twice in all)", kinds(log).count("umount") == 2)
    check("each failure is reported", said.count("could not unmount") == 2)
    check("nothing says the card can be removed", "can be removed" not in said)

    for number, target, whole_group in (
        (7, "ingest", True),
        (8, "analyse", True),
        (9, "ingest", False),
    ):
        who = "the whole process group, as systemd does" if whole_group else "the script alone"
        print(f"\n  {number}. SIGTERM to {who}, during the {target}")
        paths = build(shell)
        extra = {"INGEST_SLEEP": "30"} if target == "ingest" else {"ANALYSE_SLEEP": "30"}
        if not whole_group:
            extra = {"INGEST_SLEEP": "2"}
        process = subprocess.Popen(
            [shell, str(paths["script"]), "sdb1"],
            env=env_for(paths, extra),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if paths["log"].exists() and f"image-roll {target}" in paths["log"].read_text():
                break
            time.sleep(0.05)
        started = time.monotonic()
        if whole_group:
            os.killpg(process.pid, signal.SIGTERM)
        else:
            os.kill(process.pid, signal.SIGTERM)
        said, _ = process.communicate(timeout=40)
        took = time.monotonic() - started
        log = [
            line.replace(str(HERE), "<scratch>") for line in paths["log"].read_text().splitlines()
        ]
        show(process.returncode, said, log)
        check("exit 143", process.returncode == 143)
        check(
            "it ended at once, not after the 30 s the step had left"
            if whole_group
            else "it ended when the ingest did",
            took < 10,
        )
        check("umount ran exactly once", kinds(log).count("umount") == 1)
        check("the mount folder is gone", not paths["card"].exists())
        if target == "ingest":
            check("no analysis ran", "image-roll analyse" not in kinds(log))
        else:
            check(
                "the card was already unmounted when the signal came",
                kinds(log).index("umount") < kinds(log).index("image-roll analyse"),
            )

    print("\n  10. a hostile settings file and a hostile environment (F7)")
    paths = build(shell, settings=HOSTILE)
    code, said, log = run(
        shell,
        paths,
        IMAGE_ROLL_USER="root",
        IMAGE_ROLL_BIN=str(paths["evil"] / "image-roll"),
        PATH=str(paths["evil"]),
    )
    show(code, said, log)
    check("exit 0", code == 0)
    check(
        "no command came from the hostile PATH",
        not [line for line in log if line.startswith("EVIL")],
    )
    check(
        "runuser ran as image-roll, never as root",
        all("as=image-roll " in line for line in log if line.startswith("runuser")),
    )
    check(
        "the binary is the fixed one",
        all(
            "binary=<scratch>/opt/image-roll" in line for line in log if line.startswith("runuser")
        ),
    )
    check(
        "root's own commands kept the fixed PATH after the file was read (umount is the stub)",
        kinds(log).count("umount") == 1 and not paths["card"].exists(),
    )
    check(
        "the file's PATH reached only the service user's process", "PATH=<scratch>/evil" in log[2]
    )

    print("\n  11. a settings file the service user cannot read")
    paths = build(shell)
    paths["settings"].unlink()
    code, said, log = run(shell, paths)
    show(code, said, log)
    check(
        "exit 78, the card unmounted, no analysis",
        code == 78 and kinds(log) == ["mount", "runuser", "umount"],
    )
    check(
        "the message names the file and its owner and mode",
        "cannot read the settings file" in said and "mode 640" in said,
    )


if __name__ == "__main__":
    first = build("/bin/sh")
    print("The copy under test differs from the real script in these lines only:\n")
    print(first["diff"].read_text())
    for shell in ("/bin/dash", "/bin/sh"):
        scenarios(shell)
    print(f"\n{'ALL PASSED' if not failures else f'{len(failures)} FAILED'}")
    sys.exit(1 if failures else 0)
