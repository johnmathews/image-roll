"""``image-roll init``: the dataset folders and the catalogue database."""

from __future__ import annotations

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

import image_roll.cli
from image_roll.catalogue import cli as catalogue_cli
from image_roll.catalogue import db
from image_roll.catalogue.store import Catalogue
from image_roll.config import ENV_CATALOGUE_DB, ENV_PHOTOS_ROOT, Settings
from image_roll.errors import ConfigError

LATEST = db.discover_migrations()[-1].version


def run(argv: list[str], settings: Settings) -> int:
    """Run a command through a parser built the way ``image_roll.cli`` builds its own."""
    parser = argparse.ArgumentParser(prog="image-roll")
    catalogue_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    code: int = args.handler(args, settings)
    return code


@pytest.fixture
def fresh(tmp_path: Path) -> Settings:
    """Settings for a dataset root that does not exist yet."""
    return Settings(photos_root=tmp_path / "photos")


def version(path: Path) -> int:
    with closing(sqlite3.connect(path, autocommit=True)) as connection:
        return int(connection.execute("PRAGMA user_version").fetchone()[0])


def test_init_creates_every_dataset_folder_and_the_database(
    fresh: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert not fresh.photos_root.exists()

    assert run(["init"], fresh) == 0

    for folder in fresh.layout():
        assert folder.is_dir()
    assert fresh.catalogue_db.is_file()
    assert version(fresh.catalogue_db) == LATEST
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        *(f"created  {folder}" for folder in fresh.layout()),
        f"created  {fresh.catalogue_db} (catalogue, schema version {LATEST})",
    ]


def test_init_is_safe_to_run_twice(fresh: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(["init"], fresh) == 0
    with Catalogue.open(fresh.catalogue_db) as catalogue:
        catalogue.create_roll("kept", "test", [], actor="test")
    (fresh.inbox / "kept").mkdir()
    (fresh.inbox / "kept" / "photo.jpg").write_bytes(b"original")
    before = fresh.catalogue_db.read_bytes()
    capsys.readouterr()

    assert run(["init"], fresh) == 0

    assert fresh.catalogue_db.read_bytes() == before
    assert (fresh.inbox / "kept" / "photo.jpg").read_bytes() == b"original"
    with Catalogue.open(fresh.catalogue_db) as catalogue:
        assert [roll.name for roll in catalogue.list_rolls()] == ["kept"]
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        *(f"exists   {folder}" for folder in fresh.layout()),
        f"exists   {fresh.catalogue_db} (catalogue, schema version {LATEST})",
    ]


def test_init_creates_only_what_is_missing(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.done.rmdir()

    assert run(["init"], settings) == 0

    lines = capsys.readouterr().out.splitlines()
    assert f"created  {settings.done}" in lines
    assert f"exists   {settings.inbox}" in lines
    assert settings.done.is_dir()


def test_init_puts_the_database_where_the_setting_says(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    local = tmp_path / "local-disk" / "state" / "catalogue.db"
    settings = Settings(photos_root=tmp_path / "photos", catalogue_db_override=local)

    assert run(["init"], settings) == 0

    assert local.is_file()
    assert not (settings.cull / "catalogue.db").exists()
    assert f"created  {local} (catalogue, schema version {LATEST})" in capsys.readouterr().out


def test_init_reports_an_upgrade_of_an_older_database(
    fresh: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fresh.ensure_layout()
    fresh.catalogue_db.touch()  # an empty file is a database at schema version 0

    assert run(["init"], fresh) == 0

    assert version(fresh.catalogue_db) == LATEST
    assert (
        f"upgraded {fresh.catalogue_db} (catalogue, schema version 0 to {LATEST})"
        in capsys.readouterr().out
    )


def test_init_with_a_file_in_the_way_of_a_folder_says_which(tmp_path: Path) -> None:
    settings = Settings(photos_root=tmp_path / "photos")
    settings.photos_root.mkdir()
    settings.inbox.write_text("a file where the inbox folder belongs")

    with pytest.raises(ConfigError) as caught:
        run(["init"], settings)

    assert str(settings.inbox) in caught.value.message
    assert caught.value.hint is not None
    assert ENV_PHOTOS_ROOT in caught.value.hint
    assert not settings.catalogue_db.exists()


def test_init_registers_with_the_image_roll_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The lead lists the module in ``COMMAND_MODULES``; this is what happens once it is there."""
    monkeypatch.setattr(image_roll.cli, "COMMAND_MODULES", ("image_roll.catalogue.cli",))
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(tmp_path / "photos"))
    monkeypatch.delenv(ENV_CATALOGUE_DB, raising=False)

    assert image_roll.cli.main(["init"]) == 0
    assert (tmp_path / "photos" / "10_cull" / "catalogue.db").is_file()
    capsys.readouterr()

    assert image_roll.cli.main([]) == 2
    assert "init" in capsys.readouterr().err


def test_an_unusable_database_is_an_error_message_through_the_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(image_roll.cli, "COMMAND_MODULES", ("image_roll.catalogue.cli",))
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(tmp_path / "photos"))
    blocked = tmp_path / "not-a-database.db"
    blocked.write_bytes(b"holiday photo" * 500)
    monkeypatch.setenv(ENV_CATALOGUE_DB, str(blocked))

    assert image_roll.cli.main(["init"]) == 1

    err = capsys.readouterr().err
    assert err.startswith("error: ")
    assert str(blocked) in err
    assert "Traceback" not in err
