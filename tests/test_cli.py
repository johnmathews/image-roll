from __future__ import annotations

from pathlib import Path

import pytest

from image_roll import __version__
from image_roll.cli import main
from image_roll.config import ENV_PHOTOS_ROOT


def test_version_prints_the_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        main(["--version"])
    assert caught.value.code == 0
    assert capsys.readouterr().out.strip() == f"image-roll {__version__}"


def test_no_command_prints_help_and_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 2
    assert "paths" in capsys.readouterr().err


def test_unknown_command_exits_2_and_lists_the_commands(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as caught:
        main(["develop-film"])
    assert caught.value.code == 2
    err = capsys.readouterr().err
    assert "develop-film" in err
    assert "paths" in err


def test_paths_reports_each_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(tmp_path))
    (tmp_path / "00_inbox").mkdir()
    assert main(["paths"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert f"ok      {tmp_path / '00_inbox'}" in lines
    assert f"missing {tmp_path / '30_done'}" in lines


def test_a_missing_setting_is_an_error_message_not_a_traceback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv(ENV_PHOTOS_ROOT, raising=False)
    assert main(["paths"]) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: ")
    assert ENV_PHOTOS_ROOT in err
    assert "Traceback" not in err
