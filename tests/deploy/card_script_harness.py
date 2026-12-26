"""Run deploy/bin/image-roll-ingest-card and image-roll-analyse against stubs, under dash and sh.

Nothing here mounts anything or needs root: mount, umount, mountpoint, runuser,
systemd-run and systemctl are stubs that write to a log, and the image-roll binary is a
stub that records whether the card was mounted when it ran. The systemd-run stub runs
the analysis in its own process group, as systemd runs it in its own unit, with the
settings file read the way systemd reads an EnvironmentFile; the systemctl stub's stop
ends that group. The scripts under test are the real files with their path lines
redirected into a scratch folder (the diffs are printed first). The unit's ExecStopPost
line, which systemd runs after every end of the script, is run from the real unit too.
"""

from __future__ import annotations

import difflib
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

#: Usage: card_script_harness.py <the card script> <an empty work folder>
#: The analysis helper is read from beside the card script.
SCRIPT = Path(sys.argv[1])
HELPER = SCRIPT.with_name("image-roll-analyse")
UNIT = SCRIPT.parents[1] / "systemd" / "image-roll-ingest@.service"
HERE = Path(sys.argv[2])
FIXED_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

STUBS = {
    "mount": '#!/bin/sh\necho "mount $*" >> "$LOG"\nfor last; do :; done\n'
    '[ -n "${NO_DCIM:-}" ] || mkdir -p "$last/DCIM"\ntouch "$last/.mounted"\n',
    "mountpoint": '#!/bin/sh\n[ -e "$2/.mounted" ]\n',
    # macOS has no flock. FLOCK_FAIL plays an upgrade that never ends.
    "flock": '#!/bin/sh\n[ -z "${FLOCK_FAIL:-}" ] || { echo "flock $*" >> "$LOG"; exit 1; }\n',
    # A folder that is gone gets the answer of util-linux 2.41.
    "umount": '#!/bin/sh\necho "umount $*" >> "$LOG"\n'
    '[ -e "$1" ] || { echo "umount: $1: no mount point specified." >&2; exit 32; }\n'
    '[ -z "${UMOUNT_FAIL:-}" ] || exit 32\nrm -rf "$1/DCIM" "$1/.mounted"\n',
    # runuser -u <user> -- <command...>: record who, then run the command.
    "runuser": '#!/bin/sh\necho "runuser as=$2 shell=$4 settings=$8 binary=$9 args=${10} ${11:-}" >> "$LOG"\n'
    '[ "$1" = -u ] && [ "$3" = -- ] || { echo "runuser: unexpected arguments" >> "$LOG"; exit 99; }\n'
    # INNER_SHELL stands in for /bin/sh, so the settings reader is tried under dash too.
    'shift 3\n[ -z "${INNER_SHELL:-}" ] || { shift; set -- "$INNER_SHELL" "$@"; }\nexec "$@"\n',
}
# systemd-run [options] -- <command...>: record the options, then run the command in a
# process group of its own with a fresh environment and the EnvironmentFile's variables.
SYSTEMD_RUN = """#!{python}
import os, sys

args = sys.argv[1:]
cut = args.index("--")
options, command = args[:cut], args[cut + 1 :]
log = os.environ["LOG"]
with open(log, "a") as out:
    out.write("systemd-run " + " ".join(options) + " | " + " ".join(command) + "\\n")
# A transient unit does not inherit the caller's environment. Only the stubs' controls pass.
env = {{"PATH": "/usr/bin:/bin"}}
env.update({{k: v for k, v in os.environ.items() if k in ("LOG", "CARD", "ANALYSE_SLEEP", "ANALYSE_EXIT")}})
for option in options:
    if option.startswith("--property=EnvironmentFile="):
        for line in open(option.split("=", 2)[2]):
            line = line.strip()
            if not line or line[0] in "#;":
                continue
            name, sep, value = line.partition("=")
            if not sep or not name.replace("_", "a").isalnum() or name[0].isdigit():
                continue
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\\"'":
                value = value[1:-1]
            env[name] = value
    if option.startswith("--unit="):
        with open(os.path.join(os.path.dirname(log), option[len("--unit="):] + ".pid"), "w") as pid:
            pid.write(str(os.getpid()))
os.setsid()
os.execve(command[0], command, env)
"""
# systemctl stop <unit>.service: end the stub unit's process group, as systemd ends its cgroup.
SYSTEMCTL = """#!{python}
import os, signal, sys

log = os.environ["LOG"]
with open(log, "a") as out:
    out.write("systemctl " + " ".join(sys.argv[1:]) + "\\n")
if sys.argv[1:2] == ["stop"]:
    unit = sys.argv[2].removesuffix(".service")
    try:
        with open(os.path.join(os.path.dirname(log), unit + ".pid")) as pid:
            os.killpg(int(pid.read()), signal.SIGTERM)
    except (OSError, ValueError):
        pass
"""
# A long step is one process that says when it runs. The stub becomes it (exec), so there is no
# child to start: on macOS a child forked while the group is signalled misses the signal, and a
# `sleep` started that way held the output open until it ended. It writes <log>.running only once
# nothing is left to start, so a signal sent after that reaches the step itself.
LONG_STEP = """#!{python}
import sys, time

seconds, running = sys.argv[1:]
open(running, "w").close()
time.sleep(float(seconds))
"""
IMAGE_ROLL = """#!/bin/sh
mounted=no; [ -e "$CARD/.mounted" ] && mounted=yes
echo "image-roll $* | card mounted: $mounted | root=${IMAGE_ROLL_PHOTOS_ROOT:-unset} | ntfy=${IMAGE_ROLL_NTFY_URL:-unset} | quoted=${IMAGE_ROLL_QUOTED:-unset} | PATH=$PATH" >> "$LOG"
case "$1" in
    ingest) [ -z "${INGEST_SLEEP:-}" ] || exec "${0%/*}/long-step" "$INGEST_SLEEP" "$LOG.running"; exit "${INGEST_EXIT:-0}" ;;
    analyse) [ -z "${ANALYSE_SLEEP:-}" ] || exec "${0%/*}/long-step" "$ANALYSE_SLEEP" "$LOG.running"; exit "${ANALYSE_EXIT:-0}" ;;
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
    for name, text in (("systemd-run", SYSTEMD_RUN), ("systemctl", SYSTEMCTL)):
        (paths["bin"] / name).write_text(text.format(python=sys.executable))
        (paths["bin"] / name).chmod(0o755)
    for name in (
        "mount",
        "umount",
        "mountpoint",
        "flock",
        "runuser",
        "rmdir",
        "mkdir",
        "cat",
        "image-roll",
        "systemd-run",
        "systemctl",
        "image-roll-analyse",
    ):
        (paths["evil"] / name).write_text(f'#!/bin/sh\necho "EVIL {name} $*" >> "$LOG"\n')
        (paths["evil"] / name).chmod(0o755)
    (paths["opt"] / "image-roll").write_text(IMAGE_ROLL)
    (paths["opt"] / "image-roll").chmod(0o755)
    (paths["opt"] / "long-step").write_text(LONG_STEP.format(python=sys.executable))
    (paths["opt"] / "long-step").chmod(0o755)
    (paths["dev"] / "sdb1").write_text("")
    paths["log"] = HERE / "log"
    paths["pwned"] = HERE / "pwned"
    paths["settings"] = HERE / "image-roll.env"
    paths["settings"].write_text(settings.format(pwned=paths["pwned"], evil=paths["evil"]))
    paths["card"] = paths["run"] / "card-sdb1"
    paths["helper"] = HERE / "image-roll-analyse"
    paths["script"] = HERE / "card-script"
    common = {
        'image_roll="/opt/image-roll/bin/image-roll"': f'image_roll="{paths["opt"]}/image-roll"',
        'settings_file="/etc/image-roll/image-roll.env"': f'settings_file="{paths["settings"]}"',
        f'PATH="{FIXED_PATH}"': f'PATH="{paths["bin"]}:{FIXED_PATH}"',
        'upgrade_lock="/run/image-roll/upgrade.lock"': f'upgrade_lock="{paths["run"]}/upgrade.lock"',
    }
    card_edits = {
        **common,
        'analyse="/usr/local/sbin/image-roll-analyse"': f'analyse="{paths["helper"]}"',
        'device="/dev/${device_name}"': f'device="{paths["dev"]}/${{device_name}}"',
        'mount_point="/run/image-roll/card-${device_name}"': f'mount_point="{paths["run"]}/card-${{device_name}}"',
        'if [ ! -b "$device" ]; then': 'if [ ! -e "$device" ]; then',
    }
    diffs = ""
    for source, target, edits in (
        (SCRIPT, paths["script"], card_edits),
        (HELPER, paths["helper"], common),
    ):
        original = source.read_text()
        text = original
        for old, new in edits.items():
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        target.write_text(text)
        target.chmod(0o755)
        diffs += "".join(
            difflib.unified_diff(
                original.splitlines(True),
                text.splitlines(True),
                f"deploy/bin/{source.name}",
                "the copy under test",
                n=0,
            )
        )
    paths["diff"] = HERE / "diff"
    paths["diff"].write_text(diffs.replace(str(HERE), "<scratch>"))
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
    shell: str,
    paths: dict[str, Path],
    device: str = "sdb1",
    *,
    script: str = "script",
    args: tuple[str, ...] = (),
    **extra: str,
) -> tuple[int, str, list[str]]:
    done = subprocess.run(
        [shell, str(paths[script]), *(args or (device,))],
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


def running(paths: dict[str, Path]) -> bool:
    """Wait until the long step itself runs. False when it has not started within 20 s.

    The log cannot say this: the systemd-run stub logs its command, "image-roll analyse", before
    it starts it, and a signal sent then ends the stub, or finds no unit to stop.
    """
    mark = paths["log"].with_name("log.running")
    deadline = time.monotonic() + 20
    while not mark.exists():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


def stop_post(paths: dict[str, Path], device: str = "sdb1", **extra: str) -> str:
    """Run the unit's ExecStopPost line, as systemd does however the script ended.

    Returns what it printed, which is what the journal gets.
    """
    # A backslash at the end of a line joins the next one to it.
    unit = UNIT.read_text().replace("\\\n", " ")
    [line] = [
        line.partition("=")[2] for line in unit.splitlines() if line.startswith("ExecStopPost=")
    ]
    prefix = line[: line.index("/")]
    # Without ":" systemd puts its own variables in place of $NAME, which this does not imitate.
    assert "$" not in line or ":" in prefix, line
    words = [
        word.replace("\\\\", "\\")
        .replace("%%", "\0")
        .replace("%I", device)
        .replace("\0", "%")
        .replace("/run/image-roll", str(paths["run"]))
        .replace("/usr/bin/umount", str(paths["bin"] / "umount"))
        for word in shlex.split(line.removeprefix(prefix))
    ]
    assert words[0] == "/bin/sh", line
    done = subprocess.run(
        [INNER, *words[1:]],
        env=env_for(paths, extra),
        capture_output=True,
        text=True,
        timeout=60,
    )
    return done.stderr + done.stdout


def umounts(paths: dict[str, Path]) -> int:
    lines = paths["log"].read_text().splitlines() if paths["log"].exists() else []
    return sum(line.startswith("umount ") for line in lines)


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


def blocked_run(line: str, binary: str = "<scratch>/opt/image-roll") -> bool:
    """A systemd-run line that starts the analysis as image-roll with the network block."""
    options = line.split(" | ")[0].split()
    return (
        "--uid=image-roll" in options
        and "--gid=image-roll" in options
        and "--property=IPAddressDeny=any" in options
        and "--property=InaccessiblePaths=-/run/systemd/resolve" in options
        and "--property=InaccessiblePaths=-/run/dbus/system_bus_socket" in options
        and "--property=EnvironmentFile=<scratch>/image-roll.env" in options
        and "--wait" in options
        and "--expand-environment=no" in options
        and any(option.startswith("--unit=image-roll-analyse-") for option in options)
        and line.split(" | ")[1].startswith(f"{binary} analyse")
    )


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
        == ["mount", "runuser", "image-roll ingest", "umount", "systemd-run", "image-roll analyse"],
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
    after = stop_post(paths)
    show(code, after, [])
    check("the unit's stop command says nothing and does not unmount again (#37)", not after)
    check("one umount in all, the unit's included", umounts(paths) == 1)
    check(
        "the analysis ran as image-roll in a unit with no network, the settings and the fixed binary",
        blocked_run(log[4]) and log[4].endswith("analyse --pending"),
    )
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
    check("the message names the command to rerun", "sudo image-roll-analyse --pending" in said)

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

    print("\n  5b. an upgrade that does not end")
    paths = build(shell)
    code, said, log = run(shell, paths, FLOCK_FAIL="1")
    show(code, said, log)
    check(
        "exit 75 after a wait, and nothing was mounted",
        code == 75 and log == ["flock --shared --timeout 900 9"],
    )
    check("the output says why", "an upgrade has been running for 15 minutes" in said)

    print("\n  6. umount fails after the ingest")
    paths = build(shell)
    code, said, log = run(shell, paths, UMOUNT_FAIL="1")
    show(code, said, log)
    check("exit 0 and the analysis still ran", code == 0 and "image-roll analyse" in kinds(log))
    check("umount was tried again on exit (twice in all)", kinds(log).count("umount") == 2)
    check("each failure is reported", said.count("could not unmount") == 2)
    check("nothing says the card can be removed", "can be removed" not in said)
    stop_post(paths)
    check(
        "the unit's stop command unmounts what the script could not",
        umounts(paths) == 3 and not (paths["card"] / ".mounted").exists(),
    )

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
        check("the step was running when the signal came", running(paths))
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
        after = stop_post(paths)
        show(process.returncode, after, [])
        check("the unit's stop command says nothing (#37)", not after)
        check("one umount in all, the unit's included", umounts(paths) == 1)
        if target == "ingest":
            check("no analysis ran", "image-roll analyse" not in kinds(log))
        else:
            check(
                "the card was already unmounted when the signal came",
                kinds(log).index("umount") < kinds(log).index("image-roll analyse"),
            )
            check(
                "the analysis's own unit was stopped",
                any(line.startswith("systemctl stop image-roll-analyse-") for line in log),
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
        "the analysis ran as image-roll with the block and the fixed binary",
        kinds(log).count("systemd-run") == 1
        and blocked_run(next(line for line in log if line.startswith("systemd-run"))),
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

    print("\n  12. the analysis helper, run by hand for one roll")
    paths = build(shell)
    code, said, log = run(shell, paths, script="helper", args=("2026-05-04_x100vi_01",))
    show(code, said, log)
    check("exit 0", code == 0)
    check(
        "one blocked unit ran image-roll analyse with the roll's name and the settings",
        kinds(log) == ["systemd-run", "image-roll analyse"]
        and blocked_run(log[0])
        and log[0].endswith("analyse 2026-05-04_x100vi_01")
        and "root=/mnt/photos" in log[1],
    )

    print("\n  13. the analysis helper passes on the analysis's exit code")
    paths = build(shell)
    code, said, log = run(shell, paths, script="helper", args=("--pending",), ANALYSE_EXIT="4")
    show(code, said, log)
    check("exit 4", code == 4)

    print("\n  14. SIGTERM to the analysis helper alone, during the analysis")
    paths = build(shell)
    process = subprocess.Popen(
        [shell, str(paths["helper"]), "--pending"],
        env=env_for(paths, {"ANALYSE_SLEEP": "30"}),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    check("the analysis was running when the signal came", running(paths))
    started = time.monotonic()
    os.kill(process.pid, signal.SIGTERM)
    said, _ = process.communicate(timeout=40)
    took = time.monotonic() - started
    log = [line.replace(str(HERE), "<scratch>") for line in paths["log"].read_text().splitlines()]
    show(process.returncode, said, log)
    check("exit 143", process.returncode == 143)
    check(
        "it stopped the unit it started",
        log[-1] == f"systemctl stop {log[0].split('--unit=')[1].split()[0]}.service",
    )
    check("the analysis ended at once, not after the 30 s it had left", took < 10)

    print("\n  15. the analysis helper in a hostile environment")
    paths = build(shell)
    code, said, log = run(
        shell, paths, script="helper", args=("--pending",), PATH=str(paths["evil"])
    )
    show(code, said, log)
    check(
        "exit 0, and systemd-run came from the fixed PATH",
        code == 0 and not [line for line in log if line.startswith("EVIL")] and blocked_run(log[0]),
    )

    print("\n  16. SIGKILL during the ingest: the unit's stop command is the only unmount")
    paths = build(shell)
    process = subprocess.Popen(
        [shell, str(paths["script"]), "sdb1"],
        env=env_for(paths, {"INGEST_SLEEP": "30"}),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        text=True,
        start_new_session=True,
    )
    check("the step was running when the signal came", running(paths))
    os.killpg(process.pid, signal.SIGKILL)
    process.wait(timeout=40)
    mounted = (paths["card"] / ".mounted").exists()
    check("the script left the card mounted", mounted and umounts(paths) == 0)
    after = stop_post(paths)
    show(process.returncode, after, [])
    check(
        "the unit's stop command unmounted it",
        umounts(paths) == 1 and not (paths["card"] / ".mounted").exists(),
    )

    print(
        "\n  17. an instance with a slash, started by hand: image-roll-ingest@disk-by\\x2dlabel-CARD"
    )
    device = "disk/by-label/CARD"
    for killed in (False, True):
        paths = build(shell)
        (paths["dev"] / device).parent.mkdir(parents=True)
        (paths["dev"] / device).write_text("")
        card = paths["run"] / f"card-{device}"
        if killed:
            card.mkdir(parents=True)
            (card / ".mounted").touch()
        else:
            code, said, log = run(shell, paths, device=device)
            check("a good run unmounts it once", code == 0 and umounts(paths) == 1)
        after = stop_post(paths, device)
        show(0, after, [])
        if killed:
            check(
                "left mounted by a kill, the unit's stop command unmounts it",
                umounts(paths) == 1 and not (card / ".mounted").exists(),
            )
        else:
            check("and the unit's stop command says nothing", not after and umounts(paths) == 1)

    print("\n  18. the check of the unit's stop command fails: it unmounts all the same")
    for command, status in (("grep", 2), ("grep", 127), ("ls", 2)):
        paths = build(shell)
        (paths["evil"] / command).write_text(f"#!/bin/sh\nexit {status}\n")
        (paths["evil"] / command).chmod(0o755)
        paths["card"].mkdir()
        (paths["card"] / ".mounted").touch()
        after = stop_post(paths, PATH=f"{paths['evil']}:/usr/bin:/bin")
        show(0, after, [])
        check(
            f"{command} ends with {status}: the card is unmounted",
            umounts(paths) == 1 and not (paths["card"] / ".mounted").exists(),
        )

    print("\n  19. sdb1 beside sdb10")
    paths = build(shell)
    neighbour = paths["run"] / "card-sdb10"
    neighbour.mkdir()
    (neighbour / ".mounted").touch()
    check("sdb1 is gone: nothing is said", not stop_post(paths) and umounts(paths) == 0)
    paths["card"].mkdir()
    (paths["card"] / ".mounted").touch()
    stop_post(paths)
    check(
        "sdb1 is there: it alone is unmounted",
        umounts(paths) == 1
        and not (paths["card"] / ".mounted").exists()
        and (neighbour / ".mounted").exists(),
    )


if __name__ == "__main__":
    first = build("/bin/sh")
    print("The copy under test differs from the real script in these lines only:\n")
    print(first["diff"].read_text())
    for shell in ("/bin/dash", "/bin/sh"):
        scenarios(shell)
    print(f"\n{'ALL PASSED' if not failures else f'{len(failures)} FAILED'}")
    sys.exit(1 if failures else 0)
