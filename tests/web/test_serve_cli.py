"""``image-roll serve``."""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

import image_roll.cli
from image_roll.config import ENV_CATALOGUE_DB, ENV_PHOTOS_ROOT, Settings
from image_roll.web import cli as web_cli
from tests.demo.support import new_settings
from tests.web.support import BASE_URL


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Stand in for ``uvicorn.run`` and record what it was asked to serve."""
    calls: list[dict[str, Any]] = []

    def fake_run(app: Any, **options: Any) -> None:
        calls.append({"app": app, **options})

    monkeypatch.setattr(uvicorn, "run", fake_run)
    return calls


def run(argv: list[str], settings: Settings) -> int:
    """Run a command through a parser built the way ``image_roll.cli`` builds its own."""
    parser = argparse.ArgumentParser(prog="image-roll")
    web_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    code: int = args.handler(args, settings)
    return code


def test_serve_listens_on_localhost_port_8420_by_default(
    shared: Settings, served: list[dict[str, Any]]
) -> None:
    assert run(["serve"], shared) == 0

    (call,) = served
    assert (call["host"], call["port"]) == ("127.0.0.1", 8420)
    assert isinstance(call["app"], FastAPI)
    # The app it serves is the review API on this dataset.
    with TestClient(call["app"], base_url=BASE_URL) as client:
        assert client.get("/api/health").json()["dataset_ready"] is True
        assert len(client.get("/api/rolls").json()["rolls"]) == 1


def test_serve_takes_the_host_and_port_the_systemd_unit_and_the_image_pass(
    shared: Settings, served: list[dict[str, Any]]
) -> None:
    assert run(["serve", "--host", "0.0.0.0", "--port", "9000"], shared) == 0

    (call,) = served
    assert (call["host"], call["port"]) == ("0.0.0.0", 9000)


def test_serve_runs_one_process(shared: Settings, served: list[dict[str, Any]]) -> None:
    """The undo lock lives in the process, so more than one worker would break it."""
    run(["serve"], shared)

    assert served[0].get("workers", 1) in (None, 1)
    assert not served[0].get("reload", False)


@pytest.mark.parametrize("port", ["0", "70000", "http"])
def test_serve_refuses_a_port_that_is_no_port(
    shared: Settings, served: list[dict[str, Any]], port: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stopped:
        run(["serve", "--port", port], shared)

    assert stopped.value.code == 2
    assert "port" in capsys.readouterr().err
    assert served == []


def test_serve_on_a_dataset_that_is_not_set_up_says_so_and_still_starts(
    tmp_path: Path, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    settings = new_settings(tmp_path / "photos")

    assert run(["serve"], settings) == 0

    err = capsys.readouterr().err
    assert str(settings.catalogue_db) in err
    assert "image-roll init" in err
    assert len(served) == 1
    assert not settings.photos_root.exists()


def test_serve_says_which_host_names_it_answers_to(
    shared: Settings, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    """Inside a container it listens on every address, and still serves this machine's names."""
    run(["serve", "--host", "0.0.0.0"], shared)
    by_default = capsys.readouterr().err
    run(["serve"], replace(shared, allowed_hosts=("photos.example.com",)))
    named = capsys.readouterr().err
    run(["serve"], replace(shared, allowed_hosts=("*",)))
    any_host = capsys.readouterr().err

    assert "localhost, 127.0.0.1, ::1" in by_default
    assert "IMAGE_ROLL_ALLOWED_HOSTS" in by_default
    assert "photos.example.com" in named
    assert "whatever host name" in any_host
    with TestClient(served[1]["app"], base_url=BASE_URL) as client:
        assert client.get("/api/health").status_code == 400
        assert client.get("/api/health", headers={"Host": "photos.example.com"}).status_code == 200


def test_serve_registers_with_the_image_roll_command(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    served: list[dict[str, Any]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The lead lists the module in ``COMMAND_MODULES``; this is what happens once it is there."""
    monkeypatch.setattr(image_roll.cli, "COMMAND_MODULES", ("image_roll.web.cli",))
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(tmp_path / "photos"))
    monkeypatch.delenv(ENV_CATALOGUE_DB, raising=False)

    assert image_roll.cli.main(["serve", "--port", "8421"]) == 0

    assert served[0]["port"] == 8421
    capsys.readouterr()
    assert image_roll.cli.main([]) == 2
    assert "serve" in capsys.readouterr().err
