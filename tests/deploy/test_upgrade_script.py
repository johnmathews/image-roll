"""The server upgrades itself, or stays as it was (``deploy/bin/image-roll-upgrade``).

The real script runs against a stand-in for the machine: the folders, links, locks and the
catalogue are real files in a temporary folder, and the commands (systemctl, docker, uv,
sqlite3, systemd-run) are played by :class:`Machine`. Real systemd and a real registry are not
used here: docs/self-upgrade.md §6 says where they were.
"""

from __future__ import annotations

import fcntl
import importlib.machinery
import importlib.util
import json
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Callable, Sequence
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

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
        )
        self.root = folder / "photos"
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
        self.requests = '"GET /api/health HTTP/1.1" 200 OK'
        #: What fails: the first words of a command, or "answers <version>".
        self.fails: dict[str, BaseException] = {}
        #: The schema each version brings, by number.
        self.schemas: dict[int, int] = {}
        #: Called after a command ran, with its words.
        self.after: Callable[[list[str]], None] = lambda words: None
        self.publish(10)

    # -- the registry -----------------------------------------------------------------------

    def publish(self, number: int, *, deploy: str = "units", package: str | None = None) -> None:
        shutil.rmtree(self.registry, ignore_errors=True)
        (self.registry / "deploy" / "bin").mkdir(parents=True)
        (self.registry / "deploy" / "bin" / "script").write_text(deploy)
        (self.registry / "requirements.txt").write_text("numpy==2.5 --hash=sha256:00\n")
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
            case ["docker", "cp", "box:/release", folder]:
                shutil.copytree(self.registry, folder)
            case ["uv", "--no-config", "venv", *_, place]:
                (Path(place) / "bin").mkdir(parents=True)
            case ["uv", "--no-config", "pip", "install", *_, package] if package.endswith(".whl"):
                python = Path(words[words.index("--python") + 1])
                (python.parent / "image-roll").write_text(Path(package).read_text())
            case ["systemctl", "list-units", *_]:
                rows = [f"{name} loaded active running x" for name in self.up if "service" in name]
                rows.append("image-roll-web-firewall.service loaded active exited Admit two hosts")
                return "\n".join(rows)
            case ["systemctl", "show", *_, name]:
                return "active\n" if name in self.up else "inactive\n"
            case ["systemctl", "reset-failed", *names] if not set(names) <= self.up:
                raise upgrade.Broken("Unit not loaded")  # What systemd 257 says.
            case ["systemctl", "stop", *names]:
                self.up -= set(names)
            case ["systemctl", "start", *names]:
                self.up |= set(names)
            case ["journalctl", *_]:
                return self.requests
            case ["runuser", "-u", "image-roll", "--", "mkdir", "-p", folder]:
                Path(folder).mkdir(parents=True, exist_ok=True)
            case ["runuser", "-u", "image-roll", "--", "rm", "--", path]:
                Path(path).unlink()
            case ["runuser", "-u", "image-roll", "--", "sqlite3", "-bail", file, asked]:
                return self._sqlite3(file, asked)
            case ["systemd-run", *_, binary, "init"]:
                number = self.version
                assert Path(binary) == self.current / "bin" / "image-roll"
                if number in self.schemas:
                    with closing(sqlite3.connect(self.catalogue)) as database, database:
                        database.execute(f"PRAGMA user_version = {self.schemas[number]}")
                        database.execute("CREATE TABLE of_the_new_version (x)")
        return ""

    @staticmethod
    def _sqlite3(database: str, asked: str) -> str:
        with closing(sqlite3.connect(database)) as mine:
            verb, _, path = asked.partition(" ")
            if verb in (".backup", ".restore"):
                with closing(sqlite3.connect(path.strip("'"))) as other:
                    mine.backup(other) if verb == ".backup" else other.backup(mine)
                return ""
            return "\n".join(str(row[0]) for row in mine.execute(asked)) + "\n"

    def answers(self, *, fully: bool, seconds: float = 45) -> None:
        self.commands.append(["answers", str(self.version)])
        assert WEB in self.up
        if error := self.fails.get(f"answers {self.version}"):
            raise error

    def tell(self, title: str, message: str, *, urgent: bool = False) -> None:
        self.messages.append((f"URGENT {title}" if urgent else title, message))

    # -- a run, and what it left ------------------------------------------------------------

    def go(self, **asked: Any) -> int:
        return int(upgrade.Upgrade(self).run(**asked))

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
    """Every command of image-roll goes to the service user, and only wheels with the checksums
    CI tested are installed, so nothing of a package runs while root installs it."""
    machine.install(10)
    machine.publish(11)
    machine.go()

    mine = [words for words in machine.commands if any("bin/image-roll" in w for w in words)]
    assert mine
    for words in mine:
        assert words[0] == "systemd-run"
        assert {"--uid=image-roll", "--gid=image-roll", "--expand-environment=no"} <= set(words)
    installs = [words for words in machine.commands if words[2:4] == ["pip", "install"]]
    assert len(installs) == 2
    for words in installs:
        assert words[words.index("--only-binary") + 1] == ":all:"
        assert "--require-hashes" in words or "--no-deps" in words
    assert not any(words[:2] == ["docker", "run"] for words in machine.commands)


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
    folder.mkdir(parents=True)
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

    # The same files in a later version are.
    later = machine.messages[-1][1].split()[-1]
    machine.publish(13, deploy="another unit")
    assert machine.go(files_done=later) == 0
    assert machine.version == 13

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
        "systemd-run --quiet --wait --pipe --collect --expand-environment=no --uid=image-roll "
        "--gid=image-roll INIT",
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
            if words[-1] == "init":
                raise broken

        machine.after = half_a_migration
    else:
        machine.fails = {step: broken}

    assert machine.go() == upgrade.FAILED

    assert machine.version == 10
    assert machine.all_is_up()
    assert machine.tables == {"decisions"}
    assert machine.schema() == 13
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


def test_a_failed_way_back_is_urgent_and_the_next_run_tries_again(machine: Machine) -> None:
    machine.install(10)
    machine.publish(11)
    no = upgrade.Broken("no answer")
    machine.fails = {"answers 11": no, "answers 10": no}

    assert machine.go() == upgrade.FAILED
    [(title, _)] = machine.messages
    assert title == "URGENT Image roll is down"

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
    class PowerCut(BaseException):
        pass

    machine.install(10)
    machine.publish(11)
    machine.schemas = {11: 14}

    def cut(words: list[str]) -> None:
        if words[-1].startswith(f".{killed_after}") or words[-1] == killed_after:
            raise PowerCut

    machine.after = cut
    with pytest.raises(PowerCut):
        machine.go()
    assert not machine.all_is_up()
    machine.after = lambda words: None
    machine.schemas = {}

    machine.go()

    assert machine.version == left_with
    assert machine.all_is_up()
    assert machine.recall("switch.json") is None
    assert len(machine.messages) == 1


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
