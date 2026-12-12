"""scripts/check_tool_versions.py compares pinned tools with their latest stable release."""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from scripts import check_tool_versions as ctv

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "check_tool_versions.py"


def write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text))


def make_repo(
    root: Path,
    *,
    immich_go: str = "v0.32.0",
    exiftool: str = "13.68",
    uv: str = "0.13.15",
    node: str = "22.24.0",
    playwright: str = "1.66.0",
    locked_playwright: str = "1.66.0",
) -> Path:
    write(
        root,
        "Dockerfile",
        f"""\
        ARG UV_IMAGE=ghcr.io/astral-sh/uv:{uv}@sha256:{"a" * 64}
        ARG NODE_IMAGE=node:{node}-trixie-slim@sha256:{"b" * 64}
        ARG IMMICH_GO_VERSION={immich_go}
        ARG EXIFTOOL_TAG={exiftool}
        ARG EXIFTOOL_SHA={"c" * 40}
        """,
    )
    write(
        root,
        ".github/workflows/ci.yml",
        f"""\
        jobs:
          checks:
            steps:
              - name: Install exiftool
                env:
                  EXIFTOOL_TAG: "{exiftool}"
                  EXIFTOOL_SHA: {"c" * 40}
          e2e-shard:
            container:
              image: mcr.microsoft.com/playwright:v{playwright}-noble@sha256:{"d" * 64}
        """,
    )
    write(root, "frontend/.node-version", f"{node}\n")
    lock = {"packages": {"node_modules/@playwright/test": {"version": locked_playwright}}}
    write(root, "frontend/package-lock.json", json.dumps(lock))
    return root


def release(tag: str, *, prerelease: bool = False, draft: bool = False) -> dict[str, object]:
    return {"tag_name": tag, "prerelease": prerelease, "draft": draft}


def fake_fetch(
    *,
    immich_go: list[dict[str, object]] | None = None,
    uv: list[dict[str, object]] | None = None,
    exiftool: str = "13.68\n",
    node: list[dict[str, object]] | None = None,
) -> ctv.Fetch:
    bodies: dict[str, str] = {
        ctv.IMMICH_GO_URL: json.dumps(immich_go or [release("v0.32.0")]),
        ctv.UV_URL: json.dumps(uv or [release("0.13.15")]),
        ctv.EXIFTOOL_URL: exiftool,
        ctv.NODE_URL: json.dumps(node or [{"version": "v22.24.0", "lts": "Jod"}]),
    }

    def fetch(url: str) -> str:
        return bodies[url]

    return fetch


def by_name(results: list[ctv.Result]) -> dict[str, ctv.Result]:
    return {r.tool: r for r in results}


def test_current_pins_pass(tmp_path: Path) -> None:
    results = ctv.check(make_repo(tmp_path), fake_fetch())
    assert {r.status for r in results} == {"ok"}
    assert len(results) == 7


def test_an_old_pin_is_reported_behind(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, exiftool="13.55")
    results = by_name(ctv.check(repo, fake_fetch()))
    assert results["exiftool (Dockerfile)"].status == "behind"
    assert results["exiftool (ci.yml)"].status == "behind"
    assert results["immich-go"].status == "ok"
    assert ctv.exit_code(list(results.values())) == 1


def test_a_newer_prerelease_is_ignored(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    releases = [
        release("v0.33.0-rc.1", prerelease=True),
        release("v0.33.0-beta", prerelease=False),  # a tag with a suffix is never stable
        release("v0.34.0", draft=True),
        release("v0.32.0"),
    ]
    results = by_name(ctv.check(repo, fake_fetch(immich_go=releases)))
    assert results["immich-go"].status == "ok"
    assert results["immich-go"].latest == "0.32.0"


def test_a_stray_old_tag_with_a_high_number_does_not_win(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    releases = [release("v0.32.0"), release("v0.31.0"), release("1.21.3")]
    results = by_name(ctv.check(repo, fake_fetch(immich_go=releases)))
    assert results["immich-go"].status == "ok"
    assert results["immich-go"].latest == "0.32.0"


def test_a_stable_release_newer_than_the_pin_is_behind(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    releases = [release("v0.33.0-rc.1", prerelease=True), release("v0.33.0"), release("v0.32.0")]
    results = by_name(ctv.check(repo, fake_fetch(immich_go=releases)))
    assert results["immich-go"].status == "behind"
    assert results["immich-go"].latest == "0.33.0"


@pytest.mark.parametrize("bad", ["v0.32.0-rc.1", "latest", ""])
def test_an_unparseable_pin_is_an_error_never_a_pass(tmp_path: Path, bad: str) -> None:
    repo = make_repo(tmp_path, immich_go=bad)
    results = by_name(ctv.check(repo, fake_fetch()))
    assert results["immich-go"].status == "error"
    assert ctv.exit_code(list(results.values())) == 2


def test_a_missing_pin_is_an_error(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    (repo / "frontend" / ".node-version").unlink()
    results = by_name(ctv.check(repo, fake_fetch()))
    assert results["node (.node-version)"].status == "error"


def test_a_failed_fetch_is_an_error_never_a_pass(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)

    def broken(url: str) -> str:
        raise OSError("no network")

    results = ctv.check(repo, broken)
    # The Playwright image is compared with package-lock.json, so it needs no network.
    assert {r.tool for r in results if r.status == "error"} == {r.tool for r in results} - {
        "playwright image"
    }
    assert ctv.exit_code(results) == 2


def test_node_compares_with_the_latest_lts_release(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, node="22.24.0")
    node: list[dict[str, object]] = [
        {"version": "v27.0.0", "lts": False},  # a current, non-LTS release
        {"version": "v26.15.0", "lts": "Lithium"},
        {"version": "v22.24.0", "lts": "Jod"},
    ]
    results = by_name(ctv.check(repo, fake_fetch(node=node)))
    assert results["node (.node-version)"].status == "behind"
    assert results["node (.node-version)"].latest == "26.15.0"


def test_the_playwright_image_must_equal_the_locked_package(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, playwright="1.65.1", locked_playwright="1.66.0")
    results = by_name(ctv.check(repo, fake_fetch()))
    assert results["playwright image"].status == "behind"
    assert ctv.exit_code(list(results.values())) == 1


def test_a_playwright_image_ahead_of_the_lock_is_also_a_mismatch(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, playwright="1.67.0", locked_playwright="1.66.0")
    results = by_name(ctv.check(repo, fake_fetch()))
    assert results["playwright image"].status == "error"


def test_main_prints_one_line_per_tool_and_exits_non_zero_when_behind(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = make_repo(tmp_path, uv="0.13.0")
    code = ctv.main([str(repo)], fetch=fake_fetch())
    lines = capsys.readouterr().out.strip().splitlines()
    assert code == 1
    assert len(lines) == 7
    assert any(line.startswith("BEHIND") and "uv image" in line for line in lines)


def test_main_exits_zero_when_all_current(tmp_path: Path) -> None:
    assert ctv.main([str(make_repo(tmp_path))], fetch=fake_fetch()) == 0


def test_the_github_token_goes_only_to_github(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "secret-token")
    github = ctv.build_request("https://api.github.com/repos/x/y/releases")
    other = ctv.build_request("https://nodejs.org/dist/index.json")
    assert github.get_header("Authorization") == "Bearer secret-token"
    assert other.get_header("Authorization") is None
    assert github.get_header("User-agent") == "image-roll-version-check"
    assert other.get_header("User-agent") == "image-roll-version-check"


def test_no_token_means_no_authorization_header(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert ctv.build_request("https://api.github.com/x").get_header("Authorization") is None


def test_the_repository_pins_all_parse() -> None:
    pins = ctv.read_pins(REPO)
    assert [p.error for p in pins if p.error] == []
    assert {p.tool for p in pins} >= {
        "immich-go",
        "uv image",
        "node (.node-version)",
        "node (Dockerfile)",
        "exiftool (ci.yml)",
        "exiftool (Dockerfile)",
        "playwright image",
    }


def test_selftest_passes_offline() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--selftest"], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_dependabot_covers_the_four_ecosystems_weekly_and_grouped() -> None:
    text = (REPO / ".github" / "dependabot.yml").read_text()
    for ecosystem, directory in [
        ("uv", "/"),
        ("npm", "/frontend"),
        ("github-actions", "/"),
        ("docker", "/"),
    ]:
        assert f'package-ecosystem: "{ecosystem}"' in text
        assert f'directory: "{directory}"' in text
    assert text.count('interval: "weekly"') == 4
    assert text.count('- "*"') == 4
    assert "version: 2" in text
