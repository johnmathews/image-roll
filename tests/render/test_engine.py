"""Finding darktable, and running it on one file."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

import pytest

from image_roll.config import Settings
from image_roll.render import engine as engine_module
from image_roll.render.engine import Engine, find_engine
from image_roll.render.errors import EngineError, FileNotRenderedError
from image_roll.render.recipe import RECIPE
from tests.render.stub import StubEngine


class Stopped(BaseException):
    """Stands in for a Ctrl-C."""


@pytest.fixture
def raw(tmp_path: Path) -> Path:
    path = tmp_path / "copy" / "photo.xyz"
    path.parent.mkdir()
    path.write_bytes(b"raw bytes")
    return path


@pytest.fixture
def work(tmp_path: Path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


def gone(process: int) -> bool:
    try:
        os.kill(process, 0)
    except ProcessLookupError:
        return True
    return False


# --- finding it ----------------------------------------------------------------------------


def test_the_right_version_is_found(settings: Settings, stub: StubEngine) -> None:
    assert find_engine(settings) == Engine(stub.program)


def test_darktable_gets_no_secret_when_it_is_asked_for_its_version(
    settings: Settings, stub: StubEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("IMAGE_ROLL_IMMICH_API_KEY", "secret")
    find_engine(settings)
    given = stub.version_environment
    assert "secret" not in given.values()
    assert {"PATH", "HOME", "LC_ALL"} <= given.keys()


def test_a_missing_engine_says_what_to_install(settings: Settings, tmp_path: Path) -> None:
    with pytest.raises(EngineError) as caught:
        find_engine(replace(settings, darktable_cli=str(tmp_path / "nowhere")))

    assert "not installed" in caught.value.message
    assert caught.value.hint is not None
    for word in ("darktable 5.8.0", "IMAGE_ROLL_DARKTABLE_CLI", "docs/runbook.md"):
        assert word in caught.value.hint


@pytest.mark.parametrize("version", ["5.8.1", "5.4.1", "5.8.0+12~gabc", "15.8.0"])
def test_another_version_is_refused(settings: Settings, stub: StubEngine, version: str) -> None:
    stub.says_version(f"darktable {version}\n")

    with pytest.raises(EngineError) as caught:
        find_engine(settings)

    assert f"is darktable {version}," in caught.value.message
    assert "5.8.0" in (caught.value.hint or "")


def test_a_program_that_is_not_darktable_is_refused(settings: Settings, stub: StubEngine) -> None:
    stub.says_version("something else 5.8.0")
    with pytest.raises(EngineError, match="did not say which version"):
        find_engine(settings)


def test_a_program_for_another_machine_is_refused(settings: Settings, stub: StubEngine) -> None:
    stub.program.write_bytes(b"\x7fELF not for this machine")
    with pytest.raises(EngineError, match="does not run"):
        find_engine(settings)


def test_a_program_that_never_answers_is_refused(
    settings: Settings, stub: StubEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    stub.program.write_text("#!/bin/sh\nexec sleep 60\n")
    monkeypatch.setattr(engine_module, "_VERSION_SECONDS", 0.01)
    with pytest.raises(EngineError, match="did not answer"):
        find_engine(settings)


# --- running it ----------------------------------------------------------------------------


def test_everything_darktable_writes_but_the_picture_goes_into_its_own_folder(
    stub: StubEngine, raw: Path, work: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DISPLAY", ":0")
    output = tmp_path / "out.tif"

    Engine(stub.program).develop(raw, RECIPE, output, work)

    [call] = stub.calls
    argv: list[str] = call["argv"]
    assert argv[:3] == [str(raw), str(work / "recipe.xmp"), str(output)]
    assert call["xmp"].encode() == RECIPE.xmp
    core = argv[argv.index("--core") :]
    assert "--disable-opencl" in core
    assert core[core.index("--library") + 1] == ":memory:"
    for option in ("--configdir", "--cachedir", "--tmpdir"):
        folder = Path(core[core.index(option) + 1])
        assert folder.is_absolute() and folder.parent == work
    given = [core[place + 1] for place, part in enumerate(core) if part == "--conf"]
    assert given == list(RECIPE.settings)
    assert argv[3 : argv.index("--core")] == list(RECIPE.options)
    assert call["env"]["HOME"] == str(work / "home")
    assert "DISPLAY" not in call["env"]
    assert Path(call["cwd"]).samefile(work)
    assert output.is_file()


def test_relative_paths_are_made_absolute(
    stub: StubEngine, raw: Path, work: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    relative = [path.relative_to(tmp_path) for path in (raw, tmp_path / "out.tif", work)]

    Engine(stub.program).develop(relative[0], RECIPE, relative[1], relative[2])

    assert all(Path(part).is_absolute() for part in stub.calls[0]["argv"][:3])
    assert (tmp_path / "out.tif").is_file()


def test_an_exit_code_of_1_with_a_picture_is_no_failure(
    stub: StubEngine, raw: Path, work: Path, tmp_path: Path
) -> None:
    stub.goes("exit 1")
    Engine(stub.program).develop(raw, RECIPE, tmp_path / "out.tif", work)
    assert (tmp_path / "out.tif").is_file()


def test_no_picture_is_a_failure_whatever_the_exit_code_and_quotes_the_log(
    stub: StubEngine, raw: Path, work: Path, tmp_path: Path
) -> None:
    stub.goes("nothing")
    with pytest.raises(FileNotRenderedError) as caught:
        Engine(stub.program).develop(raw, RECIPE, tmp_path / "out.tif", work)
    assert "exit code 0" in caught.value.message
    assert "no pixels came out" in caught.value.message


def test_a_darktable_killed_by_the_system_is_named_as_out_of_memory(
    stub: StubEngine, raw: Path, work: Path, tmp_path: Path
) -> None:
    stub.goes("killed")
    with pytest.raises(FileNotRenderedError, match="signal 9, most likely because it ran out of"):
        Engine(stub.program).develop(raw, RECIPE, tmp_path / "out.tif", work)


def test_a_darktable_that_hangs_is_stopped(
    stub: StubEngine, raw: Path, work: Path, tmp_path: Path
) -> None:
    stub.goes("held")
    with pytest.raises(FileNotRenderedError, match="stopped after 0 seconds"):
        Engine(stub.program).develop(raw, RECIPE, tmp_path / "out.tif", work, time_limit=0)


def test_no_darktable_is_left_behind_when_the_run_is_stopped(
    stub: StubEngine, raw: Path, work: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stub.goes("held")
    monkeypatch.setattr(engine_module, "_TICK_SECONDS", 0.01)

    def stop_once_it_hangs() -> None:
        if stub.held.exists():
            raise Stopped

    with pytest.raises(Stopped):
        Engine(stub.program).develop(
            raw, RECIPE, tmp_path / "out.tif", work, alive=stop_once_it_hangs
        )

    assert gone(int(stub.held.read_text()))
    stub.held.unlink()


def test_darktable_is_told_to_end_with_the_command_where_the_system_can(
    stub: StubEngine, raw: Path, work: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``setpriv`` is Linux's. It becomes darktable, so there is no process in between."""
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "setpriv").write_text(
        f'#!/bin/sh\necho "$1 $2" > "{tools}/asked"\nshift 2\nexec "$@"\n'
    )
    (tools / "setpriv").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tools}:/usr/bin:/bin")

    Engine(stub.program).develop(raw, RECIPE, tmp_path / "out.tif", work)

    assert (tools / "asked").read_text() == "--pdeathsig KILL\n"
    assert stub.calls[0]["argv"][0] == str(raw)


def test_a_program_that_went_away_stops_the_run(raw: Path, work: Path, tmp_path: Path) -> None:
    with pytest.raises(EngineError, match="does not run"):
        Engine(tmp_path / "gone").develop(raw, RECIPE, tmp_path / "out.tif", work)
