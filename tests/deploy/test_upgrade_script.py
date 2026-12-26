"""The server upgrades itself, or stays as it was (``deploy/bin/image-roll-upgrade``).

The real script runs against a stand-in for the machine: the folders, links, locks and the
catalogue are real files in a temporary folder, and the commands (systemctl, docker, uv,
sqlite3, systemd-run) are played by :class:`Machine`. Real systemd and a real registry are not
used here: docs/self-upgrade.md §6 says where they were.
"""

from __future__ import annotations

import errno
import fcntl
import http.server
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import urllib.parse
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing
from datetime import UTC, datetime, timedelta
from fnmatch import fnmatch
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from fastapi.testclient import TestClient

from image_roll.web.app import create_app
from tests.demo.support import new_settings
from tests.deploy.test_sweep_units import UNITS, unit

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy" / "bin" / "image-roll-upgrade"
WEB, QUEUE = "image-roll-web.service", "image-roll-render-queue.service"


def _load() -> ModuleType:
    loader = importlib.machinery.SourceFileLoader("image_roll_upgrade", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    before, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = before
    return module


upgrade: Any = _load()
STARTERS = list(upgrade.STARTERS)


class Machine(upgrade.Server):  # type: ignore[misc]
    """A server with version 10 on it, installed by hand, and everything running."""

    def __init__(self, folder: Path) -> None:
        super().__init__(
            current=folder / "opt" / "image-roll",
            releases=folder / "opt" / "image-roll-releases",
            memory=folder / "memory",
            lock=folder / "run" / "upgrade.lock",
            settings=folder / "image-roll.env",
            keys=folder / "upgrade.env",
            proc=folder / "proc",
        )
        self.proc.mkdir()
        self.root = folder / "photos"
        (self.root / "10_cull").mkdir(parents=True)
        self.catalogue = folder / "catalogue.db"
        self.registry = folder / "registry"
        self.memory.mkdir()
        (folder / "run").mkdir()
        (self.current / "bin").mkdir(parents=True)
        (self.current / "bin" / "image-roll").write_text("by hand")
        self.settings.write_text(
            f"# a comment\nIMAGE_ROLL_PHOTOS_ROOT={self.root}\n"
            f"IMAGE_ROLL_CATALOGUE_DB='{self.catalogue}'\n"
        )
        with closing(sqlite3.connect(self.catalogue)) as database, database:
            database.execute("CREATE TABLE decisions (what TEXT)")
            database.execute("INSERT INTO decisions VALUES ('keep')")
            database.execute("PRAGMA user_version = 13")
        self.up = {WEB, *STARTERS}
        self.commands: list[list[str]] = []
        self.messages: list[tuple[str, str]] = []
        self.network = True
        self.requests = '"GET /api/health HTTP/1.1" 200 OK'
        self.writes = 0
        #: What fails: the first words of a command, or "answers <version>".
        self.fails: dict[str, BaseException] = {}
        #: The schema that a version and every later one bring, by number. Before: 13.
        self.schemas: dict[int, int] = {}
        #: Called after a command ran, with its words.
        self.after: Callable[[list[str]], None] = lambda words: None
        self.publish(10)

    # -- the registry -----------------------------------------------------------------------

    def publish(self, number: int, *, deploy: str = "units", package: str | None = None) -> None:
        shutil.rmtree(self.registry, ignore_errors=True)
        (self.registry / "deploy" / "bin").mkdir(parents=True)
        (self.registry / "deploy" / "bin" / "script").write_text(deploy)
        (self.registry / "requirements.txt").write_text(
            f"numpy==2.5 \\\n    --hash=sha256:{0:064x}\n    # via image-roll\n"
        )
        (self.registry / "image_roll-0.1.0-py3-none-any.whl").write_text(package or str(number))
        changes = [{"number": n, "subject": f"Change {n}"} for n in range(number, 0, -1)]
        facts = {"number": number, "commit": f"{number:040x}", "changes": changes}
        (self.registry / "release.json").write_text(json.dumps(facts))

    def install(self, number: int) -> None:
        """Put ``number`` on the server as an upgrade with a person does."""
        self.publish(number)
        self.go(files_done=upgrade.read_release(self.registry).deploy_name)
        assert self.version == number
        self.commands.clear()
        self.messages.clear()

    @property
    def version(self) -> int | None:
        found = self.installed()
        return None if found is None else int(found.number)

    # -- the commands -----------------------------------------------------------------------

    def run(self, *command: str | Path, timeout: float = 600) -> str:
        words = [str(word) for word in command]
        self.commands.append(words)
        for start, error in self.fails.items():
            if " ".join(words).startswith(start):
                raise error
        said = self._play(words)
        self.after(words)
        return said

    def _play(self, words: list[str]) -> str:
        match words:
            case ["docker", "image", "inspect", *_]:
                files = [path for path in self.registry.rglob("*") if path.is_file()]
                return str(upgrade.digest_of(files, self.registry)) + "\n"
            case ["docker", "create", *_]:
                return "box\n"
            case ["docker", "cp", "box:/release/.", folder]:
                shutil.copytree(self.registry, folder, dirs_exist_ok=True, symlinks=True)
            case ["uv", "--no-config", "venv", *_, place]:
                (Path(place) / "bin").mkdir(parents=True)
            case ["uv", "--no-config", "pip", "install", *_, "-r", wanted]:
                python = Path(words[words.index("--python") + 1])
                asked = Path(wanted).read_text()
                [wheel] = re.findall(
                    r"^image-roll @ file://(\S+) \\\n +--hash=sha256:", asked, re.M
                )
                (python.parent / "image-roll").write_text(Path(wheel).read_text())
                (Path(words[words.index("--cache-dir") + 1]) / "archive-v0").mkdir(parents=True)
            case ["systemctl", "list-units", *_]:
                rows = [f"{name} loaded active running x" for name in self.up if "service" in name]
                rows.append("image-roll-web-firewall.service loaded active exited Admit two hosts")
                return "\n".join(rows)
            case ["systemctl", "show", *_, name]:
                return "active\n" if name in self.up else "inactive\n"
            case ["systemctl", "reset-failed", *names] if not set(names) <= self.up:
                raise upgrade.Broken("Unit not loaded")  # What systemd 257 says.
            case ["systemctl", "stop", *names]:
                stopped = {n for n in self.up if any(fnmatch(n, name) for name in names)}
                self.up -= stopped
            case ["systemctl", "start", *names]:
                self.up |= set(names)
            case ["journalctl", *_]:
                return self.requests
            case ["runuser", "-u", "image-roll", "--", "test", "-d", folder]:
                if not Path(folder).is_dir():
                    raise upgrade.Broken("test failed")
            case ["runuser", "-u", "image-roll", "--", "mkdir", "-p", folder]:
                Path(folder).mkdir(parents=True, exist_ok=True)
            case ["runuser", "-u", "image-roll", "--", "rm", "--", path]:
                Path(path).unlink()
            case ["runuser", "-u", "image-roll", "--", "sqlite3", "-bail", file, asked]:
                try:
                    return self._sqlite3(file, asked)
                except sqlite3.OperationalError as error:
                    raise upgrade.Broken(str(error)) from error
            case ["systemd-run", *_, binary, "init"]:
                assert Path(binary) == self.current / "bin" / "image-roll"
                brings = [s for n, s in self.schemas.items() if n <= (self.version or 0)]
                has, knows = self.schema(), max([13, *brings])
                if has > knows:
                    raise upgrade.Broken(f"the catalogue has schema {has}, I know {knows}")
                if has < knows:
                    with closing(sqlite3.connect(self.catalogue)) as database, database:
                        database.execute(f"PRAGMA user_version = {knows}")
                        database.execute("CREATE TABLE of_the_new_version (x)")
        return ""

    @staticmethod
    def _sqlite3(database: str, asked: str) -> str:
        with closing(sqlite3.connect(database, uri=database.startswith("file:"))) as mine:
            verb, _, path = asked.partition(" ")
            if verb in (".backup", ".restore"):
                with closing(sqlite3.connect(path.strip("'"))) as other:
                    mine.backup(other) if verb == ".backup" else other.backup(mine)
                return ""
            return "\n".join(str(row[0]) for row in mine.execute(asked)) + "\n"

    def service_uid(self) -> int:
        return os.getuid()

    def health(self) -> dict[str, Any]:
        if WEB not in self.up:
            raise ConnectionRefusedError
        return {"status": "ok", "writes_in_progress": self.writes}

    def answers(self, *, fully: bool, seconds: float = 45) -> None:
        self.commands.append(["answers", str(self.version)])
        assert WEB in self.up
        if error := self.fails.get(f"answers {self.version}"):
            raise error

    def tell(self, title: str, message: str, *, urgent: bool = False) -> bool:
        if self.network:
            self.messages.append((f"URGENT {title}" if urgent else title, message))
        return self.network

    # -- a run, and what it left ------------------------------------------------------------

    def go(self, **asked: Any) -> int:
        return int(upgrade.one_run(self, **asked))

    def process(self, number: int, unit: str, name: str = "image-roll") -> None:
        """A process of the service user, as /proc shows it."""
        folder = self.proc / str(number)
        folder.mkdir()
        (folder / "cgroup").write_text(f"0::/system.slice/{unit}\n")
        (folder / "comm").write_text(f"{name}\n")

    def decide(self, what: str) -> None:
        with closing(sqlite3.connect(self.catalogue)) as database, database:
            database.execute("INSERT INTO decisions VALUES (?)", (what,))

    @property
    def decisions(self) -> list[str]:
        with closing(sqlite3.connect(self.catalogue)) as database:
            return [str(row[0]) for row in database.execute("SELECT what FROM decisions")]

    @property
    def stopped_anything(self) -> bool:
        return any(words[:2] == ["systemctl", "stop"] for words in self.commands)

    @property
    def tables(self) -> set[str]:
        with closing(sqlite3.connect(self.catalogue)) as database:
            return {row[0] for row in database.execute("SELECT name FROM sqlite_master")}

    def all_is_up(self) -> bool:
        return self.up == {WEB, *STARTERS}


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    return Machine(tmp_path)


@pytest.fixture(autouse=True)
def _signals(monkeypatch: pytest.MonkeyPatch) -> None:
    """Going back turns SIGTERM and Ctrl-C off for the rest of the run: not for the tests'."""
    monkeypatch.setattr(upgrade.signal, "signal", lambda *_: None)


# -- an upgrade ---------------------------------------------------------------------------------


def test_a_new_version_is_installed_and_everything_runs_again(machine: Machine) -> None:
    machine.install(10)
    machine.publish(12)
    machine.schemas = {12: 14}

    assert machine.go() == 0

    assert machine.version == 12
    assert (machine.current / "bin" / "image-roll").read_text() == "12"
    assert machine.all_is_up()
    assert machine.tables == {"decisions", "of_the_new_version"}
    [(title, message)] = machine.messages
    assert title == "Image roll is upgraded to version 12"
    assert message == "Change 12\nChange 11"
    assert not (machine.memory / "switch.json").exists()


def test_a_long_list_of_changes_says_that_it_is_cut(machine: Machine) -> None:
    machine.install(10)
    machine.publish(20)
    machine.go()

    lines = machine.messages[0][1].splitlines()
    assert lines[0] == "Change 20"
    assert lines[8:] == ["and 2 more"]


def test_the_steps_come_in_the_safe_order(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    machine.go()

    def at(*start: str) -> int:
        return next(
            place
            for place, words in enumerate(machine.commands)
            if words[: len(start)] == list(start) or words[-len(start) :] == list(start)
        )

    order = [
        at("uv", "--no-config", "venv"),
        at("models", "check"),
        at("systemctl", "stop", *STARTERS),
        at("systemctl", "stop", QUEUE, WEB),
        at("runuser", "-u", "image-roll", "--", "mkdir"),
        at("init"),
        at("systemctl", "start", WEB),
        at("answers", "11"),
        at("systemctl", "start", *STARTERS),
    ]
    assert order == sorted(order)


def test_root_runs_no_code_of_the_release(machine: Machine) -> None:
    """Every command of image-roll goes to the service user. Root unpacks wheels with the
    checksums CI tested, in one call: a second one would start a Python that runs the start-up
    files of what the first one installed."""
    machine.install(10)
    machine.publish(11)
    machine.go()

    mine = [words for words in machine.commands if any("bin/image-roll" in w for w in words)]
    assert mine
    for words in mine:
        assert words[0] == "systemd-run"
        assert {"--uid=image-roll", "--gid=image-roll", "--expand-environment=no"} <= set(words)
    [install] = [words for words in machine.commands if words[0] == "uv" and "pip" in words]
    assert install[install.index("--only-binary") + 1] == ":all:"
    assert "--require-hashes" in install
    assert "--compile-bytecode" not in install
    assert not any("bin/python" in words[0] and "/opt/" in words[0] for words in machine.commands)
    assert not any(words[:2] == ["docker", "run"] for words in machine.commands)


def test_a_version_shares_no_file_with_another_install(machine: Machine) -> None:
    """uv links what it installs to its store. Given to the service user in one place, such a file
    is theirs in every place, and the app could change its own code."""
    machine.install(10)
    machine.publish(11)
    machine.go()

    [install] = [words for words in machine.commands if words[0] == "uv" and "pip" in words]
    store = Path(install[install.index("--cache-dir") + 1])
    assert store.parent == machine.current.resolve()
    assert not store.exists()


def test_only_what_ran_before_is_started_again(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    machine.up.discard("image-roll-sweep.timer")

    machine.go()

    assert machine.version == 11
    assert "image-roll-sweep.timer" not in machine.up


def test_the_version_before_stays_and_older_ones_go(machine: Machine) -> None:
    machine.install(10)
    for number in (11, 12):
        machine.publish(number)
        machine.go()

    left = {place.name.partition("-")[0] for place in machine.releases.iterdir()}
    assert left == {"11", "12"}


def test_ten_backups_stay_and_no_other_file_is_deleted(machine: Machine) -> None:
    folder = machine.root / "10_cull" / "backup"
    folder.mkdir()
    (folder / "catalogue.db").write_text("the daily one")
    (folder / "catalogue-before-6cb8f0c.db").write_text("made by hand")
    machine.install(10)
    for number in range(11, 24):
        machine.publish(number)
        assert machine.go() == 0

    names = {path.name for path in folder.iterdir()}
    assert {"catalogue.db", "catalogue-before-6cb8f0c.db"} < names
    assert len(names) == 2 + upgrade.BACKUPS_KEPT
    assert any(name.startswith("auto-before-23-") for name in names)


# -- nothing to do ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("number", "package"),
    [(10, None), (9, "an old workflow run was started again"), (11, "10")],
    ids=["the same", "an earlier one", "a later one with the same files"],
)
def test_nothing_happens_without_a_newer_version(
    machine: Machine, number: int, package: str | None
) -> None:
    machine.install(10)
    machine.publish(number, package=package)

    assert machine.go() == 0
    assert machine.version == 10
    assert not machine.stopped_anything
    assert machine.messages == []


# -- not now ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "service",
    ["image-roll-ingest@sdb1.service", "image-roll-upload.service", "image-roll-sweep.service"]
    + [f"image-roll-{run}-4711.service" for run in ("analyse", "render", "check-presets")],
)
def test_it_waits_for_whatever_is_at_work(machine: Machine, service: str) -> None:
    machine.install(10)
    machine.publish(11)
    machine.up.add(service)

    assert machine.go() == 0
    assert machine.version == 10
    assert not machine.stopped_anything

    machine.up.discard(service)
    machine.go()
    assert machine.version == 11


def test_it_does_not_wait_for_the_queue_which_goes_on_afterwards(machine: Machine) -> None:
    """Preparing the kept photos of a roll can take half a day."""
    machine.install(10)
    machine.publish(11)
    machine.up.add(QUEUE)

    machine.go()

    assert machine.version == 11
    assert "image-roll-render-queue.path" in machine.up


def test_it_waits_while_someone_works_in_the_app(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    machine.requests = '"PUT /api/rolls/a/shots/1/decision HTTP/1.1" 200 OK'

    machine.go()

    assert machine.version == 10
    assert not machine.stopped_anything


def test_it_waits_for_a_change_that_the_app_is_still_making(machine: Machine) -> None:
    """The app's log has a request only once it is answered, and an approve can take minutes."""
    machine.install(10)
    machine.publish(11)
    machine.writes = 1

    assert machine.go() == 0
    assert machine.version == 10
    assert not machine.stopped_anything


def test_a_change_that_began_at_the_last_moment_is_not_cut_off(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)

    def an_approve_begins(words: list[str]) -> None:
        if words[:2] == ["systemctl", "stop"]:
            machine.writes = 1

    machine.after = an_approve_begins

    assert machine.go() == 0
    assert machine.version == 10
    assert machine.all_is_up()

    machine.after, machine.writes = lambda words: None, 0
    machine.go()
    assert machine.version == 11


@pytest.mark.parametrize(
    ("unit", "waits"),
    [
        ("session-5.scope", True),
        ("run-u71.service", True),
        (WEB, False),
        (QUEUE, False),
        ("image-roll-upgrade.service", False),
        ("docker-0a1b.scope", False),
    ],
)
def test_it_waits_for_a_command_that_a_person_started_by_hand(
    machine: Machine, unit: str, waits: bool
) -> None:
    machine.install(10)
    machine.publish(11)
    machine.process(4711, unit)

    assert machine.go() == 0

    assert (machine.version == 10) is waits


def test_a_process_that_ends_while_it_is_looked_at_is_no_error(machine: Machine) -> None:
    (machine.proc / "4711").mkdir()
    (machine.proc / "self").mkdir()
    assert upgrade.strays(machine.proc, os.getuid()) == []


def test_it_waits_for_a_card_that_holds_the_lock(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    with machine.lock.open("w") as card:
        fcntl.flock(card, fcntl.LOCK_SH)
        machine.go()
        assert machine.version == 10
        assert not machine.stopped_anything

    machine.go()
    assert machine.version == 11


def test_only_root_can_hold_the_lock(machine: Machine) -> None:
    with machine.alone():
        assert machine.lock.stat().st_mode & 0o777 == 0o600


def test_a_run_that_began_at_the_last_moment_is_left_alone(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)

    def an_upload_begins(words: list[str]) -> None:
        if words[:2] == ["systemctl", "stop"]:
            machine.up.add("image-roll-upload.service")

    machine.after = an_upload_begins

    assert machine.go() == 0
    assert machine.version == 10
    assert machine.up == {WEB, *STARTERS, "image-roll-upload.service"}
    assert not (machine.memory / "switch.json").exists()
    assert machine.messages == []


def test_a_prepared_version_is_not_prepared_again(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    with machine.lock.open("w") as card:
        fcntl.flock(card, fcntl.LOCK_SH)
        machine.go()
    machine.commands.clear()

    machine.go()

    assert machine.version == 11
    assert not any(words[0] == "uv" for words in machine.commands)


@pytest.mark.parametrize("step", ["docker pull", "uv --no-config pip"])
def test_a_day_without_an_end_is_told_once(machine: Machine, step: str) -> None:
    machine.install(10)
    machine.publish(11)
    machine.fails = {step: upgrade.Broken("no network")}

    assert machine.go() == 0
    assert machine.messages == []
    state = machine.recall("state.json")
    assert state is not None
    yesterday = datetime.now(UTC) - timedelta(hours=25)
    machine.remember("state.json", {**state, "waiting_since": yesterday.isoformat()})
    machine.go()
    machine.go()
    [(title, message)] = machine.messages
    assert title == "Image roll has not been able to upgrade for a day"
    assert "no network" in message

    machine.fails = {}
    machine.go()
    assert machine.version == 11
    after = machine.recall("state.json")
    assert after is not None and after["waiting_since"] == ""


# -- a person's part ----------------------------------------------------------------------------


def test_the_first_time_a_person_installs_the_files(machine: Machine) -> None:
    """An install made by hand moves in with the releases, and is the way back."""
    assert machine.go() == upgrade.NEEDS_A_PERSON
    [(title, message)] = machine.messages
    assert title == "Image roll needs you for its next version"
    name = message.split()[-1]
    assert not machine.stopped_anything
    assert not machine.current.is_symlink()

    assert machine.go(files_done=name) == 0

    assert machine.version == 10
    assert machine.current.is_symlink()
    assert (machine.releases / "by-hand" / "bin" / "image-roll").read_text() == "by hand"


def test_the_first_time_can_go_back_too(machine: Machine) -> None:
    machine.fails = {"answers 10": upgrade.Broken("no answer")}

    machine.go(files_done=upgrade.read_release(machine.registry).deploy_name)

    assert (machine.current / "bin" / "image-roll").read_text() == "by hand"
    assert machine.all_is_up()


def test_a_release_that_changes_what_root_runs_waits_for_a_person(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11, deploy="a new unit")

    assert machine.go() == machine.go() == upgrade.NEEDS_A_PERSON
    assert machine.version == 10
    assert not machine.stopped_anything
    [(_, message)] = machine.messages  # Once, not every 15 minutes.

    # The files changed once more after the person looked: theirs are not the ones.
    asked = message.split()[-1]
    machine.publish(12, deploy="another unit")
    assert machine.go(files_done=asked) == upgrade.NEEDS_A_PERSON
    assert machine.version == 10

    # What the first message named is still there as it was, beside the new files.
    first, second = (
        Path(text.split("They are in ")[1].split(",")[0]) for _, text in machine.messages
    )
    assert (first / "bin" / "script").read_text() == "a new unit"
    assert (second / "bin" / "script").read_text() == "another unit"

    # The same files in a later version are.
    later = machine.messages[-1][1].split()[-1]
    machine.publish(13, deploy="another unit")
    assert machine.go(files_done=later) == 0
    assert machine.version == 13
    assert not first.exists() and not second.exists()

    machine.publish(14, deploy="another unit")
    assert machine.go() == 0
    assert machine.version == 14


def test_missing_model_files_wait_for_a_person_with_the_app_running(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11, deploy="a new unit")
    files = upgrade.read_release(machine.registry).deploy_name
    failing = "systemd-run"
    machine.fails = {}
    real = machine.as_service_user

    def no_models(*command: str | Path, timeout: float = 600) -> str:
        if command[1:] == ("models", "check"):
            raise upgrade.Broken(f"{failing}: 1 file is missing")
        return str(real(*command, timeout=timeout))

    machine.as_service_user = no_models
    assert machine.go(files_done=files) == machine.go() == upgrade.NEEDS_A_PERSON
    assert len(machine.messages) == 1  # And nobody is asked for the files again.
    assert "models fetch" in machine.messages[0][1]
    assert machine.version == 10
    assert not machine.stopped_anything

    machine.as_service_user = real
    machine.go()
    assert machine.version == 11


# -- going back ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "step",
    [
        "runuser -u image-roll -- mkdir",
        "INIT",
        "answers 11",
    ],
    ids=["the backup", "the migration", "the answer"],
)
def test_a_version_that_does_not_work_is_undone(machine: Machine, step: str) -> None:
    machine.install(10)
    machine.publish(11)
    machine.schemas = {11: 14}
    broken = upgrade.Broken("it does not work")
    if step.endswith("INIT"):

        def half_a_migration(words: list[str]) -> None:
            if words[-1] == "init" and machine.version == 11:
                raise broken

        machine.after = half_a_migration
    else:
        machine.fails = {step: broken}

    assert machine.go() == upgrade.FAILED

    assert machine.version == 10
    assert machine.all_is_up()
    assert machine.tables == {"decisions"}
    assert machine.schema() == 13
    assert not list(machine.releases.glob("11-*"))  # Each takes a few hundred MB.
    [(title, message)] = machine.messages
    assert title == "Image roll went back to its last version"
    assert "it does not work" in message
    assert not (machine.memory / "switch.json").exists()


def test_a_version_that_went_back_is_not_tried_again_by_itself(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    machine.fails = {"answers 11": upgrade.Broken("no answer")}
    machine.go()
    machine.fails = {}
    machine.commands.clear()

    assert machine.go() == 0
    assert machine.version == 10
    assert not machine.stopped_anything

    assert machine.go(retry=True) == 0
    assert machine.version == 11


def test_a_newer_version_follows_one_that_went_back(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    machine.fails = {"answers 11": upgrade.Broken("no answer")}
    machine.go()

    machine.publish(12)
    machine.go()

    assert machine.version == 12


def test_a_catalogue_that_did_not_change_is_not_put_back(machine: Machine) -> None:
    """A restore would take away what someone decided in the seconds after the backup."""
    machine.install(10)
    machine.publish(11)
    machine.fails = {"answers 11": upgrade.Broken("no answer")}

    machine.go()

    assert not any(".restore" in word for words in machine.commands for word in words)


def test_a_stop_half_way_goes_back(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    machine.fails = {"answers 11": upgrade.Stopped("the run was stopped by signal 15")}

    assert machine.go() == upgrade.FAILED
    assert machine.version == 10
    assert machine.all_is_up()


def test_a_failed_way_back_is_urgent_and_the_next_run_tries_again(
    machine: Machine, capsys: pytest.CaptureFixture[str]
) -> None:
    machine.install(10)
    machine.publish(11)
    no = upgrade.Broken("no answer")
    machine.fails = {"answers 11": no, "answers 10": no}

    assert machine.go() == upgrade.FAILED
    [(title, _)] = machine.messages
    assert title == "URGENT Image roll is down"
    capsys.readouterr()
    machine.go()
    assert len(machine.messages) == 1
    assert "Image roll is down" in capsys.readouterr().out  # A person who looks is told.

    machine.fails = {}
    machine.go()
    assert machine.version == 10
    assert machine.all_is_up()
    assert machine.recall("switch.json") is None


@pytest.mark.parametrize(
    ("killed_after", "left_with"),
    [("backup", 10), ("init", 11)],
    ids=["before the switch", "after the switch"],
)
def test_the_next_run_ends_what_a_killed_one_began(
    machine: Machine, killed_after: str, left_with: int
) -> None:
    cut_off(machine, after=killed_after)
    assert not machine.all_is_up()

    machine.go()

    assert machine.version == left_with
    assert machine.all_is_up()
    assert machine.recall("switch.json") is None
    assert len(machine.messages) == 1


class PowerCut(BaseException):
    """The run ends here, and nothing of it gets to tidy up."""


def cut_off(machine: Machine, after: str = "init", *, schema: int | None = 14) -> None:
    """Upgrade 10 to 11, which may change the schema, and kill the run after one command."""
    machine.install(10)
    machine.publish(11)
    machine.schemas = {} if schema is None else {11: schema}

    def cut(words: list[str]) -> None:
        if words[-1].startswith(f".{after}") or words[-1] == after:
            raise PowerCut

    machine.after = cut
    with pytest.raises(PowerCut):
        machine.go()
    machine.after = lambda words: None


def the_server_starts_again(machine: Machine) -> None:
    machine.up |= {WEB, *STARTERS}


def test_what_was_decided_after_a_power_cut_is_never_put_back(machine: Machine) -> None:
    """systemd starts the app on the new version, and hours can pass before the next run."""
    cut_off(machine)
    the_server_starts_again(machine)
    machine.decide("after the power cut")
    machine.fails = {"answers 11": upgrade.Broken("no answer")}

    assert machine.go() == machine.go() == upgrade.FAILED

    assert machine.decisions == ["keep", "after the power cut"]
    assert machine.version == 11
    assert machine.up >= {WEB, *STARTERS}
    [(title, message)] = machine.messages  # Once, and not every 15 minutes.
    assert title == "URGENT Image roll needs you: an upgrade cannot end"
    assert "no answer" in message

    machine.fails = {}
    machine.go()
    assert machine.recall("switch.json") is None
    assert machine.messages[-1][0] == "Image roll is upgraded to version 11"
    assert machine.decisions == ["keep", "after the power cut"]


def test_an_interrupted_upgrade_waits_for_what_runs_since(machine: Machine) -> None:
    cut_off(machine)
    the_server_starts_again(machine)
    machine.up.add("image-roll-upload.service")
    machine.commands.clear()

    assert machine.go() == 0
    assert not [words for words in machine.commands if words[:2] == ["systemctl", "start"]]
    assert machine.messages == []  # The app is up.
    assert machine.recall("switch.json") is not None

    machine.up.discard("image-roll-upload.service")
    machine.go()
    assert machine.recall("switch.json") is None
    assert machine.version == 11


def test_a_card_that_keeps_the_app_down_is_told(machine: Machine) -> None:
    cut_off(machine)
    with machine.lock.open("w") as card:
        fcntl.flock(card, fcntl.LOCK_SH)
        machine.go()
        machine.go()
    [(title, _)] = machine.messages
    assert title == "URGENT Image roll is down for now"

    machine.go()
    assert machine.all_is_up()
    assert machine.version == 11


def test_an_interrupted_version_that_changed_nothing_can_go_back(machine: Machine) -> None:
    cut_off(machine, schema=None)
    machine.decide("since")
    machine.fails = {"answers 11": upgrade.Broken("no answer")}

    machine.go()

    assert machine.version == 10
    assert machine.all_is_up()
    assert machine.decisions == ["keep", "since"]


def test_what_a_person_put_in_use_after_an_interruption_stays(machine: Machine) -> None:
    cut_off(machine)
    theirs = machine.releases / "theirs"
    [old] = machine.releases.glob("10-*")
    shutil.copytree(old, theirs)
    machine.point(theirs)
    machine.publish(10)

    machine.go()

    assert machine.current.resolve() == theirs.resolve()
    assert machine.recall("switch.json") is None
    assert not any(".restore" in word for words in machine.commands for word in words)


@pytest.mark.parametrize("ends", ["stopped", "killed"])
def test_a_migration_does_not_go_on_behind_the_way_back(machine: Machine, ends: str) -> None:
    """systemd-run's unit is not this script's child: it outlives a run that ends."""
    machine.install(10)
    machine.publish(11)
    unit_name = f"{upgrade.COMMAND}1-2.service"
    error = upgrade.Stopped("the run was stopped by signal 15") if ends == "stopped" else PowerCut()

    def in_the_migration(words: list[str]) -> None:
        if words[-1] == "init" and machine.version == 11:
            machine.up.add(unit_name)
            raise error

    machine.after = in_the_migration
    if ends == "killed":
        with pytest.raises(PowerCut):
            machine.go()
        machine.after = lambda words: None
        machine.commands.clear()

    machine.go()

    assert unit_name not in machine.up
    ended = machine.commands.index(["systemctl", "stop", f"{upgrade.COMMAND}*"])
    later = [n for n, words in enumerate(machine.commands) if words[-1] == "PRAGMA user_version"]
    assert not later or ended < later[-1]
    assert machine.all_is_up()


def test_a_migration_that_cannot_be_ended_is_not_put_back(machine: Machine) -> None:
    cut_off(machine, after="backup")
    machine.up.add(f"{upgrade.COMMAND}1-2.service")
    machine.fails = {"systemctl stop image-roll-upgrade-do": upgrade.Broken("timed out")}
    machine.commands.clear()

    assert machine.go() == upgrade.FAILED

    assert not any(".restore" in word for words in machine.commands for word in words)


def test_the_catalogue_is_kept_aside_before_a_backup_takes_its_place(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    machine.schemas = {11: 14}
    machine.fails = {"answers 11": upgrade.Broken("no answer")}

    def someone_is_quick(words: list[str]) -> None:
        if words == ["systemctl", "start", WEB] and machine.version == 11:
            machine.decide("in the minute after")

    machine.after = someone_is_quick

    assert machine.go() == upgrade.FAILED

    assert machine.decisions == ["keep"]
    [(_, message)] = machine.messages
    [aside] = (machine.root / "10_cull" / "backup").glob("auto-undone-11-*.db")
    assert str(aside) in message
    with closing(sqlite3.connect(aside)) as database:
        kept = [row[0] for row in database.execute("SELECT what FROM decisions")]
    assert kept == ["keep", "in the minute after"]


def test_an_error_that_nobody_foresaw_goes_back_too(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    machine.fails = {"answers 11": ValueError("not a number")}

    assert machine.go() == upgrade.FAILED

    assert machine.version == 10
    assert machine.all_is_up()
    assert "not a number" in machine.messages[0][1]


@pytest.mark.parametrize("stuck_on", ["the new version", "the way back"])
def test_a_newer_version_can_end_what_could_not_end(machine: Machine, stuck_on: str) -> None:
    no = upgrade.Broken("no answer")
    if stuck_on == "the new version":
        cut_off(machine)
        machine.fails = {"answers 11": no}
    else:
        machine.install(10)
        machine.publish(11)
        machine.fails = {"answers 11": no, "answers 10": no}
    assert machine.go() == machine.go() == upgrade.FAILED
    assert machine.recall("switch.json") is not None

    machine.publish(12)
    machine.decide("since")
    assert machine.go() == 0

    assert machine.version == 12
    assert machine.all_is_up()  # What the first run stopped too.
    assert machine.decisions == ["keep", "since"]
    assert machine.recall("switch.json") is None


def test_a_stuck_upgrade_is_not_forgotten_when_a_newer_version_has_to_wait(
    machine: Machine,
) -> None:
    cut_off(machine)
    machine.fails = {"answers 11": upgrade.Broken("no answer")}
    machine.publish(12)

    def an_upload_begins(words: list[str]) -> None:
        if words[-2:] == ["models", "check"]:
            machine.up.add("image-roll-upload.service")

    machine.after = an_upload_begins
    machine.go()

    kept = machine.recall("switch.json")
    assert kept is not None and kept["number"] == 11
    assert set(kept["starters"]) == set(STARTERS)
    assert machine.version == 11


def _away(backup: str, schema: int) -> str:
    raise upgrade.Broken("the dataset is away")


def the_way_back_failed(machine: Machine) -> None:
    """11 changed the catalogue and did not work, and its backup could not be put back: 10 is in
    use again, with a catalogue that it cannot open."""
    machine.install(10)
    machine.publish(11)
    machine.schemas = {11: 14}
    machine.fails = {"answers 11": upgrade.Broken("no answer")}
    works, machine.restore = machine.restore, _away
    assert machine.go() == upgrade.FAILED
    machine.restore = works
    assert (machine.version, machine.schema()) == (10, 14)
    assert machine.messages[-1][0] == "URGENT Image roll is down"
    machine.messages.clear()


@pytest.mark.parametrize("attempt", ["a newer version", "--retry"])
def test_a_second_attempt_keeps_the_backup_that_the_old_version_can_open(
    machine: Machine, attempt: str
) -> None:
    the_way_back_failed(machine)
    machine.fails["answers 12"] = upgrade.Broken("no answer")
    if attempt == "a newer version":
        machine.publish(12)
    # The way back fails once more before the new attempt, and then the dataset is there again.
    works, machine.restore = machine.restore, _away

    def it_is_there_again(words: list[str]) -> None:
        if words[:2] == ["docker", "pull"]:
            machine.restore = works

    machine.after = it_is_there_again
    machine.go(retry=attempt == "--retry")

    assert (machine.version, machine.schema()) == (10, 13)
    assert machine.decisions == ["keep"]
    assert machine.all_is_up()
    assert machine.messages[-1][0] == "Image roll went back to its last version"


def test_all_is_never_said_to_be_well_with_a_catalogue_that_cannot_be_opened(
    machine: Machine,
) -> None:
    """The app's health does not open the catalogue, so the old version is made to."""
    the_way_back_failed(machine)
    [backup] = (machine.root / "10_cull" / "backup").glob("auto-before-11-*.db")
    backup.unlink()
    machine.publish(12)
    machine.fails = {"answers 12": upgrade.Broken("no answer")}

    assert machine.go() == machine.go() == upgrade.FAILED

    assert machine.recall("switch.json") is not None
    assert {title for title, _ in machine.messages} == {"URGENT Image roll is down"}

    machine.publish(13)  # And the way forward stays open.
    machine.fails = {}
    assert machine.go() == 0
    assert machine.version == 13


def test_the_old_version_has_to_open_the_catalogue_before_all_is_said_to_be_well(
    machine: Machine,
) -> None:
    """Its schema is right and the app would answer, and still the old version cannot read it."""
    machine.install(10)
    machine.publish(11)
    machine.fails = {"answers 11": upgrade.Broken("no answer")}

    def not_by_the_old_one(words: list[str]) -> None:
        if words[-1] == "init" and machine.version == 10:
            raise upgrade.Broken("the file is damaged")

    machine.after = not_by_the_old_one

    assert machine.go() == upgrade.FAILED

    assert [title for title, _ in machine.messages] == ["URGENT Image roll is down"]
    assert machine.recall("switch.json") is not None
    assert upgrade.WEB not in machine.up


def test_an_attempt_that_has_to_wait_does_not_forget_the_way_back_that_failed(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    the_way_back_failed(machine)
    machine.publish(12)
    machine.restore = _away
    remember = machine.remember

    def and_a_card_begins(name: str, what: Any) -> None:
        remember(name, what)
        if name == "switch.json" and what and what["number"] == 12:
            machine.up.add("image-roll-ingest@sdb1.service")

    monkeypatch.setattr(machine, "remember", and_a_card_begins)

    assert machine.go() == 0  # Not now.

    kept = machine.recall("switch.json")
    assert kept is not None
    assert kept["number"] == 11
    assert kept["backup"]


def test_what_was_done_in_the_old_version_since_is_in_the_next_backup(machine: Machine) -> None:
    """The way back failed, but the catalogue is as it was: the old backup is not the one."""
    machine.install(10)
    machine.publish(11)
    no = upgrade.Broken("no answer")
    machine.fails = {"answers 11": no, "answers 10": no}
    machine.go()
    machine.decide("since")
    machine.publish(12)
    machine.schemas = {12: 14}
    machine.fails["answers 12"] = no

    machine.go()

    assert machine.version == 10
    assert machine.decisions == ["keep", "since"]


@pytest.mark.parametrize("error", [OSError("disk"), upgrade.Stopped("signal 15")], ids=str)
def test_a_version_that_was_not_tried_is_not_held_against(
    machine: Machine, error: BaseException, monkeypatch: pytest.MonkeyPatch
) -> None:
    machine.install(10)
    machine.publish(11)
    real = machine.remember

    def fails(name: str, value: dict[str, Any] | None) -> None:
        real(name, value)
        if name == "state.json" and value and 11 in value["went_back"]:
            raise error

    monkeypatch.setattr(machine, "remember", fails)
    if isinstance(error, upgrade.Stopped):
        with pytest.raises(upgrade.Stopped):
            machine.go()
    else:
        machine.go()
    monkeypatch.undo()
    monkeypatch.setattr(upgrade.signal, "signal", lambda *_: None)
    assert not machine.stopped_anything

    machine.go()

    assert machine.version == 11


@pytest.mark.parametrize("command", ["systemctl show", "systemctl list-units"])
def test_a_failure_before_the_first_stop_is_no_judgement(machine: Machine, command: str) -> None:
    machine.install(10)
    machine.publish(11)
    machine.fails = {command: upgrade.Broken("systemd is away")}
    machine.go()
    machine.fails = {}

    machine.go()

    assert machine.version == 11


def test_nothing_begins_while_the_dataset_is_away(machine: Machine) -> None:
    """The way back runs the old version's init, which needs the dataset's folders."""
    machine.install(10)
    machine.publish(11)
    away = machine.root.rename(machine.root.with_name("away"))

    assert machine.go() == 0
    assert machine.version == 10
    assert not machine.stopped_anything

    away.rename(machine.root)
    machine.go()
    assert machine.version == 11


def test_an_app_that_a_person_stopped_is_left_alone(machine: Machine) -> None:
    """They may be putting a backup of the catalogue back at this moment (runbook §2)."""
    machine.install(10)
    machine.publish(11)
    machine.schemas = {11: 14}
    machine.up.clear()

    assert machine.go() == 0

    assert (machine.version, machine.schema(), machine.up) == (10, 13, set())


def test_an_app_that_a_person_stops_during_the_install_is_left_alone(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    machine.schemas = {11: 14}

    def they_stop_it(words: list[str]) -> None:
        if words[-2:] == ["models", "check"]:
            machine.up.clear()

    machine.after = they_stop_it

    assert machine.go() == 0

    assert (machine.version, machine.schema(), machine.up) == (10, 13, set())


def test_an_app_that_crashed_gets_the_version_that_repairs_it(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    machine.up.discard(WEB)
    real = machine.state
    machine.state = lambda unit: (
        "failed" if unit == WEB and WEB not in machine.up else str(real(unit))
    )

    machine.go()

    assert machine.version == 11
    assert machine.all_is_up()


@pytest.mark.parametrize("backup", ["gone", "empty"])
def test_a_backup_that_is_not_there_never_takes_the_catalogues_place(
    machine: Machine, backup: str
) -> None:
    """sqlite3 makes an empty database of a missing file, and restores it without an error."""
    machine.install(10)
    machine.publish(11)
    machine.schemas = {11: 14}

    def it_goes(words: list[str]) -> None:
        if words[-1] == "init" and machine.version == 11:
            [path] = (machine.root / "10_cull" / "backup").glob("auto-before-11-*.db")
            path.unlink()
            if backup == "empty":
                path.touch()
            raise upgrade.Broken("the migration broke")

    machine.after = it_goes

    assert machine.go() == upgrade.FAILED

    assert machine.decisions == ["keep"]
    assert machine.messages[-1][0] == "URGENT Image roll is down"


# -- a network that is away ---------------------------------------------------------------------


def test_an_urgent_message_is_sent_once_there_is_a_network(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    no = upgrade.Broken("no answer")
    machine.fails = {"answers 11": no, "answers 10": no}
    machine.network = False
    machine.go()
    machine.go()
    assert machine.messages == []

    machine.network = True
    machine.go()
    machine.go()
    assert [title for title, _ in machine.messages] == ["URGENT Image roll is down"]


def test_how_an_upgrade_ended_is_said_later_when_it_could_not_be(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    machine.fails = {"answers 11": upgrade.Broken("no answer")}
    machine.network = False
    machine.go()
    machine.publish(12)
    machine.go()

    machine.network = True
    machine.go()
    machine.go()

    assert [title for title, _ in machine.messages] == [
        "Image roll went back to its last version",
        "Image roll is upgraded to version 12",
    ]


# -- a disk that is full ------------------------------------------------------------------------


def _full(machine: Machine) -> Callable[[], None]:
    """Nothing can be written to the script's folder any more. Gives what ends that."""
    real = machine.remember

    def remember(name: str, value: dict[str, Any] | None) -> None:
        if value is not None:
            raise OSError(errno.ENOSPC, "No space left on device")
        real(name, value)

    machine.remember = remember

    def space() -> None:
        machine.remember = real

    return space


def test_a_full_disk_is_told_once_and_stops_nothing(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    space = _full(machine)

    assert machine.go() == machine.go() == upgrade.FAILED

    assert machine.version == 10
    assert not machine.stopped_anything
    [(title, message)] = machine.messages
    assert title == "URGENT Image roll's upgrades do not run"
    assert "No space left on device" in message

    space()
    assert machine.go() == 0
    assert machine.version == 11
    _full(machine)
    machine.publish(12)
    machine.go()
    assert machine.messages[-1][0] == "URGENT Image roll's upgrades do not run"


def test_a_version_that_fails_as_the_disk_fills_is_not_tried_every_15_minutes(
    machine: Machine,
) -> None:
    machine.install(10)
    machine.publish(11)
    machine.fails = {"answers 11": upgrade.Broken("no answer")}

    def fills(words: list[str]) -> None:
        if words[-1] == "init":
            _full(machine)

    machine.after = fills
    machine.go()
    assert machine.version == 10
    assert machine.all_is_up()
    machine.after = lambda words: None
    machine.commands.clear()

    machine.go()

    assert not machine.stopped_anything


def test_a_version_that_could_not_be_prepared_leaves_nothing(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    machine.fails = {"uv --no-config pip": upgrade.Broken("No space left on device")}

    machine.go()

    assert {path.name[:2] for path in machine.releases.iterdir()} == {"10", "by"}


# -- the app's own answer, and Pushover ----------------------------------------------------------


@pytest.fixture
def web() -> Iterator[Any]:
    """A small web server: it gives ``web.says`` to a GET, and keeps the body of a POST."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(server.says).encode())

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"])).decode()
            server.posts.append(dict(urllib.parse.parse_qsl(body)))
            self.send_response(server.status)
            self.end_headers()

        def log_message(self, *_: Any) -> None:
            pass

    server: Any = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.says, server.posts, server.status = {}, [], 200
    server.url = f"http://127.0.0.1:{server.server_address[1]}/"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def _real(tmp_path: Path) -> Any:
    return upgrade.Server(keys=tmp_path / "upgrade.env", memory=tmp_path)


def test_the_real_apps_health_is_what_the_script_reads(
    tmp_path: Path, web: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A field that gets another name in the app would make every upgrade go back."""
    photos = tmp_path / "photos"
    photos.mkdir()
    with TestClient(create_app(new_settings(photos)), base_url="http://localhost") as app:
        web.says = app.get("/api/health").json()
    assert {"status", "dataset_ready", "models_not_ready", "writes_in_progress"} <= set(web.says)
    monkeypatch.setattr(upgrade, "HEALTH", web.url)
    monkeypatch.setattr(upgrade.time, "sleep", lambda _: None)
    real = _real(tmp_path)

    real.answers(fully=False, seconds=5)
    with pytest.raises(upgrade.Broken, match="dataset_ready"):
        real.answers(fully=True, seconds=0.3)  # No catalogue, and no model files.
    web.says |= {"dataset_ready": True, "models_not_ready": []}
    real.answers(fully=True, seconds=5)


def test_an_app_that_does_not_answer_is_said(
    tmp_path: Path, web: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(upgrade, "HEALTH", web.url.replace("http://", "http://user@"))
    monkeypatch.setattr(upgrade.time, "sleep", lambda _: None)
    with pytest.raises(upgrade.Broken, match="did not answer"):
        _real(tmp_path).answers(fully=False, seconds=0.3)


def test_a_message_goes_to_pushover_when_its_keys_are_there(
    tmp_path: Path, web: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(upgrade, "PUSHOVER", web.url)
    real = _real(tmp_path)
    assert real.tell("A title", "no keys yet") is True
    assert web.posts == []
    assert "A title. no keys yet" in capsys.readouterr().out

    (tmp_path / "upgrade.env").write_text("PUSHOVER_TOKEN=a-token\nPUSHOVER_USER=a-user\n")
    real.tell("A title", "x" * 2000, urgent=True)
    [post] = web.posts
    assert (post["token"], post["user"], post["priority"]) == ("a-token", "a-user", "1")
    assert (post["title"], len(post["message"])) == ("A title", 1000)

    web.status = 400  # Never the reason that an upgrade fails, and no use to try again.
    assert real.tell("A title", "refused") is True
    web.status = 503
    assert real.tell("A title", "not now") is False
    monkeypatch.setattr(upgrade, "PUSHOVER", "http://127.0.0.1:1/")
    assert real.tell("A title", "no network") is False
    said = capsys.readouterr()
    assert "was not sent" in said.out
    assert "a-token" not in said.out + said.err


# -- an image that is not to be trusted ----------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "--no-binary numpy",
        "--no-binary=:all:",
        "-e /tmp/evil",
        "-r /etc/other.txt",
        "--index-url https://example.com/simple",
        "evil @ https://example.com/evil-1.0.tar.gz \\",
        "evil @ file:///tmp/evil-1.0.tar.gz \\",
        "/tmp/evil-1.0.tar.gz",
        "git+https://example.com/evil.git",
        "evil",
        "evil>=1 \\",
        "-r==x \\",
        "evil==1 --no-binary evil \\",
        "    --hash=sha256:00 --no-binary evil",
    ],
)
def test_a_list_of_packages_with_anything_but_versions_is_refused(
    machine: Machine, line: str
) -> None:
    """An option there can make uv build a package from its source, and a build runs its code."""
    machine.install(10)
    machine.publish(11)
    with (machine.registry / "requirements.txt").open("a") as file:
        file.write(line + "\n")

    assert machine.go() == 0

    assert machine.version == 10
    assert not any(words[0] == "uv" for words in machine.commands)


def test_the_real_list_of_packages_is_accepted() -> None:
    """What the Dockerfile's ``package`` stage writes. A new shape of line would stop upgrades."""
    said = subprocess.run(
        ["uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--no-header"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout.splitlines()
    assert len(said) > 100
    assert [line for line in said if not upgrade.PINNED.fullmatch(line)] == []
    for line in ("a[b,c]==1.0 ; sys_platform == 'win32' \\", "a==1!2.0+cpu \\", ""):
        assert upgrade.PINNED.fullmatch(line)


def test_install_files_with_a_link_are_refused_and_nothing_is_written_through_it(
    machine: Machine, tmp_path: Path
) -> None:
    machine.install(10)
    outside = tmp_path / "cron.d"
    outside.mkdir()
    machine.publish(11)
    (machine.registry / "deploy" / "link").symlink_to(outside)
    assert machine.go() == 0
    assert machine.version == 10

    # What an earlier image or run left in the way is taken away, and not what it leads to.
    machine.publish(12)
    shutil.rmtree(machine.memory / "fresh", ignore_errors=True)
    (machine.memory / "fresh").symlink_to(outside)
    shutil.rmtree(machine.memory / "newest")
    (machine.memory / "newest").symlink_to(outside)
    machine.go()

    assert machine.version == 12
    assert outside.is_dir() and list(outside.iterdir()) == []


def test_a_copied_file_never_runs_as_its_owner(machine: Machine) -> None:
    """Root copies the files, so a set-user-ID bit would make a program that runs as root."""
    machine.install(10)
    machine.publish(11)
    (machine.registry / "deploy" / "bin" / "script").chmod(0o6755)

    machine.go()

    assert machine.version == 11
    kept = machine.current / "release" / "deploy" / "bin" / "script"
    assert kept.stat().st_mode & 0o7777 == 0o755


# -- the small readers --------------------------------------------------------------------------


def test_the_settings_file_is_read_as_systemd_reads_it() -> None:
    text = "# A=1\n; B=2\nC=3\nD='four words here'\nE=\"5\"\nF=a=b\n9G=1\nno line\nH I=1\nJ=\n"
    assert upgrade.read_settings(text) == {
        "C": "3",
        "D": "four words here",
        "E": "5",
        "F": "a=b",
        "J": "",
    }


@pytest.mark.parametrize(
    ("line", "changed"),
    [
        ('INFO:     10.0.0.1:5 - "GET /api/health HTTP/1.1" 200 OK', False),
        ('INFO:     10.0.0.1:5 - "POST /api/rolls/a/undo HTTP/1.1" 200 OK', True),
        ('INFO:     10.0.0.1:5 - "GET /api/search/shots?q=POST%20/ HTTP/1.1" 200 OK', False),
        ("", False),
    ],
)
def test_a_request_that_changes_something_is_told_from_one_that_reads(
    line: str, changed: bool
) -> None:
    assert upgrade.changed_something(line) is changed


@pytest.mark.parametrize("lost", ["release.json", "requirements.txt", "deploy", "wheel"])
def test_install_files_that_are_not_whole_are_not_used(machine: Machine, lost: str) -> None:
    path = next(machine.registry.glob("*.whl")) if lost == "wheel" else machine.registry / lost
    shutil.rmtree(path) if path.is_dir() else path.unlink()

    with pytest.raises(upgrade.Later):
        upgrade.read_release(machine.registry)


# -- the script and the files beside it ---------------------------------------------------------


def test_every_unit_that_starts_something_is_stopped_first() -> None:
    """A new timer or path unit that is not in the script's list would start a run half-way."""
    found = {path.name for path in UNITS.iterdir() if path.suffix in (".timer", ".path")}
    assert found - {"image-roll-upgrade.timer"} == set(STARTERS)


def test_the_timer_keeps_the_quiet_hours() -> None:
    timer = unit(UNITS / "image-roll-upgrade.timer")
    assert timer["Timer"]["OnCalendar"] == "*-*-* 09..22:07/15:00"
    assert timer["Timer"]["Unit"] == "image-roll-upgrade.service"
    assert timer["Timer"].get("Persistent", "false") == "false"
    assert not {key for key in timer["Timer"] if key.startswith("On")} - {"OnCalendar"}


def test_a_terminal_that_is_closed_ends_a_run_like_a_stop_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert set(upgrade.STOPS) == {signal.SIGTERM, signal.SIGINT, signal.SIGHUP}
    monkeypatch.setattr(sys, "stdout", ClosedTerminal())
    upgrade.log("nobody reads this")


def test_a_second_stop_does_not_end_the_way_back(monkeypatch: pytest.MonkeyPatch) -> None:
    now: dict[int, object] = {}
    monkeypatch.setattr(upgrade.signal, "signal", now.__setitem__)
    with pytest.raises(upgrade.Stopped):
        upgrade._stopped(signal.SIGTERM, None)
    assert now == dict.fromkeys(upgrade.STOPS, signal.SIG_IGN)


def test_the_way_to_stop_everything_stops_the_upgrade_by_itself_first() -> None:
    """In one command with the others, a run that goes back starts them after they were stopped."""
    alone = "sudo systemctl stop image-roll-upgrade.timer image-roll-upgrade.service"
    for name in ("runbook.md", "self-upgrade.md"):
        text = (ROOT / "docs" / name).read_text(encoding="utf-8")
        first = re.search(re.escape(alone) + r"(`|\n)", text)
        assert first is not None, name
        others = [m.start() for m in re.finditer(r"systemctl stop [^`\n]*image-roll-web", text)]
        assert any(place > first.end() for place in others), name
        assert not re.search(r"systemctl stop [^`\n]*upgrade\.service [^`\n]*image-roll", text), (
            name
        )


class ClosedTerminal(io.StringIO):
    def write(self, _: str) -> int:
        raise OSError(errno.EIO, "Input/output error")


def test_a_release_that_waits_for_a_person_is_no_failed_unit() -> None:
    service = unit(UNITS / "image-roll-upgrade.service")["Service"]
    assert service["ExecStart"] == "/usr/local/sbin/image-roll-upgrade"
    assert service["SuccessExitStatus"] == str(upgrade.NEEDS_A_PERSON)
    assert service["KillMode"] == "mixed"


def test_it_runs_alone_as_root_and_with_the_systems_python() -> None:
    assert SCRIPT.read_text(encoding="utf-8").startswith("#!/usr/bin/python3 -I\n")
    asked: Sequence[str] = [sys.executable, "-I", str(SCRIPT), "--help"]
    said = subprocess.run(asked, check=True, capture_output=True, text=True, timeout=60).stdout
    assert "--deploy-files-done" in said and "--retry" in said
